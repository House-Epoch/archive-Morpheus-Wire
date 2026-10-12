"""Swap an entity in every shot it appears in — an edit, not a redraw (WP-11 O6, O8).

Two ways a shot gets its new face:

* **swap** — three images by position: the frame, the plate the entity *used*
  to look like, the plate it looks like now. The instruction is the operator's
  own ``cast_swap.SWAP_PROMPT``. This is the path when a snapshot of the
  previous look exists (a recast: the references were redrawn and
  :func:`pipeline.media.cast_swap.snapshot_cast_references` kept the old one).
* **replace** — two images: the frame and the new plate, with the
  ``replace_entity`` preset and an agent-written ``prior_description`` that
  pins *which* figure in this frame is being replaced. This is the path when
  there is no previous plate to point at — a fresh upload replacing someone
  the pipeline never drew that way — and it is why the description is
  derived from the frame's own blocking rather than invented.

Both keep the picture that was replaced (``frames/pre_swap/``) and stamp the
edited frame with the story's fingerprint **and the new bytes' hash**, so the
clip that starts on this still goes stale and the next video run redraws it
from the swapped picture. Props follow the same two paths as cast.

Money: :func:`run_entity_swap_lane` prices every edit as one frame image at
the ``frames`` stage and reserves each item before the provider call, exactly
as the frame lane does, so a swap spends only under the same consent frames
do.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from media.paths import prop_image_path
from pipeline.media.cast_swap import (
    PRE_SWAP_REL_DIR,
    SwapReport,
    _keep_pre_swap_copy,
    previous_reference_index,
    swap_prompt,
)
from pipeline.media.references import cast_reference_index
from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph, open_story_atom_graph

LOGGER = logging.getLogger("morpheuswire.entity_swap")

#: Where the swap request the chat approved is kept for the worker.
SWAP_SPEC_REL_DIR = Path("reports") / "swaps"
#: Where a prop's previous plate is kept before a recast.
PROP_PREVIOUS_REL_DIR = Path("props") / "previous"

_CAST_PREFIXES = ("cast_", "xtr_", "crd_")


class EntitySwapError(RuntimeError):
    """A swap could not be planned."""


@dataclass(frozen=True, slots=True)
class SwapEdit:
    """One frame to edit, with its images in the order the prompt means."""

    picture_cid: str
    mode: str  # "swap" | "replace"
    prompt: str
    images: tuple[Path, ...]
    current_rel: str
    previous_rel: str = ""

    @property
    def target_image(self) -> Path:
        return self.images[0]


@dataclass(slots=True)
class SwapPlan:
    entity_id: str
    entity_name: str
    edits: list[SwapEdit] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)

    @property
    def frame_ids(self) -> list[str]:
        return [edit.picture_cid for edit in self.edits]

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "frames": self.frame_ids,
            "edits": [
                {
                    "frame_id": edit.picture_cid,
                    "mode": edit.mode,
                    "current_reference": edit.current_rel,
                    "previous_reference": edit.previous_rel,
                    "prompt": edit.prompt,
                }
                for edit in self.edits
            ],
            "skipped": dict(self.skipped),
        }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _text(value: Any) -> str:
    return str(value or "").strip()


def entity_display_name(sa: StoryAtomGraph, entity_id: str) -> str:
    node = sa.node(entity_id) or {}
    name = _text(node.get("name") or node.get("title"))
    if name:
        return name
    for prefix in (*_CAST_PREFIXES, "prop_"):
        if entity_id.startswith(prefix):
            return entity_id[len(prefix):].replace("_", " ").strip().title()
    return entity_id


def is_cast_entity(entity_id: str) -> bool:
    return entity_id.startswith(_CAST_PREFIXES)


def prior_description(sa: StoryAtomGraph, picture: PictureUnit, entity_id: str, entity_name: str) -> str:
    """Which figure in *this* frame is being replaced, from the frame's blocking.

    The ``replace_entity`` preset asks the model to change "only the targeted
    cast {prior_description}"; a bare name is not enough when two people wear
    the same suit. Blocking marks carry placement and facing per subject, so
    the description says where the figure stands and which way it faces.
    """
    position = picture.fields.get("position") if isinstance(picture.fields.get("position"), dict) else {}
    for mark in position.get("mark") or []:
        if not isinstance(mark, dict) or _text(mark.get("subject")) != entity_id:
            continue
        parts = [entity_name]
        placement = _text(mark.get("placement"))
        facing = _text(mark.get("facing"))
        looking = _text(mark.get("looking"))
        if placement:
            parts.append(placement)
        if facing:
            parts.append(f"facing {facing}")
        if looking:
            parts.append(f"looking {looking}")
        return ", ".join(parts)
    return entity_name


def entity_look_text(sa: StoryAtomGraph, entity_id: str, state_id: str = "", age_id: str = "") -> str:
    """The person's written look, from the graph, to accompany the plate.

    A plate alone was not enough live (2026-09-03): the provider kept the
    wrong face and added the hat. The words that tell one man from another
    are on the nodes — colouring and description on the cast, face/hair/build
    on the age, headwear on the state — so they go into the edit instruction.
    """
    cast = sa.node(entity_id) or {}
    age = sa.node(age_id) or {} if age_id else {}
    state = sa.node(state_id) or {} if state_id else {}
    parts: list[str] = []
    color = cast.get("color") if isinstance(cast.get("color"), dict) else {}
    for key in ("hair", "eyes", "skin"):
        if _text(color.get(key)):
            parts.append(f"{key} {_text(color.get(key))}")
    for key in ("face", "hair", "build", "height", "marks"):
        value = _text(age.get(key))
        if value and value.lower() not in {"none visible.", "none visible", "none"}:
            parts.append(f"{key}: {value}")
    if not age and _text(cast.get("description")):
        parts.append(_text(cast.get("description")))
    wardrobe = state.get("wardrobe") if isinstance(state.get("wardrobe"), dict) else {}
    if _text(wardrobe.get("headware")):
        parts.append(f"headwear: {_text(wardrobe.get('headware'))}")
    return "; ".join(parts)


def _pictures_showing(
    sa: StoryAtomGraph,
    entity_id: str,
    frame_ids: Sequence[str] | None,
) -> list[tuple[PictureUnit, dict[str, str]]]:
    wanted = {_text(item) for item in (frame_ids or []) if _text(item)}
    found: list[tuple[PictureUnit, dict[str, str]]] = []
    for picture in sa.pictures():
        if wanted and picture.cid not in wanted:
            continue
        references = sa.frame_reference_ids(picture)
        if is_cast_entity(entity_id):
            entry = next(
                (
                    item
                    for item in references.get("cast") or []
                    if isinstance(item, dict) and _text(item.get("cast_id")) == entity_id
                ),
                None,
            )
            if entry is not None:
                found.append((picture, {k: _text(v) for k, v in entry.items()}))
            continue
        props: list[str] = []
        for item in references.get("props") or []:
            # Production graphs list dict rows here beside bare ids.
            if isinstance(item, dict):
                props.append(_text(item.get("prop_id") or item.get("cid") or item.get("entity_id")))
            else:
                props.append(_text(item))
        if entity_id in props:
            found.append((picture, {"prop_id": entity_id}))
    return found


def _local_media(root: Path, rel: str) -> Path | None:
    """The local file behind a project-relative media path, or ``None``.

    A runtime pod holds the graph but not necessarily the pictures: live on
    2026-09-04 every one of Jimmy Bowen's 19 frames came back "frame image
    missing on disk" from a pod that had never rendered them, so the swap
    quoted zero edits and the approval had nothing to run. The picture
    reviewer already mirrors from cloud storage before it looks; the planner
    does the same here, and only calls a file missing when the mirror has no
    copy either.
    """
    rel = _text(rel)
    if not rel:
        return None
    path = root / rel
    if path.is_file():
        return path
    try:
        from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local_sync

        local = ensure_media_head_local_sync(root, rel)
    except Exception as exc:  # noqa: BLE001 - a miss is a named skip, never a crash
        LOGGER.info("entity_swap_media_not_local rel=%s error=%s", rel, f"{type(exc).__name__}: {exc}"[:200])
        return None
    if not local.is_file():
        return None
    if local != path:
        # The edit replaces the head in place and stamps its project-relative
        # path; a mirror-cache path must never become the artifact id.
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local, path)
    return path


def _current_reference(sa: StoryAtomGraph, entity_id: str, entry: dict[str, str]) -> str:
    root = sa.project_dir
    if is_cast_entity(entity_id):
        index = cast_reference_index(root)
        for key in (entry.get("state_id"), entry.get("age_id"), entity_id):
            record = index.get(_text(key)) if key else None
            if record and _text(record.get("path")):
                return _text(record.get("path"))
        # The plate directories are a local scan; on a pod that never
        # rendered them the graph's artifact pointer still names the plate.
        for key in (entry.get("state_id"), entry.get("age_id"), entity_id):
            rel = _text(sa.image_artifact(_text(key))) if key else ""
            if rel and _local_media(root, rel) is not None:
                return rel
        return ""
    rel = _text(sa.image_artifact(entity_id)) or prop_image_path(entity_id)
    return rel if _local_media(root, rel) is not None else ""


def _previous_reference(sa: StoryAtomGraph, entity_id: str, entry: dict[str, str]) -> str:
    root = sa.project_dir
    if is_cast_entity(entity_id):
        kept = previous_reference_index(root, entity_id)
        for key in (entry.get("state_id"), entry.get("age_id"), entity_id):
            rel = kept.get(_text(key)) if key else ""
            if rel:
                return rel
        return ""
    directory = root / PROP_PREVIOUS_REL_DIR
    if not directory.is_dir():
        return ""
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.stem.startswith(entity_id):
            return path.relative_to(root).as_posix()
    return ""


def plan_entity_swap(
    sa: StoryAtomGraph,
    entity_id: str,
    *,
    new_reference_rel: str | None = None,
    frame_ids: Sequence[str] | None = None,
) -> SwapPlan:
    """Every rendered shot showing ``entity_id``, with the images each edit needs.

    A shot is skipped, with the reason named, rather than sent short: an
    instruction that addresses images by position must not be sent with a
    slot missing.
    """
    from pipeline.ensemble.edit_presets import render_preset

    target = _text(entity_id)
    if not target:
        raise EntitySwapError("a swap needs an entity id")
    if sa.node(target) is None:
        raise EntitySwapError(f"no entity {target} in the graph")
    root = sa.project_dir
    name = entity_display_name(sa, target)
    new_rel = _text(new_reference_rel)
    if new_rel and _local_media(root, new_rel) is None:
        raise EntitySwapError(f"new reference image missing on disk: {new_rel}")

    plan = SwapPlan(entity_id=target, entity_name=name)
    for picture, entry in _pictures_showing(sa, target, frame_ids):
        frame_rel = _text(sa.image_artifact(picture.cid))
        if not frame_rel:
            plan.skipped[picture.cid] = "no rendered frame to edit"
            continue
        frame = _local_media(root, frame_rel)
        if frame is None:
            plan.skipped[picture.cid] = f"frame image missing on disk: {frame_rel}"
            continue
        current_rel = new_rel or _current_reference(sa, target, entry)
        if not current_rel:
            plan.skipped[picture.cid] = f"no reference plate for {name} to swap in"
            continue
        current = _local_media(root, current_rel)
        if current is None:
            plan.skipped[picture.cid] = f"reference plate missing on disk: {current_rel}"
            continue
        previous_rel = _previous_reference(sa, target, entry)
        previous = _local_media(root, previous_rel) if previous_rel and previous_rel != current_rel else None
        if previous is not None:
            plan.edits.append(
                SwapEdit(
                    picture_cid=picture.cid,
                    mode="swap",
                    prompt=swap_prompt(name, name),
                    images=(frame, previous, current),
                    current_rel=current_rel,
                    previous_rel=previous_rel,
                )
            )
            continue
        look = entity_look_text(sa, target, _text(entry.get("state_id")), _text(entry.get("age_id")))
        prompt = render_preset(
            "replace_entity",
            prior_description=prior_description(sa, picture, target, name),
            entity_name=name,
        )
        if look:
            prompt += (
                f" {name} in image2 has: {look}. Replace that figure's head and face completely with "
                f"{name}'s from image2; keep the pose, the suit, the position and everyone else."
            )
        plan.edits.append(
            SwapEdit(
                picture_cid=picture.cid,
                mode="replace",
                prompt=prompt,
                images=(frame, current),
                current_rel=current_rel,
            )
        )
    if plan.skipped:
        LOGGER.info("entity_swap_skipped entity=%s count=%d", target, len(plan.skipped))
    return plan


# ── the approved request, kept for the worker ───────────────────────────────


def swap_spec_path(project_dir: Path | str, entity_id: str) -> Path:
    return Path(project_dir) / SWAP_SPEC_REL_DIR / f"{entity_id}.json"


def write_swap_spec(
    project_dir: Path | str,
    entity_id: str,
    *,
    new_reference_rel: str | None = None,
    frame_ids: Sequence[str] | None = None,
    actor: str = "",
) -> Path:
    path = swap_spec_path(project_dir, entity_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "entity_id": entity_id,
                "new_reference_rel": _text(new_reference_rel),
                "frame_ids": [_text(item) for item in (frame_ids or []) if _text(item)],
                "actor": actor,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def read_swap_spec(project_dir: Path | str, entity_id: str) -> dict[str, Any]:
    path = swap_spec_path(project_dir, entity_id)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


# ── execution ────────────────────────────────────────────────────────────────


async def run_entity_swap(
    sa: StoryAtomGraph,
    plan: SwapPlan,
    *,
    handler: Any,
    publish: Callable[[str], None] | None = None,
    reserve: Callable[[PictureUnit, Path], Any] | None = None,
    verify: Callable[[str], dict[str, Any]] | None = None,
    max_attempts: int = 2,
    report: SwapReport | None = None,
) -> SwapReport:
    """Edit each shot, keeping the picture it replaces and re-fingerprinting it.

    ``reserve`` is the money hook: given the picture and its target path it
    returns a lease whose ``should_execute`` gates the provider call and whose
    ``settle``/``release`` close it. The lane supplies the real one; tests pass
    none.

    ``verify`` looks at the edited frame and answers ``{"matched": bool|None,
    "note": str}`` for the swapped entity. When it says the identity did not
    land and an attempt remains, the edit is redone once from the ORIGINAL
    frame (the pre-swap copy) with a firmer instruction. The provider is not
    reliable at identity from a plate alone (live, 2026-09-03: fedora added,
    face kept), and a second edit on top of a half-edit compounds the blend.
    The stamp records ``swap_verified`` and ``swap_attempts`` either way, and a
    frame the reviewer still rejects is kept but named in ``failed``.
    """
    from pipeline.handlers.models import ImageEditInput

    out = report if report is not None else SwapReport()
    units = {picture.cid: picture for picture in sa.pictures()}

    async def _edit(prompt: str, images: list[Path], cid: str, lease: Any) -> Path:
        request = ImageEditInput(frame_id=cid, prompt=prompt, images=images, output_dir=sa.project_dir)
        context = lease.operation_context() if lease is not None and hasattr(lease, "usage_context") else None
        if context is not None:
            with context:
                output = await handler.generate(request)
        else:
            output = await handler.generate(request)
        if not getattr(output, "success", False):
            raise EntitySwapError(getattr(output, "error", "") or "swap returned no image")
        produced = Path(getattr(output, "image_path", "") or "")
        if not produced.is_file():
            raise EntitySwapError("swap reported success with no image on disk")
        return produced

    async with handler:
        for edit in plan.edits:
            unit = units.get(edit.picture_cid)
            lease = None
            provider_completed = False
            try:
                if reserve is not None and unit is not None:
                    lease = await reserve(unit, edit.target_image)
                if lease is not None and not getattr(lease, "should_execute", True):
                    out.failed[edit.picture_cid] = "reservation says this edit already settled"
                    continue
                original = _keep_pre_swap_copy(sa.project_dir, edit.target_image) or edit.target_image
                attempts = 0
                matched: bool | None = None
                verdict: dict[str, Any] = {}
                while True:
                    attempts += 1
                    prompt = edit.prompt
                    images = list(edit.images)
                    if attempts > 1:
                        prompt += RETRY_SUFFIX
                        images[0] = original
                    produced = await _edit(prompt, images, edit.picture_cid, lease)
                    provider_completed = True
                    produced.replace(edit.target_image)
                    if verify is None:
                        break
                    try:
                        verdict = dict(verify(edit.picture_cid) or {})
                    except Exception:  # noqa: BLE001 - a broken verifier never undoes a paid edit
                        LOGGER.warning("entity_swap_verify_failed cid=%s", edit.picture_cid, exc_info=True)
                        verdict = {}
                    matched = verdict.get("matched") if isinstance(verdict.get("matched"), bool) else None
                    if matched is False and attempts < max_attempts:
                        LOGGER.info(
                            "entity_swap_retry cid=%s attempt=%d note=%s",
                            edit.picture_cid,
                            attempts + 1,
                            _text(verdict.get("note"))[:160],
                        )
                        continue
                    break

                rel = edit.target_image.relative_to(sa.project_dir).as_posix()
                content_hash = _sha256(edit.target_image)
                if unit is not None:
                    # Stamped with the edited story's fingerprint so the shot
                    # reads as current, and with the new bytes' hash so the
                    # clip bound to this still goes stale and is redrawn.
                    sa.stamp_image(
                        edit.picture_cid,
                        image_artifact_id=rel,
                        prompt=edit.prompt,
                        input_hash=sa.unit_input_hash(unit),
                        artifact_content_hash=content_hash,
                        swap_mode=edit.mode,
                        swap_entity=plan.entity_id,
                        swap_attempts=attempts,
                        swap_verified=matched,
                        swap_verdict=_text(verdict.get("note")) or None,
                    )
                out.swapped.append(rel)
                if matched is False:
                    out.failed[edit.picture_cid] = (
                        f"edited, but the reviewer still does not see {plan.entity_name}: "
                        + (_text(verdict.get("note")) or "identity mismatch")
                    )
                if publish is not None:
                    publish(rel)
                if lease is not None and hasattr(lease, "complete"):
                    await lease.complete(artifact_content_hash=content_hash)
            except Exception as exc:  # noqa: BLE001 - one shot must not kill the recast
                if lease is not None and not provider_completed and hasattr(lease, "fail"):
                    try:
                        await lease.fail(f"{type(exc).__name__}: {exc}")
                    except Exception:  # noqa: BLE001
                        LOGGER.exception("entity_swap_operation_failure_receipt_failed frame=%s", edit.picture_cid)
                LOGGER.warning("entity_swap_failed cid=%s", edit.picture_cid, exc_info=True)
                out.failed[edit.picture_cid] = f"{type(exc).__name__}: {exc}"

    sa.save_production()
    return out


#: Added to the edit instruction when the reviewer says the first attempt kept the wrong face.
RETRY_SUFFIX = (
    " The previous attempt kept the wrong face. Replace that figure's head and face entirely "
    "with the person in image2 - their face shape, skin tone, hair and headwear - do not blend "
    "the two faces; leave everything else exactly as it is."
)


def review_verifier(project_dir: Path | str, entity_id: str) -> Callable[[str], dict[str, Any]]:
    """A ``verify`` callback backed by the vision reviewer (advisory, never a spend gate)."""

    def _verify(picture_cid: str) -> dict[str, Any]:
        from pipeline.llm.vision_review import review_picture

        review = review_picture(
            project_dir,
            picture_cid,
            question=f"Is {entity_id} now drawn with the face from their plate? Compare closely.",
        )
        if not review.get("available"):
            return {"matched": None, "note": _text(review.get("reason"))}
        for row in review.get("entities_seen") or []:
            if isinstance(row, dict) and _text(row.get("entity_id")) == entity_id:
                return {
                    "matched": bool(row.get("present")) and bool(row.get("matches_reference")),
                    "note": _text(row.get("note")),
                    "verdict": _text(review.get("verdict")),
                }
        return {
            "matched": False,
            "note": f"{entity_id} not seen in the frame",
            "verdict": _text(review.get("verdict")),
        }

    return _verify


async def run_entity_swap_lane(
    project_dir: Path | str,
    *,
    entity_id: str,
    new_reference_rel: str | None = None,
    frame_ids: Sequence[str] | None = None,
    handler: Any,
    require_spend: bool = True,
    grant: Any = None,
    expected_authoring_revision: str | None = None,
    publish: Callable[[str], None] | None = None,
):
    """The local lane: estimate frames, record each operation, and swap."""
    from pipeline.media.workflow import (
        WorkflowReport,
        _approved_operation_plan,
        _record,
        _reserve_picture_item,
    )

    root = Path(project_dir)
    sa = open_story_atom_graph(root)
    if not sa.ready:
        raise EntitySwapError(f"no Story Atom graph to swap against at {root}")
    spec = read_swap_spec(root, entity_id)
    new_rel = _text(new_reference_rel) or _text(spec.get("new_reference_rel"))
    frames = list(frame_ids or []) or [str(item) for item in spec.get("frame_ids") or []]

    plan = plan_entity_swap(sa, entity_id, new_reference_rel=new_rel or None, frame_ids=frames or None)
    report = WorkflowReport(kind="entity_swap", stage="frames")
    report.planned = list(plan.frame_ids)
    report.skipped = list(plan.skipped)
    for cid, reason in plan.skipped.items():
        report.notes.append(f"{cid}: {reason}")
    if not plan.edits:
        report.notes.append(f"no rendered frame shows {plan.entity_name}; nothing to swap")
        _record(sa, report)
        return report

    operation_plan = _approved_operation_plan(
        root,
        project_id=root.name,
        stage="frames",
        authoring_hash=sa.authoring_hash("frames"),
        authoring_revision=_text(expected_authoring_revision),
        items=[f"frame:{cid}" for cid in plan.frame_ids],
        clip_seconds=None,
        require_approval=require_spend,
        approval=grant,
    )
    report.plan_hash = operation_plan.plan_hash
    report.estimated_provider_cost_usd = operation_plan.estimated_provider_cost_usd

    async def _reserve(unit: PictureUnit, target: Path):
        return await _reserve_picture_item(sa, unit, stage="frames", target=target, video=False)

    verify = review_verifier(root, plan.entity_id) if os.environ.get("XAI_API_KEY") else None
    outcome = await run_entity_swap(sa, plan, handler=handler, publish=publish, reserve=_reserve, verify=verify)
    report.rendered = list(outcome.swapped)
    for cid, error in outcome.failed.items():
        report.fail(cid, error)
    _record(sa, report)
    return report


__all__ = [
    "PROP_PREVIOUS_REL_DIR",
    "PRE_SWAP_REL_DIR",
    "SWAP_SPEC_REL_DIR",
    "EntitySwapError",
    "SwapEdit",
    "SwapPlan",
    "entity_display_name",
    "is_cast_entity",
    "plan_entity_swap",
    "prior_description",
    "read_swap_spec",
    "review_verifier",
    "run_entity_swap",
    "run_entity_swap_lane",
    "swap_spec_path",
    "write_swap_spec",
]
