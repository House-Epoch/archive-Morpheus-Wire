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

import asyncio
import hashlib
import logging
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from pipeline.media.billing import (
    MediaItemBillingError,
    MediaItemLease,
    media_item_rate,
    reserve_media_item,
)
from pipeline.ensemble.spend import (
    MediaSpendPlan,
    SpendAuthorizationError,
    authorize_spend_plan,
    finalize_spend_plan,
    persist_spend_plan,
    require_spend_authorization,
    spend_authorization_required,
)
from pipeline.graph.progress_markers import emit_activity
from pipeline.storyatom.graph_handle import (
    PictureUnit,
    StoryAtomGraph,
    _is_spoken_line_id,
    open_story_atom_graph,
)

LOGGER = logging.getLogger(__name__)

#: Rendered stills land here, relative to the project directory.
IMAGE_REL_DIR = Path("frames") / "composed"
#: Rendered clips land here, relative to the project directory.
CLIP_REL_DIR = Path("video") / "clips"
#: Rendered comic pages land here, relative to the project directory.
PAGE_REL_DIR = Path("comic") / "pages"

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


def _dialogue_safe_clip_seconds(
    unit: PictureUnit,
    dialogue_text: str,
    stated: dict[str, float] | None = None,
) -> float:
    """The authored cut, raised when its old duration cannot fit its line."""
    from pipeline.whisper_check import dialogue_safe_primary_clip_seconds

    authored = _clip_seconds(unit, stated)
    if not dialogue_text.strip():
        return authored
    dialogue_floor = dialogue_safe_primary_clip_seconds(
        dialogue_text,
        minimum_seconds=_MIN_CLIP_SECONDS,
        maximum_seconds=_MAX_CLIP_SECONDS,
    )
    return max(authored, dialogue_floor)


def _reference_paths(
    sa: StoryAtomGraph,
    unit: PictureUnit,
    *,
    strict_cast: bool = False,
) -> list[Path]:
    """Rendered references for the people, props and places in this picture.

    Story Atom names the subjects; it does not own their pictures. The image a
    reference points at is production state, so it is read back out of
    ``production_state.json``. Paid comic pages pass ``strict_cast=True``
    and refuse the provider call when mapped identity plates are unavailable.
    Ordinary frame work retains the soft-missing behavior described below.
    A subject with nothing rendered yet simply contributes no reference; the
    ordinary frame shot still draws.
    """
    from pipeline.media.references import frame_reference_paths

    return frame_reference_paths(
        sa.project_dir,
        sa.frame_reference_ids(unit),
        strict_cast=strict_cast,
    )


class MediaWorkflowError(RuntimeError):
    """A media workflow could not complete."""


class AuthoringRevisionMismatchError(MediaWorkflowError):
    """The queued Story Atom revision is no longer current."""

    # Package executors deliberately catch ordinary provider failures so one
    # bad unit can be reported without discarding its siblings.  A revision
    # fence is not an item failure: continuing (or stamping it as failed under
    # the old plan) would let a stale authorization cross authority.  Keep the
    # marker dependency-free so package-native callers can propagate the fence
    # without importing the media workflow module and creating a cycle.
    fatal_execution_fence = True


def _require_expected_authoring_revision(
    project_dir: Path | str,
    expected_authoring_revision: str | None,
) -> str:
    """Return the exact current agent-truth package fingerprint, or fail.

    ``authoring_revision`` is the compatibility wire name for a deterministic
    fingerprint of agent-emitted truth, not deterministic authoring. An empty
    expectation is the explicit legacy/direct-call compatibility
    lane. Queue-owned current Story Atom work always supplies an expectation;
    those calls query Store authority at each provider boundary so a revision
    that moves after planning cannot spend against the old authorization.
    """
    expected = str(expected_authoring_revision or "").strip()
    if not expected:
        return ""
    try:
        from pipeline.storyatom.adapter import current_authoring_revision

        current = str(
            current_authoring_revision(
                project_dir,
                expected_authoring_revision=expected,
            ) or ""
        ).strip()
    except Exception as exc:  # noqa: BLE001 - revision authority fails closed
        raise AuthoringRevisionMismatchError(
            "authoring_revision_unavailable: "
            f"expected={expected!r} ({type(exc).__name__}: {exc})"
        ) from exc
    if current != expected:
        raise AuthoringRevisionMismatchError(
            "authoring_revision_mismatch: "
            f"expected={expected!r} current={current or 'missing'!r}"
        )
    return current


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
    leftover: list[str] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    plan_hash: str = ""
    estimated_max_usd: float = 0.0

    @property
    def complete(self) -> bool:
        # Leftover Story Atom clip waits are warnings on a delivered sibling
        # set. A genuine provider/package failure still keeps the run incomplete.
        return not self.failed

    def fail(self, item_id: str, error: str) -> None:
        self.failed.append({"id": item_id, "error": error})

    def to_dict(self) -> dict[str, Any]:
        from pipeline.media.retry_identity import is_media_retry_identity
        leftover_ids = set(self.leftover)
        failed_ids = [
            str(item.get("id") or "").strip()
            for item in self.failed
            if (
                isinstance(item, dict)
                and str(item.get("id") or "").strip()
                and str(item.get("id") or "").strip() not in leftover_ids
                and is_media_retry_identity(str(item.get("id") or ""))
            )
        ]
        payload: dict[str, Any] = {
            "kind": self.kind,
            "stage": self.stage,
            "planned": list(self.planned),
            "rendered": list(self.rendered),
            "skipped": list(self.skipped),
            "leftover": list(self.leftover),
            "failed": list(self.failed),
            "notes": list(self.notes),
            "planHash": self.plan_hash,
            "estimatedMaxUsd": self.estimated_max_usd,
        }
        # A plain partial provider failure has no Story Atom leftovers, but it
        # still owes the wrapper exact retry scope. Previously these fields
        # were emitted only inside the ``self.leftover`` branch, so a healthy
        # 23/26 video batch ended as an opaque ``unknown`` failure and the
        # website could not safely resume just the two missing clips.
        if failed_ids:
            payload["retryTargets"] = list(dict.fromkeys(failed_ids))
            payload["failedItemIds"] = list(dict.fromkeys(failed_ids))
            payload["blockerClasses"] = ["provider_item_failed"]
            payload["resolutionAction"] = "retry_failed_media"
            payload["failure_cause"] = "media_partial_failure"
        if self.leftover:
            payload["reauthorTargets"] = list(dict.fromkeys(self.leftover))
            payload["retryTargets"] = list(dict.fromkeys(failed_ids))
            if failed_ids:
                payload["failedItemIds"] = list(
                    dict.fromkeys([*self.leftover, *failed_ids])
                )
                payload["blockerClasses"] = [
                    "authored_package_incomplete",
                    "provider_item_failed",
                ]
                payload["resolutionAction"] = "reauthor_then_retry_media"
                payload["failure_cause"] = "phase_6_composite_blockers"
            else:
                payload["failedItemIds"] = []
                payload["blockerClasses"] = []
                payload["resolutionAction"] = "wait_story_atom"
                payload["warning_cause"] = "waiting_for_story_atom"
        return payload


