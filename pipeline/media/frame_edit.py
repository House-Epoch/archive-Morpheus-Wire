"""Changing one picture because the user asked, in words.

A user looks at a frame and says something about it. There are only two things
they can mean, and telling them apart is the whole job:

* **"get new image"** — draw this shot again. Everything about the current
  picture is up for grabs; the story is what it is and the render was simply not
  good. This does not edit anything: it clears the picture's record so the next
  image run redraws it, priced through the ordinary spend plan like any other
  render, because a redraw is a real charge.

* **"edit image"** — change *this* picture and leave the rest of it alone. The
  composition, the light, the location, the staging and everyone else in the
  shot are already what was asked for. Only one thing is wrong.

Reaching for a redraw when an edit was meant is the expensive mistake, and it is
invisible: the frame that comes back satisfies the same description, so nothing
flags it, but the character now sits at a different angle, the lamp falls
differently and the prop has moved across the desk. Nobody asked for any of
that. On a 34-frame film it is also 34 new pictures instead of 23 edits.

The edit prompts address their images by number, so :func:`plan_image_edit`
returns them ordered and the handler sends them exactly so. Image 1 is always
the picture being edited — it is the structure being kept.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from pipeline.media.references import cast_reference_index, frame_reference_paths
from pipeline.storyatom.graph_handle import StoryAtomGraph

LOGGER = logging.getLogger(__name__)

#: Phrases that mean "draw it again" rather than "change this one".
REDRAW_TRIGGERS = ("get new image", "new image", "redraw", "regenerate")

#: Phrases that mean "change this picture, keep its structure".
EDIT_TRIGGERS = ("edit image", "edit this", "change this image")

#: The structure-preserving edit, in the same voice as the swap preset.
#:
#: "image 1" is named explicitly because the model is being told which of its
#: inputs is the thing it must not restructure.
EDIT_IMAGE_PROMPT = (
    "edit image only. Maintain the structure of image 1 — its composition, camera, "
    "staging, lighting and everything not named in this instruction. {instruction}. "
    "Use the images that follow as the reference for anything introduced, blended "
    "into the scene with proportionate adjustments needed. Maintain everything else "
    "without changing."
)


class FrameEditError(RuntimeError):
    """A frame edit could not be planned or carried out."""


@dataclass(frozen=True, slots=True)
class EditPlan:
    """One picture to edit: the instruction, and the images it addresses."""

    picture_cid: str
    prompt: str
    images: tuple[Path, ...]

    @property
    def target(self) -> Path:
        return self.images[0]


def classify_request(text: str) -> str:
    """``"redraw"``, ``"edit"``, or ``""`` when the user named neither.

    Checked longest-phrase-first so "get new image" is not read as an edit
    merely because it also contains the word "image".
    """
    lowered = str(text or "").strip().lower()
    if not lowered:
        return ""
    for phrase in REDRAW_TRIGGERS:
        if phrase in lowered:
            return "redraw"
    for phrase in EDIT_TRIGGERS:
        if phrase in lowered:
            return "edit"
    return ""


def best_references(sa: StoryAtomGraph, picture: Any) -> list[Path]:
    """The rendered references this shot is actually drawn from.

    Cast state plates first (the wardrobe the shot names), then the props and
    the location. This is the same resolution the renderer uses, so an edit
    introduces the same likeness the frame was composed with rather than a
    second opinion about it.
    """
    project_dir = Path(sa.project_dir)
    references = sa.frame_reference_ids(picture)
    paths = list(frame_reference_paths(project_dir, references))

    index = cast_reference_index(project_dir)
    for key in [*(references.get("props") or []), *(references.get("prop_modes") or []),
                references.get("location") or ""]:
        record = index.get(str(key).strip())
        if not record:
            continue
        candidate = project_dir / str(record.get("path") or "")
        if candidate.is_file() and candidate not in paths:
            paths.append(candidate)
    return paths


def plan_image_edit(
    sa: StoryAtomGraph,
    picture_cid: str,
    instruction: str,
    *,
    extra_images: Sequence[Path] = (),
) -> EditPlan:
    """What to send, in order, to change this picture as asked.

    ``extra_images`` are appended after the shot's own references, for callers
    that already know what the edit introduces — a recast supplies the old and
    new look of the character, and the swap prompt names them by position.
    """
    cid = str(picture_cid).strip()
    picture = next((item for item in sa.pictures() if item.cid == cid), None)
    if picture is None:
        raise FrameEditError(f"no picture {cid} in the graph")

    rel = sa.image_artifact(cid)
    if not rel:
        raise FrameEditError(
            f"{cid} has no rendered picture to edit; ask for a new image instead"
        )
    target = Path(sa.project_dir) / rel
    if not target.is_file():
        raise FrameEditError(f"{cid} records an image that is not on disk: {rel}")

    text = str(instruction or "").strip().rstrip(".")
    if not text:
        raise FrameEditError("an edit needs an instruction saying what to change")

    images = [target, *best_references(sa, picture), *[Path(p) for p in extra_images]]
    return EditPlan(
        picture_cid=cid,
        prompt=EDIT_IMAGE_PROMPT.format(instruction=text),
        images=tuple(images),
    )


#: Stamped on a picture the user has asked to be drawn again.
#:
#: Any value that cannot equal a real fingerprint would do; a readable one means
#: that a person looking at production state can see *why* the shot is queued.
REDRAW_SENTINEL = "redraw-requested"


def mark_for_redraw(sa: StoryAtomGraph, picture_cid: str) -> bool:
    """Record that this picture is no longer the one wanted.

    Deliberately not a render. A redraw is a real charge, so it goes through the
    ordinary spend plan with everything else rather than being spent here on the
    side — the same reason nothing in the media workflow renders without an
    authorized plan in hand.

    Also deliberately not a deletion. `save_production_state` unions what it is
    given with what is already on disk, so that a worker holding a stale copy
    cannot erase an artifact it never observed — which means a removed row comes
    straight back on the next save. The fingerprint is overwritten instead:
    live fields win for the cid being saved, so this survives, and
    :meth:`~StoryAtomGraph.unit_is_current` reads a stamp that cannot match
    today's inputs and reports the shot as stale.
    """
    cid = str(picture_cid).strip()
    artifacts = sa.production.get("artifacts")
    if not isinstance(artifacts, dict) or cid not in artifacts:
        # Never drawn, so already not current and nothing to invalidate.
        return False
    sa.stamp_image(
        cid,
        image_artifact_id=str((artifacts.get(cid) or {}).get("image_artifact_id") or ""),
        input_hash=REDRAW_SENTINEL,
    )
    sa.save_production()
    LOGGER.info("picture_marked_for_redraw cid=%s", cid)
    return True


async def run_image_edit(
    sa: StoryAtomGraph,
    plans: Sequence[EditPlan],
    *,
    handler: Any,
    keep_previous: Callable[[Path], Any] | None = None,
    publish: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Apply each edit, keeping the picture it replaces."""
    from pipeline.handlers.models import ImageEditInput

    edited: list[str] = []
    failed: dict[str, str] = {}
    units = {picture.cid: picture for picture in sa.pictures()}

    async with handler:
        for plan in plans:
            try:
                output = await handler.generate(
                    ImageEditInput(
                        frame_id=plan.picture_cid,
                        prompt=plan.prompt,
                        images=list(plan.images),
                        output_dir=Path(sa.project_dir),
                    )
                )
                if not getattr(output, "success", False):
                    raise FrameEditError(getattr(output, "error", "") or "edit returned no image")
                produced = Path(getattr(output, "image_path", "") or "")
                if not produced.is_file():
                    raise FrameEditError("edit reported success with no image on disk")

                if keep_previous is not None:
                    keep_previous(plan.target)
                produced.replace(plan.target)

                rel = plan.target.relative_to(Path(sa.project_dir)).as_posix()
                unit = units.get(plan.picture_cid)
                if unit is not None:
                    sa.stamp_image(
                        plan.picture_cid,
                        image_artifact_id=rel,
                        prompt=plan.prompt,
                        input_hash=sa.unit_input_hash(unit),
                    )
                edited.append(rel)
                if publish is not None:
                    publish(rel)
            except Exception as exc:  # noqa: BLE001 - one shot must not kill the pass
                LOGGER.warning("image_edit_failed cid=%s", plan.picture_cid, exc_info=True)
                failed[plan.picture_cid] = f"{type(exc).__name__}: {exc}"

    sa.save_production()
    return {"edited": edited, "failed": failed, "total": len(edited)}


__all__ = [
    "EDIT_IMAGE_PROMPT",
    "EDIT_TRIGGERS",
    "REDRAW_TRIGGERS",
    "EditPlan",
    "FrameEditError",
    "best_references",
    "classify_request",
    "mark_for_redraw",
    "plan_image_edit",
    "run_image_edit",
]
