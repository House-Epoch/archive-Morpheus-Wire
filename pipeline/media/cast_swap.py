"""Recasting somebody, mechanically, without redrawing the film.

A user says "make the crow a cat" or "make the keeper a man". That is four
steps, and every one of them is mechanical once the first has been answered:

1. find the cast member they meant — :func:`~pipeline.storyatom.agent_edit.find_nodes`
2. change their authored details — :func:`~pipeline.storyatom.agent_edit.edit_node`
3. redraw their base and their state references
4. swap them into the shots they appear in

Step 4 is what this module is for, and why it is a swap rather than a re-render.
Every shot the character appears in is now wrong in exactly one respect: the
staging, the light, the location, the other characters and the composition are
all still what was asked for. Re-rendering those shots from their prompts throws
that away and draws new pictures that merely satisfy the same description
again — the keeper sits at a different angle, the lamp falls differently, the
ledger moves across the desk. Nobody asked for any of that, and on a 34-frame
film it is 34 new pictures instead of 23 edits.

The swap needs one thing the pipeline did not previously keep: **what the
character used to look like**. Redrawing the references overwrites it, so
:func:`snapshot_cast_references` copies the current plates aside first. Do that
before step 3, not after — the snapshot is the "previous" image the edit prompt
points at, and once the reference has been redrawn there is nothing left to
point to.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from pipeline.media.references import cast_reference_index
from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph

LOGGER = logging.getLogger(__name__)

#: Where the pre-edit look of a cast member is kept.
PREVIOUS_REL_DIR = Path("cast") / "previous"

#: Where a frame's pre-swap copy is kept, so a recast can be undone.
PRE_SWAP_REL_DIR = Path("frames") / "pre_swap"

#: The edit instruction, as the operator wrote it.
#:
#: Reproduced verbatim, including its own spelling. A generation prompt is not
#: prose to be tidied: it is the input that decides what the model does, and
#: "correcting" it is changing the behaviour of every swap without saying so.
#: The bracketed names are the only substitution.
# The operator's words (2026-09-04), kept verbatim including spelling: a
# generation prompt is an input, not prose.
SWAP_PROMPT = (
    "edit image swap the entity defined with the new entity proffessionally seemlessly "
    "merged with the new lighting and coloring, maintain targets pose and position. "
    "Swap out the entity of image 2 {previous_name} with the new entity image3 "
    "{current_name}. Maintain everything else without changing."
)


class CastSwapError(RuntimeError):
    """A recast could not be carried out."""


@dataclass(frozen=True, slots=True)
class SwapTarget:
    """One shot to edit, with its three images in the order the prompt means."""

    picture_cid: str
    state_id: str
    target_image: Path
    previous_reference: Path
    current_reference: Path

    @property
    def ordered_images(self) -> tuple[Path, Path, Path]:
        return (self.target_image, self.previous_reference, self.current_reference)


@dataclass
class SwapReport:
    """What was edited, what was skipped, and why."""

    swapped: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "swapped": list(self.swapped),
            "failed": dict(self.failed),
            "skipped": dict(self.skipped),
            "total": len(self.swapped),
        }


def _owns(cast_id: str, rel_path: str) -> bool:
    """Is this reference file a picture of ``cast_id``?

    Read off the filename, which carries the whole identity in order
    (``cast_keeper_age_keeper_adult_state_keeper_lighthouse_working``). Matching
    on the cid alone would be wrong in both directions: ``cast_wren`` is a
    prefix of nothing else here, but a bare ``in`` test would make ``cast_ren``
    match ``cast_wren``'s files.
    """
    stem = Path(rel_path).stem
    return stem == cast_id or stem.startswith(f"{cast_id}_")


def snapshot_cast_references(project_dir: Path | str, cast_id: str) -> dict[str, str]:
    """Keep what this cast member looks like now, before they are redrawn.

    Returns ``{owning cid: relative path of the kept copy}``. Call this *before*
    re-rendering the references: afterwards the old look no longer exists
    anywhere, and the swap prompt has nothing to point at when it says "the
    entity of image 2".

    Snapshots are overwritten rather than accumulated. The prompt wants the
    look being replaced — the one immediately previous — not a history of every
    look the character has ever had.
    """
    root = Path(project_dir)
    target_dir = root / PREVIOUS_REL_DIR
    kept: dict[str, str] = {}

    for cid, record in cast_reference_index(root).items():
        rel = str(record.get("path") or "")
        if not rel or not _owns(cast_id, rel):
            continue
        source = root / rel
        if not source.is_file():
            continue
        target_dir.mkdir(parents=True, exist_ok=True)
        destination = target_dir / source.name
        shutil.copy2(source, destination)
        kept[cid] = destination.relative_to(root).as_posix()

    LOGGER.info(
        "cast_reference_snapshot cast=%s kept=%d cids=%s",
        cast_id,
        len(kept),
        ",".join(sorted(kept)) or "(none)",
    )
    return kept


def previous_reference_index(project_dir: Path | str, cast_id: str) -> dict[str, str]:
    """The snapshot taken by :func:`snapshot_cast_references`, read back."""
    root = Path(project_dir)
    directory = root / PREVIOUS_REL_DIR
    if not directory.is_dir():
        return {}
    from pipeline.media.references import _split_owning_cid

    index: dict[str, str] = {}
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if not _owns(cast_id, rel):
            continue
        cid, _kind = _split_owning_cid(path.stem)
        if cid:
            index.setdefault(cid, rel)
    return index


def swap_targets(
    sa: StoryAtomGraph,
    cast_id: str,
    *,
    previous: dict[str, str] | None = None,
) -> tuple[list[SwapTarget], dict[str, str]]:
    """Every shot showing ``cast_id``, paired with its three images.

    Returns ``(targets, skipped)``. A shot is skipped rather than guessed at
    when any of the three is missing — an edit addressed by position cannot be
    sent short, because "the entity of image 2" would then address whatever
    landed in that slot instead and the swap would replace the wrong thing.
    """
    project_dir = sa.project_dir
    kept = previous_reference_index(project_dir, cast_id) if previous is None else previous
    current = cast_reference_index(project_dir)

    targets: list[SwapTarget] = []
    skipped: dict[str, str] = {}

    for picture in sa.pictures():
        references = sa.frame_reference_ids(picture)
        entry = next(
            (
                item
                for item in references.get("cast") or []
                if str(item.get("cast_id") or "").strip() == cast_id
            ),
            None,
        )
        if entry is None:
            continue

        state_id = str(entry.get("state_id") or "").strip()
        frame_rel = sa.image_artifact(picture.cid)
        if not frame_rel:
            skipped[picture.cid] = "no rendered frame to edit"
            continue
        frame_image = project_dir / frame_rel
        if not frame_image.is_file():
            skipped[picture.cid] = f"frame image missing on disk: {frame_rel}"
            continue

        previous_rel = kept.get(state_id) or kept.get(str(entry.get("age_id") or "")) or kept.get(cast_id)
        if not previous_rel:
            skipped[picture.cid] = (
                f"no snapshot of the previous look for {state_id or cast_id}; "
                "snapshot_cast_references must run before the references are redrawn"
            )
            continue

        current_record = current.get(state_id) or current.get(str(entry.get("age_id") or "")) or current.get(cast_id)
        if not current_record:
            skipped[picture.cid] = f"no rendered reference for {state_id or cast_id} to swap in"
            continue

        targets.append(
            SwapTarget(
                picture_cid=picture.cid,
                state_id=state_id,
                target_image=frame_image,
                previous_reference=project_dir / previous_rel,
                current_reference=project_dir / str(current_record.get("path") or ""),
            )
        )

    if skipped:
        LOGGER.info("cast_swap_skipped cast=%s count=%d", cast_id, len(skipped))
    return targets, skipped


def swap_prompt(previous_name: str, current_name: str) -> str:
    """The operator's instruction with the two names filled in."""
    return SWAP_PROMPT.format(
        previous_name=str(previous_name or "").strip(),
        current_name=str(current_name or "").strip(),
    )


