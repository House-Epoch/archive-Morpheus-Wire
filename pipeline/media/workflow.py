"""The Morpheus media workflow wrapper.

Story Atom says what a picture *is*. It is a text-only story grapher and renders
nothing. Morpheus decides whether to draw that picture, pays for drawing it,
draws it, and records what came back. This module is that wrapper, and it is
deliberately thin: read units off the graph, price them, authorize the spend,
call the handler, stamp production state.

Three workflows, one shape:

* ``run_image_generation`` — stills, from ``frame_``/``panel_`` picture units
* ``run_clip_generation``  — motion, from ``video_`` leaves on those pictures
* ``run_edit_media``       — one existing artifact, re-rendered under an operation

**Costing is structural here, not procedural.** ``_render`` is private and takes
an already-authorized :class:`MediaSpendPlan` as a required argument, so there
is no ordering a caller can choose that reaches a provider without one. That is
a direct response to how the previous arrangement failed: a render branch was
added ahead of the spend check and simply ``return``-ed before reaching it, so
it built no plan, took no authorization and placed no hold — and nothing in the
shape of the code objected. A plan you must already be holding cannot be skipped
by control flow.

What this module does NOT do: author story, re-shape the graph, validate Story
Atom's output, or keep a second copy of anything. Artifact paths, status and
style live in ``graph/production_state.json``; everything else is read from the
Story Atom graph through :class:`StoryAtomGraph`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from pipeline.ensemble.spend import (
    MediaSpendPlan,
    SpendAuthorizationError,
    authorize_spend_plan,
    finalize_spend_plan,
    persist_spend_plan,
    require_spend_authorization,
    spend_authorization_required,
)
from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph, open_story_atom_graph

LOGGER = logging.getLogger(__name__)

#: Rendered stills land here, relative to the project directory.
IMAGE_REL_DIR = Path("frames") / "composed"
#: Rendered clips land here, relative to the project directory.
CLIP_REL_DIR = Path("video") / "clips"

#: Clip clamp, mirrored from ``pipeline.ensemble.spend`` so the price and the
#: request agree. A unit with no usable duration prices at the full clamp:
#: over-pricing a clip is a smaller failure than under-pricing one.
_MIN_CLIP_SECONDS = 1.0
_MAX_CLIP_SECONDS = 10.0
#: Fields a Story Atom video leaf may carry its length in.
_DURATION_KEYS = ("duration_target", "duration", "seconds", "length_seconds")


def _clip_seconds(unit: PictureUnit, stated: dict[str, float] | None = None) -> float:
    """How long this clip will actually ask for, clamped to the render range.

    ``stated`` is the cut Story Atom wrote — wave 9 packages a `video_` node
    whose prompt gives every clip an explicit ``clip_s``. Prefer it over any
    field guess: on the first film through this path Story Atom asked for
    ``clip_s=2.00`` on all 34 clips while this function returned the 10s worst
    case, which would have priced 340 seconds of video against a cut that runs
    68 — a five-fold overcharge on work nobody asked for.

    The worst case remains the answer when the cut says nothing, because a clip
    priced at less than it might request is a clip that renders past its
    authorization.
    """
    if stated:
        target = stated.get(unit.cid)
        if target and target > 0:
            return max(_MIN_CLIP_SECONDS, min(_MAX_CLIP_SECONDS, float(target)))
    for key in _DURATION_KEYS:
        raw = (unit.fields or {}).get(key)
        try:
            target = float(raw or 0.0)
        except (TypeError, ValueError):
            continue
        if target > 0:
            return max(_MIN_CLIP_SECONDS, min(_MAX_CLIP_SECONDS, target))
    return _MAX_CLIP_SECONDS


def _reference_paths(sa: StoryAtomGraph, unit: PictureUnit) -> list[Path]:
    """Rendered references for the people, props and places in this picture.

    Story Atom names the subjects; it does not own their pictures. The image a
    reference points at is production state, so it is read back out of
    ``production_state.json`` rather than off the graph. A subject with nothing
    rendered yet simply contributes no reference — the shot still draws.
    """
    paths: list[Path] = []
    seen: set[str] = set()
    for subject in list(unit.subjects or []) + ([unit.location_id] if unit.location_id else []):
        cid = str(subject or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        rel = sa.image_artifact(cid)
        if not rel:
            continue
        candidate = sa.project_dir / rel
        if candidate.is_file():
            paths.append(candidate)
    return paths


class MediaWorkflowError(RuntimeError):
    """A media workflow could not complete."""


@dataclass(frozen=True, slots=True)
class SpendGrant:
    """An operator's authorization to spend, carried from the gate approval."""

    actor_id: str
    max_usd: float
    idempotency_key: str