def _rel(project_dir: Path, path: Path) -> str:
    try:
        return path.relative_to(project_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _content_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
        drawn = sa.video_available(unit.cid) if video else sa.image_available(unit.cid)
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
    project_dir: Path | str,
    *,
    project_id: str,
    stage: str,
    authoring_hash: str,
    authoring_revision: str = "",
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
        authoring_hash=authoring_hash,
        authoring_revision=authoring_revision,
        items=items,
        clip_seconds=clip_seconds,
    )
    return _require_plan_authorization(
        project_dir,
        plan,
        require_spend=require_spend,
        grant=grant,
    )


def _require_plan_authorization(
    project_dir: Path | str,
    plan: MediaSpendPlan,
    *,
    require_spend: bool,
    grant: SpendGrant | None,
) -> MediaSpendPlan:
    """Persist and authorize an already-finalized plan before provider access."""
    persist_spend_plan(project_dir, plan)
    from pipeline.media.billing import per_item_media_billing_enabled

    if per_item_media_billing_enabled():
        # Gate/retry consent lives in the execution-authorization table. Each
        # provider call reserves its own item immediately before execution.
        return plan
    if not require_spend or not spend_authorization_required():
        return plan
    if grant is not None:
        # Authorize the plan built right here. A plan authorized under a
        # different hash would not match this run, and the gate would reject it
        # for the wrong reason.
        authorize_spend_plan(
            project_dir,
            plan,
            actor_id=grant.actor_id,
            max_usd=grant.max_usd,
            idempotency_key=grant.idempotency_key,
        )
    require_spend_authorization(project_dir, plan)
    return plan


def _dialogue_row_words(row: dict[str, Any]) -> tuple[str, str, str]:
    """Resolve one ``spk_`` / ``dlgx_`` / ``dlg_`` node to (speaker_id, speaker_name, text).

    Story Atom authors the panel as an id. The spoken line lives on the
    dialogue node (``line`` on extracted ``dlg_``, ``text`` on authored
    ``dlgx_``). Rehydration never mutates that id — it adds a display
    companion — so the map is always id → node → words.
    """
    fields = row.get("fields") if isinstance(row.get("fields"), dict) else {}
    words = ""
    for key in ("line", "text", "speech", "content"):
        words = str(row.get(key) or fields.get(key) or "").strip()
        if words:
            break
    speaker_id = str(
        row.get("speaker")
        or row.get("speaker_id")
        or row.get("cast_id")
        or fields.get("speaker")
        or fields.get("speaker_id")
        or fields.get("cast_id")
        or ""
    ).strip()
    speaker = str(
        row.get("speaker_display")
        or row.get("speaker_name")
        or fields.get("speaker_display")
        or fields.get("speaker_name")
        or ""
    ).strip()
    return speaker_id, speaker, words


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
    cast_names = {
        str(row.get("cid") or "").strip(): str(row.get("name") or "").strip()
        for row in sa.cast()
        if str(row.get("cid") or "").strip()
    }
    lines: list[str] = []
    for cid in wanted:
        row = by_cid.get(cid)
        if not isinstance(row, dict):
            continue
        speaker_id, speaker, text = _dialogue_row_words(row)
        if not text:
            continue
        name = speaker or cast_names.get(speaker_id) or ""
        lines.append(f"{name}: {text}" if name else text)
    return "\n".join(lines)


_COMIC_PAGE_LEAD = (
    "Create one finished comic-book page, fully orchestrated as a single image."
)


