"""Native v0.2.1 media executor — renders Studio media directly from graph-v5.

Replaces the retired legacy-orchestrator "compatibility" pass: references,
frames, and clips are produced by driving the pipeline handlers in-process
against the direct graph, then writing artifact paths back onto the v5 nodes
the Studio surfaces read (``CastNode.states[].reference_artifact_ids``,
``LocationCameraView.asset_path``, ``FrameNode.image_artifact_id``,
``VideoClipNode.video_artifact_id``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from collections.abc import Callable, Collection
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from media.paths import (
    age_plate_is_base_alias,
    cast_age_identity_path,
    cast_composite_path,
    cast_state_variant_rel,
    frame_composed_dir,
    frame_image_path,
    is_cast_state_reference_path,
    is_prop_state_grid_path,
    location_primary_path,
    prop_image_path,
    prop_state_grid_path,
    prop_variant_path,
    reference_category_for_path,
)
from pipeline.storyatom.reuse import REUSE_MIN_SAME
from pipeline.ensemble.media_plan import (
    FRAME_RENDER_SCOPES,
    Phase5Plan,
    comic_page_render_set,
    narrative_beat_order,
    page_panel_frame_ids,
    scoped_render_plan,
)
from pipeline.ensemble.edit_presets import (
    age_change_prompt,
    age_of_life_label,
    outfit_change_prompt,
)
from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.storyatom.translate import dialogue_line_key
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorize_spend_plan,
    build_spend_plan,
    finalize_spend_plan,
    persist_spend_plan,
    require_spend_authorization,
    spend_authorization_required,
    stage_spend_required,
)
from pipeline.agent.graph_sdk import resolve_injects
from pipeline.storyatom.entity_hydrate import hydrate_entities_from_storyatom
from pipeline.storyatom.location_degree_views import (
    cells_from_camera_views,
    degree_cell_prompt_clause,
    is_degree_key,
    location_tour_grid_jobs,
)

LOGGER = logging.getLogger(__name__)
from pipeline.graph.progress_markers import (
    emit_activity,
    emit_checkpoint,
    emit_substage,
)
from pipeline.graph.reference_collector import resolve_cast_state_reference_path

if TYPE_CHECKING:
    from pipeline.graph.v5.models import (
        DirtyRecord,
        ExportNode,
        NarrativeGraphV5,
        VideoClipNode,
    )


def _v5_invalidation():
    from pipeline.graph.v5 import invalidation as _invalidation

    return _invalidation


def _v5_models():
    from pipeline.graph.v5 import models as _models

    return _models


def dirty_targets(*args, **kwargs):
    return _v5_invalidation().dirty_targets(*args, **kwargs)


def clear_legacy_rows(*args, **kwargs):
    return _v5_invalidation().clear_legacy_rows(*args, **kwargs)


def legacy_rows_present(*args, **kwargs):
    return _v5_invalidation().legacy_rows_present(*args, **kwargs)
from pipeline.handlers import get_handler
from pipeline.handlers._placeholders import log_missing_reference
from pipeline.handlers.models import (
    PROP_REFERENCE_ASPECT_RATIO,
    CastImageInput,
    FrameInput,
    LocationGridInput,
    VideoClipInput,
)
from pipeline.handlers.video_clip import video_prompt_sheet_overflow
from pipeline.media_style import lead_with_media_style_prefix, resolve_media_style_prefix
from pipeline.project_runtime_config import active_project_scopes
from pipeline.spatial.constructs import file_hash


class MediaRuntimeError(RuntimeError):
    """A media render failed in a way the operation cannot recover from."""


# A cast age plate is the img2img source for every state that age owns, so a
# single empty response used to drop the whole branch. Retry before falling
# back to the cast base.
_CAST_AGE_RENDER_ATTEMPTS = 2


@dataclass(frozen=True)
class SpendGrant:
    """An approved edit's permission to pay for the run it priced.

    Morpheus quotes a price with ``estimate_edit_cost``, the user approves that
    quote, and ``plan_commit`` turns the approval into this. It exists so the
    agent can finish an edit the user already said yes to, without becoming
    able to spend on its own initiative: the grant is minted per commit, and
    ``max_usd`` is the quote. If the plan the engine actually builds costs more
    than was quoted, authorization fails and nothing renders — the user is
    re-quoted rather than billed for a number they never saw.
    """

    actor_id: str
    max_usd: float
    idempotency_key: str


@dataclass
class MediaRenderReport:
    operation: str
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    item_errors: dict[str, str] = field(default_factory=dict)
    # Dirty-scoped runs: "kind:target_id" records this operation resolved
    # (report-only — the pydantic graph ledger itself is cleared in place).
    resolved_dirty: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    deferred: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failures and set(self.expected).issubset(self.completed)

    @property
    def job_ok(self) -> bool:
        """Chargeable work had no failures. Waiting siblings are not errors."""
        return not self.failures

    def fail(self, item_id: str, error: str) -> None:
        self.failures.append(item_id)
        self.item_errors[item_id] = error

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "expected": list(self.expected),
            "expectedCount": len(self.expected),
            "renderedCount": len(self.rendered),
            "rendered": self.rendered,
            "skipped": self.skipped,
            "deferred": self.deferred,
            "failures": self.failures,
            "itemErrors": self.item_errors,
            "resolvedDirty": self.resolved_dirty,
            "notes": self.notes,
            "complete": self.complete,
            "jobOk": self.job_ok,
        }


@dataclass
class _PageRenderOutcome:
    """One comic page's result, held until the fan-out is joined.

    The page renders run concurrently and therefore finish out of order, but
    the report is read as the issue's running order — `rendered` is what the
    export index and the page strip enumerate. Each page reports into its own
    record and the caller folds them back in page order, so concurrency does
    not reshuffle the issue.
    """

    rendered: str = ""
    skipped: str = ""
    completed: bool = False
    failure: tuple[str, str] | None = None


def _fields_line(values: dict[str, str]) -> str:
    return ", ".join(f"{key} {value}" for key, value in values.items() if value)


@dataclass
class _RenderProgress:
    """Emit durable item-level progress for the worker bridge."""

    phase: int
    stage: str
    label: str
    total: int
    done: int = 0

    def __post_init__(self) -> None:
        emit_substage(phase=self.phase, stage=self.stage, label=self.label, total=self.total)

    def start(self, *, kind: str, item_id: str, action: str) -> None:
        emit_activity(
            kind=kind,
            id=item_id,
            action=action,
            done=self.done,
            total=self.total,
        )

    def finish(
        self,
        *,
        kind: str,
        item_id: str,
        status: str,
        path: str = "",
        error_type: str = "",
    ) -> None:
        self.done += 1
        emit_checkpoint(
            kind=kind,
            id=item_id,
            status=status,
            path=path,
            error_type=error_type,
            done=self.done,
            total=self.total,
        )


class EnsembleMediaRuntime:
    """Drive the render handlers against a loaded :class:`EnsemblePipeline`."""

    def __init__(
        self,
        pipeline: Any,
        *,
        replicate_token: str | None = None,
        xai_key: str | None = None,
        handler_factory: Callable[..., Any] | None = None,
        require_spend: bool | None = None,
        spend_grant: SpendGrant | None = None,
    ) -> None:
        self.pipeline = pipeline
        # An approved, priced edit's permission to pay for exactly this run.
        # None (the default) leaves the gate exactly as it was: a render must
        # find an authorization someone else already wrote.
        self.spend_grant = spend_grant
        self.project_dir = Path(pipeline.project_dir)
        # Onboarding / runtime config (story engine, scope). Required by
        # Story Atom wave-9 + clip-pack helpers; always assigned so tests that
        # construct the runtime via __new__ can set it, and the static self.*
        # guard in test_cast_age_empty_output_degrade stays green.
        try:
            from pipeline.project_runtime_config import read_onboarding_config

            self.config: dict[str, Any] = dict(
                getattr(pipeline, "config", None)
                or read_onboarding_config(self.project_dir)
                or {}
            )
        except Exception:  # noqa: BLE001 - never block media on config read
            self.config = dict(getattr(pipeline, "config", None) or {})
        self.replicate_token = (
            replicate_token
            if replicate_token is not None
            else str(os.getenv("REPLICATE_API_TOKEN") or "")
        )
        self.xai_key = xai_key if xai_key is not None else str(os.getenv("XAI_API_KEY") or "")
        # Resolved at call time so tests can monkeypatch the module factory.
        self.handler_factory = handler_factory or get_handler
        self.require_spend = (
            bool(require_spend)
            if require_spend is not None
            else handler_factory is None and spend_authorization_required()
        )
        self._reference_generate_semaphore: asyncio.Semaphore | None = None
        self._reference_generate_limit = 6
        self._reference_lane_semaphores: dict[str, asyncio.Semaphore] = {}
        self._page_generate_semaphore: asyncio.Semaphore | None = None
        self._frame_generate_semaphore: asyncio.Semaphore | None = None
        self._page_publish_lock: asyncio.Lock | None = None
        self._page_publish_loop: asyncio.AbstractEventLoop | None = None
        # (kind, target_id) pairs this run has already re-rendered. Subtracted
        # by _merge_disk_dirty so a mid-render checkpoint cannot resurrect a
        # record the run just resolved.
        self._resolved_records: set[tuple[str, str]] = set()

    # ── shared helpers ──────────────────────────────────────────────────

    def _graph(self) -> NarrativeGraphV5:
        """The graph as it should RENDER: authored, with agent injects resolved.

        Resolution belongs here rather than in ``EnsemblePipeline.load_existing``
        because that method serves two callers with opposite needs. Authoring
        re-runs mutate ``self.graph`` and write it back, so if the checkpoint
        arrived with injects already folded in, Story Atom would bake an agent's
        override into the authored base and the override would stop being
        reversible. Rendering has the opposite need: a prompt built from the
        authored text would draw the thing the user just changed away from.

        So the split is: the checkpoint stays authored, and the render side
        resolves. Without this an inject would show in the Studio and never
        reach the picture, which is worse than not applying it at all — the
        text and the image would disagree with nothing saying why.

        Entities are expected to be ON the checkpoint already: stage 1 writes
        Story Atom's cast, ages, states, props and locations into the graph
        before saving it. :meth:`_backfill_entities_once` covers projects
        authored before that existed — it runs at most once per runtime, and
        persists, so nothing here reconstructs the same entities on every read.
        """
        self._backfill_entities_once()
        return resolve_injects(self.pipeline._graph())

    def _backfill_entities_once(self) -> None:
        """One-time repair for a checkpoint saved without its entities.

        A render reads the graph many times, so this must not be a per-read
        rebuild: it hydrates the AUTHORED graph, saves it, and never runs
        again for this runtime. The authored graph is the right target because
        the render-side copy has injects resolved, and writing that back would
        bake an agent's override into the authored base.
        """
        if getattr(self, "_entities_backfilled", False):
            return
        self._entities_backfilled = True

        authored = self.pipeline._graph()
        # Always fold in Story Atom sockets that translate missed. The old
        # guard (`if authored.cast: return`) left extras/crowds/sublocs off
        # every project that already had featured cast — live orchid film
        # had 10 xtr_ in SA, 0 on v5, and reference never drew them.
        try:
            added = hydrate_entities_from_storyatom(authored, self.project_dir)
            if not any(added.values()):
                return
            self.pipeline._save_graph()
            LOGGER.info(
                "entities_backfilled_onto_checkpoint cast=%d ages=%d locations=%d props=%d",
                added["cast"],
                added["ages"],
                added["locations"],
                added["props"],
            )
        except Exception:  # noqa: BLE001 - a render must not die on a repair
            LOGGER.warning(
                "entity_backfill_failed project_dir=%s", self.project_dir, exc_info=True
            )

    def _handler(self, name: str) -> Any:
        return self.handler_factory(
            name,
            replicate_token=self.replicate_token,
            xai_key=self.xai_key,
        )

    def _refuse_retired_v5_planner(self, operation: str) -> MediaRenderReport | None:
        """Fail closed instead of planning paid media from leftover v5 debris."""
        from pipeline.storyatom.legacy_v5 import story_atom_owns_project

        if not story_atom_owns_project(self.project_dir):
            return None
        report = MediaRenderReport(operation=operation)
        report.fail(
            "packages",
            "story_atom_owns_project: refusing retired NarrativeGraphV5 planner",
        )
        report.notes.append("refused_v5_planner")
        return report

    async def _render_packages(
        self,
        operation: str,
        kinds: list[str],
        *,
        force: bool = False,
        only: Collection[str] | None = None,
    ) -> MediaRenderReport | None:
        """Execute Story Atom packages when a handoff exists.

        If the project has generation_packages*.json, that contract is
        authoritative. The retired v5 planner is not consulted.
        """
        from pipeline.storyatom.packages import (
            FRAME_CONSUME_ALLOWED_GAP_KINDS,
            LANE_LEGACY_GRAPH,
            PackageReadError,
            VIDEO_CONSUME_ALLOWED_GAP_KINDS,
            resolve_package_authority,
        )
        from pipeline.storyatom.packages.execute import execute_packages
        from pipeline.storyatom.packages.planner import (
            COMPLETE,
            GENERATING,
            QUEUED,
            READY_FOR_GENERATION,
            SIBLING_SAFE_WAITING,
            STALE,
            WAITING_FOR_PARENT,
            plan_packages,
        )

        allowed_gap_kinds: Collection[str] = ()
        if operation == "video_generation":
            allowed_gap_kinds = VIDEO_CONSUME_ALLOWED_GAP_KINDS
        elif operation == "frame_generation":
            allowed_gap_kinds = FRAME_CONSUME_ALLOWED_GAP_KINDS
        elif operation == "reference_build":
            from pipeline.media.reference_workflow import (
                REFERENCE_CONSUME_ALLOWED_GAP_KINDS,
            )

            allowed_gap_kinds = REFERENCE_CONSUME_ALLOWED_GAP_KINDS
        try:
            authority = resolve_package_authority(
                self.project_dir,
                allowed_gap_kinds=allowed_gap_kinds,
            )
        except PackageReadError as exc:
            report = MediaRenderReport(operation=operation)
            report.fail("packages", f"{exc.code}: {exc}")
            report.notes.append(exc.code)
            return report
        if authority.lane == LANE_LEGACY_GRAPH:
            return None
        registry = authority.registry
        if registry is None:
            return None
        if kinds and not registry.of_kind(*kinds):
            # Once a handoff is authoritative, an absent family is a Story
            # Atom readiness failure, never permission to reopen raw semantics.
            report = MediaRenderReport(operation=operation)
            report.fail(
                "packages",
                "waiting_for_story_atom: authoritative handoff has no "
                + ",".join(kinds)
                + " packages",
            )
            return report

        planned = plan_packages(
            self.project_dir,
            registry,
            kinds=kinds,
            only=tuple(str(item) for item in only) if only is not None else None,
            force=force,
        )
        explicit_force_ids: list[str] = []
        if force and only is not None:
            explicit_force_ids = [
                item.identity
                for item in plan_packages(
                    self.project_dir,
                    registry,
                    kinds=kinds,
                    only=tuple(str(value) for value in only),
                    force=force,
                    include_parent_dependencies=False,
                )
            ]
        chargeable = []
        preflight = MediaRenderReport(operation=operation)
        planned_ids = {item.identity for item in planned}
        waiting_items = []
        for item in planned:
            if item.readiness in {READY_FOR_GENERATION, STALE}:
                chargeable.append(item)
                preflight.expected.append(item.identity)
            elif item.readiness == COMPLETE and force:
                chargeable.append(item)
                preflight.expected.append(item.identity)
            elif item.readiness in {COMPLETE, QUEUED, GENERATING}:
                preflight.skipped.append(item.identity)
                if item.readiness == COMPLETE:
                    preflight.completed.append(item.identity)
                    preflight.expected.append(item.identity)
            elif (
                item.readiness == WAITING_FOR_PARENT
                and str(item.package.get("parent_package_id") or "") in planned_ids
            ):
                # The parent is part of this exact package batch. Execution
                # replans after each materialized parent and will promote the
                # child when its declared binding resolves.
                continue
            elif item.readiness in SIBLING_SAFE_WAITING:
                waiting_items.append(item)
            else:
                preflight.fail(item.identity, item.why())
                preflight.expected.append(item.identity)
        if chargeable:
            for item in waiting_items:
                # Live 0824/0902: leftover Video v2 clips stay not
                # provider_ready. Ready siblings still render. The leftover is
                # a warning, not a job failure, so the video gate can open on
                # the rendered set.
                preflight.skipped.append(item.identity)
                preflight.deferred.append(item.identity)
                preflight.notes.append(item.why())
        else:
            delivered_siblings = bool(preflight.skipped)
            for item in waiting_items:
                if operation == "video_generation" and delivered_siblings:
                    preflight.deferred.append(item.identity)
                    preflight.notes.append(item.why())
                    continue
                preflight.fail(
                    item.identity,
                    (
                        f"waiting_for_story_atom ({item.reason})"
                        if operation == "video_generation"
                        else item.why()
                    ),
                )
                preflight.expected.append(item.identity)
                if operation == "video_generation":
                    preflight.deferred.append(item.identity)
            preflight.notes.append(
                "package preflight found no chargeable provider work"
            )
            return preflight
        if "clip" in kinds:
            from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec
            from pipeline.storyatom.packages.registry import LANE_LEGACY_PACKAGE

            valid = []
            for item in chargeable:
                try:
                    clip_runtime_spec(
                        item.package,
                        allow_legacy_aliases=(
                            item.execution_lane == LANE_LEGACY_PACKAGE
                        ),
                    )
                except Exception as exc:
                    preflight.fail(
                        item.identity,
                        f"{type(exc).__name__}: {exc}",
                    )
                else:
                    valid.append(item)
            chargeable = valid
            if not chargeable:
                preflight.notes.append(
                    "no valid clip package reached spend authorization"
                )
                return preflight
        chargeable_ids = [item.identity for item in chargeable]
        execution_ids = (
            [item.identity for item in planned]
            if operation == "reference_build"
            else chargeable_ids
        )

        stage = {
            "frame_generation": "frames",
            "page_generation": "pages",
            "video_generation": "clips",
        }.get(operation)
        if stage is not None:
            self._check_spend(
                stage,
                only=chargeable_ids,
            )

        async def generate(name: str, payload: Any) -> Any:
            handler = self._handler(name)
            async with handler:
                return await handler.generate(payload)

        family = await execute_packages(
            self.project_dir,
            generate=generate,
            kinds=kinds,
            only=execution_ids,
            force=force,
            force_only=explicit_force_ids or None,
            expected_authoring_revision=authority.authoring_revision or None,
        )
        report = preflight
        report.rendered.extend(family.rendered)
        report.skipped.extend(family.skipped)
        report.completed.extend(family.completed)
        sibling_blocks = {item.identity for item in waiting_items} | {
            item.identity
            for item in family.planned
            if item.identity in set(family.blocked_ids)
            and item.readiness in SIBLING_SAFE_WAITING
        }
        report.failures.extend(
            [
                *family.failed,
                *[
                    identity
                    for identity in family.blocked_ids
                    if identity not in sibling_blocks
                ],
            ]
        )
        report.item_errors.update(family.item_errors)
        blocked_by_id = {
            item.identity: item.why()
            for item in family.planned
            if item.identity in set(family.blocked_ids)
            and item.identity not in sibling_blocks
        }
        report.item_errors.update(blocked_by_id)
        report.notes.append("package_native")
        report.notes.append(f"execution_lane={authority.lane}")
        if authority.authoring_revision:
            report.notes.append(
                f"authoring_revision={authority.authoring_revision}"
            )
        report.notes.extend(family.blocked)
        return report

    async def _recover_package_dependencies(
        self,
        kinds: Collection[str],
        *,
        only: Collection[str] | None = None,
    ) -> None:
        """Render only the missing media prerequisites of selected packages."""
        try:
            from pipeline.storyatom.packages import packages_available
            from pipeline.storyatom.packages.planner import (
                package_missing_frame_ids,
                package_missing_reference_ids,
            )

            if not packages_available(self.project_dir):
                return
            missing_references = package_missing_reference_ids(
                self.project_dir,
                kinds=kinds,
                only=only,
            )
            missing_frames = package_missing_frame_ids(
                self.project_dir,
                kinds=kinds,
                only=only,
            )
        except Exception:
            LOGGER.warning(
                "package_dependency_discovery_failed kinds=%s",
                sorted(kinds),
                exc_info=True,
            )
            return
        if missing_references:
            await self.render_references(only=missing_references)
        if missing_frames:
            # Frame recovery recursively resolves its own exact reference
            # bindings before making the selected frame provider calls.
            await self.render_frames(only=missing_frames)

    def _reference_semaphore(self) -> asyncio.Semaphore:
        """Bound concurrent reference provider calls across the render DAG."""
        if self._reference_generate_semaphore is None:
            try:
                configured = int(
                    os.getenv("MORPHEUSWIRE_REFERENCE_CONCURRENCY", "6")
                )
            except ValueError:
                configured = 6
            self._reference_generate_limit = max(3, min(configured, 12))
            self._reference_generate_semaphore = asyncio.Semaphore(
                self._reference_generate_limit
            )
        return self._reference_generate_semaphore

    # A comic page is drawn in one provider call from its own panel prose,
    # its own dialogue and its own reference plates — nothing on a page reads
    # another page's render, so the issue is a flat fan-out with no edges.
    # This lane was serial only because it was written as a `for` loop.
    _PAGE_GENERATE_LIMIT = 10

    def _page_semaphore(self) -> asyncio.Semaphore:
        """Bound concurrent page provider calls.

        Unbounded would mean a 30-page issue opening 30 simultaneous
        `gpt-image-2` calls, which is a rate-limit refusal rather than a fast
        render. Capped at 16 for the same reason the reference lane is.
        """
        if self._page_generate_semaphore is None:
            try:
                configured = int(
                    os.getenv(
                        "MORPHEUSWIRE_PAGE_CONCURRENCY", str(self._PAGE_GENERATE_LIMIT)
                    )
                )
            except ValueError:
                configured = self._PAGE_GENERATE_LIMIT
            self._page_generate_semaphore = asyncio.Semaphore(
                max(1, min(configured, 16))
            )
        return self._page_generate_semaphore

    _FRAME_GENERATE_LIMIT = 6

    def _frame_semaphore(self) -> asyncio.Semaphore:
        """Bound concurrent frame provider calls.

        The frame lane was the only media lane with no bound at all. References
        (``_reference_semaphore``), pages (``_page_semaphore``) and restyle all
        gate their fan-out; ``_render_storyatom_frames`` handed a whole reuse
        wave straight to ``asyncio.gather``.

        A wave is only small when ``blocking_agent`` (Story Atom wave 7) marked
        shots as sharing ≥75% of the picture -- those chain sequentially off the
        previous still. When it marks nothing, *every* frame is independent and
        the entire film becomes one wave: The Orchids Gambit has 54 frames, none
        carrying ``position.reuse``, so the lane opened 54 simultaneous calls,
        each with its own handler from ``handler_factory``. That is the exact
        shape ``_page_semaphore`` already exists to prevent -- a rate-limit
        refusal rather than a fast render, and with nothing drawn the whole job
        looks like a silent stall.

        Six matches the reference lane's default, which is the closest
        comparable: many independent image calls against the same provider.
        """
        if self._frame_generate_semaphore is None:
            try:
                configured = int(
                    os.getenv(
                        "MORPHEUSWIRE_FRAME_CONCURRENCY",
                        str(self._FRAME_GENERATE_LIMIT),
                    )
                )
            except ValueError:
                configured = self._FRAME_GENERATE_LIMIT
            self._frame_generate_semaphore = asyncio.Semaphore(
                max(1, min(configured, 12))
            )
        return self._frame_generate_semaphore

    def _page_publish_gate(self) -> asyncio.Lock:
        """Serialize the per-page graph publish.

        Each publish saves and uploads the WHOLE graph, so two of them in
        flight together is a last-writer-wins race over one object — the same
        shape that froze `narrative_graph.v5.json` at a pre-stage-4 revision
        and wedged the comic ladder. Pages draw concurrently; they hand their
        stamps to Storage one at a time, in the order they finished.
        """
        loop = asyncio.get_running_loop()
        if self._page_publish_lock is None or self._page_publish_loop is not loop:
            self._page_publish_lock = asyncio.Lock()
            self._page_publish_loop = loop
        return self._page_publish_lock

    def _reference_lane_semaphore(
        self, lane: str
    ) -> asyncio.Semaphore:
        self._reference_semaphore()
        key = str(lane or "reference")
        if key not in self._reference_lane_semaphores:
            per_lane = max(1, self._reference_generate_limit // 3)
            self._reference_lane_semaphores[key] = asyncio.Semaphore(per_lane)
        return self._reference_lane_semaphores[key]

    def _with_media_style_lead(self, payload: Any) -> Any:
        """Guarantee the media-style prefix leads this render's prompt.

        :meth:`_style` states that the prefix "must LEAD every image prompt
        this runtime assembles" — but that was a convention every assembler had
        to remember individually, and ``CastImageInput`` alone is built at eight
        call sites. A lane that forgets renders in the default house style and
        nothing reports it, because a prompt missing the envelope is still a
        perfectly valid prompt. It fails silently and looks like a model mood.

        Enforced here instead, at the single point every reference render
        passes through. ``lead_with_media_style_prefix`` is idempotent and
        case-insensitive, so the assemblers that already lead correctly are
        untouched; this only catches the ones that drop it.

        ``CastImageHandler`` now runs the same guard one layer lower, so the
        lanes that never reach this runtime (the sidecar and agent tools) are
        covered too. This method therefore also stamps the prefix it resolved
        onto payloads that carry ``media_style_prefix``: the handler resolves
        through that field first, so a project whose onboarding supplied a
        custom prefix gets the SAME text back instead of the table entry its
        slug maps to — which would read as a missing envelope and stack a
        second, different one on the prompt.
        """
        prompt = getattr(payload, "prompt", None)
        if not isinstance(prompt, str) or not prompt.strip():
            return payload
        _, style = self._style()
        update: dict[str, Any] = {}
        led = lead_with_media_style_prefix(prompt, style)
        if led != prompt:
            update["prompt"] = led
        if hasattr(payload, "media_style_prefix") and not str(
            getattr(payload, "media_style_prefix", "") or ""
        ).strip():
            update["media_style_prefix"] = style
        if not update:
            return payload
        try:
            return payload.model_copy(update=update)
        except AttributeError:
            # `field` would shadow the dataclasses import (flake8 F402).
            for field_name, value in update.items():
                setattr(payload, field_name, value)
            return payload

    async def _generate_reference(
        self,
        handler_name: str,
        payload: Any,
        *,
        lane: str,
    ) -> Any:
        payload = self._with_media_style_lead(payload)
        async with self._reference_lane_semaphore(lane):
            async with self._reference_semaphore():
                handler = self._handler(handler_name)
                async with handler:
                    return await handler.generate(payload)

    def _check_spend(
        self,
        stage: str,
        *,
        multi_frame_r2v_verified: bool = False,
        only: list[str] | None = None,
    ) -> None:
        """Demand authorization for exactly the items this run will execute.

        ``only`` threads the dirty-render scope into the plan so a scoped run
        prices (and records) only its own items. Subset acceptance: an
        authorization covering a superset of the run's items for the same
        authoring hash — the full-stage plan for a dirty-scoped run, or the
        film superset the timeline gate priced for clips — authorizes the
        run; the scoped plan is then restored as the persisted spend record
        so reservations reflect actual scope.
        """
        graph = self._graph()
        # The project directory is load-bearing for spend: it selects the
        # Story Atom authoring graph first. Scope is still supplied explicitly
        # for the retiring v5 fallback so its render set matches this runtime.
        scoped: dict[str, Any] = {"project_dir": self.project_dir}
        if stage in {"clips", "pages"}:
            scoped["scopes"] = self._active_scopes()
        # A comic (or any scope that does not render this lane) has no payable
        # items. build_spend_plan still raises for that empty set so the HTTP
        # plan route can 409 a misconfigured film; the render job must skip
        # instead of failing the pipeline row (live 2026-08-12 comic_test).
        if not stage_spend_required(
            graph,
            stage,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            **scoped,
        ):
            return
        plan = build_spend_plan(
            graph,
            stage,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            only=only,
            **scoped,
        )
        persist_spend_plan(self.project_dir, plan)
        if not self.require_spend:
            return
        if self.spend_grant is not None:
            # Authorize the plan built right here, rather than re-deriving it
            # in the caller: a plan authorized under a different hash would not
            # match this run, and the gate would reject it for the wrong
            # reason. Over-ceiling raises out of this call and stops the render
            # before a provider is touched.
            authorize_spend_plan(
                self.project_dir,
                plan,
                actor_id=self.spend_grant.actor_id,
                max_usd=self.spend_grant.max_usd,
                idempotency_key=self.spend_grant.idempotency_key,
            )
        try:
            require_spend_authorization(self.project_dir, plan)
            return
        except SpendAuthorizationError as exc:
            fallbacks: list[Any] = []
            if only is not None:
                fallbacks.append(
                    build_spend_plan(
                        graph,
                        stage,
                        multi_frame_r2v_verified=multi_frame_r2v_verified,
                        **scoped,
                    )
                )
            if stage == "clips":
                # The timeline gate authorizes clips before phase 5 authors
                # the trailer_cut selection, so its plan can price the film
                # clip superset.
                fallbacks.append(
                    build_spend_plan(
                        graph,
                        stage,
                        multi_frame_r2v_verified=multi_frame_r2v_verified,
                        scopes=self._active_scopes(),
                        project_dir=self.project_dir,
                        _v5_full_stage_fallback=True,
                    )
                )
            for fallback in fallbacks:
                if fallback.plan_hash == plan.plan_hash:
                    continue
                if fallback.authoring_hash != plan.authoring_hash:
                    continue
                if not set(plan.expected_items) <= set(fallback.expected_items):
                    continue
                try:
                    require_spend_authorization(self.project_dir, fallback)
                except SpendAuthorizationError:
                    continue
                persist_spend_plan(self.project_dir, plan)
                return
            persist_spend_plan(self.project_dir, plan)
            raise exc from None

    def _style(self) -> tuple[str, str]:
        """(media_style slug, resolved prefix text).

        The prefix text must LEAD every image prompt this runtime assembles;
        the slug is for routing decisions only (e.g. live-action upscale).
        """
        project = self._graph().project
        return project.media_style or "live_clear", resolve_media_style_prefix(
            project.media_style_prefix, project.media_style
        )

    def _active_scopes(self) -> tuple[str, ...]:
        """Active scope passes: the graph's primary scope plus config extras."""
        return active_project_scopes(self.pipeline.config, self._graph().project.scope)

    def _phase5_render_plan(self, *, multi_frame_r2v_verified: bool = False) -> Phase5Plan:
        """Load the scope-authoring selection before spending on media."""
        return scoped_render_plan(
            self._graph(),
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            scopes=self._active_scopes(),
            project_dir=self.project_dir,
        )

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.project_dir).as_posix()

    def _collect_live_media_rels(self, *media_rels: str) -> list[str]:
        """Dedupe graph + media paths that currently exist on disk."""
        rels: list[str] = []
        for rel in (
            "graph/narrative_graph.v5.json",
            "graph/narrative_graph.json",
            *media_rels,
        ):
            cleaned = str(rel or "").replace("\\", "/").lstrip("/")
            if not cleaned or cleaned in rels:
                continue
            if (self.project_dir / cleaned).is_file():
                rels.append(cleaned)
        return rels

    def _publish_live_media(self, *media_rels: str) -> None:
        """Save graph stamps + push graph/media so Studio tabs fill mid-job.

        Historical bug: stamps stayed local until job-end ``sync_project_tree``,
        so CAST/LOCATIONS/PROPS/timeline only painted after refresh or full job
        completion. A prior ``asyncio.run()`` checkpoint also no-op'd inside the
        media async loop (RuntimeError swallowed).

        Prefer :meth:`_flush_live_media` at stage boundaries — concurrent
        fire-and-forget graph uploads can leave Studio on a mid-job snapshot
        (observed: graph stuck after first location base while grids uploaded).
        """
        self._merge_disk_dirty()
        self.pipeline._save_graph()
        try:
            from persistence.runtime import (
                _fire_and_forget,
                get_persistence_client,
                schedule_graph_snapshot_sync,
            )
        except Exception:
            return
        schedule_graph_snapshot_sync(
            self.project_dir, reason="live_media_checkpoint"
        )
        persistence = get_persistence_client()
        if persistence is None:
            return
        rels = self._collect_live_media_rels(*media_rels)
        if not rels:
            return

        project_dir = self.project_dir

        async def _runner() -> None:
            try:
                for rel in rels:
                    path = project_dir / rel
                    if not path.is_file():
                        continue
                    await persistence.ensure_asset_synced(
                        project_dir,
                        rel,
                        local_path=path,
                        metadata={
                            "source": "ensemble_live_media",
                            "status": "live",
                        },
                    )
            except Exception:
                # Live publish is advisory — never fail the render.
                return

        _fire_and_forget(_runner)

    async def _flush_live_media(self, *media_rels: str) -> None:
        """Blocking graph+media push for stage boundaries (references end).

        Awaits Storage sync so Studio cannot stay on a mid-job graph while
        later media already exists in the bucket.
        """
        self._merge_disk_dirty()
        self.pipeline._save_graph()
        try:
            from persistence.runtime import get_persistence_client
        except Exception:
            return
        persistence = get_persistence_client()
        if persistence is None:
            return
        project_dir = self.project_dir
        try:
            await persistence.upsert_graph_snapshot(
                project_dir, reason="live_media_flush"
            )
        except Exception:
            pass
        for rel in self._collect_live_media_rels(*media_rels):
            path = project_dir / rel
            if not path.is_file():
                continue
            try:
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    metadata={
                        "source": "ensemble_live_media_flush",
                        "status": "live",
                    },
                )
            except Exception:
                continue

    def _publish_graph_checkpoint(self) -> None:
        """Backward-compatible alias for frame-generation live publish."""
        self._publish_live_media()

    @staticmethod
    def _relocate(source: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != target.resolve():
            shutil.move(str(source), str(target))
        return target

    @staticmethod
    def _state_label(state: Any) -> str:
        """Human state/age name for overlays: prefer ``name``, then ``label``."""
        if state is None:
            return ""
        for key in ("name", "label", "state_tag"):
            value = str(getattr(state, key, "") or "").strip()
            if value:
                return value
        return str(
            getattr(state, "state_id", None)
            or getattr(state, "age_id", None)
            or getattr(state, "source_age_id", None)
            or ""
        ).strip()

    @staticmethod
    def _cast_reference_label(cast: Any, state: Any = None, *, is_base: bool = False) -> str:
        """Burned-in tag: ``cast.name`` or ``cast.name — state.name``."""
        cast_name = str(getattr(cast, "name", "") or getattr(cast, "cast_id", "") or "").strip()
        if is_base or state is None:
            return cast_name
        state_name = EnsembleMediaRuntime._state_label(state)
        if cast_name and state_name and state_name != cast_name:
            return f"{cast_name} — {state_name}"
        return cast_name or state_name

    def _tag_reference_image(self, path: Path, label: str, *, force: bool = False) -> None:
        """Stamp a visible identity label onto a generated reference image.

        Soft-fails: tagging must never fail the media render. Uses the same
        image tagger as Phase 4 / Sentinel (media/image_tagger.py).
        """
        text = str(label or "").strip()
        if not text or not path.exists() or path.stat().st_size <= 0:
            return
        try:
            from media.image_tagger import tag_image

            tag_image(path, text, self.project_dir, force=force)
        except Exception as exc:  # noqa: BLE001 - advisory only
            print(f"[ImageTagger] Inline tag failed for {path.name}: {exc}", flush=True)

    def _tag_all_reference_images(self) -> None:
        """Batch safety net so any untagged refs still get cast/prop/loc names."""
        try:
            from media.image_tagger import tag_all_project_images

            count, _ = tag_all_project_images(self.project_dir)
            if count:
                print(f"[ImageTagger] Tagged {count} reference image(s)", flush=True)
        except Exception as exc:  # noqa: BLE001 - advisory only
            print(f"[ImageTagger] Batch tag failed: {exc}", flush=True)

    @staticmethod
    def _version_aside(target: Path) -> None:
        """Move a superseded artifact to a versioned sibling (never delete)."""
        if not target.exists():
            return
        import time

        stamp = time.strftime("%Y%m%d%H%M%S")
        sibling = target.with_name(f"{target.stem}_replaced_{stamp}{target.suffix}")
        counter = 1
        while sibling.exists():
            sibling = target.with_name(
                f"{target.stem}_replaced_{stamp}_{counter}{target.suffix}"
            )
            counter += 1
        shutil.move(str(target), str(sibling))

    def _resolve_dirty_scope(
        self,
        report: MediaRenderReport,
        graph: NarrativeGraphV5,
        *,
        operation: str,
        kind: str,
        dirty_only: bool,
        only: Collection[str] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Return (records-in-scope, degrade-to-full) for a dirty_only run.

        Backfill rule for in-flight projects: legacy pipelineInvalidations
        rows with an empty graph ledger degrade to the full operation (and
        the caller clears the consumed phase row on success) — no guessing
        coarse rows into fake node records, no double render.

        ``only`` names the exact node ids the caller is willing to pay for —
        how Morpheus asks for one frame or one entity rather than "everything
        currently dirty". It is a hard ceiling, and it disables the legacy
        degrade above: a targeted regeneration that found no matching record
        must render *nothing*, never fall back to the full operation. Widening
        an explicit single-node request into a whole-film re-render is the one
        outcome that spends real money against an intent nobody expressed.
        """
        if not dirty_only:
            return {}, False
        records = dirty_targets(graph, kind)
        if only is not None:
            wanted = {str(item) for item in only}
            records = {
                node_id: record
                for node_id, record in records.items()
                if node_id in wanted
            }
            if not records:
                report.notes.append(
                    f"dirty_only: no dirty {kind} records among the requested "
                    f"target(s) {sorted(wanted)}; nothing to render"
                )
            return records, False
        if records:
            return records, False
        if legacy_rows_present(self.project_dir, operation):
            report.notes.append(
                "dirty_only degraded to full render: legacy invalidation rows "
                "present with an empty graph.dirty ledger"
            )
            return {}, True
        report.notes.append(f"dirty_only: no dirty {kind} records; nothing to render")
        return {}, False

    def _merge_disk_dirty(self, drop: Collection[tuple[str, str]] = ()) -> None:
        """union(disk dirty, live dirty) - resolved, onto the LIVE graph.

        Every save this runtime makes goes through here first, and it has to.
        ``_save_graph`` serializes ``pipeline.graph`` verbatim, and
        ``_publish_live_media`` calls it after EVERY rendered item -- so
        without this, a producer that marks something dirty while a
        multi-minute render is in flight has its record overwritten by the
        next item's checkpoint. The edit is lost and the stale picture is
        never re-rendered.

        Merging at the end was not enough: by then the record had already been
        erased from disk by an earlier checkpoint, so there was nothing left to
        re-merge.
        """
        graph = self.pipeline._graph()
        disk: list[DirtyRecord] = []
        graph_path = getattr(self.pipeline, "graph_path", None)
        try:
            if graph_path is not None:
                payload = json.loads(Path(graph_path).read_text(encoding="utf-8"))
                # Lazily, like every other v5 model use here. `DirtyRecord` is a
                # TYPE_CHECKING-only import, so naming it directly raised
                # NameError at runtime -- and the guard below catches OSError
                # and ValueError, not that. This runs from _publish_live_media
                # after every rendered item, so any project carrying a dirty
                # record crashed mid-stage (regressed 052b39f3, 2026-08-15).
                disk = [
                    _v5_models().DirtyRecord.model_validate(item)
                    for item in payload.get("dirty") or []
                    if isinstance(item, dict)
                ]
        except (OSError, ValueError):
            disk = []
        self._resolved_records |= {(str(kind), str(target)) for kind, target in drop}
        merged = {(item.kind, item.target_id): item for item in disk}
        merged.update({(item.kind, item.target_id): item for item in graph.dirty})
        graph.dirty = [
            item
            for item in merged.values()
            if (item.kind, item.target_id) not in self._resolved_records
        ]

    def _finalize_dirty_ledger(
        self,
        report: MediaRenderReport,
        graph: NarrativeGraphV5,
        resolved: list[tuple[str, str]],
    ) -> None:
        """Record what this run resolved and re-merge anything concurrent.

        ``graph`` is intentionally unused: callers obtain it from
        ``self._graph()``, which is ``resolve_injects(pipeline._graph())`` -- a
        model_copy whenever the project has active injects, so mutating it
        never reached disk on exactly those projects. ``_merge_disk_dirty``
        writes to the live graph instead.
        """
        drop = set(resolved)
        self._merge_disk_dirty(drop)
        if drop:
            report.resolved_dirty.extend(
                sorted(f"{kind}:{target}" for kind, target in drop)
            )

    # ── references (R-REF-CAST / R-REF-PROP / R-REF-LOC) ────────────────

    def _launch_project_cover_after_references(self) -> None:
        """Start poster generation without failing the paid media operation.

        Package-native reference/frame/clip renders return before the legacy
        graph loop, so this hook has to run on those early exits too. Cover
        art is cosmetic: swallow every failure here.
        """
        try:
            emit_substage(
                phase=4,
                stage="4c",
                label="Preparing the project cover",
            )
        except Exception:
            pass
        try:
            self._ensure_project_cover_after_references()
        except Exception as exc:  # cover is non-blocking, but never invisible
            LOGGER.exception(
                "project_cover_after_references_failed project_dir=%s error=%s",
                self.project_dir,
                str(exc)[:500],
            )
            try:
                emit_activity(
                    kind="cover",
                    id="project_cover",
                    action=f"cover generation failed: {str(exc)[:160]}",
                )
            except Exception:
                pass

    def _ensure_project_cover_after_references(self) -> None:
        """Generate the project poster once entity reference media exists.

        Stage-2 / reference_build is the first point with cast/location/prop
        images suitable for poster composition. Frame generation keeps a
        secondary ensure (``EnsemblePipeline._ensure_project_cover_at_frame_generation_start``)
        as a safety net for older projects that never ran this path.

        Restored from 549b7a19 after the dirty-scope media_runtime rewrite
        dropped the post-references cover trigger.
        """
        try:
            from pipeline.project_cover import (
                launch_project_cover_after_references,
                run_project_cover_subprocess,
            )
        except Exception:
            return

        config = getattr(self.pipeline, "config", None)
        run_id = config.get("runId") if isinstance(config, dict) else None
        pipeline_run_id = str(
            run_id
            or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
            or f"ensemble-cover-{self.project_dir.name}"
        )

        def stream_subprocess(*args: Any, **kwargs: Any):
            # Injected/unit clients must stay deterministic and skip live image
            # generation; the cover module then takes its local fallback path.
            # Live runs lazily construct pipeline.client mid-run, so gate on
            # how the client arrived, not on whether one exists — the presence
            # check forced every production cover to the fallback poster.
            if getattr(self.pipeline, "_client_injected", False):
                import subprocess

                command = args[0] if args else kwargs.get("cmd", [])
                return subprocess.CompletedProcess(command, 1, "", "injected client")
            return run_project_cover_subprocess(*args, **kwargs)

        def _log(message: str, *_args: Any) -> None:
            try:
                emit_activity(
                    kind="cover",
                    id="project_cover",
                    action=str(message)[:120] or "cover",
                )
            except Exception:
                pass

        launch_project_cover_after_references(
            self.project_dir,
            pipeline_run_id=pipeline_run_id,
            phase="phase_2_references",
            stream_subprocess=stream_subprocess,
            log=_log,
        )

    def _media_file_ready(self, rel: str) -> bool:
        path = self.project_dir / str(rel or "")
        try:
            return path.is_file() and path.stat().st_size > 0
        except OSError:
            return False

    @staticmethod
    def _append_reference_artifact(state: Any, rel: str) -> bool:
        """Append a logical media path onto a cast/prop state stamp list."""
        path = str(rel or "").strip().replace("\\", "/")
        if not path or state is None:
            return False
        current = list(getattr(state, "reference_artifact_ids", None) or [])
        if path in current:
            return False
        current.append(path)
        try:
            state.reference_artifact_ids = current
        except Exception:
            try:
                getattr(state, "reference_artifact_ids").append(path)  # type: ignore[union-attr]
            except Exception:
                return False
        return True

    def _materialize_base_state_variant(
        self,
        cast: Any,
        state: Any,
        *,
        source_age: str,
        composite_rel: str,
    ) -> str:
        """Copy a sole-identity cast composite into its ``cast/variants/`` slot.

        A cast whose only state is a wardrobe-less base placeholder never gets a
        wardrobe plate rendered -- the composite already IS that identity, so
        spending a generation on an identical image is waste. But the frame
        reference pack only accepts cast references that live under
        ``cast/variants/``/``cast/states/`` (the no-composites contract in
        ``pipeline/handlers/reference_pack.py``), so stamping the composite
        alone left those cast with NO identity reference in the request at all:
        the pack dropped it on the floor and the frame model invented a face.

        Copying (not generating) keeps the spend saving that the sole-identity
        shortcut exists for while giving the state a real state image on disk.
        Returns the variant path, or "" when the composite is not available.
        """
        variant_rel = cast_state_variant_rel(
            cast.cast_id,
            state,
            age_id=source_age if source_age != "default" else "",
        )
        if not variant_rel:
            return ""
        if not self._media_file_ready(variant_rel):
            if not self._media_file_ready(composite_rel):
                return ""
            variant = self.project_dir / variant_rel
            variant.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(self.project_dir / composite_rel, variant)
            except OSError:
                return ""
        self._append_reference_artifact(state, variant_rel)
        return variant_rel

    def _existing_location_media_for_heal(self, location_id: str) -> tuple[list[str], str]:
        """Discover local tour grid + cut cells for stamp recovery.

        Tour candidates are tour grids only. ``locations/primary/{id}.png`` used
        to be listed last here, which meant a root -- whose deliverable is that
        single 16:9 establishing plate, no 2x3 tour of its own -- ended every
        references run with its base plate stamped into
        ``spatial.grid_artifact_ids``. Benign for the root itself (the plate is
        its only image and the right frame reference) but the field's name and
        its consumers mean "tour grid": ``_frame_reference_images`` feeds every
        entry in as a full grid plate, and a consumer that cropped six cells out
        of one would have been handed a 16:9 establishing still. A gridless
        location now legitimately carries an empty list; its plate travels
        ``uploaded_base_identity`` (see ``_base_identity_for_heal``), the field
        that means "base plate".
        """
        tour_candidates = [
            f"locations/{location_id}_grid.png",
            f"locations/{location_id}_grid.jpg",
            f"locations/{location_id}_grid.jpeg",
            f"locations/{location_id}_grid.webp",
            f"locations/{location_id}_interior_grid.png",
            f"locations/{location_id}_exterior_grid.png",
        ]
        tour_rel = next((rel for rel in tour_candidates if self._media_file_ready(rel)), "")
        cells: list[str] = []
        variants_dir = self.project_dir / "locations" / "variants"
        if variants_dir.is_dir() and location_id:
            prefix = f"{location_id}_"
            for path in sorted(variants_dir.glob(f"{location_id}_*.png")):
                if not path.is_file() or path.stat().st_size <= 0:
                    continue
                stem_key = path.stem[len(prefix) :] if path.stem.startswith(prefix) else ""
                if stem_key in {"grid", "primary", "ref"} or stem_key.endswith("_grid"):
                    continue
                cells.append(self._rel(path))
        if cells:
            return cells, tour_rel or cells[0]
        if tour_rel:
            return [tour_rel], tour_rel
        return [], ""

    def _base_identity_for_heal(self, location: Any) -> str:
        """Local 16:9 base plate for a location, or "" when it owns none.

        Read through ``uploaded_base_identity`` because that is the field which
        means "base plate" -- and because a root's declared plate may be the
        legacy ``locations/{id}_base.png`` rather than the canonical primary
        path. Only roots stamp the field and only roots write to
        ``locations/primary/``, so a sublocation resolves to "" here and keeps
        healing its views from its own tour cells instead of inheriting a parent
        establishing still that is not a view of it.
        """
        declared = (
            str(getattr(location, "uploaded_base_identity", "") or "")
            .strip()
            .replace("\\", "/")
        )
        if declared and self._media_file_ready(declared):
            return declared
        location_id = str(getattr(location, "location_id", "") or "")
        if not location_id:
            return ""
        primary = location_primary_path(location_id)
        return primary if self._media_file_ready(primary) else ""

    def _heal_cast_reference_stamps(self) -> int:
        """Back-fill cast base/age/state reference_artifact_ids from local media."""
        healed = 0
        graph = self._graph()
        for cast in list(getattr(graph, "cast", None) or []):
            cast_id = str(getattr(cast, "cast_id", "") or "")
            if not cast_id:
                continue
            changed = False
            base_rel = cast_composite_path(cast_id)
            if self._media_file_ready(base_rel):
                # Tier-neutral record first: this is the ONLY stamp a crowd can
                # take, and healing it is what lets a project whose crowds
                # rendered before the field existed pass the phase-4 gate
                # without paying to render those plates a second time.
                if str(getattr(cast, "base_reference_artifact_id", "") or "") != base_rel:
                    try:
                        cast.base_reference_artifact_id = base_rel
                        changed = True
                    except Exception:  # noqa: BLE001 - healing is best-effort
                        pass
                for state in list(getattr(cast, "states", None) or [])[:1]:
                    if self._append_reference_artifact(state, base_rel):
                        changed = True
            ages = self._ages_for_cast(graph, cast) if hasattr(self, "_ages_for_cast") else []
            for age in ages:
                source_age = str(
                    getattr(age, "source_age_id", "") or getattr(age, "age_id", "") or ""
                ).strip() or "default"
                age_rel = cast_age_identity_path(cast_id, source_age)
                if self._media_file_ready(age_rel):
                    refs = list(getattr(age, "reference_artifact_ids", None) or [])
                    if age_rel not in refs:
                        refs.append(age_rel)
                        try:
                            age.reference_artifact_ids = refs
                            changed = True
                        except Exception:
                            pass
                for state in list(getattr(age, "states", None) or []):
                    state_id = str(getattr(state, "state_id", "") or "").strip()
                    if not state_id:
                        continue
                    variant_rel = cast_state_variant_rel(
                        cast_id,
                        state,
                        state_id=state_id,
                        age_id=source_age,
                    )
                    candidates = [
                        variant_rel,
                        f"cast/variants/{cast_id}_{state_id}.png",
                        f"cast/variants/{cast_id}_{source_age}_{state_id}.png",
                    ]
                    for rel in candidates:
                        if self._media_file_ready(rel) and self._append_reference_artifact(state, rel):
                            changed = True
                            # Mirror onto cast.states when present.
                            for mirror in list(getattr(cast, "states", None) or []):
                                if str(getattr(mirror, "state_id", "") or "") == state_id:
                                    self._append_reference_artifact(mirror, rel)
                            break
            # Flat cast.states without ages.
            if not ages:
                for state in list(getattr(cast, "states", None) or []):
                    state_id = str(getattr(state, "state_id", "") or "").strip()
                    if not state_id:
                        continue
                    for rel in (
                        f"cast/variants/{cast_id}_{state_id}.png",
                        cast_state_variant_rel(cast_id, state, state_id=state_id),
                    ):
                        if rel and self._media_file_ready(rel) and self._append_reference_artifact(state, rel):
                            changed = True
                            break
            if changed:
                healed += 1
        return healed

    def _heal_prop_reference_stamps(self) -> int:
        """Back-fill prop base/state stamps from local media (harbor-radio stall)."""
        healed = 0
        graph = self._graph()
        for prop in list(getattr(graph, "props", None) or []):
            prop_id = str(getattr(prop, "prop_id", "") or "")
            if not prop_id:
                continue
            states = list(getattr(prop, "states", None) or [])
            if not states:
                continue
            changed = False
            # props/generated only holds operator uploads now, but those still
            # belong on the base state stamp.
            base_rel = prop_image_path(prop_id)
            if self._media_file_ready(base_rel) and self._append_reference_artifact(states[0], base_rel):
                changed = True
            # The all-states grid is the prop's canonical reference for EVERY
            # state; legacy per-state variants still heal so pre-grid projects
            # keep theirs.
            state_ids = [str(getattr(item, "state_id", "") or "") for item in states]
            grid_rels = [
                prop_state_grid_path(prop_id, state_ids),
                prop_state_grid_path(prop_id, state_ids, ".jpg"),
            ]
            for state in states:
                for rel in grid_rels:
                    if self._media_file_ready(rel) and self._append_reference_artifact(state, rel):
                        changed = True
                        break
            for state in states:
                state_id = str(getattr(state, "state_id", "") or "").strip()
                if not state_id:
                    continue
                # RAW state_id, not prop_variant_path: legacy renders and
                # per-state uploads (web/workspace_graph_v5) both write the
                # unsanitized id, so a state whose id carries uppercase,
                # spaces, or punctuation would not be found through the
                # lowercasing helper.
                for rel in (
                    f"props/variants/{prop_id}_{state_id}.png",
                    f"props/variants/{prop_id}_{state_id}.jpg",
                ):
                    if self._media_file_ready(rel) and self._append_reference_artifact(state, rel):
                        changed = True
                        break
            if not list(getattr(states[0], "reference_artifact_ids", None) or []):
                variants_dir = self.project_dir / "props" / "variants"
                if variants_dir.is_dir():
                    for path in sorted(variants_dir.glob(f"{prop_id}_*.png")):
                        if path.is_file() and path.stat().st_size > 0:
                            if self._append_reference_artifact(states[0], self._rel(path)):
                                changed = True
                            break
            if changed:
                healed += 1
        return healed

    def _heal_location_reference_stamps(self) -> int:
        """Back-fill empty location camera_view / grid stamps from local media.

        Two independent recoveries, one per field: tour cells / tour grid heal
        ``camera_views`` and ``spatial.grid_artifact_ids``, while a root's base
        plate heals ``camera_views`` alone. The plate is deliberately not a grid
        candidate -- see ``_existing_location_media_for_heal``.
        """
        healed = 0
        graph = self._graph()
        locations = [
            *list(getattr(graph, "locations", None) or []),
            *list(getattr(graph, "sublocations", None) or []),
        ]
        for location in locations:
            location_id = str(getattr(location, "location_id", "") or "")
            if not location_id:
                continue
            cells, grid_artifact = self._existing_location_media_for_heal(location_id)
            # A gridless root has no cut cells to stamp views from; its one plate
            # is the only image it owns, so all six directions point at it --
            # exactly what _render_location_references does for a root.
            view_sources = cells or [
                rel for rel in (self._base_identity_for_heal(location),) if rel
            ]
            views = list(getattr(location, "camera_views", None) or [])
            fully = bool(views) and all(
                str(getattr(view, "asset_path", "") or "").strip() for view in views
            )
            spatial = getattr(location, "spatial", None)
            grid_ids = list(getattr(spatial, "grid_artifact_ids", None) or []) if spatial is not None else []
            needs_grid = bool(grid_artifact) and grid_artifact not in {
                str(item).strip().replace("\\", "/") for item in grid_ids
            }
            if fully and not needs_grid:
                continue
            if not view_sources and not grid_artifact:
                continue
            changed = False
            if views and not fully and view_sources:
                stamped = []
                for index, view in enumerate(views):
                    asset = view_sources[index % len(view_sources)]
                    try:
                        stamped.append(
                            view.model_copy(
                                update={
                                    "asset_path": asset,
                                    "untagged_asset_path": grid_artifact
                                    or asset
                                    or str(getattr(view, "untagged_asset_path", "") or ""),
                                }
                            )
                        )
                    except Exception:
                        try:
                            view.asset_path = asset
                            stamped.append(view)
                        except Exception:
                            stamped.append(view)
                location.camera_views = stamped
                changed = True
            if spatial is not None and needs_grid:
                try:
                    location.spatial = spatial.model_copy(
                        update={"grid_artifact_ids": [*grid_ids, grid_artifact]}
                    )
                    changed = True
                except Exception:
                    try:
                        spatial.grid_artifact_ids = [*grid_ids, grid_artifact]
                        changed = True
                    except Exception:
                        pass
            if changed:
                healed += 1
        return healed

    def _heal_reference_stamps(self) -> dict[str, int]:
        """Heal cast/prop/location graph stamps from on-disk media after render."""
        return {
            "cast": self._heal_cast_reference_stamps(),
            "prop": self._heal_prop_reference_stamps(),
            "location": self._heal_location_reference_stamps(),
        }

    async def render_references(
        self, *, dirty_only: bool = False, only: Collection[str] | None = None
    ) -> MediaRenderReport:
        packaged = await self._render_packages(
            "reference_build",
            [
                "cast_base",
                "cast_variant",
                "prop_base",
                "prop_variant",
                "location_base",
                "location_variant",
            ],
            force=bool(dirty_only or only),
            only=only,
        )
        if packaged is not None:
            self._launch_project_cover_after_references()
            return packaged
        refused = self._refuse_retired_v5_planner("reference_build")
        if refused is not None:
            return refused
        report = MediaRenderReport(operation="reference_build")
        graph = self._graph()
        dirty_entities, degrade = self._resolve_dirty_scope(
            report,
            graph,
            operation="references",
            kind="entity",
            dirty_only=dirty_only,
            only=only,
        )
        if dirty_only and not degrade and not dirty_entities:
            # A scoped retry is a spend boundary, not a general repair pass.
            # Missing-but-clean entities are surfaced by the normal/full lane;
            # silently widening this run used to buy unrelated reference media.
            return report
        missing = self._missing_reference_ids(graph)
        if missing:
            report.notes.append(
                "lightweight_recovery entities=" + ",".join(sorted(missing))
            )
        only = set(dirty_entities) if dirty_entities else None
        self._check_spend("references", only=sorted(only) if only is not None else None)
        # Degrade means the legacy row declared every output stale: force the
        # full re-render (version superseded artifacts aside) so consuming
        # the row is legitimate — never a free clear.
        force = only is not None or degrade
        # Progress budget: cast base + age plate + each state under each age.
        total = 0
        for cast in graph.cast:
            if only is not None and cast.cast_id not in only:
                continue
            ages = [
                age
                for age in list(getattr(graph, "ages", None) or [])
                if str(getattr(age, "cast_id", "") or "") == cast.cast_id
            ]
            total += 1
            if ages:
                for age in ages:
                    total += 1 + max(0, len(list(getattr(age, "states", None) or [])))
            else:
                total += max(1, len(list(getattr(cast, "states", None) or [])))
        # A prop is exactly ONE render: the all-states grid. No hero pass, and
        # never one render per state.
        total += sum(
            1
            for prop in graph.props
            if only is None or prop.prop_id in only
        )
        total += sum(
            1 for location in graph.locations if only is None or location.location_id in only
        )
        total += sum(
            1
            for sublocation in graph.sublocations
            if only is None
            or sublocation.location_id in only
            or sublocation.parent_location_id in only
        )
        progress = _RenderProgress(4, "references", "Rendering entity references", total)
        # Three independent reference lanes share one bounded provider
        # semaphore. Their dependency trees run concurrently; each tree keeps
        # only its true parent edges serial (cast -> age -> state,
        # prop -> state, root location -> sublocation).
        await asyncio.gather(
            self._render_cast_references(
                report, progress, only=only, force=force
            ),
            self._render_prop_references(
                report, progress, only=only, force=force
            ),
            self._render_location_references(
                report, progress, only=only, force=force
            ),
        )
        # Always heal stamps after the render loop so media that landed while
        # graph stamps were lost (harbor-radio / mid-loop replace) still opens
        # the references gate before the live flush publishes the graph.
        self._heal_reference_stamps()
        resolved: list[tuple[str, str]] = []
        if only is not None:
            failed = {
                item.split(":", 2)[1] for item in report.failures if ":" in item
            }
            entity_ids = {
                *(cast.cast_id for cast in graph.cast),
                *(prop.prop_id for prop in graph.props),
                *(location.location_id for location in graph.locations),
                *(sublocation.location_id for sublocation in graph.sublocations),
            }
            resolved = [
                ("entity", target)
                for target in only
                if target in entity_ids and target not in failed
            ]
        self._finalize_dirty_ledger(report, graph, resolved)
        # Burn cast.name / state.name (and prop/location names) onto every
        # reference still untagged. Inline tags run per-item above; this is
        # the Phase-4 parity safety net for race/skipped paths.
        self._tag_all_reference_images()
        # Final blocking flush so Studio cannot keep a mid-job graph while
        # cast/location/prop media already landed in Storage (see job
        # location_test_grid: graph stuck at first location base timestamp).
        await self._flush_live_media()
        if degrade and report.complete:
            clear_legacy_rows(self.project_dir, "references")
        self._launch_project_cover_after_references()
        return report

    # Northstar cast_reference_handler base preset (Morpheuswire.io.md).
    # Live copy lives in agent_prompts/shared/R_templates/ref_cast.md — this
    # string is only the fallback if that file cannot be read.
    _CAST_BASE_PRESET = (
        "White gray gradient background fullbody image of this character in "
        "safe undergarments, neutral pose"
    )
    _CAST_STATE_PRESET = (
        "Edit image: change the outfit of the entity to match this description."
    )
    _REF_CAST_TEMPLATE = "shared/R_templates/ref_cast.md"
    _WARDROBE_GARMENT_KEYS = (
        "headware",
        "headwear",
        "top",
        "bottoms",
        "footware",
        "footwear",
    )

    # An operator-uploaded reference is the identity source of truth, so every
    # downstream render off it is an EDIT of that photograph, not a fresh
    # interpretation. The uploaded image carries whatever background, outfit,
    # pose, and lens the operator happened to shoot with; the reference lane
    # needs the canonical studio plate instead. Lead the prompt with the edit
    # instruction and keep the FULL graph-derived prompt underneath it — the
    # old behaviour cut the graph data down to a lone wardrobe line, which
    # dropped species anatomy, age, and appearance deltas from the render.
    _USER_REFERENCE_EDIT_PREAMBLE = (
        "Edit image: get a new image of this entity, maintain its identity but "
        "replace background, outfit, pose and get new angle to set to a full "
        "body portrait head to feet standing in front of a gradient grey "
        "background."
    )
    # ...but "keep the FULL graph-derived prompt underneath it" turned out to be
    # the identity leak itself. When the uploaded photograph IS the identity,
    # every graph-derived physical descriptor is a competing instruction: the
    # editor model reads "hair style: loose and flowing", "eyes: bright amber",
    # "build: lean and agile", "Species: Lyran (erect ears, golden manes...)" as
    # edits to PERFORM, and the render comes back as a different person wearing
    # the right clothes (observed on every cast in the 2026-08-03
    # reference_build — all five had uploaded_base_identity set). So an upload
    # ships wardrobe and age difference only; the pictured anatomy is copied,
    # never re-described.
    #
    # The lock is scoped to ANATOMY, not to medium. "Do not restyle" written
    # flat contradicted the media-style prefix that leads the same prompt: on
    # an anime project with an uploaded photograph the two instructions fight,
    # and the lock wins — the plate comes back photoreal in a hand-drawn film.
    # Identity is what must survive the render; the medium is what the render
    # converts it INTO.
    _USER_REFERENCE_IDENTITY_LOCK = (
        "Identity lock: the uploaded image is the ONLY source of truth for WHO "
        "this entity is. Carry over the face and its proportions, head shape, "
        "hair (style, length, colour, texture), fur, skin tone, eye colour, "
        "markings, species features, build, and height exactly as pictured — do "
        "not idealise, correct, slim, age, or re-interpret any of them, and do "
        "not substitute a different individual. No physical description is "
        "supplied on purpose; nothing about this entity's body is open to "
        "invention. The lock covers identity only, never medium: render that "
        "same individual in the media style this prompt opens with, even when "
        "the uploaded image was shot in a different one."
    )
    # Wardrobe fields are authored free text and routinely smuggle anatomy in
    # ("headware: bare head with dark hair swept by wind"). The wardrobe line is
    # the one thing an upload is allowed to change, so it still ships — with an
    # explicit instruction to read it as garments only.
    _USER_REFERENCE_WARDROBE_GUARD = (
        "Wardrobe means garments only: ignore any hair, fur, face, body, or "
        "expression wording that appears in the wardrobe list and keep those "
        "traits as pictured."
    )
    # Wardrobe was not the only thing an upload is allowed to change. A state
    # also authors what HAPPENED to the subject — soaked, bloodied, mid-flight,
    # dust on the hem — and dropping those alongside the physical descriptors
    # shipped a clean studio plate for every state a cast had. They ship again,
    # behind the same read-it-as-condition guard the wardrobe line carries,
    # because an appearance delta is authored free text and smuggles anatomy in
    # ("gaunter now, hair cropped short") exactly the way wardrobe does.
    _USER_REFERENCE_STATE_GUARD = (
        "Read the state lines as surface condition and situation only — what "
        "has happened TO this entity and what it is wearing or carrying. Any "
        "wording there that describes anatomy (face, hair, fur, build, height, "
        "age, species features) is not an instruction: keep those exactly as "
        "pictured in the uploaded image."
    )
    # Same contract for props, where "full body portrait" and "outfit" have no
    # meaning: preserve the pictured object, replace everything around it.
    _USER_REFERENCE_PROP_EDIT_PREAMBLE = (
        "Edit image: get a new image of this entity, maintain its identity but "
        "replace background, surface, lighting and camera angle to set to a "
        "clean full-object product view standing in front of a gradient grey "
        "background."
    )

    def _species_anatomy_line(self, cast: Any) -> str:
        """Pull species anatomy from world.species_records when available."""
        graph = self._graph()
        species = ""
        genotype = dict(getattr(cast, "genotype", None) or {})
        phenotype = dict(getattr(cast, "phenotype", None) or {})
        for key in ("species", "Species"):
            species = str(genotype.get(key) or phenotype.get(key) or "").strip()
            if species:
                break
        if not species or species.lower() in {"human", "person"}:
            return ""
        anatomy = ""
        for record in getattr(graph.world, "species_records", None) or []:
            if isinstance(record, dict):
                # Story Atom custom species are keyed by ``name`` and the
                # translated enum entries use ``species_id``.  Accept all
                # graph-native aliases so their anatomy is not silently
                # dropped from cast reference prompts.
                tag = str(
                    record.get("tag")
                    or record.get("species")
                    or record.get("species_id")
                    or record.get("name")
                    or ""
                ).strip()
                if tag.lower() == species.lower():
                    anatomy = str(record.get("anatomy") or record.get("description") or "").strip()
                    break
            else:
                tag = str(
                    getattr(record, "tag", "")
                    or getattr(record, "species", "")
                    or getattr(record, "species_id", "")
                    or getattr(record, "name", "")
                    or ""
                ).strip()
                if tag.lower() == species.lower():
                    anatomy = str(
                        getattr(record, "anatomy", "") or getattr(record, "description", "") or ""
                    ).strip()
                    break
        if anatomy:
            return f"Species: {species} ({anatomy}). Honor this anatomy as the biological baseline."
        return f"Species: {species}. Treat this as the biological baseline."

    @staticmethod
    def _state_lookup_key(state_id: str, age_id: str = "") -> str:
        sid = str(state_id or "").strip()
        aid = str(age_id or "").strip()
        return f"{aid}::{sid}" if aid else sid

    @staticmethod
    def _match_cast_state(cast: Any, *, state_id: str, age_id: str = "") -> Any | None:
        """Resolve a cast EntityState by pure state_id + optional age_id.

        Accepts legacy composite state_ids (``age_1_state_1``) when age_id is empty.
        """
        sid = str(state_id or "").strip()
        aid = str(age_id or "").strip()
        if not sid:
            return None
        states = list(getattr(cast, "states", None) or [])
        for state in states:
            state_sid = str(getattr(state, "state_id", "") or "").strip()
            state_aid = str(getattr(state, "age_id", "") or "").strip()
            if aid and state_sid == sid and state_aid == aid:
                return state
            if not aid and state_sid == sid:
                return state
            # Legacy composite binding: state_id was age_id_state_id
            if not aid and state_aid and state_sid and sid == f"{state_aid}_{state_sid}":
                return state
        return None

    def _most_used_cast_state(self, cast: Any) -> Any | None:
        """Pick the age/wardrobe state most bound on frames (northstar base_cast_build).

        Falls back to ``states[0]`` when the graph has no frame bindings yet
        (typical at Stage 2 reference generation before beats exist).
        """
        states = list(getattr(cast, "states", None) or [])
        if not states:
            return None
        counts: dict[str, int] = {}
        by_key: dict[str, Any] = {}
        for state in states:
            key = self._state_lookup_key(
                str(getattr(state, "state_id", "") or ""),
                str(getattr(state, "age_id", "") or ""),
            )
            if key:
                by_key[key] = state
        graph = self._graph()
        bindings: list[Any] = []
        for frame in getattr(graph, "frames", None) or []:
            bindings.extend(getattr(frame, "bound_states", None) or [])
            bindings.extend(getattr(frame, "cast_states", None) or [])
        for beat in getattr(graph, "beats", None) or []:
            bindings.extend(getattr(beat, "cast_states", None) or [])
        for binding in bindings:
            if str(getattr(binding, "entity_id", "") or "") != str(cast.cast_id):
                continue
            matched = self._match_cast_state(
                cast,
                state_id=str(getattr(binding, "state_id", "") or ""),
                age_id=str(getattr(binding, "age_id", "") or ""),
            )
            if matched is None:
                continue
            key = self._state_lookup_key(
                str(getattr(matched, "state_id", "") or ""),
                str(getattr(matched, "age_id", "") or ""),
            )
            counts[key] = counts.get(key, 0) + 1
        if not counts:
            return states[0]
        best_key = max(counts.items(), key=lambda item: (item[1], item[0]))[0]
        return by_key.get(best_key, states[0])

    def _ref_cast_section(self, heading: str) -> str:
        """The live R-REF-CAST preset block, or empty if the file is missing."""
        try:
            text = read_prompt_module(self._REF_CAST_TEMPLATE)
        except Exception:  # noqa: BLE001 — fall back to the hardcoded preset
            return ""
        for chunk in text.split("## "):
            first, _, rest = chunk.partition("\n")
            if heading.lower() in first.lower():
                return rest.strip()
        return ""

    def _ref_cast_preset_line(self, heading: str, fallback: str, style: str) -> str:
        """First sentence of a ref_cast.md section, style already leading."""
        body = self._ref_cast_section(heading)
        line = ""
        for raw in body.splitlines():
            token = raw.strip()
            if not token or token.startswith("#"):
                continue
            line = token
            break
        line = (line or fallback).replace("{style_token_qualities}", style).strip()
        if line.lower().startswith("style:"):
            line = line.split(":", 1)[1].strip()
        # The runtime already leads with the media-style prefix. A trailing
        # "Style: {token}" on the preset would state the envelope twice.
        if ". Style:" in line:
            line = line.split(". Style:", 1)[0].strip()
        return line.rstrip(".")

    def _wardrobe_garments(self, wardrobe: Any) -> str:
        """Clothes only. `register` is dress-occasion / wave-1, not a garment."""
        raw = dict(wardrobe or {}) if isinstance(wardrobe, dict) else {}
        garments = {
            key: value
            for key, value in raw.items()
            if str(key).strip().lower() in self._WARDROBE_GARMENT_KEYS
            and str(value or "").strip()
        }
        return _fields_line(garments)

    def _cast_prompt(
        self,
        cast: Any,
        state: Any = None,
        *,
        kind: str = "base",
        age: Any = None,
        user_reference: bool = False,
    ) -> str:
        """Assemble cast reference prompts for the identity cascade.

        * ``base`` — cast identity only (undergarments, no wardrobe).
        * ``age`` — life-period plate img2img from cast base (physiology for that age).
        * ``state`` — wardrobe/look variant img2img from the age plate.

        When ``user_reference`` is set the prompt is an edit of the operator's
        uploaded image, and every graph-derived physical descriptor is dropped —
        see ``_user_reference_cast_prompt``.
        """
        _, style = self._style()
        if user_reference:
            return self._user_reference_cast_prompt(
                cast, state, kind=kind, age=age, style=style
            )
        identity = _fields_line(dict(cast.genotype or {}))
        phenotype = _fields_line(dict(cast.phenotype or {}))
        species = str(getattr(cast, "species", "") or "").strip()
        subject = f"{cast.name or cast.cast_id} — {identity}; {phenotype}".strip(" —;")
        if species:
            subject = f"{subject}; species={species}".strip(" ;")
        species_line = self._species_anatomy_line(cast)

        if kind == "base":
            is_extra = str(getattr(cast, "tier", "") or "").strip().lower() == "extra"
            extra_look = (
                str(getattr(cast, "description", "") or "").strip() if is_extra else ""
            )
            # Extras have one authored appearance and no state tree. Their
            # clothes live in that paragraph, so the undergarments identity
            # pass would throw away the only look they have.
            preset = (
                "White gray gradient background fullbody image of this character, "
                "neutral pose"
                if is_extra
                else self._ref_cast_preset_line(
                    "base_cast_build", self._CAST_BASE_PRESET, style
                )
            )
            lines = [
                f"{style} {preset}.",
                f"Subject: {subject}.",
            ]
            if species_line:
                lines.append(species_line)
            if extra_look:
                lines.append(f"Appearance: {extra_look}.")
            # World / aes_ / wave-1 never enter a reference prompt. The
            # authored body description already carries the world.
            if is_extra:
                lines.append(
                    "Single subject, one image, head-to-toe, front three-quarter view, even lighting. "
                    "Render the authored appearance including dress. "
                    "Not a grid, not a contact sheet, not a scene. Must read clearly at small sizes."
                )
            else:
                lines.append(
                    "Identity pass only: no authored wardrobe state, costume variant, "
                    "injury, dirt, wetness, blood, carried prop, held object, or scene action. "
                    "Single subject, one image, head-to-toe, front three-quarter view, even lighting. "
                    "Not a grid, not a contact sheet, not a location. "
                    "Must read clearly at small sizes."
                )
            return "\n".join(lines)

        if kind == "age":
            preset = age_change_prompt(age_of_life_label(age))
            return "\n".join(
                part for part in (style, preset, "even lighting.") if part
            )

        # State build — edit the approved still's outfit. The input image is
        # the person; this prompt only names what they should now be wearing.
        # Cause/trigger names a place ("runs to flower shop") and used to
        # stage a location into a studio plate — leave it out.
        # Do not restate genotype/phenotype here: the model treats those as
        # edits and returns a different person in the new clothes.
        preset = outfit_change_prompt()
        wardrobe = (
            self._wardrobe_garments(getattr(state, "wardrobe", None))
            if state is not None
            else ""
        )
        name = str(getattr(cast, "name", "") or getattr(cast, "cast_id", "") or "").strip()
        lines = [part for part in (style, preset) if part]
        if name:
            lines.append(f"Subject: {name}.")
        if state is not None:
            label = str(getattr(state, "label", "") or state.state_id).strip()
            if wardrobe:
                lines.append(f'Wardrobe state "{label}": {wardrobe}.')
            appearance = (
                str(getattr(state, "appearance_delta", "") or "").strip()
                or str(getattr(state, "description", "") or "").strip()
            )
            if appearance:
                lines.append(f"Surface / appearance delta: {appearance}.")
        lines.append(
            "Preserve identity and age from image_input[0] — one reference image only. "
            "Change clothes and surface condition. Do not invent a new person. "
            "even lighting. Not a grid, not a contact sheet, not a location."
        )
        return "\n".join(lines)

    def _crowd_prompt(self, cast: Any) -> str:
        """Group plate for a ``crowd`` tier cast — one image, no per-member identity.

        A crowd carries no ages and no states (translate strips both), so there
        is no cascade here and nothing to condition on: this is the only image
        the crowd ever gets. Everything the graph knows about the group goes in
        — station, species, genotype and phenotype prose, which is where Story
        Atom puts size, dress and bearing — because there is no second pass to
        add it later.

        The counterpart of that is what the prompt must NOT ask for: a crowd is
        a mass, and asking for full-body clarity per figure (as the cast lanes
        do) produces a line-up of individuals instead of a group.
        """
        _, style = self._style()
        name = str(getattr(cast, "name", "") or cast.cast_id)
        role = str(getattr(cast, "role", "") or "").strip()
        description = str(getattr(cast, "description", "") or "").strip()
        species = str(getattr(cast, "species", "") or "").strip()
        identity = _fields_line(dict(getattr(cast, "genotype", None) or {}))
        appearance = _fields_line(dict(getattr(cast, "phenotype", None) or {}))
        species_line = self._species_anatomy_line(cast)

        lines = [
            f"{style} Group reference plate: a crowd, photographed as one mass.",
            f"Group: {name}" + (f" — {role}." if role else "."),
        ]
        if description:
            lines.append(f"Who they are: {description}.")
        if species:
            lines.append(f"Species: {species}.")
        if species_line:
            lines.append(species_line)
        if identity:
            lines.append(f"Group traits: {identity}.")
        if appearance:
            lines.append(f"Appearance: {appearance}.")
        lines.append(
            "Show the group together in one frame at the size the text implies "
            "— overlapping, varied in height, posture and dress, faces mostly "
            "partial or turned. No named individual, no hero figure, no "
            "line-up, no portrait. Even lighting, plain neutral background, "
            "no location. Must read as a crowd at small sizes."
        )
        return "\n".join(lines)

    def _user_reference_cast_prompt(
        self,
        cast: Any,
        state: Any = None,
        *,
        kind: str = "base",
        age: Any = None,
        style: str = "",
    ) -> str:
        """Cast prompt for an operator-uploaded identity: state + age, no anatomy.

        The uploaded photograph already answers every question the graph's
        genotype/phenotype/species blocks answer, so repeating them here does
        not reinforce the identity — it overwrites it. Nothing physical about
        the subject is described: no hair, eyes, skin/fur, facial structure,
        stature, build, or species anatomy. What ships is the media style, the
        edit instruction, the identity lock, the age period the plate is for,
        and everything the state authors about the subject's CONDITION —
        wardrobe, appearance delta, description, trigger — behind a guard that
        reads those lines as situation rather than as a new body.

        The style leads. It used to sit on line 2 under the edit preamble,
        which meant the prefix did not lead the prompt at all; the runtime's
        :meth:`_with_media_style_lead` backstop then prepended a second copy,
        so uploads rendered with the style envelope stated twice.
        """
        name = str(getattr(cast, "name", "") or getattr(cast, "cast_id", "") or "").strip()
        lines: list[str] = []
        if style:
            lines.append(f"{style}")
        if kind == "state":
            lines.append(outfit_change_prompt())
        else:
            lines.append(self._USER_REFERENCE_EDIT_PREAMBLE)
        if name:
            lines.append(f"Subject: {name} — exactly as pictured in the uploaded image.")
        lines.append(self._USER_REFERENCE_IDENTITY_LOCK)

        # Age difference belongs only on an age plate. A state that also ran
        # the age-change preset rewrote the person instead of the clothes
        # (The Orchids Test / Aqiao: states shipped
        # "different age of life [age_aqiao_child]" and skipped wardrobe).
        if kind == "age" and age is not None:
            descriptor = age_of_life_label(age)
            if descriptor and descriptor != "this age of life":
                lines.append(age_change_prompt(descriptor))

        if kind == "base":
            lines.append(
                "No wardrobe change beyond safe neutral undergarments; keep the "
                "person pictured."
            )
        elif state is not None:
            label = str(
                getattr(state, "label", "") or getattr(state, "state_id", "") or ""
            ).strip()
            wardrobe = self._wardrobe_garments(getattr(state, "wardrobe", None))
            state_lines: list[str] = []
            if wardrobe:
                state_lines.append(f'Wardrobe state "{label}": {wardrobe}.')
                state_lines.append(self._USER_REFERENCE_WARDROBE_GUARD)
            # Surface wear only. Cause/trigger and situational description
            # name places and actions; they turn a studio plate into a scene.
            appearance = str(getattr(state, "appearance_delta", "") or "").strip()
            if appearance:
                state_lines.append(f"Condition / appearance delta: {appearance}.")
            if state_lines:
                lines.extend(state_lines)
                lines.append(self._USER_REFERENCE_STATE_GUARD)

        lines.append(
            "Full body, head to feet, neutral pose, front three-quarter view, flat "
            "even lighting, plain gradient grey background. Must read clearly at "
            "small sizes."
        )
        return "\n".join(lines)

    def _cast_has_user_base_reference(self, cast: Any) -> bool:
        """Whether the cast base is an operator-supplied identity lock."""
        declared = str(getattr(cast, "uploaded_base_identity", "") or "").strip()
        if declared and self._media_file_ready(declared):
            return True
        return (
            str(getattr(cast, "composite_status", "") or "").strip().lower()
            == "user_uploaded"
            and self._media_file_ready(
                cast_composite_path(str(getattr(cast, "cast_id", "") or ""))
            )
        )

    def _prop_user_base_reference(self, prop: Any) -> str:
        """The operator-uploaded prop image's project-relative path, if any.

        Resolves the DECLARED ``uploaded_base_identity`` before the canonical
        ``props/generated/{prop_id}.png``: an upload may sit at another path or
        carry a ``.jpg`` suffix, and the grid render has to send the file that
        actually exists — the prompt asks the provider to edit it.
        """
        declared = str(getattr(prop, "uploaded_base_identity", "") or "").strip()
        if declared and self._media_file_ready(declared):
            return declared.replace("\\", "/")
        prop_id = str(getattr(prop, "prop_id", "") or "")
        states = list(getattr(prop, "states", None) or [])
        if states and getattr(states[0], "user_uploaded_reference", False):
            for rel in (prop_image_path(prop_id), prop_image_path(prop_id, ".jpg")):
                if self._media_file_ready(rel):
                    return rel
        return ""

    def _prop_has_user_base_reference(self, prop: Any) -> bool:
        """Whether the prop base is an operator-supplied identity lock."""
        return bool(self._prop_user_base_reference(prop))

    def _prop_state_grid_prompt(self, prop: Any, states: list[Any], style: str) -> str:
        """One prompt covering EVERY authored prop state, base included.

        A prop has exactly one final image. Its states are variations of a
        single object (open/closed, clean/bloodied), so a grid keeps them
        mutually consistent in one pass and collapses N provider calls into
        one. There is no separate hero render; when the operator uploaded a
        prop image, that upload ships as this call's ``base_image`` instead of
        being redrawn.

        ``states`` is the prop's FULL ordered list, base first. States with a
        blank ``state_id`` are dropped, matching the path digest — prompting
        them would desynchronize cells from the cache key.
        """
        template = read_prompt_module("shared/R_templates/ref_prop.md")
        lead = template.splitlines()[0].replace("{style_token_qualities}", style)
        name = str(getattr(prop, "name", "") or prop.prop_id)
        depicted = [
            state
            for state in states
            if str(getattr(state, "state_id", "") or "").strip()
        ]
        state_lines: list[str] = []
        for index, state in enumerate(depicted, start=1):
            label = str(
                getattr(state, "label", "") or getattr(state, "state_id", "") or ""
            ).strip()
            detail = (
                str(getattr(state, "description", "") or "").strip()
                or str(getattr(state, "appearance_delta", "") or "").strip()
                or str(getattr(state, "state_id", "") or "").strip()
            )
            state_lines.append(f'  {index}. "{label or detail}": {detail}.')
        lines = [
            lead,
            f"Subject: {name} — {prop.appearance}. Function: {prop.function}.",
            (
                f"Render a single image laid out as a grid of {len(state_lines)} "
                "cells — different views of this same prop, one cell per state, "
                "in the listed order. Every cell shows the same object with "
                "consistent scale, material, and manufacture; only the state "
                "differs."
            ),
            "States to showcase:",
            *state_lines,
            (
                "Isolated on plain neutral background, even lighting, clear "
                "separation between cells, no captions, labels, or readable "
                "text of any kind."
            ),
        ]
        if self._prop_has_user_base_reference(prop):
            # Index 1, not 0: ``lead`` already carries the style token, and
            # inserting ahead of it pushed the media-style prefix off the front
            # of the prompt. The runtime backstop then prepended a second copy.
            lines.insert(1, self._USER_REFERENCE_PROP_EDIT_PREAMBLE)
        return "\n".join(lines)

    def _ages_for_cast(self, graph: NarrativeGraphV5, cast: Any) -> list[Any]:
        """First-class age nodes for a cast; fall back to grouping flat states."""
        ages = [
            age
            for age in list(getattr(graph, "ages", None) or [])
            if str(getattr(age, "cast_id", "") or "") == cast.cast_id
        ]
        if ages:
            return ages
        # Legacy graphs: synthesize age shells from flat cast.states age_id.
        by_age: dict[str, list[Any]] = {}
        for state in list(getattr(cast, "states", None) or []):
            aid = str(getattr(state, "age_id", "") or "").strip() or "default"
            by_age.setdefault(aid, []).append(state)
        shells: list[Any] = []
        for source_age_id, states in by_age.items():
            shells.append(
                type(
                    "AgeShell",
                    (),
                    {
                        "age_id": source_age_id,
                        "cast_id": cast.cast_id,
                        "source_age_id": source_age_id,
                        "label": source_age_id,
                        "years": "",
                        "physiological": {},
                        "states": states,
                        "reference_artifact_ids": [],
                    },
                )()
            )
        return shells

    async def _render_cast_base_reference(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None,
        *,
        cast_id: str,
        force: bool,
    ) -> bool:
        cast = next(
            (item for item in self._graph().cast if item.cast_id == cast_id),
            None,
        )
        if cast is None:
            return False
        media_style, _ = self._style()
        is_crowd = str(getattr(cast, "tier", "") or "").strip().lower() == "crowd"
        composite_rel = cast_composite_path(cast.cast_id)
        composite = self.project_dir / composite_rel
        user_base = self._cast_has_user_base_reference(cast)
        if progress:
            progress.start(kind="cast", item_id=cast.cast_id, action="reference")
        if force and not user_base:
            self._version_aside(composite)
        # `base_reference_artifact_id` is the tier-neutral record; the states
        # scan behind it is the pre-existing one, kept for graphs written before
        # the field existed. A crowd has no states at all, so the states scan
        # alone answered "not recorded" forever: the plate rendered, the graph
        # forgot it, unlink-after-sync deleted the file, and the next pass paid
        # to render it again.
        base_recorded = not force and (
            str(getattr(cast, "base_reference_artifact_id", "") or "").strip()
            == composite_rel
            or any(
                composite_rel
                in list(getattr(state, "reference_artifact_ids", None) or [])
                for state in list(getattr(cast, "states", None) or [])
            )
        )
        if user_base:
            report.skipped.append(composite_rel)
        elif force or (not composite.exists() and not base_recorded):
            output = await self._generate_reference(
                "cast_image",
                CastImageInput(
                    cast_id=cast.cast_id,
                    prompt=(
                        self._crowd_prompt(cast)
                        if is_crowd
                        else self._cast_prompt(cast, kind="base")
                    ),
                    media_style=media_style,
                    output_dir=self.project_dir,
                    # A crowd plate conditions on nothing and feeds nothing, so
                    # it renders on p-image at a seventh of the cast lane's cost
                    # (see MODEL_ROUTES["cast_crowd"]).
                    route_key="cast_crowd" if is_crowd else "",
                ),
                lane="cast",
            )
            if not output.image_path:
                report.failures.append(f"cast:{cast.cast_id}")
                if progress:
                    progress.finish(
                        kind="cast",
                        item_id=cast.cast_id,
                        status="failed",
                        error_type="empty_output",
                    )
                return False
            if Path(output.image_path) != composite:
                self._relocate(Path(output.image_path), composite)
            report.rendered.append(composite_rel)
        else:
            report.skipped.append(composite_rel)
        # Record the plate on the cast itself, for every tier. This is the only
        # record a crowd can carry, and for keyed cast it is a second, simpler
        # one alongside the states mirror below.
        if getattr(cast, "base_reference_artifact_id", "") != composite_rel:
            cast.base_reference_artifact_id = composite_rel
        if (
            cast.states
            and composite_rel not in cast.states[0].reference_artifact_ids
        ):
            cast.states[0].reference_artifact_ids.append(composite_rel)
        if not user_base:
            self._tag_reference_image(
                composite,
                self._cast_reference_label(cast, is_base=True),
                force=force,
            )
        self._publish_live_media(composite_rel)
        if progress:
            progress.finish(
                kind="cast",
                item_id=cast.cast_id,
                status="succeeded",
                path=composite_rel,
            )
        return composite.is_file() or base_recorded or bool(
            getattr(cast, "base_reference_artifact_id", "") == composite_rel
        )

    async def _render_cast_age_reference(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None,
        *,
        cast_id: str,
        source_age_id: str,
        force: bool,
    ) -> bool:
        cast = next(
            (item for item in self._graph().cast if item.cast_id == cast_id),
            None,
        )
        if cast is None:
            return False
        age = next(
            (
                item
                for item in self._ages_for_cast(self._graph(), cast)
                if str(
                    getattr(item, "source_age_id", "")
                    or getattr(item, "age_id", "")
                    or "default"
                )
                == source_age_id
            ),
            None,
        )
        if age is None:
            return False
        user_base = self._cast_has_user_base_reference(cast)
        media_style, _ = self._style()
        source_age = source_age_id or "default"
        age_item_id = f"{cast.cast_id}:{source_age}"
        composite_rel = cast_composite_path(cast.cast_id)
        composite = self.project_dir / composite_rel
        age_rel = cast_age_identity_path(cast.cast_id, source_age)
        ages_for_cast = self._ages_for_cast(self._graph(), cast)
        age_is_base = age_plate_is_base_alias(
            cast.cast_id, source_age, ages=ages_for_cast
        )
        age_path = composite if age_is_base else self.project_dir / age_rel
        if progress:
            progress.start(
                kind="cast_age", item_id=age_item_id, action="reference"
            )
        if age_is_base:
            report.skipped.append(f"{age_rel}#age=base")
            refs = list(
                getattr(age, "reference_artifact_ids", None) or []
            )
            if composite_rel not in refs:
                refs.append(composite_rel)
                age.reference_artifact_ids = refs
            self._publish_live_media(composite_rel)
            if progress:
                progress.finish(
                    kind="cast_age",
                    item_id=age_item_id,
                    status="succeeded",
                    path=composite_rel,
                )
            return True

        # A user image is the identity and age source of truth. Do not create
        # a contradictory physiology/species reinterpretation as an
        # intermediate age plate; state renders use this exact base image.
        if user_base:
            report.skipped.append(f"{age_rel}#user_base_identity")
            refs = list(getattr(age, "reference_artifact_ids", None) or [])
            if composite_rel not in refs:
                refs.append(composite_rel)
                age.reference_artifact_ids = refs
            if progress:
                progress.finish(
                    kind="cast_age",
                    item_id=age_item_id,
                    status="succeeded",
                    path=composite_rel,
                )
            return True

        if force:
            self._version_aside(age_path)
        age_recorded = age_rel in list(
            getattr(age, "reference_artifact_ids", None) or []
        )
        degraded_to_base = False
        if force or (not age_path.exists() and not age_recorded):
            output = None
            for attempt in range(1, _CAST_AGE_RENDER_ATTEMPTS + 1):
                output = await self._generate_reference(
                    "cast_image",
                    CastImageInput(
                        cast_id=cast.cast_id,
                        prompt=self._cast_prompt(
                            cast, kind="age", age=age
                        ),
                        media_style=media_style,
                        output_dir=self.project_dir,
                        base_image=composite if composite.exists() else None,
                        output_path=age_path,
                    ),
                    lane="cast",
                )
                if output.image_path:
                    break
                report.notes.append(
                    f"cast_age:{age_item_id} empty on attempt "
                    f"{attempt}/{_CAST_AGE_RENDER_ATTEMPTS}; retrying"
                )
            if not output or not output.image_path:
                report.item_errors[f"cast_age:{age_item_id}"] = (
                    "empty_output; states degraded to cast base"
                )
                report.notes.append(
                    f"cast_age:{age_item_id} empty after "
                    f"{_CAST_AGE_RENDER_ATTEMPTS} attempts; "
                    "states rendered from cast base"
                )
                if progress:
                    progress.finish(
                        kind="cast_age",
                        item_id=age_item_id,
                        status="failed",
                        error_type="empty_output_degraded_to_base",
                    )
                if not composite.exists():
                    report.failures.append(f"cast_age:{age_item_id}")
                    return False
                age_path = composite
                age_rel = composite_rel
                degraded_to_base = True
            else:
                if Path(output.image_path) != age_path:
                    self._relocate(Path(output.image_path), age_path)
                report.rendered.append(age_rel)
        else:
            report.skipped.append(age_rel)
        refs = list(getattr(age, "reference_artifact_ids", None) or [])
        if age_rel not in refs:
            refs.append(age_rel)
            age.reference_artifact_ids = refs
        self._tag_reference_image(
            age_path,
            self._cast_reference_label(cast, age, is_base=False),
            force=force,
        )
        self._publish_live_media(age_rel)
        if progress and not degraded_to_base:
            progress.finish(
                kind="cast_age",
                item_id=age_item_id,
                status="succeeded",
                path=age_rel,
            )
        return True

    async def _render_cast_state_reference(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None,
        *,
        cast_id: str,
        source_age_id: str,
        state_id: str,
        force: bool,
    ) -> None:
        cast = next(
            (item for item in self._graph().cast if item.cast_id == cast_id),
            None,
        )
        if cast is None:
            return
        age = next(
            (
                item
                for item in self._ages_for_cast(self._graph(), cast)
                if str(
                    getattr(item, "source_age_id", "")
                    or getattr(item, "age_id", "")
                    or "default"
                )
                == source_age_id
            ),
            None,
        )
        if age is None:
            return
        state = next(
            (
                item
                for item in list(getattr(age, "states", None) or [])
                if str(getattr(item, "state_id", "") or "") == state_id
            ),
            None,
        )
        if state is None:
            return
        source_age = source_age_id or "default"
        composite_rel = cast_composite_path(cast.cast_id)
        age_rel = cast_age_identity_path(cast.cast_id, source_age)
        age_is_base = age_rel == composite_rel
        recorded_age_refs = [
            str(item)
            for item in getattr(age, "reference_artifact_ids", None) or []
            if str(item).strip()
        ]
        source_rel = next(
            (
                item
                for item in [age_rel, *recorded_age_refs, composite_rel]
                if (self.project_dir / item).is_file()
            ),
            "",
        )
        age_path = self.project_dir / source_rel if source_rel else None
        wardrobe = dict(getattr(state, "wardrobe", None) or {})
        sid_norm = (
            state_id.lower().removeprefix("state_").strip("_")
            or state_id.lower()
        )
        age_states = list(getattr(age, "states", None) or [])
        if (
            age_is_base
            and len(age_states) == 1
            and sid_norm in {"base", "default", "state", ""}
            and not any(str(value).strip() for value in wardrobe.values())
        ):
            if composite_rel not in state.reference_artifact_ids:
                state.reference_artifact_ids.append(composite_rel)
            # Mirror the composite into cast/variants/ so the frame pack has a
            # state image to ship — see _materialize_base_state_variant.
            base_variant_rel = self._materialize_base_state_variant(
                cast,
                state,
                source_age=source_age,
                composite_rel=composite_rel,
            )
            self._publish_live_media(
                *(rel for rel in (composite_rel, base_variant_rel) if rel)
            )
            return

        media_style, _ = self._style()
        variant_rel = cast_state_variant_rel(
            cast.cast_id,
            state,
            age_id=source_age if source_age != "default" else "",
        )
        variant = self.project_dir / variant_rel
        item_id = f"{cast.cast_id}:{source_age}:{state_id}"
        if progress:
            progress.start(
                kind="cast_state", item_id=item_id, action="reference"
            )
        if bool(getattr(state, "user_uploaded_reference", False)):
            # The uploaded state image is already the requested output. A
            # forced rerun must not replace it with a generated interpretation.
            report.skipped.append(variant_rel)
            self._publish_live_media(variant_rel)
            if progress:
                progress.finish(
                    kind="cast_state",
                    item_id=item_id,
                    status="succeeded",
                    path=variant_rel,
                )
            return
        if force:
            self._version_aside(variant)
        if force or (
            not variant.exists()
            and variant_rel not in state.reference_artifact_ids
        ):
            if age_path is None or not age_path.is_file():
                report.failures.append(f"cast:{item_id}:missing_base")
                if progress:
                    progress.finish(
                        kind="cast_state",
                        item_id=item_id,
                        status="failed",
                        error_type="missing_base",
                    )
                return
            output = await self._generate_reference(
                "cast_image",
                CastImageInput(
                    cast_id=cast.cast_id,
                    prompt=self._cast_prompt(
                        cast,
                        state,
                        kind="state",
                        age=age,
                        user_reference=self._cast_has_user_base_reference(cast),
                    ),
                    media_style=media_style,
                    output_dir=self.project_dir,
                    base_image=age_path,
                    output_path=variant,
                ),
                lane="cast",
            )
            if not output.image_path:
                report.failures.append(f"cast:{item_id}")
                if progress:
                    progress.finish(
                        kind="cast_state",
                        item_id=item_id,
                        status="failed",
                        error_type="empty_output",
                    )
                return
            if Path(output.image_path) != variant:
                self._relocate(Path(output.image_path), variant)
            report.rendered.append(variant_rel)
        else:
            report.skipped.append(variant_rel)
        if variant_rel not in state.reference_artifact_ids:
            state.reference_artifact_ids.append(variant_rel)
        for mirror in cast.states:
            if (
                str(getattr(mirror, "state_id", "") or "") == state_id
                and str(getattr(mirror, "age_id", "") or "").strip()
                in {source_age, "", "default"}
                and variant_rel not in mirror.reference_artifact_ids
            ):
                mirror.reference_artifact_ids.append(variant_rel)
        self._tag_reference_image(
            variant,
            self._cast_reference_label(cast, state, is_base=False),
            force=force,
        )
        self._publish_live_media(variant_rel)
        if progress:
            progress.finish(
                kind="cast_state",
                item_id=item_id,
                status="succeeded",
                path=variant_rel,
            )

    async def _render_cast_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
        *,
        only: set[str] | None = None,
        force: bool = False,
        _parallelize: bool = True,
    ) -> None:
        """Cast base → age plates (from base) → state variants (from ages)."""
        graph = self._graph()
        if _parallelize:
            cast_ids = [
                cast.cast_id
                for cast in graph.cast
                if only is None or cast.cast_id in only
            ]

            async def _render_cast_tree(cast_id: str) -> None:
                if not await self._render_cast_base_reference(
                    report,
                    progress,
                    cast_id=cast_id,
                    force=force,
                ):
                    return
                cast = next(
                    (
                        item
                        for item in self._graph().cast
                        if item.cast_id == cast_id
                    ),
                    None,
                )
                if cast is None:
                    return
                age_ids = [
                    str(
                        getattr(age, "source_age_id", "")
                        or getattr(age, "age_id", "")
                        or "default"
                    )
                    for age in self._ages_for_cast(self._graph(), cast)
                ]

                async def _render_age_tree(source_age_id: str) -> None:
                    if not await self._render_cast_age_reference(
                        report,
                        progress,
                        cast_id=cast_id,
                        source_age_id=source_age_id,
                        force=force,
                    ):
                        return
                    live_cast = next(
                        (
                            item
                            for item in self._graph().cast
                            if item.cast_id == cast_id
                        ),
                        None,
                    )
                    if live_cast is None:
                        return
                    live_age = next(
                        (
                            item
                            for item in self._ages_for_cast(
                                self._graph(), live_cast
                            )
                            if str(
                                getattr(item, "source_age_id", "")
                                or getattr(item, "age_id", "")
                                or "default"
                            )
                            == source_age_id
                        ),
                        None,
                    )
                    if live_age is None:
                        return
                    await asyncio.gather(
                        *(
                            self._render_cast_state_reference(
                                report,
                                progress,
                                cast_id=cast_id,
                                source_age_id=source_age_id,
                                state_id=str(
                                    getattr(state, "state_id", "") or ""
                                ),
                                force=force,
                            )
                            for state in list(
                                getattr(live_age, "states", None) or []
                            )
                            if str(getattr(state, "state_id", "") or "")
                        )
                    )

                await asyncio.gather(
                    *(_render_age_tree(age_id) for age_id in age_ids)
                )

            await asyncio.gather(
                *(_render_cast_tree(cast_id) for cast_id in cast_ids)
            )
            return

        media_style, _ = self._style()
        cast_ids = [
            cast.cast_id
            for cast in graph.cast
            if only is None or cast.cast_id in only
        ]
        for cast_id in cast_ids:
            # Re-resolve after prior cast publishes replaced pipeline.graph.
            cast = next(c for c in self._graph().cast if c.cast_id == cast_id)
            ages = self._ages_for_cast(self._graph(), cast)
            live_paths: list[str] = []
            if progress:
                progress.start(kind="cast", item_id=cast.cast_id, action="reference")
            composite_rel = cast_composite_path(cast.cast_id)
            composite = self.project_dir / composite_rel
            user_base = self._cast_has_user_base_reference(cast)
            if force and not user_base:
                self._version_aside(composite)
            # Graph record is idempotency authority after unlink-after-sync —
            # base_reference_artifact_id first, because a crowd has no states
            # for the mirror scan behind it to look at.
            is_crowd = str(getattr(cast, "tier", "") or "").strip().lower() == "crowd"
            base_recorded = not force and (
                str(getattr(cast, "base_reference_artifact_id", "") or "").strip()
                == composite_rel
                or any(
                    composite_rel in list(getattr(state, "reference_artifact_ids", None) or [])
                    for state in list(getattr(cast, "states", None) or [])
                )
            )
            # 1) Cast identity base (no wardrobe), or the crowd's group plate.
            if user_base:
                report.skipped.append(composite_rel)
            elif force or (not composite.exists() and not base_recorded):
                output = await self._generate_reference(
                    "cast_image",
                    CastImageInput(
                        cast_id=cast.cast_id,
                        prompt=(
                            self._crowd_prompt(cast)
                            if is_crowd
                            else self._cast_prompt(cast, kind="base")
                        ),
                        media_style=media_style,
                        output_dir=self.project_dir,
                        route_key="cast_crowd" if is_crowd else "",
                    ),
                    lane="cast",
                )
                if not output.image_path:
                    report.failures.append(f"cast:{cast.cast_id}")
                    if progress:
                        progress.finish(
                            kind="cast",
                            item_id=cast.cast_id,
                            status="failed",
                            error_type="empty_output",
                        )
                    continue
                if Path(output.image_path) != composite:
                    self._relocate(Path(output.image_path), composite)
                report.rendered.append(composite_rel)
            else:
                report.skipped.append(composite_rel)
            # Tier-neutral record, then the cast.states[0] mirror when present.
            if getattr(cast, "base_reference_artifact_id", "") != composite_rel:
                cast.base_reference_artifact_id = composite_rel
            if cast.states and composite_rel not in cast.states[0].reference_artifact_ids:
                cast.states[0].reference_artifact_ids.append(composite_rel)
            # Visible identity tag: cast.name on the base composite.
            self._tag_reference_image(
                composite,
                self._cast_reference_label(cast, is_base=True),
                force=force,
            )
            live_paths.append(composite_rel)
            if progress:
                progress.finish(
                    kind="cast",
                    item_id=cast.cast_id,
                    status="succeeded",
                    path=composite_rel,
                )

            # 2) Age plates img2img from cast base, then 3) states from age.
            for age in ages:
                source_age = str(
                    getattr(age, "source_age_id", "") or getattr(age, "age_id", "") or ""
                ).strip() or "default"
                age_item_id = f"{cast.cast_id}:{source_age}"
                age_rel = cast_age_identity_path(cast.cast_id, source_age)
                # Lone / default ages share the cast base — do not age-change them.
                age_is_base = age_plate_is_base_alias(
                    cast.cast_id, source_age, ages=ages
                )
                age_path = composite if age_is_base else (self.project_dir / age_rel)
                if progress:
                    progress.start(kind="cast_age", item_id=age_item_id, action="reference")
                if age_is_base:
                    report.skipped.append(f"{age_rel}#age=base")
                    refs = list(getattr(age, "reference_artifact_ids", None) or [])
                    if composite_rel not in refs:
                        refs.append(composite_rel)
                        try:
                            age.reference_artifact_ids = refs
                        except Exception:  # noqa: BLE001
                            pass
                    if progress:
                        progress.finish(
                            kind="cast_age",
                            item_id=age_item_id,
                            status="succeeded",
                            path=composite_rel,
                        )
                else:
                    if force and not user_base:
                        self._version_aside(age_path)
                    age_recorded = age_rel in list(
                        getattr(age, "reference_artifact_ids", None) or []
                    )
                    if not user_base and (force or (not age_path.exists() and not age_recorded)):
                        output = None
                        degraded_to_base = False
                        for attempt in range(1, _CAST_AGE_RENDER_ATTEMPTS + 1):
                            output = await self._generate_reference(
                                "cast_image",
                                CastImageInput(
                                    cast_id=cast.cast_id,
                                    prompt=self._cast_prompt(cast, kind="age", age=age),
                                    media_style=media_style,
                                    output_dir=self.project_dir,
                                    base_image=composite if composite.exists() else None,
                                    output_path=age_path,
                                ),
                                lane="cast",
                            )
                            if output.image_path:
                                break
                            # report.notes, not a logger: EnsembleMediaRuntime
                            # has no _log method (the `_log` in the cover helper
                            # is a nested function), and calling one here raised
                            # AttributeError mid-render -- turning a single
                            # empty age plate into a hard reference_build
                            # failure, which is the opposite of what this retry
                            # exists to do.
                            report.notes.append(
                                f"cast_age:{age_item_id} empty on attempt "
                                f"{attempt}/{_CAST_AGE_RENDER_ATTEMPTS}; retrying"
                            )
                        if not output or not output.image_path:
                            # An age OWNS its states, and each state renders
                            # img2img FROM the age plate. `continue` here
                            # silently dropped every state under this age AND
                            # hard-failed the whole job -- observed live on
                            # railway-dev 2026-07-24, where cast_003:age_003
                            # came back empty_output and failed a
                            # reference_build in which every other entity had
                            # rendered and stamped.
                            #
                            # Degrade to the cast base instead of dropping the
                            # branch: the handler contract already allows a
                            # state to source from "(cast_id)_age.png OR
                            # base_(cast_id).png". The states still render, the
                            # references gate can still open, and the
                            # degradation stays visible in notes/itemErrors
                            # rather than failing an otherwise good build.
                            report.item_errors[f"cast_age:{age_item_id}"] = (
                                "empty_output; states degraded to cast base"
                            )
                            report.notes.append(
                                f"cast_age:{age_item_id} empty after "
                                f"{_CAST_AGE_RENDER_ATTEMPTS} attempts; "
                                "states rendered from cast base"
                            )
                            if progress:
                                progress.finish(
                                    kind="cast_age",
                                    item_id=age_item_id,
                                    status="failed",
                                    error_type="empty_output_degraded_to_base",
                                )
                            if not composite.exists():
                                # No base either -- nothing to source states
                                # from, so this branch really is unrenderable.
                                report.failures.append(f"cast_age:{age_item_id}")
                                continue
                            age_path = composite
                            age_rel = composite_rel
                            age_is_base = True
                            degraded_to_base = True
                        # Only the SUCCESS path may touch output.image_path. On
                        # a degrade it is empty, and Path("") is Path("."), so
                        # this relocated a directory onto the age path and threw
                        # -- failing the whole reference_build from inside the
                        # branch meant to keep it alive. The stamping below
                        # still runs: pointing the age at the base plate is the
                        # entire point of degrading.
                        if not degraded_to_base:
                            if Path(output.image_path) != age_path:
                                self._relocate(Path(output.image_path), age_path)
                            report.rendered.append(age_rel)
                    else:
                        degraded_to_base = False
                        report.skipped.append(
                            f"{age_rel}#user_base_identity" if user_base else age_rel
                        )
                    if user_base:
                        age_rel = composite_rel
                        age_path = composite
                        age_is_base = True
                    refs = list(getattr(age, "reference_artifact_ids", None) or [])
                    if age_rel not in refs:
                        refs.append(age_rel)
                        try:
                            age.reference_artifact_ids = refs
                        except Exception:  # noqa: BLE001
                            pass
                    if not user_base:
                        self._tag_reference_image(
                            age_path,
                            self._cast_reference_label(cast, age, is_base=False),
                            force=force,
                        )
                    live_paths.append(age_rel)
                    # A degraded age already emitted its "failed" checkpoint;
                    # emitting "succeeded" too would double-count progress.done
                    # and report the same item twice.
                    if progress and not degraded_to_base:
                        progress.finish(
                            kind="cast_age",
                            item_id=age_item_id,
                            status="succeeded",
                            path=age_rel,
                        )

                # 3) State variants img2img from the age plate (not cast base).
                age_states = list(getattr(age, "states", None) or [])
                for state in age_states:
                    state_id = str(getattr(state, "state_id", "") or "")
                    wardrobe = dict(getattr(state, "wardrobe", None) or {})
                    sid_norm = state_id.lower().removeprefix("state_").strip("_") or state_id.lower()
                    # Sole identity placeholder under default age: no separate
                    # wardrobe plate — the cast base already is the identity ref.
                    if (
                        age_is_base
                        and len(age_states) == 1
                        and sid_norm in {"base", "default", "state", ""}
                        and not any(str(v).strip() for v in wardrobe.values())
                    ):
                        if composite_rel not in state.reference_artifact_ids:
                            state.reference_artifact_ids.append(composite_rel)
                        # Give the frame pack a cast/variants/ state image to
                        # ship — see _materialize_base_state_variant.
                        base_variant_rel = self._materialize_base_state_variant(
                            cast,
                            state,
                            source_age=source_age,
                            composite_rel=composite_rel,
                        )
                        if base_variant_rel:
                            live_paths.append(base_variant_rel)
                        continue
                    variant_rel = cast_state_variant_rel(
                        cast.cast_id,
                        state,
                        age_id=source_age if source_age != "default" else "",
                    )
                    variant = self.project_dir / variant_rel
                    item_id = f"{cast.cast_id}:{source_age}:{state_id}"
                    if progress:
                        progress.start(
                            kind="cast_state", item_id=item_id, action="reference"
                        )
                    if bool(getattr(state, "user_uploaded_reference", False)):
                        report.skipped.append(variant_rel)
                        if progress:
                            progress.finish(
                                kind="cast_state",
                                item_id=item_id,
                                status="succeeded",
                                path=variant_rel,
                            )
                        continue
                    if force:
                        self._version_aside(variant)
                    if force or (
                        not variant.exists()
                        and variant_rel not in state.reference_artifact_ids
                    ):
                        age_base = (
                            age_path
                            if age_path.exists()
                            else (composite if composite.exists() else None)
                        )
                        if age_base is None:
                            report.failures.append(f"cast:{item_id}:missing_base")
                            if progress:
                                progress.finish(
                                    kind="cast_state",
                                    item_id=item_id,
                                    status="failed",
                                    error_type="missing_base",
                                )
                            continue
                        output = await self._generate_reference(
                            "cast_image",
                            CastImageInput(
                                cast_id=cast.cast_id,
                                prompt=self._cast_prompt(
                                    cast,
                                    state,
                                    kind="state",
                                    age=age,
                                    user_reference=user_base,
                                ),
                                media_style=media_style,
                                output_dir=self.project_dir,
                                base_image=age_base,
                                output_path=variant,
                            ),
                            lane="cast",
                        )
                        if not output.image_path:
                            report.failures.append(f"cast:{item_id}")
                            if progress:
                                progress.finish(
                                    kind="cast_state",
                                    item_id=item_id,
                                    status="failed",
                                    error_type="empty_output",
                                )
                            continue
                        if Path(output.image_path) != variant:
                            self._relocate(Path(output.image_path), variant)
                        report.rendered.append(variant_rel)
                    else:
                        report.skipped.append(variant_rel)
                    if variant_rel not in state.reference_artifact_ids:
                        state.reference_artifact_ids.append(variant_rel)
                    for mirror in cast.states:
                        if (
                            str(getattr(mirror, "state_id", "") or "") == state_id
                            and str(getattr(mirror, "age_id", "") or "").strip()
                            in {source_age, "", "default"}
                            and variant_rel not in mirror.reference_artifact_ids
                        ):
                            mirror.reference_artifact_ids.append(variant_rel)
                    # Visible identity tag: cast.name — state.name
                    self._tag_reference_image(
                        variant,
                        self._cast_reference_label(cast, state, is_base=False),
                        force=force,
                    )
                    live_paths.append(variant_rel)
                    if progress:
                        progress.finish(
                            kind="cast_state",
                            item_id=item_id,
                            status="succeeded",
                            path=variant_rel,
                        )
            # One graph+media push per cast after all stamps land on the
            # current node (mid-cascade publish would detach further mutations).
            if live_paths:
                self._publish_live_media(*live_paths)

    async def _render_prop_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
        *,
        only: set[str] | None = None,
        force: bool = False,
        _parallelize: bool = True,
    ) -> None:
        """Render each prop's ONE final image: the all-states grid.

        There is no generated hero pass. A prop is a single object whose
        states are variations of it, so the grid IS the prop's reference and
        every state binds to it. ``props/generated/{prop_id}.png`` now only
        exists when the operator uploaded one, and that upload conditions the
        grid render instead of being replaced by an interpretation.
        """
        graph = self._graph()
        prop_ids = [
            prop.prop_id
            for prop in graph.props
            if only is None or prop.prop_id in only
        ]
        if _parallelize:
            await asyncio.gather(
                *(
                    self._render_prop_state_grid(
                        report, progress, prop_id=prop_id, force=force
                    )
                    for prop_id in prop_ids
                )
            )
            return
        for prop_id in prop_ids:
            await self._render_prop_state_grid(
                report, progress, prop_id=prop_id, force=force
            )

    def _storyatom_prop_states(self, prop_id: str) -> list[Any]:
        """A prop's states as the grid prompt expects them, from Story Atom.

        `mode_` nodes carry the same three things the prompt reads off a state —
        an id, a label and the visual delta — under Story Atom's names:
        ``cid`` / ``name`` / ``appearance``. Shimmed rather than translated,
        because a second model of a prop state is what lost these in the first
        place.
        """
        try:
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            sa = open_story_atom_graph(self.project_dir)
            if not sa.ready:
                return []
            shims: list[Any] = []
            for mode in sa.prop_modes(prop_id):
                cid = str(mode.get("cid") or "").strip()
                if not cid:
                    continue
                shims.append(
                    type(
                        "SAPropState",
                        (),
                        {
                            "state_id": cid,
                            "label": str(mode.get("name") or "").strip(),
                            "description": str(mode.get("appearance") or "").strip(),
                            "appearance_delta": str(mode.get("appearance") or "").strip(),
                        },
                    )()
                )
            return shims
        except Exception:  # noqa: BLE001 - a reference must not die on the lookup
            LOGGER.warning(
                "storyatom_prop_states_failed prop=%s", prop_id, exc_info=True
            )
            return []

    async def _render_prop_state_grid(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None,
        *,
        prop_id: str,
        force: bool,
    ) -> None:
        """Render a prop's ONE final image — the all-states grid — and bind it
        to every state, base included.

        A prop's states are variations of a single object, so one grid keeps
        them mutually consistent and collapses N provider calls into one.
        There is no separate generated hero: every state records the SAME grid
        path in ``reference_artifact_ids``, so frame packs and the Studio state
        rows still resolve a reference per state.

        The one exception is an operator upload. That image IS the prop's base
        identity, so it is never redrawn — it ships as this render's
        ``base_image`` and the grid is generated as an edit of it.
        """
        prop = next(
            (item for item in self._graph().props if item.prop_id == prop_id),
            None,
        )
        if prop is None:
            return
        states = list(getattr(prop, "states", None) or [])
        if not any(
            str(getattr(item, "state_id", "") or "").strip() for item in states
        ):
            # Story Atom is the authority on what states a prop is seen in. The
            # translated copy dropped them wholesale on a comic whose graph held
            # `mode_ledger_closed`, `mode_envelope_returned` and
            # `mode_brass_route_key_carried` -- so this returned here, drew
            # nothing, said nothing, and three prop cards read "pending"
            # permanently while the reference pass reported success.
            states = self._storyatom_prop_states(prop_id)
        # A blank state_id is skipped by the path digest, so a prop with no
        # identified state at all has nothing to draw.
        if not any(
            str(getattr(item, "state_id", "") or "").strip() for item in states
        ):
            LOGGER.info(
                "prop_state_grid_skipped prop=%s reason=no_authored_states", prop_id
            )
            return
        media_style, style = self._style()
        # Only an operator upload conditions the grid; nothing else writes to
        # the prop hero path any more. Resolve the file the upload actually
        # lives at — declared path first, canonical second — because the
        # prompt asks the provider to edit that exact image.
        upload_rel = self._prop_user_base_reference(prop)
        base = self.project_dir / upload_rel if upload_rel else None
        grid_rel = prop_state_grid_path(
            prop.prop_id,
            [str(getattr(item, "state_id", "") or "") for item in states],
        )
        grid = self.project_dir / grid_rel
        # One render operation per prop, so ONE progress unit keyed on the prop
        # itself — not a per-state row. Tracker rows, completion counts, and
        # retries all count props, never states.
        item_id = prop.prop_id
        if progress:
            progress.start(kind="prop", item_id=item_id, action="reference")
        already_recorded = any(
            grid_rel in list(getattr(state, "reference_artifact_ids", None) or [])
            for state in states
        )
        if force or (not grid.exists() and not already_recorded):
            # Render to a staging path and only retire the current grid once
            # replacement bytes exist. Versioning it aside up front would, on
            # a forced rerun whose provider call comes back empty, leave every
            # state stamped with a grid_rel that has no artifact.
            staged = grid.with_name(f"{grid.stem}_incoming{grid.suffix}")
            output = await self._generate_reference(
                "cast_image",
                CastImageInput(
                    cast_id=prop.prop_id,
                    prompt=self._prop_state_grid_prompt(prop, states, style),
                    media_style=media_style,
                    output_dir=self.project_dir,
                    base_image=base if base is not None and base.exists() else None,
                    output_path=staged,
                    # Square, not the lane's 9:16 cast default: the grid's
                    # cells share a canvas, and the Studio prop card is 1:1.
                    aspect_ratio=PROP_REFERENCE_ASPECT_RATIO,
                ),
                lane="prop",
            )
            produced = Path(output.image_path) if output.image_path else None
            if produced is None or not produced.is_file():
                if staged.is_file():
                    staged.unlink()
                report.failures.append(f"prop:{item_id}")
                if progress:
                    progress.finish(
                        kind="prop",
                        item_id=item_id,
                        status="failed",
                        error_type="empty_output",
                    )
                return
            if produced != grid:
                # Superseded artifact is versioned, never deleted.
                self._version_aside(grid)
                self._relocate(produced, grid)
            report.rendered.append(grid_rel)
        else:
            report.skipped.append(grid_rel)
        # Never prune a prop's own authored per-state artifact, whatever its
        # id looks like — an id that happens to mimic the grid tag shape must
        # not cost that state its uploaded or legacy render.
        authored_rels = set()
        for state in states:
            state_id = str(getattr(state, "state_id", "") or "").strip()
            if not state_id:
                continue
            authored_rels.add(f"props/variants/{prop.prop_id}_{state_id}.png")
            authored_rels.add(f"props/variants/{prop.prop_id}_{state_id}.jpg")
            authored_rels.add(prop_variant_path(prop.prop_id, state_id))
            authored_rels.add(prop_variant_path(prop.prop_id, state_id, ".jpg"))
        for state in states:
            # Drop grids drawn for a superseded state set before stamping the
            # current one, so an edited prop's states never carry two grids.
            kept = [
                rel
                for rel in list(getattr(state, "reference_artifact_ids", None) or [])
                if rel == grid_rel
                or rel in authored_rels
                or not is_prop_state_grid_path(rel, prop.prop_id)
            ]
            if grid_rel not in kept:
                kept.append(grid_rel)
            state.reference_artifact_ids = kept
        prop_name = (
            str(getattr(prop, "name", "") or prop.prop_id).strip() or prop.prop_id
        )
        state_names = [
            name
            for name in (self._state_label(state) for state in states)
            if name
        ]
        self._tag_reference_image(
            grid,
            f"{prop_name} — {', '.join(state_names)}" if state_names else prop_name,
            force=force,
        )
        self._publish_live_media(grid_rel)
        if progress:
            progress.finish(
                kind="prop",
                item_id=item_id,
                status="succeeded",
                path=grid_rel,
            )

    def _construct_env(self, location: Any) -> tuple[dict[str, Any] | None, str]:
        ref = location.spatial_construct
        construct_path = self.project_dir / (ref.canonical_path or "")
        if not ref.canonical_path or not construct_path.is_file():
            return None, ref.construct_hash
        try:
            payload = json.loads(construct_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None, ref.construct_hash
        env = payload.get("engine_env")
        return (env if isinstance(env, dict) else None), ref.construct_hash

    def _resolve_location_node(
        self, location_id: str
    ) -> tuple[Any, bool, Any | None]:
        """Return (location, is_sublocation, parent) from the *current* graph.

        ``_save_graph`` / ``_publish_live_media`` replace ``pipeline.graph`` via
        model_dump + re-validate. Mutating a pre-save node after that writes
        into a detached object and stamps never reach disk/Studio (observed on
        location_test_grid: grids uploaded, graph.grid_artifact_ids stayed []).
        """
        graph = self._graph()
        for sub in graph.sublocations:
            if sub.location_id == location_id:
                parent = next(
                    (
                        candidate
                        for candidate in graph.locations
                        if candidate.location_id == sub.parent_location_id
                    ),
                    None,
                )
                return sub, True, parent
        for root in graph.locations:
            if root.location_id == location_id:
                return root, False, None
        raise KeyError(f"location not found in graph: {location_id}")

    def _path_is_present(self, rel: str) -> bool:
        token = str(rel or "").strip().replace("\\", "/")
        return bool(token) and (self.project_dir / token).is_file()

    def _location_reference_present(self, location: Any, *, is_sublocation: bool) -> bool:
        """True when the plate is local or durably recorded on the graph.

        Cloud workers intentionally unlink media after Storage sync. Requiring
        local bytes here turns every later pass into another paid render.
        """
        if is_sublocation:
            if self._path_is_present(f"locations/{location.location_id}_grid.png"):
                return True
            spatial = getattr(location, "spatial", None)
            for item in list(getattr(spatial, "grid_artifact_ids", None) or []):
                if str(item or "").strip():
                    return True
            if any(
                str(getattr(view, "asset_path", "") or "").strip()
                for view in list(getattr(location, "camera_views", None) or [])
            ):
                return True
            return False
        return bool(
            self._path_is_present(location_primary_path(location.location_id))
            or str(getattr(location, "uploaded_base_identity", "") or "").strip()
        )

    def _missing_reference_ids(self, graph: Any) -> set[str]:
        """Story sockets that have no plate yet — regenerate just these."""
        missing: set[str] = set()
        for cast in list(getattr(graph, "cast", None) or []):
            rel = str(getattr(cast, "base_reference_artifact_id", "") or "").strip()
            if rel or self._path_is_present(
                cast_composite_path(cast.cast_id)
            ):
                continue
            missing.add(cast.cast_id)
        for prop in list(getattr(graph, "props", None) or []):
            state_ids = [
                str(getattr(state, "state_id", "") or "")
                for state in list(getattr(prop, "states", None) or [])
                if str(getattr(state, "state_id", "") or "")
            ]
            rels = [prop_image_path(prop.prop_id)]
            if state_ids:
                rels.append(prop_state_grid_path(prop.prop_id, state_ids))
            recorded = any(
                str(ref or "").strip()
                for state in list(getattr(prop, "states", None) or [])
                for ref in list(getattr(state, "reference_artifact_ids", None) or [])
            )
            if recorded or any(self._path_is_present(rel) for rel in rels):
                continue
            missing.add(prop.prop_id)
        for location in list(getattr(graph, "locations", None) or []):
            if not self._location_reference_present(location, is_sublocation=False):
                missing.add(location.location_id)
        for sub in list(getattr(graph, "sublocations", None) or []):
            if not self._location_reference_present(sub, is_sublocation=True):
                missing.add(sub.location_id)
        return missing

    async def _render_location_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
        *,
        only: set[str] | None = None,
        force: bool = False,
        _parallelize: bool = True,
        _exact_only: bool = False,
    ) -> None:
        graph = self._graph()
        if _parallelize:
            roots = {
                location.location_id: location for location in graph.locations
            }
            children_by_root: dict[str, list[str]] = {
                root_id: [] for root_id in roots
            }
            for sublocation in graph.sublocations:
                children_by_root.setdefault(
                    sublocation.parent_location_id, []
                ).append(sublocation.location_id)

            async def _render_location_tree(root_id: str) -> None:
                child_ids = children_by_root.get(root_id, [])
                root_requested = only is None or root_id in only
                requested_children = (
                    child_ids
                    if only is None or root_requested
                    else [item for item in child_ids if item in only]
                )
                if not root_requested and not requested_children:
                    return
                root_node = roots.get(root_id)
                if (
                    not root_requested
                    and requested_children
                    and root_node is not None
                    and not self._location_reference_present(
                        root_node, is_sublocation=False
                    )
                ):
                    # Children condition on the parent plate. Recover the
                    # parent first rather than silently skipping the rooms.
                    root_requested = True
                if root_requested:
                    await self._render_location_references(
                        report,
                        progress,
                        only={root_id},
                        force=force,
                        _parallelize=False,
                        _exact_only=True,
                    )
                root = next(
                    (
                        item
                        for item in self._graph().locations
                        if item.location_id == root_id
                    ),
                    None,
                )
                if root is None:
                    return
                base_rel = str(
                    getattr(root, "uploaded_base_identity", "") or ""
                ).strip()
                base_ready = bool(base_rel) or (
                    self.project_dir
                    / f"locations/primary/{root_id}.png"
                ).is_file()
                if not base_ready:
                    return
                await asyncio.gather(
                    *(
                        self._render_location_references(
                            report,
                            progress,
                            only={child_id},
                            force=force,
                            _parallelize=False,
                            _exact_only=True,
                        )
                        for child_id in requested_children
                    )
                )

            await asyncio.gather(
                *(
                    _render_location_tree(root_id)
                    for root_id in roots
                    if only is None
                    or root_id in only
                    or any(
                        child_id in only
                        for child_id in children_by_root.get(root_id, [])
                    )
                )
            )
            return

        media_style, style_prefix = self._style()
        # Snapshot ids only — re-resolve each body from the live graph so
        # mid-loop graph replaces cannot detach our mutations.
        target_ids: list[str] = []
        for location in [*graph.locations, *graph.sublocations]:
            is_sublocation = any(
                sub.location_id == location.location_id for sub in graph.sublocations
            )
            parent_id = (
                str(getattr(location, "parent_location_id", "") or "")
                if is_sublocation
                else ""
            )
            if only is not None:
                if _exact_only and location.location_id not in only:
                    continue
                if not _exact_only and not (
                    location.location_id in only
                    or (is_sublocation and parent_id in only)
                ):
                    continue
            target_ids.append(location.location_id)

        for location_id in target_ids:
            location, is_sublocation, parent_location = self._resolve_location_node(
                location_id
            )
            graph = self._graph()
            if progress:
                progress.start(kind="location", item_id=location.location_id, action="reference")
            if not force and self._location_reference_present(
                location, is_sublocation=is_sublocation
            ):
                report.skipped.append(f"location:{location.location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="succeeded",
                        path=f"locations/primary/{location.location_id}.png",
                    )
                continue
            env, construct_hash = self._construct_env(location)
            location_scenes = [
                scene
                for scene in graph.scenes
                if (
                    location.location_id in scene.location_ids
                    or (
                        is_sublocation
                        and location.location_id in scene.sublocation_ids
                    )
                )
            ]
            scene_detail = " ".join(
                f"Scene {scene.ordinal} {scene.title}: {scene.summary or scene.start} "
                f"Resolve: {scene.end_fulfillment or scene.end}."
                for scene in location_scenes
            )
            prop_ids = {value for scene in location_scenes for value in scene.prop_ids}
            prop_detail = "; ".join(
                f"{item.name or item.prop_id}: {item.appearance}"
                for item in graph.props
                if item.prop_id in prop_ids
            )
            # Text seed for location prompts / optional Media3D rough.
            location_seed = {
                "name": location.name or location.location_id,
                "description": location.description or "",
                "structures": list(getattr(location.spatial, "structures", None) or []),
                "size": str(getattr(location.spatial, "size", "") or ""),
                "classification": getattr(location, "classification", "") or "",
            }
            from pipeline.handlers.location_grid import location_previs_enabled
            from pipeline.spatial.preferred_path import preferred_spatial_enabled

            spatial_active = preferred_spatial_enabled() and location_previs_enabled()
            # Northstar owns one base identity on the main location. Sub-location
            # grids inherit that image; they never manufacture a second base plate.
            base_owner = parent_location or location
            declared_base = str(
                getattr(base_owner, "uploaded_base_identity", "") or ""
            ).strip()
            base_path = (
                self.project_dir / declared_base
                if declared_base
                else self.project_dir / f"locations/primary/{base_owner.location_id}.png"
            )
            alt_base = self.project_dir / f"locations/{base_owner.location_id}_base.png"
            if alt_base.is_file() and not base_path.is_file():
                base_path = alt_base
            base_existed = base_path.is_file()
            if not is_sublocation and not base_path.is_file():
                base_path.parent.mkdir(parents=True, exist_ok=True)
                # Reuse the cast image lane for generation plumbing only —
                # force 16:9 landscape so location heroes are not portrait
                # (cast_image defaults to 9:16).
                base_out = await self._generate_reference(
                    "cast_image",
                    CastImageInput(
                        cast_id=base_owner.location_id,
                        prompt=(
                            f"{style_prefix} "
                            f"Empty establishing still of location "
                            f"{base_owner.name or base_owner.location_id}. "
                            f"{base_owner.description or ''} "
                            f"Era {graph.world.era}. {graph.world.advancements}. "
                            "No people, clear architecture and set dressing, "
                            "single coherent wide establishing view, "
                            "landscape 16:9 finished production design."
                        ),
                        media_style=media_style,
                        output_dir=self.project_dir,
                        output_path=base_path,
                        aspect_ratio="16:9",
                        resolution="1K",
                    ),
                    lane="location",
                )
                if base_out.image_path and Path(base_out.image_path) != base_path:
                    self._relocate(Path(base_out.image_path), base_path)
            if base_path.is_file() and not is_sublocation:
                location.uploaded_base_identity = self._rel(base_path)
                self._tag_reference_image(
                    base_path,
                    str(getattr(location, "name", "") or location.location_id).strip()
                    or location.location_id,
                    force=force,
                )
                # Defer Storage push until after grid stamps — publishing here
                # replaces pipeline.graph and would detach further mutations.

            if not is_sublocation:
                # Main location: 16:9 establishing still. Tour grids live on
                # sublocations when they exist. A root with no children still
                # needs a 2×3 tour (Wren comic: 5 loc_, 0 subloc_).
                if not base_path.is_file():
                    report.failures.append(f"location:{location.location_id}")
                    if progress:
                        progress.finish(
                            kind="location",
                            item_id=location.location_id,
                            status="failed",
                            error_type="empty_output",
                        )
                    continue
                base_rel = self._rel(base_path)
                if not location.camera_views:
                    from pipeline.spatial.location_views import build_descriptive_views

                    location.camera_views = build_descriptive_views(
                        location.location_id,
                        label=location.name or location.location_id,
                        description=location.description,
                        space_kind=str(getattr(location, "space_kind", "") or "interior"),
                    )
                has_children = any(
                    str(getattr(sub, "parent_location_id", "") or "")
                    == location.location_id
                    for sub in list(getattr(graph, "sublocations", None) or [])
                )
                if has_children:
                    for view in location.camera_views:
                        view.asset_path = base_rel
                    if base_existed:
                        report.skipped.append(f"location:{location.location_id}")
                    else:
                        report.rendered.append(base_rel)
                    self._publish_live_media(base_rel)
                    if progress:
                        progress.finish(
                            kind="location",
                            item_id=location.location_id,
                            status="succeeded",
                            path=base_rel,
                        )
                    continue
                if not base_existed:
                    report.rendered.append(base_rel)
                    self._publish_live_media(base_rel)

            if is_sublocation and parent_location is not None:
                location_seed = {
                    **location_seed,
                    "parent_name": parent_location.name or parent_location.location_id,
                    "parent_description": parent_location.description or "",
                }
            location_context = (
                (
                    f"Main location: {parent_location.name or parent_location.location_id} — "
                    f"{parent_location.description}. "
                    f"Sub-location: {location.name or location.location_id} — "
                    f"{location.description}. "
                )
                if is_sublocation and parent_location is not None
                else f"{location.name or location.location_id} — {location.description} — "
            )
            degree_cells = cells_from_camera_views(location)
            if degree_cells:
                tour_instruction = (
                    "Tour this place as the authored Story Atom degree views "
                    "on a 21:9 2x3 grid. "
                    + degree_cell_prompt_clause(degree_cells)
                    + ". Preserve layout identity across the cells."
                )
            elif not spatial_active or graph.spatial_world.status == "failed":
                tour_instruction = (
                    "Derive six coherent directional views (northwest, north, "
                    "northeast, southwest, south, southeast) from these approved "
                    "location-node details; preserve layout identity across the "
                    "21:9 2x3 tour grid."
                )
            else:
                tour_instruction = (
                    "Preserve the supplied Spatial3D construct across all six "
                    "21:9 2x3 tour cells."
                )
            base_prompt = (
                location_context
                + f"Story use: {scene_detail or 'approved location node only'} "
                f"Required physical details: {prop_detail or 'none declared'}. "
                + tour_instruction
            )
            location_seed = {
                **location_seed,
                "description": location.description or "",
            }
            if degree_cells:
                location_seed["degree_cells"] = [
                    {"key": key, "prose": prose} for key, prose in degree_cells
                ]
            # Northstar (Morpheuswire.io.md location_reference_handler):
            # Always launch the product 21:9 / 2×3 six-dir tour for roots and
            # graph-owned sublocations so Studio NW–SE cells fill. Root still
            # owns a separate 16:9 establishing base; grids condition on it
            # when present. Spatial-on adds Media3D previs conditioning.
            grid_jobs = location_tour_grid_jobs(location, is_sublocation=is_sublocation)
            if not base_path.is_file():
                report.failures.append(f"location:{location.location_id}:missing_base")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="failed",
                        error_type="missing_base",
                    )
                continue
            outputs = []
            for grid_role, template_type in grid_jobs:
                output = await self._generate_reference(
                    "location_grid",
                    LocationGridInput(
                        location_id=location.location_id,
                        prompt=base_prompt,
                        template_type=template_type,
                        grid_role=grid_role,
                        # Resolved prefix text, not the slug — the grid
                        # builders lead the prompt with this verbatim.
                        media_style=style_prefix,
                        output_dir=self.project_dir,
                        construct_env=env if spatial_active else None,
                        construct_hash=construct_hash if spatial_active else "",
                        location_seed=location_seed,
                        base_image=base_path,
                    ),
                    lane="location",
                )
                outputs.append(output)
            if not grid_jobs:
                report.failures.append(f"location:{location.location_id}:no_grid_jobs")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="failed",
                        error_type="no_grid_jobs",
                    )
                continue
            if not any(out.image_path for out in outputs):
                report.failures.append(f"location:{location.location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="failed",
                        error_type="empty_output",
                    )
                continue
            for output in outputs:
                if not output.image_path:
                    report.failures.append(
                        f"location:{location.location_id}:{getattr(output, 'grid_role', '') or 'grid'}"
                    )
                    continue
                report.rendered.append(self._rel(Path(output.image_path)))
                grid_artifact = self._rel(Path(output.image_path))
                if grid_artifact not in location.spatial.grid_artifact_ids:
                    location.spatial.grid_artifact_ids.append(grid_artifact)
            # Prefer interior cells for camera_view attachment (canonical spectrum
            # keys); fall back to exterior / single-grid variants.
            interior_out = next(
                (o for o in outputs if (getattr(o, "grid_role", "") or "") == "interior" and getattr(o, "variant_paths", None)),
                None,
            )
            exterior_out = next(
                (o for o in outputs if (getattr(o, "grid_role", "") or "") == "exterior" and getattr(o, "variant_paths", None)),
                None,
            )
            primary_out = interior_out or next((o for o in outputs if getattr(o, "variant_paths", None)), None) or outputs[0]
            variants = [
                self._rel(Path(path)) for _, path in sorted(primary_out.variant_paths.items())
            ]
            if exterior_out and exterior_out is not primary_out:
                # Keep exterior cells on the location artifact list for Studio dual cards.
                for path in exterior_out.variant_paths.values():
                    rel = self._rel(Path(path))
                    if rel not in location.spatial.grid_artifact_ids:
                        location.spatial.grid_artifact_ids.append(rel)
            rough_rel = (
                self._rel(Path(primary_out.rough_grid_path))
                if primary_out.rough_grid_path
                else ""
            )
            # Spatial-degrade / hydrate races can leave camera_views empty even
            # after a grid render. Seed descriptive views so asset stamps and
            # the ensemble references gate (camera_views.asset_path) can close.
            # Prefer authored rad_/orb_ slices — do not invent compass six-dir
            # on top of a Story Atom place that already named its degrees.
            if not location.camera_views:
                from pipeline.spatial.location_views import build_descriptive_views

                location.camera_views = build_descriptive_views(
                    location.location_id,
                    label=location.name or location.location_id,
                    description=location.description,
                    # Without this an exterior sublocation's six fallback views
                    # were all classified interior, discarding the graph's
                    # authored classification and skewing
                    # select_location_views() scoring for establishing/wide
                    # shots onto the wrong reference cell.
                    space_kind=str(getattr(location, "space_kind", "") or "interior"),
                )
            # Map each crop to the view that shares its cell key. Degree views
            # (rad_000 / orb_180) replace compass six-dir when present.
            from pipeline.spatial.location_contract import SIX_DIR_VIEW_KEYS

            def _direction_of(rel_path: str) -> str:
                stem = Path(rel_path).stem.lower()
                tokens = [
                    *SIX_DIR_VIEW_KEYS,
                    *(str(cell[0]) for cell in degree_cells),
                ]
                for key in sorted({token.lower() for token in tokens if token}, key=len, reverse=True):
                    if stem.endswith(f"_{key}"):
                        return key
                return ""

            interior_by_dir = {d: rel for rel in variants if (d := _direction_of(rel))}
            exterior_by_dir: dict[str, str] = {}
            if exterior_out:
                exterior_by_dir = {
                    d: rel
                    for _, path in sorted(exterior_out.variant_paths.items())
                    if (d := _direction_of(rel := self._rel(Path(path))))
                }
            for index, view in enumerate(location.camera_views):
                by_dir = interior_by_dir
                if exterior_by_dir and getattr(view, "view_class", "") == "exterior":
                    by_dir = exterior_by_dir
                view_id = str(getattr(view, "view_id", "") or "").strip().lower()
                direction = str(getattr(view, "role", "") or "").strip().lower()
                if is_degree_key(view_id):
                    direction = view_id
                elif direction not in SIX_DIR_VIEW_KEYS:
                    direction = ""
                resolved = by_dir.get(direction) if direction else None
                if resolved is None:
                    # Legacy graphs still carry 3x3 spectrum roles; fall back to
                    # position so they keep rendering rather than blanking.
                    view_variants = list(by_dir.values()) or variants
                    resolved = view_variants[index % len(view_variants)] if view_variants else None
                if resolved:
                    view.asset_path = resolved
                else:
                    view.asset_path = self._rel(Path(primary_out.image_path)) if primary_out.image_path else ""
                view.untagged_asset_path = rough_rel or view.asset_path
            grid_artifact = (
                self._rel(Path(primary_out.image_path))
                if primary_out.image_path
                else f"locations/{location.location_id}_grid.png"
            )
            # Publish base + grid + dissected cells once stamps are on the
            # current graph node (single save avoids detached-mutation loss).
            live_paths = [grid_artifact]
            if base_path.is_file() and not is_sublocation:
                live_paths.append(self._rel(base_path))
            for path in (primary_out.variant_paths or {}).values():
                try:
                    live_paths.append(self._rel(Path(path)))
                except Exception:  # noqa: BLE001
                    continue
            self._publish_live_media(*live_paths)
            if progress:
                progress.finish(
                    kind="location",
                    item_id=location.location_id,
                    status="succeeded",
                    path=grid_artifact,
                )

    # ── frames (mechanical 2x4 solve -> timeline-selected renders) ──────

    def _storyatom_cast_reference_paths(self, frame: Any) -> list[tuple[str, Path]]:
        """The state plate for each cast member in this shot, from Story Atom.

        Returns ``(cast_id, path)`` so the caller knows which entities it no
        longer needs to resolve from the translated binding.

        The frame ids differ between the two sources: graph-v5 writes
        ``frame_beat_scene_0001_01_frame_scene_0001_0001`` while Story Atom's
        picture is ``frame_scene_0001_0001``. The v5 id ends with the SA cid, so
        match on that rather than requiring equality -- an exact-match lookup
        finds nothing and looks exactly like "this frame has no cast".

        State only, deliberately: the age and base plates are the same person in
        different clothes, and the prompt this reference accompanies names the
        state. A missing plate contributes nothing and is logged.
        """
        frame_id = str(getattr(frame, "frame_id", "") or "").strip()
        if not frame_id:
            return []
        try:
            from pipeline.media.references import cast_reference_index, frame_reference_paths
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            sa = open_story_atom_graph(self.project_dir)
            if not sa.ready:
                return []
            picture = next(
                (
                    unit
                    for unit in sa.pictures()
                    if unit.cid == frame_id or frame_id.endswith(unit.cid)
                ),
                None,
            )
            if picture is None:
                return []
            reference_ids = sa.frame_reference_ids(picture)
            index = cast_reference_index(self.project_dir)
            resolved: list[tuple[str, Path]] = []
            for entry in reference_ids.get("cast") or []:
                paths = frame_reference_paths(
                    self.project_dir, {"cast": [entry]}, index=index
                )
                for path in paths:
                    resolved.append((str(entry.get("cast_id") or ""), path))
            return resolved
        except Exception:  # noqa: BLE001 - never fail a render on the reference lookup
            LOGGER.warning(
                "storyatom_cast_reference_lookup_failed frame=%s", frame_id, exc_info=True
            )
            return []

    def _frame_reference_images(self, graph: NarrativeGraphV5, frame: Any) -> list[Path]:
        """Collect refs for one SA frame; pack layer owns final send order.

        Product order (Morpheuswire.io.md): optional spatial previs → location
        grid → cast_state refs → prop refs → prior frame. Prompt sheet is
        attached by the handler pack, not here.
        """
        refs: list[Path] = []
        # 1. Optional Spatial act previs only when an artifact exists (spatial
        # on). Spatial bypass leaves this empty by design.
        if frame.previs_artifact_id:
            previs = self.project_dir / frame.previs_artifact_id
            if previs.exists():
                refs.append(previs)
        clean_pov = str(
            getattr(getattr(frame, "act_frame", None), "clean_pov_artifact_id", "") or ""
        ).strip()
        if clean_pov:
            clean_path = self.project_dir / clean_pov
            if clean_path.exists():
                refs.append(clean_path)

        locations = [*graph.sublocations, *graph.locations]
        beat = next(
            (item for item in graph.beats if item.beat_id == frame.beat_id),
            None,
        )
        beat_sublocation_id = str(
            getattr(beat, "sublocation_id", "") or ""
        ).strip()
        target_sublocation_id = str(
            getattr(frame, "sublocation_id", "") or beat_sublocation_id
        ).strip()
        location = next(
            (
                item
                for item in locations
                if target_sublocation_id
                and item.location_id == target_sublocation_id
            ),
            None,
        ) or next(
            (item for item in locations if item.location_id == frame.location_id),
            None,
        )
        if location is not None:
            # 2. Location reference: prefer the frame's camera_facing_direction
            # cell (six-dir tagged PNG), then grid plate, then camera_views.
            authored = getattr(frame, "authored_camera", None)
            facing = str(getattr(authored, "facing_direction", "") or "").strip().lower()
            loc_id = str(getattr(location, "location_id", "") or "")
            # "Did we resolve a single view that COUNTS as this frame's
            # location reference?" Both halves matter.
            #
            # Tracked explicitly rather than inferred from a path substring
            # over the accumulated refs, because a role-tagged camera_view
            # resolves the facing just as well as a cut cell.
            #
            # But it must also be classifiable as a location by
            # reference_category_for_path: build_reference_pack buckets by
            # path, so a view stored outside a location directory packs as
            # `misc`. Suppressing the plate on the strength of it would leave
            # the frame with ZERO location references -- which
            # _assert_location_ref_strict rejects outright under
            # MORPHEUSWIRE_DIRECTIONAL_STRICT=1, and which mislabels the view
            # as generic context even when strict mode is off. For such a view
            # we keep the plate so the location bucket stays populated; the
            # plate then satisfies the substring guards below, so the tail
            # still cannot pile on identity and primary as well.
            resolved_facing_view = False

            def _counts_as_location(path: Path) -> bool:
                try:
                    rel = path.relative_to(self.project_dir)
                except ValueError:
                    rel = path
                return reference_category_for_path(rel) in {"location", "directional"}
            if facing and loc_id:
                from media.paths import location_variant_path
                from pipeline.handlers.location_grid import (
                    SIX_DIR_FROM_SPECTRUM,
                    SIX_DIR_KEYS,
                )

                facing_aliases = {
                    "nw": "northwest",
                    "n": "north",
                    "ne": "northeast",
                    "se": "southeast",
                    "s": "south",
                    "sw": "southwest",
                    "w": "northwest",
                    "west": "northwest",
                    "e": "northeast",
                    "east": "northeast",
                }
                facing_key = facing_aliases.get(facing, facing)
                candidate_keys: list[str] = []
                # The EXACT requested facing first, always. west/east alias onto
                # northwest/northeast because a 2x3 tour has no due-west or
                # due-east cell -- but that substitution is 45 degrees off, so
                # it must never outrank a cell that genuinely faces the way the
                # shot does. A cardinal 2x2 location does publish <id>_east.png,
                # and resolving the alias before building this list meant
                # northeast was tried first and the exact cell was only reached
                # if northeast happened to be missing.
                if facing != facing_key:
                    candidate_keys.append(facing)
                if facing_key in SIX_DIR_KEYS:
                    candidate_keys.append(facing_key)
                spectrum = SIX_DIR_FROM_SPECTRUM.get(facing_key)
                if spectrum:
                    candidate_keys.append(spectrum)
                candidate_keys.extend(
                    key for key in (facing, facing_key) if key and key not in candidate_keys
                )
                for key in candidate_keys:
                    cell = self.project_dir / location_variant_path(loc_id, key)
                    if cell.is_file():
                        refs.append(cell)
                        resolved_facing_view = _counts_as_location(cell)
                        break
                # Role-tagged camera_views (role == six-dir or spectrum key).
                if not resolved_facing_view:
                    for view in location.camera_views:
                        role = str(getattr(view, "role", "") or "").strip().lower()
                        if role in candidate_keys and view.asset_path:
                            path = self.project_dir / view.asset_path
                            if path.exists():
                                refs.append(path)
                                resolved_facing_view = _counts_as_location(path)
                                break
            spatial = getattr(location, "spatial", None)
            grid_ids = list(getattr(spatial, "grid_artifact_ids", []) or [])
            # Full grid plate ONLY as a fallback, never alongside the cell.
            #
            # This used to append the plate unconditionally ("after (or instead
            # of) the facing cell"). A grid plate is a contact sheet: six (or
            # four) viewpoints, separator bands and baked corner labels. Handing
            # it to the frame model next to the single correct facing cell asks
            # it to reconcile the shot's direction against five wrong ones, and
            # invites grid seams and label chips into the render. When we have
            # resolved the cell for the direction the shot actually faces, that
            # cell IS the environment reference.
            # Explicitly SELECTED views, and any rendered camera_view, are both
            # single views and both beat the contact sheet -- so they are tried
            # BEFORE it, not after. The plate used to be appended first, and the
            # "locations" substring guard below then saw it and skipped this
            # block entirely, so a frame carrying an explicit
            # selected_location_view_ids never got the views its author picked.
            if not resolved_facing_view:
                views = {view.view_id: view for view in location.camera_views}
                for view_id in frame.selected_location_view_ids:
                    view = views.get(view_id)
                    if view and view.asset_path:
                        path = self.project_dir / view.asset_path
                        if path.exists():
                            refs.append(path)
                            # ANY selected view that classifies as a location
                            # satisfies the bucket; this loop does not break, so
                            # a later non-location view must not clear it.
                            resolved_facing_view = resolved_facing_view or _counts_as_location(path)
                # Prefer any rendered camera_view assets when selection empty.
                if not resolved_facing_view and not frame.selected_location_view_ids:
                    for view in location.camera_views:
                        if view.asset_path:
                            path = self.project_dir / view.asset_path
                            if path.exists():
                                refs.append(path)
                                resolved_facing_view = _counts_as_location(path)
                                break
            if not resolved_facing_view:
                for artifact_id in grid_ids:
                    path = self.project_dir / str(artifact_id)
                    if path.exists() and path not in refs:
                        refs.append(path)
            # The substring test alone is not enough: a resolved view whose
            # asset_path sits outside a locations/ directory leaves it open, and
            # this block would then add parent identity, the primary plate AND
            # the same contact sheet beside the correct single view.
            if not resolved_facing_view and not any(
                "locations" in path.as_posix().replace("\\", "/") for path in refs
            ):
                identity = str(
                    getattr(location, "uploaded_base_identity", "") or ""
                ).strip()
                if not identity and hasattr(location, "parent_location_id"):
                    parent = next(
                        (
                            item
                            for item in graph.locations
                            if item.location_id == location.parent_location_id
                        ),
                        None,
                    )
                    identity = str(
                        getattr(parent, "uploaded_base_identity", "") or ""
                    ).strip() if parent is not None else ""
                if identity:
                    identity_path = self.project_dir / identity
                    if identity_path.exists():
                        refs.append(identity_path)
                primary = self.project_dir / "locations" / "primary" / f"{location.location_id}.png"
                if primary.exists():
                    refs.append(primary)
                # Same contact sheet as grid_artifact_ids above, reached by a
                # different route. The whole block is now gated on
                # resolved_facing_view, so this is the last-resort environment
                # reference for a frame that resolved no single view at all.
                grid_fallback = self.project_dir / "locations" / f"{location.location_id}_grid.png"
                if grid_fallback.exists():
                    refs.append(grid_fallback)

        cast_ids = {item.cast_id for item in graph.cast}
        prop_ids = {item.prop_id for item in graph.props}
        binding_by_entity: dict[str, Any] = {
            binding.entity_id: binding for binding in frame.bound_states
        }
        # Story Atom's structured blocking is the same source used by the
        # frame prompt and packet sheet. It must override legacy/native
        # bound_states when both are present; otherwise the prompt can name
        # one cast state while the image slot resolves another cast variant.
        structured_entity_order: list[str] = []

        def _remember(entity_id: str) -> None:
            if entity_id and entity_id not in structured_entity_order:
                structured_entity_order.append(entity_id)

        for item in list(getattr(frame, "cast_blocking", None) or []):
            cast_id = str(getattr(item, "cast_id", "") or "")
            if cast_id:
                _remember(cast_id)
                binding_by_entity[cast_id] = type(
                    "B",
                    (),
                    {
                        "entity_id": cast_id,
                        "state_id": str(getattr(item, "state_id", "") or ""),
                        "age_id": str(getattr(item, "age_id", "") or ""),
                    },
                )()
        for item in list(getattr(frame, "prop_blocking", None) or []):
            prop_id = str(getattr(item, "prop_id", "") or "")
            if prop_id:
                _remember(prop_id)
                binding_by_entity[prop_id] = type(
                    "B",
                    (),
                    {
                        "entity_id": prop_id,
                        "state_id": str(getattr(item, "state_id", "") or ""),
                        "age_id": "",
                    },
                )()

        # Keep the same deterministic entity order as the textual prompt:
        # cast_blocking, then prop_blocking, then any legacy visible IDs that
        # were not represented by structured Story Atom blocking.
        visible: list[str] = list(structured_entity_order)
        for entity_id in list(getattr(frame, "visible_entity_ids", None) or []):
            if entity_id not in visible:
                visible.append(entity_id)
        if not visible:
            visible = list(binding_by_entity)

        # 3. Cast, from Story Atom, which is the only place the STATE survives.
        #
        # The v5 binding below carries `state_id: "state"` -- the literal type
        # name, not the state -- so `_match_cast_state` can never match and the
        # cascade produced no candidates. Live 2026-08-11: all 34 frames of a
        # film packed a location reference, a prop reference and NO cast
        # reference, so every character was drawn from prose alone with nothing
        # holding a likeness between shots.
        sa_cast_paths = self._storyatom_cast_reference_paths(frame)
        covered_cast: set[str] = set()
        for cast_id, path in sa_cast_paths:
            if path not in refs:
                refs.append(path)
            covered_cast.add(cast_id)

        # 3b–4. Cast cascade: state plate (from age) → age plate → cast base.
        for entity_id in visible:
            if entity_id in cast_ids and entity_id not in covered_cast:
                binding = binding_by_entity.get(entity_id)
                cast = next(item for item in graph.cast if item.cast_id == entity_id)
                age_id = (
                    str(getattr(binding, "age_id", "") or "").strip()
                    if binding is not None
                    else ""
                )
                state_id = (
                    str(getattr(binding, "state_id", "") or "").strip()
                    if binding is not None
                    else ""
                )
                matched = None
                if binding is not None:
                    matched = self._match_cast_state(
                        cast, state_id=state_id, age_id=age_id
                    )
                # Every candidate here must be a cast STATE image
                # (cast/variants/ or cast/states/). build_reference_pack drops
                # anything else in the cast bucket outright, so falling back to
                # cast/composites/ -- as this cascade used to -- shipped the
                # frame with no cast identity reference at all and left only a
                # log line behind. The fallbacks below mirror
                # resolve_cast_state_reference_path, which is the contract the
                # collector path has always honored.
                candidates: list[str] = []
                if matched is not None and state_id:
                    # Exact binding age token first, then the matched state's
                    # own token: the renderer writes the variant using the AGE
                    # node's source_age_id, which is not always the token the
                    # frame binding carries, and the mismatch silently missed.
                    for age_token in (
                        age_id or getattr(matched, "age_id", ""),
                        getattr(matched, "age_id", ""),
                        "",
                    ):
                        rel = cast_state_variant_rel(
                            entity_id, matched, age_id=age_token
                        )
                        if rel and rel not in candidates:
                            candidates.append(rel)
                # Recorded state stamps (non-composite only).
                for stamp in list(getattr(matched, "reference_artifact_ids", None) or []):
                    rel = str(stamp or "").strip().replace("\\", "/")
                    if rel and is_cast_state_reference_path(rel) and rel not in candidates:
                        candidates.append(rel)
                chosen = next(
                    (rel for rel in candidates if (self.project_dir / rel).exists()),
                    "",
                )
                if not chosen:
                    # Shared resolver: covers alternate suffixes, age_variants /
                    # state_variants media stamps, and the base-state fallback.
                    chosen = resolve_cast_state_reference_path(
                        cast,
                        None,
                        state_tag=state_id,
                        age_tag=age_id,
                        project_dir=self.project_dir,
                    )
                if not chosen:
                    # Nothing on disk honors the contract. Ship the composite so
                    # the drop is recorded in pack provenance (and caught by the
                    # strict cast guard) instead of vanishing before the pack
                    # ever sees it -- the pack still refuses to send it.
                    chosen = cast_composite_path(entity_id)
                    log_missing_reference(
                        "cast",
                        chosen,
                        context=f"frame:{frame.frame_id}",
                        reason="cast_state_reference_unresolved",
                        extra_meta={
                            "cast_id": entity_id,
                            "state_id": state_id,
                            "age_id": age_id,
                        },
                    )
                refs.append(self.project_dir / chosen)
            elif entity_id in prop_ids:
                binding = binding_by_entity.get(entity_id)
                state_id = str(getattr(binding, "state_id", "") or "") if binding is not None else ""
                prop = next(item for item in graph.props if item.prop_id == entity_id)
                # EVERY state — base included — resolves to the prop's single
                # all-states grid. A legacy per-state variant still wins when
                # one is on disk, so projects rendered before the grid keep the
                # tighter single-state reference they already paid for.
                # Legacy/upload paths carry the RAW state_id (see
                # web/workspace_graph_v5), so probe that before the sanitized
                # helper — otherwise a state id with uppercase, spaces, or
                # punctuation misses its own uploaded image. JPG is probed
                # alongside PNG because the heal pass stamps either.
                legacy_candidates = [
                    f"props/variants/{entity_id}_{state_id}.png",
                    f"props/variants/{entity_id}_{state_id}.jpg",
                    prop_variant_path(entity_id, state_id),
                    prop_variant_path(entity_id, state_id, ".jpg"),
                ] if state_id else []
                grid_rel = prop_state_grid_path(
                    entity_id,
                    [str(getattr(item, "state_id", "") or "") for item in prop.states],
                )
                rel = next(
                    (
                        candidate
                        for candidate in legacy_candidates
                        if (self.project_dir / candidate).is_file()
                    ),
                    "",
                )
                if not rel and (self.project_dir / grid_rel).is_file():
                    rel = grid_rel
                if not rel:
                    # Grid absent: an operator upload is the only other real
                    # prop artifact, and it still beats shipping nothing.
                    upload_rel = prop_image_path(entity_id)
                    rel = (
                        upload_rel
                        if (self.project_dir / upload_rel).is_file()
                        else grid_rel
                    )
                refs.append(self.project_dir / rel)

        # 5. Story Atom blocking reuse: the last known moment (at least REUSE_MIN_SAME the same
        # picture). Unlinked shots generate from plates only — no invented
        # previous-frame attach.
        reuse_of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
        reuse_same = int(getattr(frame, "reuse_same", 0) or 0)
        if reuse_of and reuse_same >= REUSE_MIN_SAME:
            from pipeline.storyatom.reuse import resolve_reuse_frame, reuse_image_rel

            matched = resolve_reuse_frame(graph, reuse_of)
            if matched is not None:
                rel = reuse_image_rel(matched, self.project_dir)
                if rel:
                    refs.append(self.project_dir / rel)
        return [item for item in dict.fromkeys(refs) if item.exists()]

    def _frame_sequential_references(
        self, graph: NarrativeGraphV5, frame: Any
    ) -> list[Path]:
        """The still this shot continues from, per Story Atom ``position.reuse``.

        Returned apart from the plate references so the pack can ship it as
        image1. It stays in the plate list too; build_reference_pack filters
        the overlap, so no caller double-ships it.

        This lane is reached only when ``authority.lane == LANE_LEGACY_GRAPH``.
        A Story Atom project renders frames through
        ``packages.execute``, which resolves the same continuation from the
        package's ``reference_bindings.reuse`` binding — keep the two in step.
        """
        reuse_of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
        reuse_same = int(getattr(frame, "reuse_same", 0) or 0)
        if not reuse_of or reuse_same < REUSE_MIN_SAME:
            return []
        from pipeline.storyatom.reuse import resolve_reuse_frame, reuse_image_rel

        matched = resolve_reuse_frame(graph, reuse_of)
        if matched is None:
            return []
        rel = reuse_image_rel(matched, self.project_dir)
        if not rel:
            return []
        path = self.project_dir / rel
        return [path] if path.exists() else []

    def _closest_sequence_still(self, graph: NarrativeGraphV5, frame: Any) -> Path | None:
        """Nearest earlier sequence still on disk. Same scene first, then any prior."""
        ordered: list[Any] = []
        try:
            beats = list(narrative_beat_order(graph))
        except Exception:
            beats = list(getattr(graph, "beats", None) or [])
        if beats:
            for beat in beats:
                beat_id = str(getattr(beat, "beat_id", "") or "")
                ordered.extend(
                    item for item in graph.frames if str(getattr(item, "beat_id", "") or "") == beat_id
                )
        if not ordered:
            ordered = list(graph.frames)
        wanted = str(getattr(frame, "frame_id", "") or "")
        index = next((i for i, item in enumerate(ordered) if item.frame_id == wanted), -1)
        if index <= 0:
            return None
        scene_id = str(getattr(frame, "scene_id", "") or "")
        scene_prior = [
            item
            for item in ordered[:index]
            if scene_id and str(getattr(item, "scene_id", "") or "") == scene_id
        ]
        search = list(reversed(scene_prior or ordered[:index]))
        for previous in search:
            rel = str(getattr(previous, "image_artifact_id", "") or "").strip()
            candidates = [rel] if rel else []
            prev_id = str(getattr(previous, "frame_id", "") or "")
            if prev_id:
                candidates.append(f"frames/composed/{prev_id}_gen.png")
            for candidate in candidates:
                path = self.project_dir / candidate
                if path.is_file() and path.stat().st_size > 32:
                    return path
        return None

    def _storyatom_frame_prompt_bundle(
        self, graph: NarrativeGraphV5, frame: Any
    ) -> tuple[str, str]:
        """Build full still prompt + packet sheet for one SA frame (single image)."""
        from pipeline.storyatom.frame_prompt import (
            assemble_frame_packet_sheet,
            assemble_storyatom_shot_prompt,
        )

        cast_names = {
            item.cast_id: str(item.name or item.cast_id) for item in graph.cast
        }
        prop_names = {
            item.prop_id: str(item.name or item.prop_id) for item in graph.props
        }
        locations = [*graph.sublocations, *graph.locations]
        location = next(
            (
                item
                for item in locations
                if frame.sublocation_id and item.location_id == frame.sublocation_id
            ),
            None,
        ) or next(
            (item for item in locations if item.location_id == frame.location_id),
            None,
        )
        # _style() already resolves onboarding prefix → table → live_clear.
        _, style = self._style()
        # Frames inherit living-environment prose from the parent beat when the
        # frame node was stored without atmosphere (older graphs / partial
        # translates). Mutating a shallow copy keeps the still prompt complete
        # for Replicate without rewriting durable graph state here.
        frame_for_prompt = frame
        if not str(getattr(frame, "atmosphere", "") or "").strip():
            beat = next(
                (
                    item
                    for item in (getattr(graph, "beats", None) or [])
                    if str(getattr(item, "beat_id", "") or "")
                    == str(getattr(frame, "beat_id", "") or "")
                ),
                None,
            )
            beat_atmosphere = (
                str(getattr(beat, "atmosphere", "") or "").strip() if beat is not None else ""
            )
            if beat_atmosphere:
                try:
                    frame_for_prompt = frame.model_copy(
                        update={"atmosphere": beat_atmosphere}
                    )
                except Exception:
                    frame_for_prompt = frame
        prompt = assemble_storyatom_shot_prompt(
            frame_for_prompt,
            media_style_prefix=style,
            location_name=str(getattr(location, "name", "") or "") if location else "",
            location_description=(
                str(getattr(location, "description", "") or "") if location else ""
            ),
            cast_names=cast_names,
            prop_names=prop_names,
        )
        packet = assemble_frame_packet_sheet(
            frame_for_prompt, cast_names=cast_names, prop_names=prop_names
        )
        return prompt, packet

    def _prefer_tagged_reference(self, path: Path) -> Path:
        """Prefer id-tagged reference plates when image_tagger has written them."""
        if not path.exists():
            return path
        tagged = path.with_name(f"{path.stem}_tagged{path.suffix}")
        if tagged.exists():
            return tagged
        # Some tagger outputs keep the same path after in-place stamp.
        return path

    def _reuse_parent_frame_id(self, graph: NarrativeGraphV5, frame: Any) -> str:
        """The earlier frame this shot piggybacks, or empty if unlinked."""
        of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
        same = int(getattr(frame, "reuse_same", 0) or 0)
        if not of or same < REUSE_MIN_SAME:
            return ""
        from pipeline.storyatom.reuse import resolve_reuse_frame

        matched = resolve_reuse_frame(graph, of)
        if matched is None:
            return ""
        return str(getattr(matched, "frame_id", "") or "")

    def _frame_reuse_waves(
        self, graph: NarrativeGraphV5, frames: list[Any]
    ) -> list[list[Any]]:
        """Independent shots together; reuse children after their tagged parent."""
        batch = {str(frame.frame_id) for frame in frames}
        parent = {
            str(frame.frame_id): self._reuse_parent_frame_id(graph, frame)
            for frame in frames
        }
        remaining = list(frames)
        waves: list[list[Any]] = []
        done: set[str] = set()
        while remaining:
            wave = [
                frame
                for frame in remaining
                if parent.get(str(frame.frame_id), "") not in batch
                or parent.get(str(frame.frame_id), "") in done
                or parent.get(str(frame.frame_id), "") == str(frame.frame_id)
            ]
            if not wave:
                waves.append(remaining)
                break
            waves.append(wave)
            done.update(str(frame.frame_id) for frame in wave)
            remaining = [frame for frame in remaining if str(frame.frame_id) not in done]
        return waves

    async def _render_one_storyatom_frame(
        self,
        graph: NarrativeGraphV5,
        frame: Any,
        progress: _RenderProgress,
        scoped: bool,
        degrade: bool,
    ) -> dict[str, Any]:
        """One still. Linked reuse waits in the wave planner, not here."""
        progress.start(kind="frame", item_id=frame.frame_id, action="generate")
        output_path = self.project_dir / f"frames/composed/{frame.frame_id}_gen.png"
        try:
            if output_path.exists() and not (scoped or degrade):
                frame.image_artifact_id = self._rel(output_path)
                progress.finish(
                    kind="frame",
                    item_id=frame.frame_id,
                    status="succeeded",
                    path=frame.image_artifact_id,
                )
                return {"skipped": frame.image_artifact_id, "completed": True}
            if output_path.exists():
                self._version_aside(output_path)
            prompt, packet = self._storyatom_frame_prompt_bundle(graph, frame)
            if not str(frame.image_prompt or "").strip() and not prompt:
                raise MediaRuntimeError(
                    f"frame {frame.frame_id} has no Story Atom shot description"
                )
            ref_paths = [
                self._prefer_tagged_reference(path)
                for path in self._frame_reference_images(graph, frame)
            ]
            handler = self._handler("frame")
            # Bound the fan-out. A reuse wave is one shot wide only when
            # blocking_agent chained it; an unchained film arrives as a single
            # wave of every frame, and without this the lane opened one
            # provider call per frame simultaneously. See _frame_semaphore.
            async with self._frame_semaphore():
                async with handler:
                    output = await handler.generate(
                        FrameInput(
                            frame_id=frame.frame_id,
                            prompt=prompt,
                            prompt_sheet_nodes_text=packet,
                            reference_images=ref_paths,
                            output_dir=self.project_dir,
                            reference_mode="frame",
                            sequential_reference_images=self._frame_sequential_references(
                                graph, frame
                            ),
                        )
                    )
            if not output.image_path:
                raise MediaRuntimeError(
                    f"frame {frame.frame_id} image provider returned no image"
                )
            if Path(output.image_path) != output_path:
                self._relocate(Path(output.image_path), output_path)
            frame.image_artifact_id = self._rel(output_path)
            frame.image_prompt = str(frame.image_prompt or "").strip() or prompt
            if output.refs_used:
                frame.reference_artifact_ids = [
                    str(item) for item in output.refs_used if item
                ][:24]
            self._publish_live_media(frame.image_artifact_id)
            progress.finish(
                kind="frame",
                item_id=frame.frame_id,
                status="succeeded",
                path=frame.image_artifact_id,
            )
            return {"rendered": frame.image_artifact_id, "completed": True}
        except (MediaRuntimeError, OSError, ValueError) as exc:
            progress.finish(
                kind="frame",
                item_id=frame.frame_id,
                status="failed",
                error_type="frame_contract",
            )
            return {"failure": (f"frame:{frame.frame_id}", str(exc))}

    async def _render_storyatom_frames_direct(
        self,
        graph: NarrativeGraphV5,
        report: MediaRenderReport,
        dirty_frames: dict[str, Any],
        degrade: bool,
        dirty_only: bool,
    ) -> MediaRenderReport:
        """Render one provider image per Story Atom event frame (never six-camera).

        Spatial act previs is optional (only when present). Reference order is
        owned by ``build_reference_pack``: previs → location → cast state →
        prop → prior → prompt_sheet packet.
        """
        scoped = bool(dirty_frames) and not degrade
        if dirty_only and not degrade and not dirty_frames:
            return report
        # One still per authored SA frame record — no beat-level camera expansion.
        frames = [
            frame
            for beat in narrative_beat_order(graph)
            for frame in graph.frames
            if frame.beat_id == beat.beat_id
            and (not scoped or frame.frame_id in dirty_frames)
        ]
        if scoped and not frames:
            report.notes.append("dirty_only: no frame records match the dirty ledger")
            return report
        self._check_spend(
            "frames",
            only=[frame.frame_id for frame in frames] if scoped else None,
        )
        report.expected = [f"frame:{frame.frame_id}" for frame in frames]
        progress = _RenderProgress(5, "frames", "Rendering Story Atom frame images", len(frames))
        resolved: list[tuple[str, str]] = []
        # Blocking reuse (≥75% the same picture) is the only parent/child
        # edge. Those children wait for the tagged still. Everything else
        # in a wave is independent and draws in parallel.
        for wave in self._frame_reuse_waves(graph, frames):
            if len(wave) == 1:
                outcomes = [await self._render_one_storyatom_frame(graph, wave[0], progress, scoped, degrade)]
            else:
                outcomes = await asyncio.gather(
                    *(
                        self._render_one_storyatom_frame(graph, frame, progress, scoped, degrade)
                        for frame in wave
                    )
                )
            for frame, outcome in zip(wave, outcomes, strict=True):
                if outcome.get("failure"):
                    report.fail(*outcome["failure"])
                    continue
                if outcome.get("skipped"):
                    report.skipped.append(outcome["skipped"])
                if outcome.get("rendered"):
                    report.rendered.append(outcome["rendered"])
                if outcome.get("completed"):
                    report.completed.append(f"frame:{frame.frame_id}")
                    if scoped:
                        resolved.append(("frame", frame.frame_id))
        self._finalize_dirty_ledger(report, graph, resolved)
        # Single-frame SA path never authors 2x4 contact grids.
        graph.frame_grids = []
        self._publish_live_media()
        if degrade and report.complete:
            clear_legacy_rows(self.project_dir, "frames")
        return report

    async def render_frames(
        self, *, dirty_only: bool = False, only: Collection[str] | None = None
    ) -> MediaRenderReport:
        # Package-native frames still depend on Morpheus-owned reference media.
        # Recover only the bindings of incomplete/requested packages before the
        # package executor plans them; otherwise it returns
        # waiting_for_reference and the one-frame Retry can never converge.
        await self._recover_package_dependencies({"frame"}, only=only)
        packaged = await self._render_packages(
            "frame_generation",
            ["frame"],
            force=bool(dirty_only or only),
            only=only,
        )
        if packaged is not None:
            self._launch_project_cover_after_references()
            return packaged
        refused = self._refuse_retired_v5_planner("frame_generation")
        if refused is not None:
            return refused
        report = MediaRenderReport(operation="frame_generation")
        scopes = self._active_scopes()
        if not (FRAME_RENDER_SCOPES & set(scopes)):
            # Comic-only: the page is the render unit. The frame records still
            # exist — they carry the panel prose render_pages draws from — but
            # rendering them as images would pay for pictures nothing reads.
            report.notes.append(
                f"scopes {list(scopes)!r} draw pages whole; no frame images to render"
            )
            return report

        # There is no "Story Atom media path". Story Atom is a text-only story
        # grapher; it authors prompts and picture nodes and renders nothing.
        # Media generation, pricing and artifact state are Morpheus's, entirely.
        #
        # A branch here used to call the provider straight off the SA picture
        # list and `return` before reaching `_render_storyatom_frames_direct`,
        # which is where `_check_spend` lives — so it built no spend plan, took
        # no authorization and placed no hold. It had never billed only because
        # no project yet carried wave-8 leaves for it to find. Removed rather
        # than patched: the priced path below is the one that should run, and a
        # second renderer on the wrong side of the boundary is what let it drift
        # out of the money path in the first place.
        graph = self._graph()
        missing_refs = self._missing_reference_ids(graph)
        if missing_refs:
            report.notes.append(
                "lightweight_recovery before frames entities="
                + ",".join(sorted(missing_refs))
            )
            try:
                await self.render_references(only=sorted(missing_refs))
            except SpendAuthorizationError:
                LOGGER.info(
                    "lightweight_recovery_unpriced stage=frames entities=%s",
                    sorted(missing_refs),
                )
            graph = self._graph()
        dirty_frames, degrade = self._resolve_dirty_scope(
            report,
            graph,
            operation="frames",
            kind="frame",
            dirty_only=dirty_only,
            only=only,
        )
        if dirty_only and not degrade and not dirty_frames:
            return report
        return await self._render_storyatom_frames_direct(
            graph, report, dirty_frames, degrade, dirty_only
        )

    # ── comic pages (Stage 6 comic scope: composed page renders) ────────

    # Leads every comic page render. The page is drawn as a whole rather than
    # assembled from separately rendered panels, so the instruction has to ask
    # for the finished object — a page — not a grid to be filled in.
    COMIC_PAGE_LEAD = (
        "Get a new image of a comic book page well orchestrated to "
        "demonstrated desired scene in full. "
    )

    # Lettering styles that say the speaker is not talking inside this panel.
    # `balloon` is the only one that puts a tail on a mouth, so it is the only
    # one the prompt can leave unqualified — a caption drawn as a balloon
    # asserts a speaker who is not in the picture.
    _LETTERING_NOTE = {
        "caption": " (caption box)",
        "thought": " (thought balloon)",
        "off-panel": " (off-panel, speaker not in frame)",
        "off_panel": " (off-panel, speaker not in frame)",
        "whisper": " (whisper balloon)",
        "shout": " (shout balloon)",
    }

    def _page_dialogue_lines(self, graph: NarrativeGraphV5, page: Any) -> list[str]:
        """Every line this page speaks, panel by panel, in reading order.

        Two things have to be true at once, and the old version got neither.

        **Placed.** Story Atom's page phase is the last place a comic's line can
        land, and it places each one inside the panel that speaks it. Carrying
        that binding into the prompt is what lets the page be drawn with its
        balloons where they were written. The beat rollup knows the words and
        not the panel, so a page built from it puts the whole page's dialogue on
        whichever picture the model reads first.

        **Complete.** A comic has no frame pass after the page, so a line this
        prompt leaves out is not spoken in the finished issue — and a silent
        panel and a panel that lost its balloon are the same picture, so nothing
        downstream notices. That is why the sources below accumulate instead of
        returning at the first one that yields anything: a line the beat carries
        and no panel claimed is a placement fault upstream, but dropping it here
        turns that into missing speech. It goes in unplaced rather than not at
        all.

        **Attributed, or honestly unattributed.** Not every speaker is a cast
        node — a harbour guard, a radio, a voice in the crowd — and the vendor
        names all of them. Only the cast id used to be read here, so those lines
        came out labelled "voice": a character who does not exist, handed to a
        model that letters what it is given. The name the author wrote is the
        fallback, and when there is no name the line goes in with none rather
        than with an invented one.
        """
        cast_names = {item.cast_id: item.name for item in graph.cast if item.name}
        dialogue = {item.dialogue_id: item for item in graph.dialogue}
        lines: list[str] = []
        # A line reaching this method from two sources — the page's map and the
        # beat rollup behind it — is one line, not two. The record id is that
        # identity, which is what lets two different unmatched speakers say the
        # same short words and keep both balloons: keyed on speaker+text they
        # were a duplicate, and the second was never lettered.
        seen: set[str] = set()
        # A map row authored before the id binding (or whose line the beat
        # never materialized) carries no id of its own. Recover it by content
        # so both sources still land on one identity rather than lettering the
        # same balloon twice.
        id_by_content: dict[str, str] = {}
        for record in graph.dialogue:
            id_by_content.setdefault(
                dialogue_line_key(
                    record.speaker_id,
                    str(getattr(record, "speaker_name", "") or ""),
                    record.text,
                ),
                record.dialogue_id,
            )

        def _add(
            speaker: str,
            text: str,
            *,
            where: str,
            style: str = "",
            speaker_name: str = "",
            dialogue_id: str = "",
        ) -> None:
            if not text:
                return
            content_key = dialogue_line_key(speaker, speaker_name, text)
            record_id = dialogue_id or id_by_content.get(content_key, "")
            key = f"id:{record_id}" if record_id else content_key
            if key in seen:
                return
            seen.add(key)
            # Cast name, then whatever the vendor called them, then nothing —
            # never the raw cast id, which is not a name and reads as one.
            name = cast_names.get(speaker) or speaker_name.strip()
            note = self._LETTERING_NOTE.get(style, "")
            # The colon is what the trailing rule keys on to separate direction
            # from speech, so keep it whenever there is any direction to give —
            # a nameless off-panel line still has to be drawn off-panel. With
            # neither a name nor a note there is nothing to direct, and the
            # words go in alone rather than after an empty label.
            label = f"{name}{note}" if name else note.strip()
            lines.append(f"{where}{label}: {text}" if label else f"{where}{text}")

        for entry in page.dialogue_map:
            if not isinstance(entry, dict):
                continue
            speaker = str(entry.get("speaker") or entry.get("speaker_id") or "").strip()
            panel = entry.get("panel")
            _add(
                speaker,
                str(entry.get("line") or entry.get("text") or "").strip(),
                where=f"Panel {panel} — " if isinstance(panel, int) and panel >= 1 else "",
                style=str(entry.get("style") or "").strip().lower(),
                speaker_name=str(entry.get("speaker_name") or "").strip(),
                dialogue_id=str(entry.get("dialogue_id") or "").strip(),
            )

        def _say(dialogue_id: str, where: str) -> None:
            line = dialogue.get(dialogue_id)
            if line:
                _add(
                    line.speaker_id,
                    line.text,
                    where=where,
                    speaker_name=str(getattr(line, "speaker_name", "") or ""),
                    dialogue_id=line.dialogue_id,
                )

        # The frames still carry the panel binding even when the page's own map
        # does not — a graph translated before pages carried one, or a scope
        # whose pages were bucketed mechanically rather than authored.
        frames = {frame.frame_id: frame for frame in graph.frames}
        for position, frame_id in enumerate(page_panel_frame_ids(graph, page), 1):
            frame = frames.get(frame_id)
            for dialogue_id in frame.dialogue_ids if frame else []:
                _say(dialogue_id, f"Panel {position} — ")

        # Anything the beat holds that no panel claimed. Unplaced, and said so:
        # the renderer letters it somewhere rather than not at all.
        beats = {item.beat_id: item for item in graph.beats}
        for beat_id in page.beat_ids:
            beat = beats.get(beat_id)
            for dialogue_id in beat.dialogue_ids if beat else []:
                _say(dialogue_id, "Unplaced — ")
        return lines

    def _page_panel_prose(self, graph: NarrativeGraphV5, page: Any) -> str:
        """What the page shows, panel by panel, in reading order.

        Story Atom's `pages` phase authors each panel's image as prose and
        writes it to the frame records; those records are never rendered for a
        comic, they are the page's own description. `atmosphere` rides along
        because the register is what makes a page read as one drawing rather
        than a strip of unrelated pictures.
        """
        frames = {frame.frame_id: frame for frame in graph.frames}
        parts: list[str] = []
        for position, frame_id in enumerate(page_panel_frame_ids(graph, page), 1):
            frame = frames.get(frame_id)
            if frame is None:
                continue
            shot = str(frame.image_prompt or "").strip()
            if not shot:
                continue
            detail = f"Panel {position}: {shot}"
            # Cast blocking on panels is the same source as film frames — who is
            # in the drawing, pose/action, age-state plate.
            block_bits: list[str] = []
            for block in list(getattr(frame, "cast_blocking", None) or []):
                name = next(
                    (
                        str(c.name or "").strip()
                        for c in graph.cast
                        if c.cast_id == block.cast_id and c.name
                    ),
                    block.cast_id,
                )
                action = str(getattr(block, "action", "") or "").strip()
                pose = str(getattr(block, "pose", "") or "").strip()
                facing = str(getattr(block, "facing", "") or "").strip()
                note = str(getattr(block, "appearance_note", "") or "").strip()
                bits = [b for b in (action, pose, facing, note) if b]
                if bits:
                    block_bits.append(f"{name}: {'; '.join(bits)}")
                elif name:
                    block_bits.append(name)
            if block_bits:
                detail += " Cast: " + "; ".join(block_bits)
            atmosphere = str(frame.atmosphere or "").strip()
            if atmosphere:
                detail += f" ({atmosphere})"
            reuse_of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
            reuse_same = int(getattr(frame, "reuse_same", 0) or 0)
            reuse_difference = str(getattr(frame, "reuse_difference", "") or "").strip()
            if reuse_of and reuse_same >= REUSE_MIN_SAME and reuse_difference:
                detail += (
                    f" Continues {reuse_of} (last known moment, {reuse_same}% same). "
                    f"Change only: {reuse_difference}."
                )
            parts.append(detail)
        return " ".join(parts)

    def _page_id_for_frame(self, graph: NarrativeGraphV5, frame_id: str) -> str:
        wanted = str(frame_id or "").strip()
        if not wanted:
            return ""
        for page in list(getattr(graph, "pages", None) or []):
            if wanted in page_panel_frame_ids(graph, page):
                return str(getattr(page, "page_id", "") or "")
        return ""

    def _page_reuse_images(self, graph: NarrativeGraphV5, page: Any) -> list[Path]:
        """Prior panel still or prior page plate for authored reuse tags.

        Same-page reuse has no still yet (the page is drawn as one picture);
        that case is prompt-only. Cross-page reuse attaches the last known
        page (or a leftover panel still) so the model can piggyback.
        """
        from pipeline.storyatom.reuse import resolve_reuse_frame, reuse_image_rel

        mine = set(page_panel_frame_ids(graph, page))
        frames = {frame.frame_id: frame for frame in graph.frames}
        refs: list[Path] = []
        for frame_id in mine:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
            same = int(getattr(frame, "reuse_same", 0) or 0)
            if not of or same < REUSE_MIN_SAME:
                continue
            matched = resolve_reuse_frame(graph, of)
            if matched is None:
                continue
            matched_id = str(getattr(matched, "frame_id", "") or "")
            if matched_id in mine:
                continue
            rel = reuse_image_rel(matched, self.project_dir)
            if rel:
                refs.append(self.project_dir / rel)
                continue
            owner = self._page_id_for_frame(graph, matched_id)
            if not owner:
                continue
            page_rel = str(getattr(next(
                (item for item in graph.pages if item.page_id == owner),
                None,
            ), "media_artifact_id", "") or "") or f"comic/pages/{owner}.png"
            path = self.project_dir / page_rel
            if path.is_file():
                refs.append(path)
        return list(dict.fromkeys(refs))

    def _pages_need_ordered_reuse(
        self, graph: NarrativeGraphV5, pages: list[Any]
    ) -> bool:
        """True when a later page piggybacks a panel that lives on an earlier page."""
        from pipeline.storyatom.reuse import resolve_reuse_frame

        frames = {frame.frame_id: frame for frame in graph.frames}
        for page in pages:
            mine = set(page_panel_frame_ids(graph, page))
            for frame_id in mine:
                frame = frames.get(frame_id)
                if frame is None:
                    continue
                of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
                same = int(getattr(frame, "reuse_same", 0) or 0)
                if not of or same < REUSE_MIN_SAME:
                    continue
                matched = resolve_reuse_frame(graph, of)
                if matched is None:
                    continue
                if str(getattr(matched, "frame_id", "") or "") not in mine:
                    return True
        return False

    def _page_prompt(self, graph: NarrativeGraphV5, page: Any, panel_count: int) -> str:
        """Page-build directive, media style, then panel prose and lettering."""
        from pipeline.media_style import compose_generation_prompt

        _, style = self._style()
        body = self._page_panel_prose(graph, page)
        if not body:
            # No authored panel prose: fall back to naming the beats so the
            # page still describes something rather than rendering blank.
            body = (
                f"{panel_count} panels drawn from beats "
                f"{', '.join(page.beat_ids) or 'on this page'}, in reading order."
            )
        # The page lane is the deliberate exception to the general style-first
        # envelope: image models otherwise interpret the panel prose as a grid
        # of unrelated stills. Ask for the finished page first, then establish
        # its medium before any authored panel details.
        prompt = self.COMIC_PAGE_LEAD + compose_generation_prompt(style, "", body)
        lines = self._page_dialogue_lines(graph, page)
        if lines:
            prompt += (
                "\nDialogue as lettered balloons, in reading order: "
                + "; ".join(lines)
                # Only when the last balloon does not already end a sentence.
                # An unconditional period gave "...what is behind it.." — and a
                # stray double stop inside quoted speech is exactly the kind of
                # thing that gets lettered.
                + ("" if lines[-1].rstrip().endswith((".", "!", "?", "…", '"')) else ".")
                # Each line is given as `Panel N — SPEAKER: words` because the
                # renderer has to know which panel and which mouth. Models
                # letter that string literally, so balloons came back reading
                # "MARCO: The pier lights failed" — the attribution drawn inside
                # the balloon as though the character says their own name. Say
                # plainly that the label is addressed to the artist and only the
                # words are lettered.
                + " The panel number and any speaker name before a colon are "
                "directions telling you where the balloon goes and whose mouth "
                "it points at — they are not part of what is said. Letter only "
                "the words after the colon. A line given without a name is "
                # The author named no speaker for it, so neither does this — a
                # placeholder here is a character the artist would then draw.
                "spoken by whoever that panel shows; letter it the same way. "
                "Never write a character's name inside a balloon or caption, "
                "and never begin a line with it."
            )
        if page.onomatopoeia_cues:
            prompt += (
                "\nOnomatopoeia cues: "
                + ", ".join(str(cue) for cue in page.onomatopoeia_cues)
                + "."
            )
        prompt += (
            "\nReading order left-right, top-bottom. Keep character appearance "
            "consistent with the supplied references across every panel. "
            "No annotation text in the output."
        )
        return prompt

    def _page_cast_references(self, graph: NarrativeGraphV5, frame_ids: tuple[str, ...]) -> list[Path]:
        """Cast identity refs for a page: the state image each panel bound.

        Mirrors the frame-render resolution (:meth:`_frame_reference_images`):
        non-base bound states resolve to their ``cast/variants/`` state image;
        the base state only exists as the identity composite, which page-mode
        packs accept (the page itself carries state continuity).
        """
        frames = {frame.frame_id: frame for frame in graph.frames}
        cast_by_id = {item.cast_id: item for item in graph.cast}
        refs: list[Path] = []
        for frame_id in frame_ids:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            binding_by_entity = {
                binding.entity_id: binding for binding in frame.bound_states
            }
            for entity_id in frame.visible_entity_ids:
                cast = cast_by_id.get(entity_id)
                if cast is None:
                    continue
                binding = binding_by_entity.get(entity_id)
                base = cast.states[0] if cast.states else None
                matched = None
                if binding is not None:
                    matched = self._match_cast_state(
                        cast,
                        state_id=str(getattr(binding, "state_id", "") or ""),
                        age_id=str(getattr(binding, "age_id", "") or ""),
                    )
                if matched is None or matched is base:
                    rel = f"cast/composites/{entity_id}_ref.png"
                else:
                    rel = cast_state_variant_rel(entity_id, matched)
                path = self.project_dir / rel
                if path.exists():
                    refs.append(path)
        return list(dict.fromkeys(refs))

    @staticmethod
    def _is_tour_grid_rel(rel: str) -> bool:
        """True for a 2×3 tour plate, false for a still or a single cell crop."""
        stem = Path(str(rel or "").replace("\\", "/")).stem.lower()
        return stem.endswith("_grid")

    def _existing_tour_grids(
        self, location: Any | None = None, *, location_id: str = ""
    ) -> list[Path]:
        """On-disk tour plates for one place. Never the 16:9 still or a cell."""
        loc_id = (
            str(location_id or "").strip()
            or str(getattr(location, "location_id", "") or "").strip()
        )
        if not loc_id:
            return []
        candidates: list[str] = []
        spatial = getattr(location, "spatial", None) if location is not None else None
        for artifact in list(getattr(spatial, "grid_artifact_ids", None) or []):
            rel = str(artifact or "").replace("\\", "/").lstrip("/")
            if rel and self._is_tour_grid_rel(rel) and rel not in candidates:
                candidates.append(rel)
        for rel in (
            f"locations/{loc_id}_interior_grid.png",
            f"locations/{loc_id}_exterior_grid.png",
            f"locations/{loc_id}_grid.png",
        ):
            if rel not in candidates:
                candidates.append(rel)
        paths: list[Path] = []
        for rel in candidates:
            path = self.project_dir / rel
            if path.is_file() and path not in paths:
                paths.append(path)
        return paths

    def _page_location_grids(self, graph: NarrativeGraphV5, location_id: str) -> list[Path]:
        """Tour grid(s) for the place a page's panels sit in.

        A comic page usually faces more than one `rad_`/`orb_` slice, so the
        environment reference is the 2×3 tour — not one cell and not the
        establishing still. Frames already pick the specific cell.
        """
        loc_id = str(location_id or "").strip()
        if not loc_id:
            return []
        places = [
            *list(getattr(graph, "sublocations", None) or []),
            *list(getattr(graph, "locations", None) or []),
        ]
        node = next(
            (
                item
                for item in places
                if str(getattr(item, "location_id", "") or "") == loc_id
            ),
            None,
        )
        if node is not None:
            grids = self._existing_tour_grids(node)
            if grids:
                return grids
            parent_id = str(getattr(node, "parent_location_id", "") or "").strip()
            if parent_id:
                parent = next(
                    (
                        item
                        for item in list(getattr(graph, "locations", None) or [])
                        if str(getattr(item, "location_id", "") or "") == parent_id
                    ),
                    None,
                )
                if parent is not None:
                    grids = self._existing_tour_grids(parent)
                    if grids:
                        return grids
        # Disk-only fallback when the node is missing or unstamped.
        return self._existing_tour_grids(location_id=loc_id)

    def _page_location_still(self, graph: NarrativeGraphV5, location_id: str) -> Path | None:
        """Last-resort establishing plate when no tour grid exists yet."""
        loc_id = str(location_id or "").strip()
        if not loc_id:
            return None
        primary = self.project_dir / f"locations/primary/{loc_id}.png"
        if primary.is_file():
            return primary
        places = [
            *list(getattr(graph, "sublocations", None) or []),
            *list(getattr(graph, "locations", None) or []),
        ]
        node = next(
            (
                item
                for item in places
                if str(getattr(item, "location_id", "") or "") == loc_id
            ),
            None,
        )
        identity = str(getattr(node, "uploaded_base_identity", "") or "").strip() if node else ""
        if identity:
            path = self.project_dir / identity
            if path.is_file():
                return path
        return None

    def _page_setting_references(
        self, graph: NarrativeGraphV5, frame_ids: tuple[str, ...]
    ) -> list[Path]:
        """Location tour grids and prop state images the page's panels sit in.

        A page is drawn in one call from several panels, and those panels
        usually face different degree views. The set reference is therefore
        the 2×3 tour grid for each place the page touches — not a single
        `rad_`/`orb_` cell (that is the frame lane) and not the 16:9
        establishing still (that is identity, used only when no grid exists).
        """
        frames = {frame.frame_id: frame for frame in graph.frames}
        props_by_id = {item.prop_id: item for item in graph.props}
        refs: list[Path] = []
        for frame_id in frame_ids:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            place_ids = (
                str(getattr(frame, "sublocation_id", "") or "").strip(),
                str(getattr(frame, "location_id", "") or "").strip(),
            )
            picked = False
            for location_id in place_ids:
                if not location_id:
                    continue
                grids = self._page_location_grids(graph, location_id)
                if grids:
                    refs.extend(grids)
                    picked = True
                    break
            if not picked:
                for location_id in place_ids:
                    if not location_id:
                        continue
                    still = self._page_location_still(graph, location_id)
                    if still is not None:
                        refs.append(still)
                        break
            binding_by_entity = {
                binding.entity_id: binding for binding in frame.bound_states
            }
            for entity_id in frame.visible_entity_ids:
                prop = props_by_id.get(entity_id)
                if prop is None:
                    continue
                binding = binding_by_entity.get(entity_id)
                state_id = str(getattr(binding, "state_id", "") or "").strip()
                candidates = []
                if state_id:
                    candidates.append(f"props/variants/{entity_id}_{state_id}.png")
                candidates.append(f"props/composites/{entity_id}_ref.png")
                for rel in candidates:
                    path = self.project_dir / rel
                    if path.exists():
                        refs.append(path)
                        break
        return list(dict.fromkeys(refs))

    async def render_pages(
        self, *, dirty_only: bool = False, only: Collection[str] | None = None
    ) -> MediaRenderReport:
        """Compose approved beat frames into rendered comic pages (northstar Stage 6)."""
        await self._recover_package_dependencies({"comic_page"}, only=only)
        packaged = await self._render_packages(
            "page_generation",
            ["comic_page"],
            force=bool(dirty_only or only),
            only=only,
        )
        if packaged is not None:
            self._launch_project_cover_after_references()
            return packaged
        refused = self._refuse_retired_v5_planner("page_generation")
        if refused is not None:
            return refused
        report = MediaRenderReport(operation="page_generation")
        graph = self._graph()
        missing_refs = self._missing_reference_ids(graph)
        if missing_refs:
            report.notes.append(
                "reference_gaps_observed before pages entities="
                + ",".join(sorted(missing_refs))
            )
            # Page generation is its own authorized spend stage. Never widen a
            # page run into surprise reference purchases; use the panel/state
            # media already available and leave reference repair to its gate.
        scopes = self._active_scopes()
        planned = comic_page_render_set(graph, scopes=scopes)
        if not planned:
            report.fail(
                "pages:plan",
                f"scopes {list(scopes)!r} plan no comic pages; comic scope inactive or unpaged",
            )
            return report
        dirty_pages, degrade = self._resolve_dirty_scope(
            report,
            graph,
            operation="pages",
            kind="page",
            dirty_only=dirty_only,
            only=only,
        )
        scoped = dirty_only and not degrade
        if scoped and not dirty_pages:
            return report
        pages = planned
        if scoped:
            pages = [page for page in planned if page.page_id in dirty_pages]
            if not pages:
                report.notes.append(
                    "dirty_only: no planned pages match the dirty page records"
                )
                return report
        self._check_spend(
            "pages",
            only=[page.page_id for page in pages] if scoped else None,
        )
        # Zero-panel pages are excluded from the paid render set but never
        # silently: they surface in the report and the export index.
        rendered_ids = {page.page_id for page in planned}
        report.skipped.extend(
            f"page:{page.page_id} (no panels)"
            for page in graph.pages
            if page.page_id not in rendered_ids
        )
        report.expected = [f"page:{page.page_id}" for page in pages]
        frames = {frame.frame_id: frame for frame in graph.frames}
        graph_pages = {page.page_id: page for page in graph.pages}
        progress = _RenderProgress(6, "pages", "Rendering comic pages", len(pages))
        # Pages are independent unless a panel piggybacks a last-known-moment
        # on an earlier page — then page N needs page N-1's still on disk.
        render_one = [
            self._render_one_page(
                graph,
                graph_pages,
                frames,
                page,
                progress,
                scoped=scoped,
                degrade=degrade,
            )
            for page in pages
        ]
        if self._pages_need_ordered_reuse(graph, pages):
            outcomes = [await item for item in render_one]
        else:
            outcomes = await asyncio.gather(*render_one)
        resolved: list[tuple[str, str]] = []
        for page, outcome in zip(pages, outcomes, strict=True):
            if outcome.failure is not None:
                report.fail(*outcome.failure)
                continue
            if outcome.rendered:
                report.rendered.append(outcome.rendered)
            if outcome.skipped:
                report.skipped.append(outcome.skipped)
            if outcome.completed:
                report.completed.append(f"page:{page.page_id}")
                if scoped and page.page_id in dirty_pages:
                    resolved.append(("page", page.page_id))
        self._finalize_dirty_ledger(report, graph, resolved)
        self.pipeline._save_graph()
        if degrade and report.complete:
            clear_legacy_rows(self.project_dir, "pages")
        return report

    async def _render_one_page(
        self,
        graph: NarrativeGraphV5,
        graph_pages: dict[str, Any],
        frames: dict[str, Any],
        page: Any,
        progress: _RenderProgress,
        *,
        scoped: bool,
        degrade: bool,
    ) -> _PageRenderOutcome:
        """Draw one comic page, alongside its siblings.

        Everything before the publish touches only this page: its own target
        file, its own graph node, its own references. The two shared objects
        are `graph.pages` (appended to, once, for a page with no node yet) and
        the graph object in Storage, and only the second of those can race —
        which is what :meth:`_page_publish_gate` is for.
        """
        outcome = _PageRenderOutcome()
        target_rel = f"comic/pages/{page.page_id}.png"
        target = self.project_dir / target_rel
        # Held across the draw so a queued page does not announce itself as
        # in flight, and released before the publish so a page waiting its
        # turn at the graph does not hold a drawing slot shut.
        async with self._page_semaphore():
            progress.start(kind="page", item_id=page.page_id, action="generate")
            node = graph_pages.get(page.page_id)
            if scoped or degrade:
                # Dirty page (or a degrade run consuming a legacy row that
                # declared every page stale): flip the recorded status stale
                # and version the old render aside so the skip guard cannot
                # shortcut it.
                if node is not None and node.render_status == "complete":
                    node.render_status = "stale"
                self._version_aside(target)
            already_recorded = bool(
                node is not None
                and node.media_artifact_id == target_rel
                and node.render_status == "complete"
            )
            if target.exists() or already_recorded:
                outcome.skipped = target_rel
            else:
                panel_frame_ids = page_panel_frame_ids(graph, page)
                if not panel_frame_ids:
                    outcome.failure = (
                        f"page:{page.page_id}",
                        "page declares no panels",
                    )
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="missing_panels",
                    )
                    return outcome
                # A page is drawn in one call from its own panel prose plus the
                # entity references, so panels are no longer rendered first. A
                # project carrying frame renders from an earlier run still
                # ships them as panel artwork — they only help — but their
                # absence is the normal case, not a failure.
                frame_refs = [
                    self.project_dir / frames[frame_id].image_artifact_id
                    for frame_id in panel_frame_ids
                    if frame_id in frames and frames[frame_id].image_artifact_id
                ]
                frame_refs = [item for item in frame_refs if item.exists()]
                references = [
                    *frame_refs,
                    *self._page_reuse_images(graph, page),
                    *self._page_cast_references(graph, panel_frame_ids),
                    *self._page_setting_references(graph, panel_frame_ids),
                ]
                # One handler per call, not one shared across the fan-out —
                # the reference lane concurrency is built the same way.
                handler = self._handler("frame")
                try:
                    async with handler:
                        # No style lead here on purpose: `_page_prompt` already
                        # carries it, placed directly after COMIC_PAGE_LEAD so
                        # the two read as one directive. A page must open by
                        # asking for a finished comic page — leading with the
                        # style instead displaces that instruction.
                        output = await handler.generate(
                            FrameInput(
                                frame_id=f"{page.page_id}_page",
                                # Panel count is what the page declares, not
                                # how many stray frame renders happened to
                                # exist — the page is authored, not assembled.
                                prompt=self._page_prompt(
                                    graph, page, len(panel_frame_ids)
                                ),
                                reference_images=list(dict.fromkeys(references)),
                                output_dir=self.project_dir,
                                reference_mode="page_panels",
                            )
                        )
                except Exception as exc:  # noqa: BLE001 - isolate one page's failure from the batch
                    outcome.failure = (f"page:{page.page_id}", str(exc))
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="handler_error",
                    )
                    return outcome
                if not output.image_path:
                    outcome.failure = (
                        f"page:{page.page_id}",
                        "provider returned no page image",
                    )
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="empty_output",
                    )
                    return outcome
                self._relocate(Path(output.image_path), target)
                outcome.rendered = target_rel
            if node is None:
                node = page.model_copy(deep=True)
                graph.pages.append(node)
                graph_pages[page.page_id] = node
            node.media_artifact_id = target_rel
            node.render_status = "complete"
            outcome.completed = True
        # Live Studio: each page appears in the strip as it is drawn, the
        # same cadence render_frames uses per still.
        #
        # Without this the whole issue stayed local until the closing
        # _save_graph, so a 30-page render showed "0 of 30 pages drawn" for
        # its entire run and then filled in at once -- with the provider
        # visibly returning images the whole time. ComicPageStrip already
        # paints per page off `media_artifact_id`; nothing was reaching it.
        #
        # Awaited under the publish gate rather than fired and forgotten:
        # concurrent pages would otherwise have several whole-graph uploads
        # in the air at once, and the loser of that race publishes a graph
        # missing the stamps the winner had already written.
        async with self._page_publish_gate():
            await self._flush_live_media(target_rel)
        progress.finish(
            kind="page",
            item_id=page.page_id,
            status="succeeded",
            path=target_rel,
        )
        return outcome

    # ── clips (Phase 5 plan execution) ──────────────────────────────────

    def _clip_dialogue_script(
        self, graph: NarrativeGraphV5, beat: Any, dialogue: dict[str, Any]
    ) -> str:
        """Everything this beat says, as ``Speaker: line`` rows in shot order.

        A clip is where dialogue is actually *performed*, so unlike a frame
        still it gets the whole script — the words, who says them, and in what
        order. Two things downstream depend on the shape, not just the content:

        * ``whisper_check.quote_dialogue_for_video_request`` reads the prompt
          line by line and quotes the spoken half of each ``Speaker: line`` row,
          so the provider is told what to say and who says it.
        * ``whisper_check.dialogue_speaker_from_text`` recovers the speakers from
          those same labels, and the dialogue-completion pass uses them to name
          the character in an extension clip.

        This was ``" ".join(...)`` over the line texts: no labels and no line
        breaks, so a beat's whole exchange arrived as one run-on quoted blob
        with every attribution gone. Grok was asked to lip-sync a paragraph with
        no idea which mouth it belonged to, and the extension pass could not
        name a speaker because there was none left to find.

        Frame order first: the frames carry the line-to-shot binding, so a beat
        whose lines were placed on its shots is delivered in the order the
        pictures show them. The beat rollup is the fallback and also the mop-up
        — a line no frame claimed still has to be spoken.
        """
        rows: list[str] = []
        seen: set[str] = set()

        def _add(dialogue_id: str) -> None:
            line = dialogue.get(dialogue_id)
            if line is None or not line.text.strip():
                return
            # The record id is the identity — two characters the graph never
            # matched can say the same short words, and keying those on
            # speaker+text drops the second from the script the provider is
            # asked to perform.
            if line.dialogue_id in seen:
                return
            seen.add(line.dialogue_id)
            speaker = next(
                (
                    item.name
                    for item in graph.cast
                    if item.cast_id == line.speaker_id and item.name
                ),
                # Whatever the vendor called them, before the bare id: the
                # extension pass reads these labels back to name a character,
                # and "cast_17" is not a name anyone says.
                str(getattr(line, "speaker_name", "") or "") or line.speaker_id,
            )
            # Unlabelled rather than labelled with a blank: the quoting pass
            # falls back to quoting the whole row, which is right for a line
            # whose speaker the graph never resolved.
            rows.append(f"{speaker}: {line.text}" if speaker else line.text)

        for frame in graph.frames:
            if frame.beat_id != beat.beat_id:
                continue
            for dialogue_id in frame.dialogue_ids:
                _add(dialogue_id)
        for dialogue_id in beat.dialogue_ids:
            _add(dialogue_id)
        return "\n".join(rows)

    async def _complete_clip_dialogue(
        self,
        report: MediaRenderReport,
        clip_plan: Any,
        hero_frame_id: str,
        clip_path: Path,
        dialogue_text: str,
    ) -> Any | None:
        """Run the northstar "whisper check dialogue" pass over a fresh clip.

        A video file may remain reviewable when dialogue verification is down,
        but it cannot be called complete. The merged take replaces a verified
        short clip at its canonical path so every downstream reader (export
        order, content hash, Studio) needs no new path rule; the pre-splice
        render survives as a versioned sibling.
        """
        if not dialogue_text.strip():
            return None
        from pipeline.ensemble.clip_dialogue import ClipDialogueOutcome, complete_clip_dialogue

        try:
            # Blocking work (ffmpeg, whisper, video extend) off the event loop.
            outcome = await asyncio.to_thread(
                complete_clip_dialogue,
                hero_frame_id,
                clip_path,
                dialogue_text,
                project_dir=self.project_dir,
                motion_prompt=clip_plan.prompt,
                clip_seconds=float(clip_plan.duration_seconds),
            )
        except Exception as exc:  # noqa: BLE001 - preserve the media and expose review state
            report.notes.append(
                f"clip:{clip_plan.beat_id} dialogue check failed ({type(exc).__name__}: {exc})"
            )
            outcome = ClipDialogueOutcome("failed", clip_path, detail=str(exc))
        if outcome.status in {"failed", "incomplete", "unverified"}:
            label = {
                "failed": "dialogue check failed",
                "incomplete": "dialogue remains incomplete",
                "unverified": "dialogue is unverified",
            }[outcome.status]
            report.notes.append(
                f"clip:{clip_plan.beat_id} {label}: {outcome.detail or 'see transcript audit'}"
            )
            if outcome.status != "unverified":
                report.fail(
                    f"clip:{clip_plan.beat_id}",
                    f"{label}: {outcome.detail or 'see transcript audit'}",
                )
            return outcome
        if not outcome.extended:
            return outcome
        self._version_aside(clip_path)
        self._relocate(outcome.video_path, clip_path)
        report.notes.append(
            f"clip:{clip_plan.beat_id} dialogue completed over "
            f"{outcome.segments} extension segment(s)"
        )
        return outcome

    def _ensure_storyatom_video_prompts(self) -> None:
        """Run SA wave 9 only when producing clips — never during frame stage 4.

        Story Atom's ``video_prompt_agent`` patches ``video_`` leaves for the
        clip renderer. Comic primary scope skips (empty wave list). Failures
        raise so spend does not proceed without authored motion prompts when
        the vendor was supposed to supply them.
        """
        from pipeline.project_runtime_config import story_engine_from_config
        from pipeline.storyatom.adapter import (
            StoryAtomStageError,
            run_stage_video,
            sandbox_root,
            storyatom_project_id,
        )

        config = getattr(self, "config", None) or {}
        if story_engine_from_config(config) != "storyatom":
            return
        project_id = storyatom_project_id(self.project_dir, config)
        sandbox_dir = sandbox_root(self.project_dir) / project_id
        if not sandbox_dir.is_dir():
            return
        try:
            result = run_stage_video(self.project_dir)
        except StoryAtomStageError:
            # No stage-4 sandbox yet — clip path may still use graph prompts.
            return
        if not result.ok:
            raise MediaRuntimeError(
                "Story Atom wave 9 (video_prompt) failed before clip render: "
                f"{result.stderr_tail or result.stdout_tail or 'unknown error'}"
            )

    def _load_storyatom_video_prompt_docs(self) -> list[Any]:
        """Load wave-9 export from the project sandbox (relative paths only)."""
        from pipeline.project_runtime_config import story_engine_from_config
        from pipeline.storyatom.adapter import sandbox_root, storyatom_project_id
        from pipeline.storyatom.sa_video_prompt import (
            docs_from_export,
            load_sa_video_prompt_export,
        )

        config = getattr(self, "config", None) or {}
        if story_engine_from_config(config) != "storyatom":
            return []
        project_id = storyatom_project_id(self.project_dir, config)
        sandbox_dir = sandbox_root(self.project_dir) / project_id
        if not sandbox_dir.is_dir():
            return []
        scope = None
        try:
            from pipeline.storyatom.adapter import project_scope

            scope = project_scope(self.project_dir, config)
        except Exception:  # noqa: BLE001
            scope = None
        export = load_sa_video_prompt_export(sandbox_dir, scope=scope)
        return docs_from_export(export)

    def _storyatom_pack_clip_plans(
        self, graph: NarrativeGraphV5
    ) -> list[Any] | None:
        """Build ClipRenderPlans from continuous frame packs (Grok ≤10s).

        Loads SA wave-9 ``video_prompts.json`` from the project sandbox when
        present so as-sent prompts carry event + motion (and phase sub-stamps)
        and each clip keeps ``source_sa_video_prompt`` for audit.

        Returns None when Story Atom is not the engine or there are no frames,
        so the caller falls back to the beat-scoped phase-5 plan.
        """
        from pipeline.ensemble.media_plan import ClipRenderPlan
        from pipeline.project_runtime_config import story_engine_from_config
        from pipeline.video_clip_plan import pack_frames_into_clips

        config = getattr(self, "config", None) or {}
        if story_engine_from_config(config) != "storyatom":
            return None
        if not graph.frames:
            return None
        sa_docs = self._load_storyatom_video_prompt_docs()
        nodes = pack_frames_into_clips(graph, sa_docs=sa_docs or None)
        if not nodes:
            return None
        # Persist the planned nodes (pending) so dirty keys and Studio see ids.
        pending = [
            node.model_copy(
                update={
                    "status": "pending",
                    "video_artifact_id": "",
                }
            )
            for node in nodes
        ]
        # Keep completed clips that aren't being re-planned this run.
        prior_complete = {
            clip.clip_id: clip
            for clip in graph.video_clips
            if clip.status == "complete" and clip.video_artifact_id
        }
        merged: list[VideoClipNode] = []
        seen: set[str] = set()
        for node in pending:
            if node.clip_id in prior_complete and not any(
                fid for fid in node.frame_ids  # always refresh plan text
            ):
                pass
            merged.append(node)
            seen.add(node.clip_id)
        for clip_id, clip in prior_complete.items():
            if clip_id not in seen:
                merged.append(clip)
        graph.video_clips = merged

        plans: list[ClipRenderPlan] = []
        for node in pending:
            dialogue_bits = [
                str(seg.dialogue_text).strip()
                for seg in node.segments
                if str(seg.dialogue_text or "").strip()
            ]
            plans.append(
                ClipRenderPlan(
                    beat_id=str(node.beat_id or ""),
                    mode=(
                        "multi_frame_cuts"
                        if node.continuous_pack
                        else "per_frame_fallback"
                    ),
                    frame_ids=tuple(node.frame_ids or [node.hero_frame_id]),
                    reference_images=tuple(node.reference_artifact_ids or ()),
                    prompt=str(node.video_prompt or ""),
                    duration_seconds=float(node.duration_seconds or 2.0),
                    clip_id=str(node.clip_id or ""),
                    dialogue_text="\n".join(dialogue_bits),
                )
            )
        return plans

    def _clip_packages_expected_but_absent(self) -> str | None:
        """Why the legacy clip planner must not run, or ``None`` to allow it.

        A cut is Story Atom's to shape. ``clip_id`` is the ship unit,
        ``frames_consumed`` is a LIST, and ``sequence`` is the order — so how
        many clips exist, which frames each carries, and what follows what are
        all authored upstream. Morpheus materialises that; it does not decide
        it.

        The legacy planner decides it: one plan per beat, degraded to
        ``mode="per_frame_fallback"`` whenever multi-frame R2V is unverified
        (media_plan.build_phase5_plan). On a Story Atom project that silently
        substitutes a one-clip-per-frame cut and bills for it — live `Brandon`
        2026-08-17 rendered 30 "clips" for 30 frames, every one keyed by a
        frame id, holding 823 credits to do it.

        The boundary is the HANDOFF, not merely "is this Story Atom". A
        canonical project with no handoff at all has no packaged cut to
        contradict, and there a prompted frame genuinely IS a clip -- that is
        the authored v1.5 model, and `gate_facts()["expected_clip_count"]`
        counts it the same way. Refusing those would block a supported path
        (see tests/test_storyatom_native_runtime.py::
        test_partial_canonical_clips_advance_to_video_generation_but_not_review).

        So: once Story Atom has written a handoff, the packages own the cut and
        a missing clip set is a failure of waves 9-11 -- the answer is to run
        them, never to substitute a different cut.
        """
        try:
            from pipeline.storyatom.packages import PackageRegistry, packages_available

            if not packages_available(self.project_dir):
                return None
            registry = PackageRegistry.load(self.project_dir)
            if registry.clips_in_order():
                return None
            authored = sum(1 for _ in registry.iter_records())
        except Exception:  # noqa: BLE001 - an unreadable registry is not a verdict
            return None

        return (
            "Story Atom has authored no clip packages for this cut "
            f"({authored} package(s) of other kinds are present). `clip_id` is "
            "the unit a cut is built from and `sequence` is its order, so "
            "Morpheus cannot decide how many clips there are or what follows "
            "what. Re-run video generation so waves 9-11 author the clip "
            "packages; a per-frame stand-in is not the same cut."
        )

    async def render_clips(
        self,
        *,
        multi_frame_r2v_verified: bool = False,
        dirty_only: bool = False,
        only: Collection[str] | None = None,
    ) -> MediaRenderReport:
        await self._recover_package_dependencies({"clip"}, only=only)
        packaged = await self._render_packages(
            "video_generation",
            ["clip"],
            force=bool(dirty_only or only),
            only=only,
        )
        if packaged is not None:
            self._launch_project_cover_after_references()
            return packaged
        # Live Story Atom jobs often have a generation handoff with no clip
        # packages yet. They take this fallback and would otherwise skip the
        # poster that package-native references also used to skip.
        self._launch_project_cover_after_references()

        # ...but a handoff that exists and carries NO clip packages is a
        # different animal, and it must not reach the legacy planner.
        #
        # `clip_id` is the v2 ship unit and a clip may consume several frames
        # (`frames_consumed`), so Story Atom decides how many clips a cut has.
        # The legacy planner decides for itself: one plan per beat, degraded to
        # `per_frame_fallback` whenever multi-frame R2V is unverified (see
        # media_plan.build_phase5_plan). On a v2 project that silently invents a
        # one-clip-per-frame cut and bills for it -- live `Brandon` 2026-08-17
        # rendered 30 "clips" for 30 frames, every one keyed by a frame id, and
        # held 823 credits to do it.
        #
        # If waves 9-11 packaged the cut, use it. If they packaged everything
        # else and no clips, that is a failure of the video authoring waves and
        # it should say so, not be papered over with a different cut. Projects
        # with no handoff at all predate packages and keep the old path.
        blocked = self._clip_packages_expected_but_absent()
        if blocked is not None:
            report = MediaRenderReport(operation="video_generation")
            report.fail("clips", blocked)
            report.notes.append(blocked)
            LOGGER.error("clip_packages_absent project_dir=%s detail=%s", self.project_dir, blocked)
            return report
        refused = self._refuse_retired_v5_planner("video_generation")
        if refused is not None:
            return refused

        report = MediaRenderReport(operation="video_generation")
        # Wave 9 only fires on produce / video clips — not frame_generation.
        self._ensure_storyatom_video_prompts()

        # Removed for the same reason as the frame branch above: Story Atom is
        # text-only and renders nothing, and this path called the video provider
        # before `_check_spend` further down — no plan, no authorization, no
        # hold. Clip motion, its style prefix and its artifact state are
        # Morpheus-side concerns and stay on the priced path.
        graph = self._graph()
        # A dirty hero frame also invalidates its beat's clip even before the
        # frame->clip downstream record lands (safety union per the edit tree).
        dirty_frames = dirty_targets(graph, "frame") if dirty_only else {}
        dirty_clips: dict[str, Any] = {}
        degrade = False
        if dirty_only and dirty_frames:
            dirty_clips = dirty_targets(graph, "clip")
        elif dirty_only:
            dirty_clips, degrade = self._resolve_dirty_scope(
                report,
                graph,
                operation="clips",
                kind="clip",
                dirty_only=True,
                only=only,
            )
        # A targeted request names hero frames or `clip_{beat_id}` ids; both
        # tables feed the plan filter below, so both have to be narrowed or the
        # untouched one would re-admit clips the caller did not ask for.
        if dirty_only and only is not None:
            wanted = {str(item) for item in only}
            dirty_frames = {
                node_id: record
                for node_id, record in dirty_frames.items()
                if node_id in wanted
            }
            dirty_clips = {
                node_id: record
                for node_id, record in dirty_clips.items()
                if node_id in wanted
            }
            degrade = False
        scoped = dirty_only and not degrade
        if scoped and not dirty_clips and not dirty_frames:
            return report
        # Prefer continuous-pack plans for Story Atom (timed prompts, ≤10s).
        packed = self._storyatom_pack_clip_plans(graph)
        if packed is not None:
            clip_plans = list(packed)
            report.notes.append(
                f"storyatom continuous clip pack: {len(clip_plans)} Grok-sized unit(s)"
            )
        else:
            plan = self._phase5_render_plan(
                multi_frame_r2v_verified=multi_frame_r2v_verified,
            )
            clip_plans = list(plan.clips)
        if scoped:
            clip_plans = [
                item
                for item in clip_plans
                if (item.clip_id and item.clip_id in dirty_clips)
                or f"clip_{item.beat_id}" in dirty_clips
                or any(fid in dirty_frames for fid in item.frame_ids)
            ]
            if not clip_plans:
                report.notes.append(
                    "dirty_only: no planned clips match the dirty clip/frame records"
                )
                return report
        # Scope mixes with no video deliverable (comic-only) render no clips,
        # so they must not demand — or persist — a clip spend plan.
        if clip_plans:
            self._check_spend(
                "clips",
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                only=[
                    (item.clip_id or item.beat_id) for item in clip_plans
                ]
                if scoped
                else None,
            )
        report.expected = [
            f"clip:{(item.clip_id or item.beat_id)}" for item in clip_plans
        ]
        dialogue = {item.dialogue_id: item for item in graph.dialogue}
        beats = {beat.beat_id: beat for beat in graph.beats}
        existing_clips = {clip.clip_id: clip for clip in graph.video_clips}
        progress = _RenderProgress(6, "clips", "Rendering video clips", len(clip_plans))
        resolved: list[tuple[str, str]] = []
        for clip_plan in clip_plans:
            dialogue_outcome: Any | None = None
            plan_key = str(clip_plan.clip_id or clip_plan.beat_id or "")
            progress.start(kind="clip", item_id=plan_key, action="generate")
            beat = beats.get(clip_plan.beat_id) if clip_plan.beat_id else None
            if not clip_plan.frame_ids:
                report.fail(f"clip:{plan_key}", "no curated frames")
                progress.finish(
                    kind="clip",
                    item_id=plan_key,
                    status="failed",
                    error_type="no_frames",
                )
                continue
            # Continuous packs may span beats; only require beat when present.
            if clip_plan.beat_id and beat is None and packed is None:
                report.fail(f"clip:{plan_key}", "no curated frames")
                progress.finish(
                    kind="clip",
                    item_id=plan_key,
                    status="failed",
                    error_type="no_frames",
                )
                continue
            hero_frame_id = clip_plan.frame_ids[0]
            frame_image = self.project_dir / f"frames/composed/{hero_frame_id}_gen.png"
            if not frame_image.exists():
                report.fail(f"clip:{plan_key}", "hero frame is missing")
                progress.finish(
                    kind="clip",
                    item_id=plan_key,
                    status="failed",
                    error_type="hero_frame_missing",
                )
                continue
            clip_id = str(clip_plan.clip_id or f"clip_{clip_plan.beat_id}" or f"clip_{hero_frame_id}")
            target_rel = f"video/clips/{hero_frame_id}.mp4"
            beat_complete = bool(beat and beat.clip.status == "complete")
            if scoped or degrade:
                # Dirty clip (or a degrade run consuming a legacy row that
                # declared every clip stale): reset the recorded status and
                # version the old asset aside so the skip guard below cannot
                # shortcut it.
                if beat is not None and beat.clip.status == "complete":
                    beat.clip.status = "stale"
                if clip_id in existing_clips and existing_clips[clip_id].status == "complete":
                    existing_clips[clip_id].status = "stale"
                self._version_aside(self.project_dir / target_rel)
                beat_complete = False
            node_complete = (
                clip_id in existing_clips
                and existing_clips[clip_id].status == "complete"
                and bool(existing_clips[clip_id].video_artifact_id)
            )
            if (
                beat_complete or node_complete or (self.project_dir / target_rel).exists()
            ) and not (scoped or degrade):
                report.skipped.append(target_rel)
            else:
                if str(getattr(clip_plan, "dialogue_text", "") or "").strip():
                    dialogue_text = str(clip_plan.dialogue_text).strip()
                elif beat is not None:
                    dialogue_text = self._clip_dialogue_script(graph, beat, dialogue)
                else:
                    dialogue_text = ""
                references = [
                    self.project_dir / item
                    for item in clip_plan.reference_images
                    if (self.project_dir / item).exists()
                ]
                # Motion prompt is the timed multi-window body for packed clips.
                motion_prompt = str(clip_plan.prompt or "").strip()
                # media_style_prefix must lead every media generation — including
                # video motion prompts. Idempotent when the plan already leads.
                _, style_prefix = self._style()
                motion_prompt = lead_with_media_style_prefix(motion_prompt, style_prefix)
                # Request duration = VideoClipNode / pack plan duration (1–10s).
                # Prefer the node on the graph when present so ship length and
                # xAI ``duration`` stay one number.
                from pipeline.video_clip_plan import video_request_duration_seconds

                node_for_duration = existing_clips.get(clip_id)
                planned_seconds = (
                    float(node_for_duration.duration_seconds)
                    if node_for_duration is not None
                    and float(node_for_duration.duration_seconds or 0) > 0
                    else float(clip_plan.duration_seconds or 0)
                )
                request_duration = video_request_duration_seconds(planned_seconds)
                handler = self._handler("video_clip")
                async with handler:
                    output = await handler.generate(
                        VideoClipInput(
                            frame_id=hero_frame_id,
                            dialogue_text=dialogue_text,
                            motion_prompt=motion_prompt,
                            frame_image_path=frame_image,
                            reference_images=references,
                            # Parity with the legacy phase6 CLI
                            # (--prompt-sheet-video-text): the handler slims
                            # these sections out of the text prompt assuming
                            # they ship in the reserved final r2v slot, so
                            # they must ride the sheet or they are lost.
                            prompt_sheet_video_text=video_prompt_sheet_overflow(
                                motion_prompt
                            ),
                            # Grok Imagine 1.5 body field ``duration`` (seconds).
                            suggested_duration=request_duration,
                            output_dir=self.project_dir,
                        )
                    )
                if not output.video_path:
                    report.fail(f"clip:{plan_key}", "provider returned no video")
                    progress.finish(
                        kind="clip",
                        item_id=plan_key,
                        status="failed",
                        error_type="empty_output",
                    )
                    continue
                report.rendered.append(self._rel(Path(output.video_path)))
                if beat is not None:
                    dialogue_outcome = await self._complete_clip_dialogue(
                        report,
                        clip_plan,
                        hero_frame_id,
                        Path(output.video_path),
                        dialogue_text,
                    )
            dialogue_status = "complete"
            if dialogue_outcome is not None:
                # Graph-v5's retired status enum has no dialogue-review state.
                # Preserve its valid shape while refusing the false `complete`;
                # the report/transcript audit carries the precise reason.
                dialogue_status = (
                    "failed"
                    if str(dialogue_outcome.status) in {"incomplete", "unverified", "failed"}
                    else "complete"
                )
            if beat is not None:
                beat.timeline_slot.clip_id = clip_id
                beat.clip.asset_ref = target_rel
                beat.clip.status = dialogue_status
            artifact_hash = (
                file_hash(self.project_dir / target_rel)
                if (self.project_dir / target_rel).is_file()
                else ""
            )
            if clip_id not in existing_clips:
                graph.video_clips.append(
                    _v5_models().VideoClipNode(
                        clip_id=clip_id,
                        beat_id=str(clip_plan.beat_id or ""),
                        hero_frame_id=hero_frame_id,
                        frame_ids=list(clip_plan.frame_ids),
                        duration_seconds=float(clip_plan.duration_seconds or 0.0),
                        continuous_pack=len(clip_plan.frame_ids) > 1,
                        reference_artifact_ids=list(clip_plan.reference_images),
                        video_prompt=str(clip_plan.prompt or ""),
                        video_artifact_id=target_rel,
                        content_hash=artifact_hash,
                        status=dialogue_status,
                    )
                )
                existing_clips[clip_id] = graph.video_clips[-1]
            else:
                node = existing_clips[clip_id]
                node.video_artifact_id = target_rel
                node.content_hash = artifact_hash or node.content_hash
                node.status = dialogue_status
                node.frame_ids = list(clip_plan.frame_ids)
                node.duration_seconds = float(clip_plan.duration_seconds or node.duration_seconds)
                node.continuous_pack = len(clip_plan.frame_ids) > 1
                node.reference_artifact_ids = list(clip_plan.reference_images)
                node.video_prompt = str(clip_plan.prompt or node.video_prompt)
                node.hero_frame_id = hero_frame_id
                if clip_plan.beat_id:
                    node.beat_id = clip_plan.beat_id
            progress.finish(
                kind="clip",
                item_id=plan_key,
                status="succeeded" if dialogue_status == "complete" else "failed",
                path=target_rel,
                error_type=(
                    ""
                    if dialogue_status == "complete"
                    else f"dialogue_{str(dialogue_outcome.status)}"
                ),
            )
            if dialogue_status == "complete":
                report.completed.append(f"clip:{plan_key}")
            if scoped and (
                clip_id in dirty_clips or f"clip_{clip_plan.beat_id}" in dirty_clips
            ):
                resolved.append(("clip", clip_id))
        self._finalize_dirty_ledger(report, graph, resolved)
        self.pipeline._save_graph()
        if degrade and report.complete:
            clear_legacy_rows(self.project_dir, "clips")
        return report

    def _rehydrate_clip_nodes(
        self, graph: NarrativeGraphV5, clip_plans: tuple[Any, ...]
    ) -> None:
        """Restore clip nodes that rendered in an earlier process.

        A Story Atom project never reads ``narrative_graph.v5.json`` back:
        resume treats it as debris and rebuilds an empty in-memory holder
        (``runner._memory_scaffold_from_config``). ``graph.video_clips`` is
        therefore ``[]`` in every fresh process, and export always runs in one
        because it is its own queue job. Export read only that holder, so it
        reported *every* clip missing on a film whose ten clips had all
        rendered and were sitting in production_state marked complete.

        render_clips already survives this -- its skip guard falls back to the
        file on disk -- which is why clips are not re-rendered but cannot be
        assembled. Rebuilding the nodes rather than routing around them keeps
        the graph self-consistent: ``ExportNode`` validates that every id it
        orders exists in ``video_clips``, so a path-only workaround assembles
        the cut and then dies in ``_save_graph``.

        production_state is the store that actually persists for these
        projects. Its status is still honoured, so a clip held back by dialogue
        review stays out of the deliverable instead of being spliced in
        silently on the strength of an mp4 existing.
        """
        known = {clip.clip_id for clip in graph.video_clips}
        wanted = {
            f"clip_{item.beat_id}": item
            for item in clip_plans
            if str(getattr(item, "beat_id", "") or "").strip()
        }
        if not wanted or wanted.keys() <= known:
            return
        # Read production_state directly rather than through StoryAtomGraph.
        # That handle's `ready` gates on a *sandbox* holding the narrative
        # graph, which an export process does not have -- production_state is
        # loaded unconditionally and is the only thing needed here. Gating on
        # `ready` made this silently skip on the live film and export failed
        # again with the same ten clips.
        try:
            from pipeline.storyatom.production_state import (
                durable_artifact_exists,
                get_artifact,
                load_production_state,
            )

            state = load_production_state(self.project_dir)
        except Exception:  # noqa: BLE001 - absence just leaves the holder as-is
            LOGGER.warning("export_production_state_unavailable", exc_info=True)
            return
        if not isinstance(state, dict) or not state.get("artifacts"):
            return

        restored: list[str] = []
        for clip_id, item in wanted.items():
            if clip_id in known:
                continue
            row = get_artifact(state, clip_id)
            if str(row.get("status") or "").strip().lower() != "complete":
                continue
            rel = str(row.get("video_artifact_id") or "").strip()
            if not rel:
                continue
            # Local absence is not proof of absence: the worker may not have
            # pulled the object yet, and export resolves it through storage.
            if not durable_artifact_exists(
                self.project_dir, row, rel=rel, field="video_artifact_id"
            ):
                continue
            frame_ids = list(getattr(item, "frame_ids", ()) or ())
            graph.video_clips.append(
                _v5_models().VideoClipNode(
                    clip_id=clip_id,
                    beat_id=str(item.beat_id or ""),
                    hero_frame_id=frame_ids[0] if frame_ids else "",
                    frame_ids=frame_ids,
                    duration_seconds=float(getattr(item, "duration_seconds", 0.0) or 0.0),
                    continuous_pack=len(frame_ids) > 1,
                    video_artifact_id=rel,
                    content_hash=str(row.get("content_hash") or ""),
                    status="complete",
                )
            )
            restored.append(clip_id)
        if restored:
            LOGGER.info(
                "export_rehydrated_clip_nodes count=%d from=production_state",
                len(restored),
            )

    async def render_export(self, *, multi_frame_r2v_verified: bool = False) -> MediaRenderReport:
        """Assemble the authoritative Stage 6 deliverables per active scope:
        film/short-story/trailer MP4s in authored order plus the comic pages
        zip + PDF."""
        from pipeline.ensemble.export_runtime import (
            ExportRuntimeError,
            export_ordered_clips,
        )

        report = MediaRenderReport(operation="final_export")
        graph = self._graph()
        scopes = self._active_scopes()
        # The exportable deliverables come from the active scope list, not the
        # scalar primary: a comic-primary project with film or trailer active
        # still ships that video deliverable alongside the comic outputs.
        export_scope = next(
            (item for item in ("film", "short_story", "trailer") if item in scopes),
            None,
        )
        comic_pass = "comic" in scopes
        if export_scope is None and not comic_pass:
            report.fail(
                "export:final",
                f"scopes {list(scopes)!r} have no exportable deliverable available in the beta",
            )
            return report
        plan = self._phase5_render_plan(
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        # A film-led export additionally assembles the authored trailer
        # selection when trailer is active; a trailer-led export already
        # renders the cut as plan.clips.
        trailer_pass = export_scope is not None and export_scope != "trailer" and "trailer" in scopes
        report.expected = (
            (["export:final"] if export_scope is not None else [])
            + (["export:trailer"] if trailer_pass else [])
            + (["export:comic"] if comic_pass else [])
        )
        self._rehydrate_clip_nodes(graph, (*plan.clips, *plan.trailer_clips))
        clips = {item.clip_id: item for item in graph.video_clips}
        graph_dirty = False

        def export_pass(scope: str, clip_plans: tuple[Any, ...], item_key: str, variant: str) -> bool:
            nonlocal graph_dirty
            export_id = f"export_{scope}"
            ordered_clip_ids = [f"clip_{item.beat_id}" for item in clip_plans]
            missing = [
                clip_id
                for clip_id in ordered_clip_ids
                if clip_id not in clips
                or clips[clip_id].status != "complete"
                or not clips[clip_id].video_artifact_id
            ]
            if missing:
                report.fail(item_key, "missing complete clips: " + ", ".join(missing))
                return False
            paths = [self.project_dir / clips[clip_id].video_artifact_id for clip_id in ordered_clip_ids]
            try:
                result = export_ordered_clips(
                    self.project_dir,
                    project_id=graph.project.project_id,
                    ordered_clip_paths=paths,
                    variant=variant,
                )
            except ExportRuntimeError as exc:
                graph.exports = [item for item in graph.exports if item.export_id != export_id]
                graph.exports.append(
                    _v5_models().ExportNode(
                        export_id=export_id,
                        scope=scope,
                        ordered_clip_ids=ordered_clip_ids,
                        status="failed",
                        error=str(exc)[:1000],
                    )
                )
                graph_dirty = True
                report.fail(item_key, str(exc))
                return False
            graph.exports = [item for item in graph.exports if item.export_id != export_id]
            graph.exports.append(
                _v5_models().ExportNode(
                    export_id=export_id,
                    scope=scope,
                    ordered_clip_ids=ordered_clip_ids,
                    artifact_id=result.artifact_id,
                    content_hash=result.content_hash,
                    size_bytes=result.size_bytes,
                    duration_seconds=result.duration_seconds,
                    video_codec=result.video_codec,
                    audio_codec=result.audio_codec,
                    resolution=result.resolution,
                    status="complete",
                )
            )
            graph_dirty = True
            report.completed.append(item_key)
            return True

        if export_scope is not None:
            primary_ok = export_pass(export_scope, plan.clips, "export:final", "final")
            if trailer_pass and primary_ok:
                if not plan.trailer_clips:
                    report.fail(
                        "export:trailer",
                        "trailer scope is active but the trailer_cut selected no clips",
                    )
                else:
                    # The trailer reuses clips the film pass already rendered — a
                    # second assembly, never additional provider spend.
                    export_pass("trailer", plan.trailer_clips, "export:trailer", "trailer")
        if comic_pass:
            # Independent deliverable: a failed video pass must not hide the
            # comic outputs and vice versa.
            graph_dirty = await self._export_comic(graph, report, scopes) or graph_dirty
        if graph_dirty:
            self._finalize_dirty_ledger(report, graph, [])
            self.pipeline._save_graph()
        return report

    async def _export_comic(
        self,
        graph: NarrativeGraphV5,
        report: MediaRenderReport,
        scopes: tuple[str, ...],
    ) -> bool:
        """Assemble the comic deliverables (pages zip + PDF) from rendered pages.

        Local assembly only — no provider spend. Returns whether the graph's
        export nodes changed. Fails loudly on any unrendered content page.
        """
        from pipeline.export_archives import (
            ExportArchiveError,
            assemble_comic_pages_zip,
            write_comic_pdf,
            zip_safe_name,
        )

        item_key = "export:comic"
        export_id = "export_comic"
        pages = comic_page_render_set(graph, scopes=scopes)
        if not pages:
            report.fail(
                item_key,
                "comic scope is active but no pages with panels are authored; run the pages render first",
            )
            return False
        missing = [
            page.page_id
            for page in pages
            if page.render_status != "complete"
            or not page.media_artifact_id
            or not (self.project_dir / page.media_artifact_id).is_file()
        ]
        if missing:
            report.fail(item_key, "missing rendered pages: " + ", ".join(missing))
            return False
        rendered_ids = {page.page_id for page in pages}
        empty_page_ids = [
            page.page_id for page in graph.pages if page.page_id not in rendered_ids
        ]
        safe = zip_safe_name(graph.project.project_id, "project")
        export_dir = self.project_dir / "comic" / "export"
        zip_path = export_dir / f"project_{safe}_comic_pages.zip"
        pdf_path = export_dir / f"project_{safe}_comic.pdf"
        graph.exports = [item for item in graph.exports if item.export_id != export_id]
        try:
            await assemble_comic_pages_zip(
                self.project_dir,
                pages,
                zip_path,
                project_id=graph.project.project_id,
                project_name=graph.project.title,
                empty_page_ids=empty_page_ids,
            )
            write_comic_pdf(self.project_dir, pages, pdf_path)
        except ExportArchiveError as exc:
            graph.exports.append(
                _v5_models().ExportNode(
                    export_id=export_id,
                    scope="comic",
                    status="failed",
                    error=str(exc)[:1000],
                )
            )
            report.fail(item_key, str(exc))
            return True
        graph.exports.append(
            _v5_models().ExportNode(
                export_id=export_id,
                scope="comic",
                artifact_id=self._rel(pdf_path),
                content_hash=file_hash(pdf_path),
                size_bytes=pdf_path.stat().st_size,
                status="complete",
            )
        )
        report.rendered.extend([self._rel(zip_path), self._rel(pdf_path)])
        report.completed.append(item_key)
        return True


    # ── Media-style restyle ───────────────────────────────────────────────

    async def restyle_media(self) -> MediaRenderReport:
        """Convert every still to the project's CURRENT media style.

        Runs after the style change has already been written to the graph, so
        ``_style()`` is the target, not the source. Each still is converted in
        place by prunaai/p-image-edit; nothing is re-generated, so composition,
        blocking and identity survive and the graph's artifact pointers stay
        valid without re-stamping.

        Video is not convertible. Instead, every clip fed by a converted frame
        is marked dirty here, and the clip re-render that follows rebuilds it
        from the new frames at the normal video price — the DAG the clips were
        built along (``clip.hero_frame_id``) is the DAG they are rebuilt along.

        The caller is expected to have archived the outgoing media as a branch
        first (``persistence.media_branches.archive_branch``): a failed
        conversion leaves the ORIGINAL file in place, so a partial run is a
        mixed-style project, and the branch is what makes that reversible.
        """
        from persistence.media_branches import (
            classify_media_rel_path,
            iter_media_rel_paths,
        )
        from pipeline.graph.v5.invalidation import plan_dirty
        from pipeline.handlers.models import RestyleImageInput

        report = MediaRenderReport(operation="restyle")
        media_style, style_prefix = self._style()
        if not style_prefix:
            report.fail("restyle", "no resolved media style prefix on the project")
            return report

        stills = [
            rel
            for rel in iter_media_rel_paths(self.project_dir)
            if classify_media_rel_path(rel) == "still"
        ]
        report.expected.extend(stills)
        if not stills:
            report.notes.append("no rendered stills to restyle")
            return report

        graph = self._graph()
        authoring_hash = str(
            getattr(graph, "authoring_hash", "")
            or getattr(graph, "content_hash", "")
            or ""
        ).strip()
        if not authoring_hash:
            raise SpendAuthorizationError(
                "restyle cannot authorize spend without an authored graph fingerprint"
            )
        plan = finalize_spend_plan(
            project_id=str(getattr(graph.project, "project_id", "") or self.project_dir.name),
            stage="restyle",
            authoring_hash=authoring_hash,
            items=tuple(f"restyle:{rel}" for rel in stills),
        )
        persist_spend_plan(self.project_dir, plan)
        if self.require_spend:
            if self.spend_grant is not None:
                authorize_spend_plan(
                    self.project_dir,
                    plan,
                    actor_id=self.spend_grant.actor_id,
                    max_usd=self.spend_grant.max_usd,
                    idempotency_key=self.spend_grant.idempotency_key,
                )
            require_spend_authorization(self.project_dir, plan)

        frame_dir = f"{frame_composed_dir()}/"
        frame_ids_by_rel = {
            f"{frame_dir}{Path(frame_image_path(frame.frame_id)).name}": frame.frame_id
            for frame in self._graph().frames
        }

        async def _restyle_one(rel: str) -> None:
            source = self.project_dir / rel
            # Convert to a sibling first, then swap: an interrupted download
            # over the head would destroy the approved picture and leave the
            # branch as the only copy.
            staged = source.with_name(f"{source.stem}.restyled{source.suffix}")
            async with self._reference_lane_semaphore("restyle"):
                async with self._reference_semaphore():
                    handler = self._handler("restyle_image")
                    async with handler:
                        output = await handler.generate(
                            RestyleImageInput(
                                source_path=source,
                                output_path=staged,
                                media_style_prefix=style_prefix,
                                media_style=media_style,
                                asset_kind=classify_media_rel_path(rel),
                                asset_id=rel,
                            )
                        )
            if not output.success or not output.image_path:
                report.fail(rel, output.error or "restyle failed")
                with suppress(OSError):
                    staged.unlink()
                return
            self._relocate(Path(output.image_path), source)
            report.rendered.append(rel)
            report.completed.append(rel)

        await asyncio.gather(*(_restyle_one(rel) for rel in stills))

        # Clips fed by a frame that actually converted. Frames that FAILED to
        # convert are excluded on purpose: their clip still matches its frame,
        # and marking it dirty would bill a video re-render to reproduce the
        # clip the project already has.
        converted_frame_ids = [
            frame_ids_by_rel[rel] for rel in report.completed if rel in frame_ids_by_rel
        ]
        if converted_frame_ids:
            graph = self._graph()
            known_clip_ids = {clip.clip_id for clip in graph.video_clips}
            clip_records = []
            seen: set[str] = set()
            for frame_id in converted_frame_ids:
                for record in plan_dirty(
                    graph,
                    kind="frame",
                    target_id=frame_id,
                    reason=f"media style changed to {media_style}",
                ):
                    # ONLY clip records. The cascade also names the frame
                    # itself and any page it sits on, and both of those were
                    # just converted — carrying them would queue a full-price
                    # re-render of the images this operation exists to avoid
                    # re-rendering. And validate against the graph before
                    # marking: an id no clip owns bills a render for nothing.
                    if record.kind != "clip":
                        continue
                    if record.target_id not in known_clip_ids:
                        continue
                    if record.target_id in seen:
                        continue
                    seen.add(record.target_id)
                    clip_records.append(record)
            if clip_records:
                merged = {(item.kind, item.target_id): item for item in graph.dirty}
                merged.update({(item.kind, item.target_id): item for item in clip_records})
                graph.dirty = list(merged.values())
                report.notes.append(
                    f"{len(clip_records)} clip(s) marked for re-render from the "
                    "restyled frames"
                )

        self._publish_live_media(*report.rendered)
        return report


RENDER_OPERATIONS = ("references", "frames", "clips", "pages", "export", "restyle")


def run_render_operation(pipeline: Any, operation: str, **kwargs: Any) -> MediaRenderReport:
    """Synchronous entry point used by the ensemble CLI/worker bridge."""
    runtime = EnsembleMediaRuntime(pipeline, spend_grant=kwargs.get("spend_grant"))
    # Opt-in dirty scoping: never the default, so a full
    # renders (and its stage-check/agent-call assertions) are untouched.
    dirty_only = bool(kwargs.get("dirty_only", False))
    # Explicit node ids the caller will pay for. Only meaningful alongside
    # dirty_only — the ceiling narrows the dirty ledger, it does not select
    # out of a full render.
    only = kwargs.get("only")
    if only is not None:
        only = [str(item) for item in only]
    if operation == "references":
        return asyncio.run(runtime.render_references(dirty_only=dirty_only, only=only))
    if operation == "frames":
        return asyncio.run(runtime.render_frames(dirty_only=dirty_only, only=only))
    if operation == "pages":
        return asyncio.run(runtime.render_pages(dirty_only=dirty_only, only=only))
    if operation == "clips":
        return asyncio.run(
            runtime.render_clips(
                multi_frame_r2v_verified=bool(kwargs.get("multi_frame_r2v_verified", False)),
                dirty_only=dirty_only,
                only=only,
            )
        )
    if operation == "export":
        # Export has no dirty scope: it recomputes from clip status and fails
        # loudly on missing complete clips when an upstream record is unresolved.
        return asyncio.run(
            runtime.render_export(
                multi_frame_r2v_verified=bool(kwargs.get("multi_frame_r2v_verified", False))
            )
        )
    if operation == "restyle":
        # Not a render: converts media that already exists to the project's
        # current media style, and marks the clips that must be re-rendered
        # from the converted frames.
        return asyncio.run(runtime.restyle_media())
    raise MediaRuntimeError(f"unknown render operation: {operation}")


__all__ = [
    "EnsembleMediaRuntime",
    "MediaRenderReport",
    "MediaRuntimeError",
    "RENDER_OPERATIONS",
    "SpendGrant",
    "run_render_operation",
]