@dataclass
class WorkflowReport:
    """What one workflow run planned, drew, skipped and failed."""

    kind: str
    stage: str
    planned: list[str] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    plan_hash: str = ""
    estimated_max_usd: float = 0.0

    @property
    def complete(self) -> bool:
        return not self.failed

    def fail(self, item_id: str, error: str) -> None:
        self.failed.append({"id": item_id, "error": error})

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "stage": self.stage,
            "planned": list(self.planned),
            "rendered": list(self.rendered),
            "skipped": list(self.skipped),
            "failed": list(self.failed),
            "notes": list(self.notes),
            "planHash": self.plan_hash,
            "estimatedMaxUsd": self.estimated_max_usd,
        }


def _rel(project_dir: Path, path: Path) -> str:
    try:
        return path.relative_to(project_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _pending_units(
    sa: StoryAtomGraph,
    units: Sequence[PictureUnit],
    *,
    video: bool,
    force: bool,
    only: Sequence[str] | None,
    report: WorkflowReport,
) -> list[PictureUnit]:
    """The units this run will actually pay to render.

    A unit whose artifact already exists on disk is skipped unless ``force``.
    Pricing follows this list rather than the full picture set, so a scoped
    re-render is charged for what it does, not for the whole stage.
    """
    wanted = {str(item).strip() for item in (only or []) if str(item).strip()}
    pending: list[PictureUnit] = []
    for unit in units:
        if wanted and unit.cid not in wanted:
            continue
        existing = sa.video_artifact(unit.cid) if video else sa.image_artifact(unit.cid)
        drawn = bool(existing) and (sa.project_dir / existing).is_file()
        if drawn and not force:
            # "Dirty" is not a ledger here, it is a comparison: the artifact is
            # current when the inputs that produced it still hash the same.
            if sa.unit_is_current(unit, video=video):
                report.skipped.append(existing)
                continue
            report.notes.append(f"{unit.cid}: inputs changed since it was drawn; re-rendering")
        pending.append(unit)
    return pending


def _authorized_plan(
    sa: StoryAtomGraph,
    *,
    project_id: str,
    stage: str,
    items: Sequence[str],
    clip_seconds: dict[str, float] | None,
    require_spend: bool,
    grant: SpendGrant | None,
) -> MediaSpendPlan:
    """Price this run and prove it is authorized, before any provider is touched.

    Raises :class:`SpendAuthorizationError` rather than returning an unusable
    plan: the caller has nothing sensible to do with "priced but not allowed",
    and every path that could swallow that distinction has historically become
    a way to render for free.
    """
    plan = finalize_spend_plan(
        project_id=project_id,
        stage=stage,
        authoring_hash=sa.authoring_hash(stage),
        items=items,
        clip_seconds=clip_seconds,
    )
    persist_spend_plan(sa.project_dir, plan)
    if not require_spend or not spend_authorization_required():
        return plan
    if grant is not None:
        # Authorize the plan built right here. A plan authorized under a
        # different hash would not match this run, and the gate would reject it
        # for the wrong reason.
        authorize_spend_plan(
            sa.project_dir,
            plan,
            actor_id=grant.actor_id,
            max_usd=grant.max_usd,
            idempotency_key=grant.idempotency_key,
        )
    require_spend_authorization(sa.project_dir, plan)
    return plan


def _dialogue_text(sa: StoryAtomGraph, unit: PictureUnit) -> str:
    """The lines spoken in this picture, in delivery order.

    ``VideoClipInput.dialogue_text`` is required by the handler, and a clip with
    no dialogue is ordinary (an establishing shot speaks nothing), so this
    returns an empty string rather than refusing.
    """
    wanted = [str(item).strip() for item in (unit.dialogue_ids or []) if str(item).strip()]
    if not wanted:
        return ""
    by_cid = {str(row.get("cid") or ""): row for row in sa.dialogue()}
    lines: list[str] = []
    for cid in wanted:
        row = by_cid.get(cid)
        if not isinstance(row, dict):
            continue
        fields = row.get("fields") if isinstance(row.get("fields"), dict) else {}
        text = ""
        for key in ("line", "text", "speech", "content"):
            text = str((fields or {}).get(key) or "").strip()
            if text:
                break
        if text:
            lines.append(text)
    return "\n".join(lines)


async def _render_images(
    sa: StoryAtomGraph,
    plan: MediaSpendPlan,
    units: Sequence[PictureUnit],
    *,
    handler: Any,
    report: WorkflowReport,
    publish: Callable[[str], None] | None,
) -> None:
    """Draw the authorized stills. ``plan`` is required, and that is the point.

    A caller must already hold an authorized plan to reach here, so no ordering
    of calls — present or future — renders unpriced work.
    """
    from pipeline.handlers.models import FrameInput

    out_dir = sa.project_dir / IMAGE_REL_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    async with handler:
        for unit in units:
            target = out_dir / f"{unit.cid}.png"
            prompt = sa.frame_generation_prompt(unit)
            try:
                if not prompt.strip():
                    raise MediaWorkflowError(f"{unit.cid} has no Story Atom prompt to render")
                output = await handler.generate(
                    FrameInput(
                        frame_id=unit.cid,
                        prompt=prompt,
                        reference_images=_reference_paths(sa, unit),
                        output_dir=sa.project_dir,
                        reference_mode="frame",
                    )
                )
                produced = getattr(output, "image_path", "")
                if not produced:
                    raise MediaWorkflowError(f"{unit.cid} image provider returned no image")
                produced_path = Path(produced)
                if produced_path != target:
                    produced_path.replace(target)
                rel = _rel(sa.project_dir, target)
                sa.stamp_image(
                    unit.cid,
                    image_artifact_id=rel,
                    prompt=prompt,
                    input_hash=sa.unit_input_hash(unit),
                )
                report.rendered.append(rel)
                if publish is not None:
                    publish(rel)
            except Exception as exc:  # noqa: BLE001 - one unit must not kill the run
                LOGGER.warning("media_workflow_image_failed cid=%s", unit.cid, exc_info=True)
                report.fail(unit.cid, f"{type(exc).__name__}: {exc}")
    _record(sa, report)


async def _render_clips(
    sa: StoryAtomGraph,
    plan: MediaSpendPlan,
    units: Sequence[PictureUnit],
    *,
    handler: Any,
    report: WorkflowReport,
    publish: Callable[[str], None] | None,
) -> None:
    """Animate the authorized pictures. ``plan`` is required, as above.

    A clip is rendered *from its still*: ``VideoClipInput.frame_image_path`` is
    required by the handler, so a picture whose image has not been drawn cannot
    be animated. That is reported as a named failure rather than skipped
    quietly — a clip missing from the output with no explanation is exactly the
    silent-drop shape this architecture exists to stop.
    """
    from pipeline.handlers.models import VideoClipInput
    from pipeline.media.clip_plan import clip_seconds_by_frame

    # The same cut that priced this run decides what each clip requests, so the
    # clip that renders cannot be longer than the clip that was authorized.
    stated_seconds = clip_seconds_by_frame(sa)

    out_dir = sa.project_dir / CLIP_REL_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    async with handler:
        for unit in units:
            target = out_dir / f"{unit.cid}.mp4"
            motion = sa.video_generation_prompt(unit)
            try:
                if not motion.strip():
                    raise MediaWorkflowError(f"{unit.cid} has no Story Atom motion prompt")
                still_rel = sa.image_artifact(unit.cid)
                still = sa.project_dir / still_rel if still_rel else None
                if still is None or not still.is_file():
                    raise MediaWorkflowError(
                        f"{unit.cid} has no rendered still to animate; run image generation first"
                    )
                output = await handler.generate(
                    VideoClipInput(
                        frame_id=unit.cid,
                        dialogue_text=_dialogue_text(sa, unit),
                        motion_prompt=motion,
                        frame_image_path=still,
                        reference_images=_reference_paths(sa, unit),
                        # The length the cut asked for, so the clip that renders
                        # is the clip that was priced.
                        suggested_duration=_clip_seconds(unit, stated_seconds),
                        output_dir=sa.project_dir,
                    )
                )
                produced = getattr(output, "video_path", "")
                if not produced:
                    raise MediaWorkflowError(f"{unit.cid} video provider returned no clip")
                produced_path = Path(produced)
                if produced_path != target:
                    produced_path.replace(target)
                rel = _rel(sa.project_dir, target)
                sa.stamp_video(
                    unit.cid,
                    video_artifact_id=rel,
                    prompt=motion,
                    input_hash=sa.unit_input_hash(unit, video=True),
                )
                report.rendered.append(rel)
                if publish is not None:
                    publish(rel)
            except Exception as exc:  # noqa: BLE001 - one unit must not kill the run
                LOGGER.warning("media_workflow_clip_failed cid=%s", unit.cid, exc_info=True)
                report.fail(unit.cid, f"{type(exc).__name__}: {exc}")
    _record(sa, report)


def _record(sa: StoryAtomGraph, report: WorkflowReport) -> None:
    """Persist what exists now. A partial run still drew real, paid-for files."""
    try:
        sa.save_production()
    except OSError as exc:
        LOGGER.error("production_state_save_failed dir=%s: %s", sa.project_dir, exc)
        report.notes.append(f"production state could not be saved: {exc}")


async def _run(
    project_dir: Path | str,
    *,
    kind: str,
    stage: str,
    video: bool,
    handler: Any,
    units: Sequence[PictureUnit],
    only: Sequence[str] | None,
    force: bool,
    require_spend: bool,
    grant: SpendGrant | None,
    publish: Callable[[str], None] | None,
    sa: StoryAtomGraph,
) -> WorkflowReport:
    report = WorkflowReport(kind=kind, stage=stage)
    pending = _pending_units(sa, units, video=video, force=force, only=only, report=report)
    report.planned = [unit.cid for unit in pending]
    if not pending:
        report.notes.append("nothing to render; every requested unit already has its artifact")
        return report

    clip_seconds = None
    if video:
        from pipeline.media.clip_plan import clip_seconds_by_frame

        stated = clip_seconds_by_frame(sa)
        clip_seconds = {unit.cid: _clip_seconds(unit, stated) for unit in pending}
    plan = _authorized_plan(
        sa,
        project_id=Path(sa.project_dir).name,
        stage=stage,
        items=report.planned,
        clip_seconds=clip_seconds,
        require_spend=require_spend,
        grant=grant,
    )
    report.plan_hash = plan.plan_hash
    report.estimated_max_usd = plan.estimated_max_usd

    if video:
        await _render_clips(sa, plan, pending, handler=handler, report=report, publish=publish)
    else:
        await _render_images(sa, plan, pending, handler=handler, report=report, publish=publish)
    return report


async def run_image_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    publish: Callable[[str], None] | None = None,
) -> WorkflowReport:
    """Draw the stills Story Atom has described, and record what was drawn."""
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to render from at {project_dir}")
    units = sa.frames() or sa.panels()
    return await _run(
        project_dir,
        kind="image_generation",
        stage="frames",
        video=False,
        handler=handler,
        units=units,
        only=only,
        force=force,
        require_spend=require_spend,
        grant=grant,
        publish=publish,
        sa=sa,
    )


async def run_clip_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    publish: Callable[[str], None] | None = None,
) -> WorkflowReport:
    """Animate the pictures that carry a Story Atom video leaf."""
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to render from at {project_dir}")
    units = [unit for unit in sa.pictures() if unit.video_prompt]
    return await _run(
        project_dir,
        kind="clip_generation",
        stage="clips",
        video=True,
        handler=handler,
        units=units,
        only=only,
        force=force,
        require_spend=require_spend,
        grant=grant,
        publish=publish,
        sa=sa,
    )


__all__ = [
    "CLIP_REL_DIR",
    "IMAGE_REL_DIR",
    "MediaWorkflowError",
    "SpendGrant",
    "WorkflowReport",
    "run_clip_generation",
    "run_image_generation",
]