def _page_prompt(sa: StoryAtomGraph, page: dict[str, Any], panels: Sequence[PictureUnit]) -> str:
    """The authored page and panels, without rebuilding their story.

    Lettering is *not* a page-level rollup. Each panel claims ``dlg_`` /
    ``dlgx_`` ids; this replaces every id with the spoken line on that
    dialogue node so the page image is drawn with the balloons that panel
    actually holds.
    """
    page_id = str(page.get("cid") or "").strip()
    parts: list[str] = []
    dialogue_by_cid = {
        str(row.get("cid") or "").strip(): row for row in sa.dialogue()
    }
    cast_names = {
        str(row.get("cid") or "").strip(): str(row.get("name") or "").strip()
        for row in sa.cast()
    }
    lettering: list[str] = []
    sfx: list[str] = []
    for position, panel in enumerate(panels, start=1):
        fields = panel.fields or {}
        body = panel.image_prompt or str(fields.get("description") or "").strip()
        layout = "; ".join(
            f"{key}={str(fields.get(key)).strip()}"
            for key in ("size", "shape", "gutter_jump")
            if str(fields.get(key) or "").strip()
        )
        parts.append(
            f"Panel {position}{f' ({layout})' if layout else ''}: {body or panel.cid}"
        )
        seen_ids: set[str] = set()
        placements: list[tuple[str, str]] = []
        for placement in fields.get("dialogue") or []:
            if isinstance(placement, dict):
                dialogue_id = str(placement.get("id") or placement.get("cid") or "").strip()
                style = str(placement.get("lettering") or "balloon").strip() or "balloon"
            else:
                dialogue_id = str(placement or "").strip()
                style = "balloon"
            if _is_spoken_line_id(dialogue_id) and dialogue_id not in seen_ids:
                seen_ids.add(dialogue_id)
                placements.append((dialogue_id, style))
        for dialogue_id in panel.dialogue_ids or ():
            token = str(dialogue_id or "").strip()
            if _is_spoken_line_id(token) and token not in seen_ids:
                seen_ids.add(token)
                placements.append((token, "balloon"))
        for dialogue_id, style in placements:
            row = dialogue_by_cid.get(dialogue_id) or {}
            speaker_id, speaker, words = _dialogue_row_words(row)
            if not words:
                continue
            name = speaker or cast_names.get(speaker_id) or ""
            direction = f"{name}, {style}" if name else style
            lettering.append(f"Panel {position} — {direction}: {words}")
        for cue in fields.get("sfx_lettering") or []:
            if str(cue or "").strip():
                sfx.append(f"Panel {position}: {str(cue).strip()}")

    body = "\n".join(parts) or f"Page {page_id} in authored reading order."
    prompt = sa.comic_page_generation_prompt(body, page_lead=_COMIC_PAGE_LEAD)
    if lettering:
        prompt += (
            "\nLetter the following dialogue in its specified panel. Panel numbers, "
            "speaker names, and lettering styles are artist directions; write only the "
            "words after the colon inside the page: " + "; ".join(lettering)
        )
    if sfx:
        prompt += "\nDraw these sound-effect cues in their panels: " + "; ".join(sfx)
    prompt += (
        "\nPreserve the authored panel sizes and reading order. Keep character, prop, "
        "and location appearance consistent with the supplied references. Do not draw "
        "panel numbers, labels, annotations, UI, signatures, or watermarks."
    )
    return prompt


def _page_references(sa: StoryAtomGraph, panels: Sequence[PictureUnit]) -> list[Path]:
    paths: list[Path] = []
    seen: set[str] = set()
    for panel in panels:
        # A comic page is the paid deliverable.  If Story Atom mapped cast to
        # a panel but the corresponding plate vanished from the local worker
        # tree, rendering from prose alone permanently changes the faces while
        # still charging for the page.  Fail before the provider call instead;
        # the media CLI's targeted hydrate can restore the durable plates and
        # a retry will then carry the exact mapped references.
        for path in _reference_paths(sa, panel, strict_cast=True):
            key = str(path.resolve())
            if key not in seen:
                seen.add(key)
                paths.append(path)
    return paths