async def run_cast_swap(
    sa: StoryAtomGraph,
    targets: Sequence[SwapTarget],
    *,
    handler: Any,
    previous_name: str,
    current_name: str,
    report: SwapReport | None = None,
    publish: Callable[[str], None] | None = None,
) -> SwapReport:
    """Edit each shot, keeping the picture it replaces.

    The pre-swap frame is copied aside before the new one takes its name, the
    same way the graph keeps the copy an edit replaced: a recast is a judgement
    call, and the operator has to be able to look at what it was.
    """
    from pipeline.handlers.models import ImageEditInput

    out = report if report is not None else SwapReport()
    prompt = swap_prompt(previous_name, current_name)
    units = {picture.cid: picture for picture in sa.pictures()}

    async with handler:
        for target in targets:
            try:
                output = await handler.generate(
                    ImageEditInput(
                        frame_id=target.picture_cid,
                        prompt=prompt,
                        # The swap prompt says "image 2" and "image3"; this
                        # tuple is what those words point at.
                        images=list(target.ordered_images),
                        output_dir=sa.project_dir,
                    )
                )
                if not getattr(output, "success", False):
                    raise CastSwapError(getattr(output, "error", "") or "swap returned no image")
                produced = Path(getattr(output, "image_path", "") or "")
                if not produced.is_file():
                    raise CastSwapError("swap reported success with no image on disk")

                _keep_pre_swap_copy(sa.project_dir, target.target_image)
                produced.replace(target.target_image)

                rel = target.target_image.relative_to(sa.project_dir).as_posix()
                unit: PictureUnit | None = units.get(target.picture_cid)
                if unit is not None:
                    # Stamped with the fingerprint of the *edited* story, so the
                    # shot reads as current and is not redrawn again by the next
                    # paid run for something this swap has already fixed.
                    sa.stamp_image(
                        target.picture_cid,
                        image_artifact_id=rel,
                        prompt=prompt,
                        input_hash=sa.unit_input_hash(unit),
                    )
                out.swapped.append(rel)
                if publish is not None:
                    publish(rel)
            except Exception as exc:  # noqa: BLE001 - one shot must not kill the recast
                LOGGER.warning(
                    "cast_swap_failed cid=%s", target.picture_cid, exc_info=True
                )
                out.failed[target.picture_cid] = f"{type(exc).__name__}: {exc}"

    sa.save_production()
    return out


def _keep_pre_swap_copy(project_dir: Path, frame_image: Path) -> Path | None:
    """Copy the frame aside before the swap takes its name."""
    try:
        destination = project_dir / PRE_SWAP_REL_DIR / frame_image.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            # Only the original is kept. A second recast of the same frame must
            # not overwrite the picture the first one replaced.
            shutil.copy2(frame_image, destination)
        return destination
    except OSError:
        LOGGER.warning("cast_swap_backup_failed frame=%s", frame_image.name, exc_info=True)
        return None


__all__ = [
    "PRE_SWAP_REL_DIR",
    "PREVIOUS_REL_DIR",
    "SWAP_PROMPT",
    "CastSwapError",
    "SwapReport",
    "SwapTarget",
    "previous_reference_index",
    "run_cast_swap",
    "snapshot_cast_references",
    "swap_prompt",
    "swap_targets",
]