async def _render_pages(
    sa: StoryAtomGraph,
    plan: MediaSpendPlan,
    pages: Sequence[dict[str, Any]],
    *,
    handler: Any,
    report: WorkflowReport,
    publish: Callable[[str], None] | None,
) -> None:
    """Draw authorized comic pages directly from Story Atom page/panel nodes."""
    from pipeline.handlers.models import FrameInput, assert_comic_page_model

    out_dir = sa.project_dir / PAGE_REL_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    async with handler:
        for page in pages:
            page_id = str(page.get("cid") or "").strip()
            target = out_dir / f"{page_id}.png"
            panels = sa.panels_for_page(page_id)
            lease = MediaItemLease(enabled=False, item_id=page_id, stage="pages")
            provider_completed = False
            try:
                if not panels:
                    raise MediaWorkflowError(f"{page_id} declares no panels")
                prompt = _page_prompt(sa, page, panels)
                references = _page_references(sa, panels)
                rate = media_item_rate("pages")
                lease = await reserve_media_item(
                    project_dir=sa.project_dir,
                    stage="pages",
                    item_id=f"page:{page_id}",
                    input_hash=sa.page_input_hash(page_id),
                    provider=rate.provider,
                    model=rate.model,
                    max_cost_usd=rate.max_cost_usd,
                    durable_artifact_path=_rel(sa.project_dir, target),
                    metadata={
                        "page_id": page_id,
                        "panel_ids": [panel.cid for panel in panels],
                    },
                )
                if lease.should_execute:
                    with lease.usage_context():
                        output = await handler.generate(
                            FrameInput(
                                frame_id=f"{page_id}_page",
                                prompt=prompt,
                                reference_images=references,
                                output_dir=sa.project_dir,
                                reference_mode="page_panels",
                            )
                        )
                    produced = getattr(output, "image_path", "")
                    if not produced:
                        raise MediaWorkflowError(
                            f"{page_id} image provider returned no page"
                        )
                    # The page provider lock, checked where the artifact is
                    # accepted. This branch used to look only at image_path, so
                    # a page drawn by anything that produced a file was kept.
                    # A lock violation fails this page (and refunds its lease);
                    # it does not ship and get discovered in the printed issue.
                    assert_comic_page_model(
                        getattr(output, "model_used", ""), page_id=page_id
                    )
                    produced_path = Path(produced)
                    if produced_path != target:
                        produced_path.replace(target)
                    provider_completed = True
                elif not target.is_file():
                    raise MediaWorkflowError(
                        f"{page_id} settled page is unavailable after hydration"
                    )
                else:
                    provider_completed = True
                rel = _rel(sa.project_dir, target)
                sa.stamp_page(
                    page_id,
                    image_artifact_id=rel,
                    prompt=prompt,
                    input_hash=sa.page_input_hash(page_id),
                    panel_ids=[panel.cid for panel in panels],
                )
                report.rendered.append(rel)
                if not await _checkpoint_page(sa, page_id, rel, report):
                    return
                if publish is not None:
                    publish(rel)
                await lease.settle(
                    artifact_content_hash=(
                        lease.reconciled_artifact_hash or _content_hash(target)
                    ),
                )
            except MediaItemBillingError:
                if provider_completed:
                    LOGGER.warning(
                        "media_item_settlement_deferred cid=%s",
                        page_id,
                        exc_info=True,
                    )
                    continue
                raise
            except Exception as exc:  # noqa: BLE001 - one page must not kill siblings
                if lease.enabled and not provider_completed:
                    try:
                        await lease.release(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        LOGGER.exception(
                            "media_item_reservation_release_failed item=%s",
                            lease.item_id,
                        )
                LOGGER.warning("media_workflow_page_failed cid=%s", page_id, exc_info=True)
                report.fail(page_id, f"{type(exc).__name__}: {exc}")
    _record(sa, report)


async def _checkpoint_page(
    sa: StoryAtomGraph,
    page_id: str,
    rel: str,
    report: WorkflowReport,
) -> bool:
    """Make one paid page durable before another provider call can begin."""
    try:
        if not _record(sa, report):
            detail = "durable page checkpoint failed: production state could not be saved"
            report.fail(page_id, detail)
            return False
        from persistence import get_assets_persistence

        persistence = get_assets_persistence()
        if persistence is None:
            return True
        page_path = sa.project_dir / rel
        state_path = sa.project_dir / "graph" / "production_state.json"
        # Publish media first, then the state that points at it. Both live in
        # Supabase/Object Storage, so a whole worker redeploy can hydrate the
        # exact checkpoint rather than buying the page again.
        await persistence.ensure_asset_synced(
            sa.project_dir,
            rel,
            local_path=page_path,
        )
        await persistence.ensure_asset_synced(
            sa.project_dir,
            "graph/production_state.json",
            local_path=state_path,
        )
        return True
    except Exception as exc:  # noqa: BLE001 - do not spend past a failed checkpoint
        detail = f"durable page checkpoint failed: {type(exc).__name__}: {exc}"
        LOGGER.error(
            "media_workflow_page_checkpoint_failed cid=%s",
            page_id,
            exc_info=True,
        )
        report.fail(page_id, detail)
        report.notes.append(detail)
        return False


async def _reserve_picture_item(
    sa: StoryAtomGraph,
    unit: PictureUnit,
    *,
    stage: str,
    target: Path,
    video: bool,
    duration_seconds: float | None = None,
) -> MediaItemLease:
    rate = media_item_rate(stage, duration_seconds=duration_seconds)
    prefix = "clip" if video else "frame"
    return await reserve_media_item(
        project_dir=sa.project_dir,
        stage=stage,
        item_id=f"{prefix}:{unit.cid}",
        input_hash=sa.unit_input_hash(unit, video=video),
        provider=rate.provider,
        model=rate.model,
        max_cost_usd=rate.max_cost_usd,
        durable_artifact_path=_rel(sa.project_dir, target),
        metadata={
            "picture_id": unit.cid,
            **(
                {"duration_seconds": duration_seconds}
                if duration_seconds is not None
                else {}
            ),
        },
    )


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
            lease = MediaItemLease(enabled=False, item_id=unit.cid, stage="frames")
            provider_completed = False
            try:
                if not prompt.strip():
                    raise MediaWorkflowError(f"{unit.cid} has no Story Atom prompt to render")
                lease = await _reserve_picture_item(
                    sa,
                    unit,
                    stage="frames",
                    target=target,
                    video=False,
                )
                if lease.should_execute:
                    with lease.usage_context():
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
                        raise MediaWorkflowError(
                            f"{unit.cid} image provider returned no image"
                        )
                    produced_path = Path(produced)
                    if produced_path != target:
                        produced_path.replace(target)
                    provider_completed = True
                elif not target.is_file():
                    raise MediaWorkflowError(
                        f"{unit.cid} settled image is unavailable after hydration"
                    )
                else:
                    provider_completed = True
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
                _record(sa, report)
                await lease.settle(
                    artifact_content_hash=(
                        lease.reconciled_artifact_hash or _content_hash(target)
                    ),
                )
            except MediaItemBillingError:
                if provider_completed:
                    LOGGER.warning(
                        "media_item_settlement_deferred cid=%s",
                        unit.cid,
                        exc_info=True,
                    )
                    continue
                raise
            except Exception as exc:  # noqa: BLE001 - one unit must not kill the run
                if lease.enabled and not provider_completed:
                    try:
                        await lease.release(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        LOGGER.exception(
                            "media_item_reservation_release_failed item=%s",
                            lease.item_id,
                        )
                LOGGER.warning("media_workflow_image_failed cid=%s", unit.cid, exc_info=True)
                report.fail(unit.cid, f"{type(exc).__name__}: {exc}")
    _record(sa, report)


def _version_aside(target: Path) -> Path | None:
    """Preserve a superseded media head beside the promoted replacement."""
    if not target.exists():
        return None
    stamp = time.strftime("%Y%m%d%H%M%S")
    sibling = target.with_name(f"{target.stem}_replaced_{stamp}{target.suffix}")
    counter = 1
    while sibling.exists():
        sibling = target.with_name(
            f"{target.stem}_replaced_{stamp}_{counter}{target.suffix}"
        )
        counter += 1
    shutil.move(str(target), str(sibling))
    return sibling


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
        for index, unit in enumerate(units):
            # Same marker the package lane emits (see execute._emit_clip_activity):
            # ids and counts only, so the worker row shows a live clip pointer.
            emit_activity(kind="clip", id=unit.cid, action="render", done=index, total=len(units))
            target = out_dir / f"{unit.cid}.mp4"
            motion = sa.video_generation_prompt(unit)
            extension_prompts = sa.video_extension_generation_prompts(unit)
            extension_durations = sa.video_extension_generation_durations(unit)
            dialogue_text = _dialogue_text(sa, unit)
            plan_row = sa.clip_plan_row_for(unit.cid)
            if isinstance(plan_row, dict) and (
                plan_row.get("clip_id") or plan_row.get("frame_ids") or plan_row.get("timeline")
            ):
                from pipeline.storyatom.packages.clip_runtime import (
                    clip_owned_prompt,
                    owned_dialogue_from_package,
                )

                planned = {
                    "clip_id": str(plan_row.get("clip_id") or unit.cid),
                    "timeline": plan_row.get("timeline") or [],
                    "extension": plan_row.get("extension"),
                    "voices": plan_row.get("voices") or [],
                    "prompt": unit.video_prompt,
                    "authored_prompt": unit.video_prompt,
                    "speakers": [
                        str(card.get("cast_id") or "")
                        for card in (plan_row.get("voices") or [])
                        if isinstance(card, dict) and card.get("cast_id")
                    ],
                }
                # A matched clip-local row is authoritative even when silent.
                dialogue_text = owned_dialogue_from_package(planned)
                planned_prompt = clip_owned_prompt(planned)
                if planned_prompt.strip():
                    motion = sa.style_led_prompt(planned_prompt)
            requested_seconds = _dialogue_safe_clip_seconds(
                unit,
                dialogue_text,
                stated_seconds,
            )
            lease = MediaItemLease(enabled=False, item_id=unit.cid, stage="clips")
            provider_completed = False
            try:
                if not motion.strip():
                    raise MediaWorkflowError(f"{unit.cid} has no Story Atom motion prompt")
                still_rel = sa.image_artifact(unit.cid)
                still = sa.project_dir / still_rel if still_rel else None
                if still is None or not still.is_file():
                    raise MediaWorkflowError(
                        f"{unit.cid} has no rendered still to animate; run image generation first"
                    )
                lease = await _reserve_picture_item(
                    sa,
                    unit,
                    stage="clips",
                    target=target,
                    video=True,
                    duration_seconds=requested_seconds,
                )
                if lease.should_execute:
                    with lease.usage_context():
                        output = await handler.generate(
                            VideoClipInput(
                                frame_id=unit.cid,
                                dialogue_text=dialogue_text,
                                motion_prompt=motion,
                                frame_image_path=still,
                                reference_images=_reference_paths(sa, unit),
                                # The length the cut asked for, so the clip that renders
                                # is the clip that was priced.
                                suggested_duration=requested_seconds,
                                output_dir=sa.project_dir,
                            )
                        )
                    produced = getattr(output, "video_path", "")
                    if not produced:
                        raise MediaWorkflowError(
                            f"{unit.cid} video provider returned no clip"
                        )
                    produced_path = Path(produced)
                    if produced_path != target:
                        produced_path.replace(target)
                    provider_completed = True
                elif not target.is_file():
                    raise MediaWorkflowError(
                        f"{unit.cid} settled clip is unavailable after hydration"
                    )
                else:
                    provider_completed = True
                dialogue_status = "complete"
                artifact_status = "complete"
                dialogue_detail = ""
                dialogue_segments = 0
                if dialogue_text.strip() and lease.should_execute:
                    from pipeline.ensemble.clip_dialogue import complete_clip_dialogue

                    outcome = await asyncio.to_thread(
                        complete_clip_dialogue,
                        unit.cid,
                        target,
                        dialogue_text,
                        project_dir=sa.project_dir,
                        motion_prompt=motion,
                        extension_prompts=extension_prompts,
                        extension_durations=extension_durations,
                        clip_seconds=requested_seconds,
                    )
                    dialogue_segments = outcome.segments
                    dialogue_detail = outcome.detail
                    if outcome.extended:
                        # Promote only a transcript-verified merged take. The
                        # extension helper leaves incomplete attempts beside
                        # the canonical head for audit. Preserve that head as
                        # a revision before making the verified take current.
                        _version_aside(target)
                        outcome.video_path.replace(target)
                    elif outcome.status == "unverified":
                        dialogue_status = "unverified"
                        artifact_status = "complete_with_dialogue_verification_warning"
                    elif outcome.status in {"incomplete", "failed"}:
                        # The verifier is advisory
                        # (docs/01-architecture/Reliability Contract.md rule 2).
                        # The inline extension budget already ran; the paid
                        # clip is durable, so deliver it with the verdict as
                        # a warning instead of failing the job.
                        dialogue_status = {
                            "incomplete": "dialogue_incomplete",
                            "failed": "dialogue_check_failed",
                        }[outcome.status]
                        artifact_status = "complete_with_dialogue_verification_warning"
                rel = _rel(sa.project_dir, target)
                sa.stamp_video(
                    f"video_{unit.cid}",
                    video_artifact_id=rel,
                    status=artifact_status,
                    prompt=motion,
                    frame_ids=[unit.cid],
                    input_hash=sa.unit_input_hash(unit, video=True),
                    dialogue_status=dialogue_status,
                    dialogue_detail=dialogue_detail or None,
                    dialogue_segments=dialogue_segments,
                    dialogue_verification_pending=(dialogue_status == "unverified"),
                    dialogue_verified=(dialogue_status == "complete"),
                )
                report.rendered.append(rel)
                if dialogue_status in {"dialogue_incomplete", "dialogue_check_failed"}:
                    report.notes.append(
                        f"{unit.cid}: delivered with dialogue warning "
                        f"({dialogue_status}: {dialogue_detail or 'see transcript audit'})"
                    )
                if publish is not None:
                    publish(rel)
                _record(sa, report)
                await lease.settle(
                    artifact_content_hash=(
                        lease.reconciled_artifact_hash or _content_hash(target)
                    ),
                )
            except MediaItemBillingError:
                if provider_completed:
                    LOGGER.warning(
                        "media_item_settlement_deferred cid=%s",
                        unit.cid,
                        exc_info=True,
                    )
                    continue
                raise
            except Exception as exc:  # noqa: BLE001 - one unit must not kill the run
                if lease.enabled and not provider_completed:
                    try:
                        await lease.release(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        LOGGER.exception(
                            "media_item_reservation_release_failed item=%s",
                            lease.item_id,
                        )
                LOGGER.warning("media_workflow_clip_failed cid=%s", unit.cid, exc_info=True)
                report.fail(unit.cid, f"{type(exc).__name__}: {exc}")
    _record(sa, report)


def _record(sa: StoryAtomGraph, report: WorkflowReport) -> bool:
    """Persist what exists now. A partial run still drew real, paid-for files."""
    try:
        sa.save_production()
        return True
    except OSError as exc:
        LOGGER.error("production_state_save_failed dir=%s: %s", sa.project_dir, exc)
        report.notes.append(f"production state could not be saved: {exc}")
        return False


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
        clip_seconds = {
            unit.cid: _dialogue_safe_clip_seconds(
                unit,
                _dialogue_text(sa, unit),
                stated,
            )
            for unit in pending
        }
    from pipeline.media.items import expected_items

    payable_items = expected_items(sa, stage, only=report.planned)
    plan = _authorized_plan(
        sa.project_dir,
        project_id=Path(sa.project_dir).name,
        stage=stage,
        authoring_hash=sa.authoring_hash(stage),
        items=payable_items,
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
    expected_authoring_revision: str | None = None,
) -> WorkflowReport:
    """Draw the stills Story Atom has described, and record what was drawn."""
    from pipeline.storyatom.packages import (
        FRAME_CONSUME_ALLOWED_GAP_KINDS,
        PackageReadError,
        resolve_package_authority,
    )

    try:
        authority = resolve_package_authority(
            project_dir,
            expected_authoring_revision=expected_authoring_revision,
            # Story Atom writes a progressive short-film handoff. Frames are
            # executable before the scene fan-outs have authored clip plans.
            # Only that explicitly future gap is tolerated here; malformed
            # frame/reference packages still fail closed.
            allowed_gap_kinds=FRAME_CONSUME_ALLOWED_GAP_KINDS,
        )
    except PackageReadError as exc:
        report = WorkflowReport(kind="image_generation", stage="frames")
        report.fail("packages", f"{exc.code}: {exc}")
        return report
    if authority.registry is not None and authority.registry.of_kind("frame"):
        return await _run_package_family(
            project_dir,
            kind="frame",
            stage="frames",
            authority=authority,
            handler=handler,
            only=only,
            force=force,
            require_spend=require_spend,
            grant=grant,
            publish=publish,
        )
    file_revision = ""
    if authority.registry is not None:
        file_revision = str(
            getattr(authority.registry.manifest, "authoring_revision", "") or ""
        ).strip()
    if file_revision:
        report = WorkflowReport(kind="image_generation", stage="frames")
        report.fail("packages", "waiting_for_story_atom: current handoff has no frame packages")
        return report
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


async def _run_package_family(
    project_dir: Path | str,
    *,
    kind: str,
    stage: str,
    authority: Any,
    handler: Any,
    only: Sequence[str] | None,
    force: bool,
    require_spend: bool,
    grant: SpendGrant | None,
    publish: Callable[[str], None] | None,
) -> WorkflowReport:
    """Plan, authorize, and execute one authoritative package family."""
    from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec
    from pipeline.storyatom.packages.clip_transport import billed_clip_seconds
    from pipeline.storyatom.packages.execute import execute_packages
    from pipeline.storyatom.packages.registry import LANE_LEGACY_PACKAGE
    from pipeline.storyatom.packages.planner import (
        COMPLETE,
        GENERATING,
        QUEUED,
        READY_FOR_GENERATION,
        SIBLING_SAFE_WAITING,
        STALE,
        plan_packages,
    )

    operation = {
        "frame": "image_generation",
        "comic_page": "page_generation",
        "clip": "clip_generation",
    }[kind]
    report = WorkflowReport(kind=operation, stage=stage)
    registry = authority.registry
    if registry is None:
        raise MediaWorkflowError("package family requested without a package registry")
    planned = plan_packages(
        project_dir,
        registry,
        kinds=[kind],
        only=only,
        force=force,
    )
    report.planned = [item.identity for item in planned]
    payable = []
    waiting_items = []
    for item in planned:
        if item.readiness in {READY_FOR_GENERATION, STALE}:
            payable.append(item)
        elif item.readiness == COMPLETE and force:
            payable.append(item)
        elif item.readiness in {COMPLETE, QUEUED, GENERATING}:
            report.skipped.append(item.identity)
        elif item.readiness in SIBLING_SAFE_WAITING:
            waiting_items.append(item)
        else:
            # Waiting for a parent that is not in this batch, or any other
            # terminal planner state, is not a billable retry merely because
            # --force was supplied.
            report.fail(item.identity, item.why())
    if payable:
        for item in waiting_items:
            if kind == "clip":
                report.leftover.append(item.identity)
                report.notes.append(item.why())
                continue
            report.skipped.append(item.identity)
            report.notes.append(item.why())
    else:
        delivered_siblings = bool(report.skipped)
        for item in waiting_items:
            if kind == "clip" and delivered_siblings:
                report.leftover.append(item.identity)
                report.notes.append(item.why())
                continue
            if kind == "clip":
                report.fail(item.identity, f"waiting_for_story_atom ({item.reason})")
                continue
            report.fail(item.identity, item.why())
        if kind == "clip" and waiting_items:
            report.notes.append(
                f"LEFTOVER_CLIPS waiting={len(waiting_items)} rendered=0"
            )
            return report
        report.notes.append(
            "nothing chargeable to render; requested packages are complete, "
            "in flight, or blocked before authorization"
        )
        return report

    clip_seconds: dict[str, float] = {}
    if kind == "clip":
        valid_payable = []
        for item in payable:
            try:
                spec = clip_runtime_spec(
                    item.package,
                    allow_legacy_aliases=(
                        item.execution_lane == LANE_LEGACY_PACKAGE
                    ),
                )
            except Exception as exc:
                report.fail(item.identity, f"{type(exc).__name__}: {exc}")
                continue
            billed = billed_clip_seconds(item.package)
            clip_seconds[spec.clip_id] = billed
            clip_seconds[item.identity] = billed
            valid_payable.append(item)
        payable = valid_payable
        if not payable:
            report.notes.append("no valid clip package reached spend authorization")
            return report
    item_ids = tuple(f"{item.kind}:{item.identity}" for item in payable)
    plan = _authorized_plan(
        project_dir,
        project_id=Path(project_dir).name,
        stage=stage,
        authoring_hash=authority.authoring_revision or registry.authoring_revision,
        authoring_revision=authority.authoring_revision or registry.authoring_revision,
        items=item_ids,
        clip_seconds=clip_seconds or None,
        require_spend=require_spend,
        grant=grant,
    )
    report.plan_hash = plan.plan_hash
    report.estimated_max_usd = plan.estimated_max_usd

    async def generate(name: str, payload: Any) -> Any:
        async with handler:
            return await handler.generate(payload)

    family = await execute_packages(
        project_dir,
        generate=generate,
        kinds=[kind],
        only=[item.identity for item in payable],
        force=force,
        expected_authoring_revision=(authority.authoring_revision or None),
        progress_items=planned,
    )
    report.rendered.extend(family.rendered)
    report.skipped.extend(family.skipped)
    for failed_id in family.failed:
        # ``execute_packages`` already retains the exact provider/transport
        # exception by package id.  Do not collapse that durable diagnostic
        # back to "package clip render failed" at the public workflow
        # boundary: doing so made a native xAI HTTP 400 indistinguishable
        # from a missing output file and left retries with no actionable
        # failedItems detail.
        report.fail(
            failed_id,
            family.item_errors.get(failed_id)
            or f"package {kind} render failed",
        )
    sibling_blocks = {item.identity for item in waiting_items} | {
        item.identity
        for item in family.planned
        if item.identity in set(family.blocked_ids)
        and item.readiness in SIBLING_SAFE_WAITING
    }
    reasons = {item.identity: item.why() for item in family.planned}
    for blocked_id in family.blocked_ids:
        if blocked_id in sibling_blocks:
            report.skipped.append(blocked_id)
            report.notes.append(reasons.get(blocked_id, "package is not ready"))
            continue
        report.fail(blocked_id, reasons.get(blocked_id, "package is not ready"))
    report.notes.extend(family.notes)
    report.notes.extend(family.blocked)
    report.notes.append(f"package_native_{kind}")
    if kind == "clip" and report.leftover:
        owed = len(planned)
        waiting = len(report.leftover)
        done = max(0, owed - waiting)
        report.notes.append(
            f"VIDEO_PRODUCE agents=done clips={done}/{owed} waiting={waiting}"
        )
        report.notes.append(
            f"LEFTOVER_CLIPS waiting={waiting} rendered={len(report.rendered)}"
        )
    if publish is not None:
        for rel in family.rendered:
            publish(rel)
    return report


async def run_clip_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    publish: Callable[[str], None] | None = None,
    expected_authoring_revision: str | None = None,
) -> WorkflowReport:
    """Animate the pictures that carry a Story Atom video leaf."""
    from pipeline.storyatom.packages import (
        PackageReadError,
        VIDEO_CONSUME_ALLOWED_GAP_KINDS,
        resolve_package_authority,
    )

    try:
        authority = resolve_package_authority(
            project_dir,
            expected_authoring_revision=expected_authoring_revision,
            allowed_gap_kinds=VIDEO_CONSUME_ALLOWED_GAP_KINDS,
        )
    except PackageReadError as exc:
        report = WorkflowReport(kind="clip_generation", stage="clips")
        report.fail("packages", f"{exc.code}: {exc}")
        return report
    if authority.registry is not None:
        if not authority.registry.of_kind("clip"):
            report = WorkflowReport(kind="clip_generation", stage="clips")
            report.fail("packages", "waiting_for_story_atom: package handoff has no clip packages")
            return report
        return await _run_package_family(
            project_dir,
            kind="clip",
            stage="clips",
            authority=authority,
            handler=handler,
            only=only,
            force=force,
            require_spend=require_spend,
            grant=grant,
            publish=publish,
        )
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


async def run_page_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    publish: Callable[[str], None] | None = None,
    expected_authoring_revision: str | None = None,
) -> WorkflowReport:
    """Draw each authored comic page as one finished image."""
    from pipeline.storyatom.packages import PackageReadError, resolve_package_authority

    try:
        authority = resolve_package_authority(
            project_dir,
            expected_authoring_revision=expected_authoring_revision,
        )
    except PackageReadError as exc:
        report = WorkflowReport(kind="page_generation", stage="pages")
        report.fail("packages", f"{exc.code}: {exc}")
        return report
    if authority.registry is not None and authority.registry.of_kind("comic_page"):
        return await _run_package_family(
            project_dir,
            kind="comic_page",
            stage="pages",
            authority=authority,
            handler=handler,
            only=only,
            force=force,
            require_spend=require_spend,
            grant=grant,
            publish=publish,
        )
    page_file_revision = ""
    if authority.registry is not None:
        page_file_revision = str(
            getattr(authority.registry.manifest, "authoring_revision", "") or ""
        ).strip()
    if page_file_revision:
        report = WorkflowReport(kind="page_generation", stage="pages")
        report.fail("packages", "waiting_for_story_atom: current handoff has no comic-page packages")
        return report
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to render from at {project_dir}")
    wanted = {str(item).strip() for item in (only or []) if str(item).strip()}
    report = WorkflowReport(kind="page_generation", stage="pages")
    pending: list[dict[str, Any]] = []
    for page in sa.pages():
        page_id = str(page.get("cid") or "").strip()
        if not page_id or (wanted and page_id not in wanted):
            continue
        rel = sa.image_artifact(page_id)
        # The worker cache is disposable. A page indexed in object Storage is
        # already drawn even when its multi-megabyte PNG is not hydrated here.
        drawn = sa.page_available(page_id)
        if drawn and not force and sa.page_is_current(page_id):
            report.skipped.append(rel)
            continue
        if drawn and not force:
            report.notes.append(f"{page_id}: inputs changed since it was drawn; re-rendering")
        pending.append(page)
    report.planned = [str(page.get("cid") or "") for page in pending]
    if not pending:
        report.notes.append("nothing to render; every requested page already has its artifact")
        return report

    from pipeline.media.items import expected_items

    plan = _authorized_plan(
        sa.project_dir,
        project_id=Path(sa.project_dir).name,
        stage="pages",
        authoring_hash=sa.authoring_hash("pages"),
        items=expected_items(sa, "pages", only=report.planned),
        clip_seconds=None,
        require_spend=require_spend,
        grant=grant,
    )
    report.plan_hash = plan.plan_hash
    report.estimated_max_usd = plan.estimated_max_usd
    await _render_pages(sa, plan, pending, handler=handler, report=report, publish=publish)
    return report


__all__ = [
    "CLIP_REL_DIR",
    "IMAGE_REL_DIR",
    "PAGE_REL_DIR",
    "MediaWorkflowError",
    "SpendGrant",
    "WorkflowReport",
    "run_clip_generation",
    "run_image_generation",
    "run_page_generation",
]
