"""Direct graph-v5 implementation of the Morpheus Wire v0.2.1 pipeline.

This module owns M0-M6 orchestration.  It does not call the legacy map/cognition
pipeline or adapt a v3/v4 graph.  Named agents author typed facts; state
continuity, SpatialLang compilation, cameras, annotations, and invalidation are
mechanical boundaries.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

from pipeline.ensemble.continuity import ContinuityIssue, apply_state_continuity
from pipeline.ensemble.contracts import (
    ContractModel,
    BeatAgentOutput,
    FrameValidatorOutput,
    PageBatchOutput,
    PropAgentOutput,
    SpatialActOutput,
    TargetedRepairOutput,
    TrailerCutOutput,
    schema_for,
    validate_contract,
)
from pipeline.ensemble.media_plan import Phase5Plan, build_phase5_plan, narrative_beat_order
from pipeline.media_style import resolve_media_style_prefix
from core.usage_tracking import activate_usage_context
from observability.api_call_logger import (
    full_pipeline_observability_enabled,
    generation_ledger,
)
from pipeline.ensemble.prompt_stack import (
    ROLE_CONTRACTS,
    PromptStack,
    assemble_prompt_stack,
    prompt_module_hash,
    read_prompt_module,
)
from pipeline.ensemble.spec import (
    GATE_ORDER,
    PIPELINE_ENGINE,
    PIPELINE_SPEC_VERSION,
    pipeline_graph_payload,
)
from pipeline.ensemble.spatial_slices import (
    SpatialSceneActsSlice,
    build_spatial_beat_acts_slice,
    build_spatial_frame_acts_slice,
    build_spatial_scene_acts_slice,
    build_spatial_world_slice,
)
from pipeline.graph.v5.invalidation import REBUILT_KINDS_BY_PHASE, carry_over_dirty
from pipeline.graph.v5.models import (
    ApprovalGate,
    ActFrameRef,
    ActRef,
    BeatNode,
    CameraIntent,
    CameraFrustum,
    CameraPose,
    CastNode,
    DialogueLine,
    EntityState,
    EntityStateBinding,
    EventNode,
    FrameAnnotation,
    FrameNode,
    LocationNode,
    LocationSpatialSpec,
    NarrativeGraphV5,
    NarrativeNode,
    PageNode,
    PerformanceNote,
    ProjectNode,
    PropNode,
    SceneNode,
    SourceDocumentRef,
    SourceSpan,
    SpatialWorldNode,
    StoryNode,
    SubLocationNode,
    TimelineFrameSelection,
    TimelineSlot,
    WorldNode,
    WorldPrinciple,
    stamp_content_hash,
)
from pipeline.project_runtime_config import (
    STORY_ENGINE_STORYATOM,
    SUPPORTED_PROJECT_SCOPES,
    active_project_scopes,
    project_scopes_from_config,
    story_engine_from_config,
)
from pipeline.storyatom.entity_hydrate import hydrate_entities_from_storyatom
from pipeline.storyatom.adapter import (
    StoryAtomEngine,
    StoryAtomError,
    StoryAtomRunResult,
    SubprocessStoryAtomEngine,
    installed_story_atom_ref,
    package_wiki,
    run_stage1,
    run_stage3,
    run_stage4,
    storyatom_authors_pages,
)
from pipeline.storyatom.translate import (
    dialogue_coverage_losses,
    load_dialogue_coverage,
    translate_stage1,
    translate_stage3,
    translate_stage4,
    write_spatial_degraded_report,
)
from pipeline.source_normalization import (
    NormalizedSource,
    is_text_source_document,
    persist_normalized_source,
    read_source_document_text,
)
from pipeline.project_cover import (
    build_project_cover_context,
    build_project_cover_summary,
    ensure_project_cover_art,
    run_project_cover_subprocess,
)
from pipeline.spatial.camera_ensemble import solve_six_camera_ensemble
from pipeline.spatial.location_views import (
    build_descriptive_views,
    build_walkthrough_views,
    select_location_views,
)
from pipeline.spatial.spatiallang.compiler import (
    CompiledSpatialDocument,
    SpatialLangCompileError,
    compile_acts,
    compile_build,
)
from pipeline.spatial.spatiallang.constructs import (
    compile_location_construct,
    persist_compiled_location,
    persist_world_serialization,
    world_hash,
)
from pipeline.spatial.spatiallang.registry import load_registry
from pipeline.spatial.act_frame import act_frame_path
from pipeline.spatial.constructs import SpatialContractError, load_location_construct
from pipeline.spatial.native_provider import (
    render_native_frame_artifacts,
    resolve_graph_v5_frame_scene,
)
from pipeline.llm.xai_client import StructuredOutputValidationError


logger = logging.getLogger(__name__)


def _vendor_context(result: StoryAtomRunResult) -> str:
    """Vendor provenance to prefix a Story Atom stage failure with.

    A wire/vendor version mismatch is otherwise invisible in the failure: the
    wire sends a phase name, the vendor's argparse rejects it with exit 2, and
    the operator sees a truncated `usage:` string with nothing saying which
    Story Atom produced it. Naming the installed commit -- and calling out the
    argparse signature explicitly -- turns that into a one-line diagnosis.
    """
    ref = installed_story_atom_ref() or "unknown"
    prefix = f"story_atom ref {ref}; "
    if result.returncode == 2 and "usage:" in (result.stderr_tail or ""):
        prefix += (
            "the vendor rejected the arguments the wire sent, which means this "
            "image's Story Atom does not know these phases -- check the pin "
            "against Dockerfile STORY_ATOM_REF; "
        )
    return prefix


class StructuredClient(Protocol):
    def generate_json(self, **kwargs: Any) -> dict[str, Any]: ...


def allocate_scene_beat_counts(beat_budget: int | None, scene_count: int) -> list[int]:
    """Distribute beats while guaranteeing every approved scene graph coverage."""

    if beat_budget is None or scene_count <= 0:
        return []
    # The user-facing beat budget is a target, not permission to erase approved
    # scenes from downstream graph slices. Expand a too-small target so every
    # scene owns at least one beat and therefore receives six frame nodes.
    effective_budget = max(beat_budget, scene_count)
    base, remainder = divmod(effective_budget, scene_count)
    return [base + (1 if index < remainder else 0) for index in range(scene_count)]


@dataclass(frozen=True, slots=True)
class AgentCall:
    sequence: int
    role: str
    schema: str
    stack_hash: str
    model: str
    attempt: int = 1
    contract_accepted: bool = True
    downstream_validation: str = "not_recorded"
    output_artifact_path: str = ""
    output_sha256: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_input_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    provider_reported_cost_usd: float | None = None
    cost_source: str = "unavailable"
    response_id: str = ""


@dataclass(frozen=True, slots=True)
class EnsembleRunResult:
    project_dir: str
    graph_path: str
    graph_hash: str
    report_path: str
    artifact_index_path: str
    completed_phases: tuple[int, ...]
    agent_calls: tuple[AgentCall, ...]
    continuity_issues: tuple[ContinuityIssue, ...] = ()
    phase5_blockers: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_dir": self.project_dir,
            "graph_path": self.graph_path,
            "graph_hash": self.graph_hash,
            "report_path": self.report_path,
            "artifact_index_path": self.artifact_index_path,
            "completed_phases": list(self.completed_phases),
            "agent_calls": [asdict(item) for item in self.agent_calls],
            "continuity_issues": [asdict(item) for item in self.continuity_issues],
            "phase5_blockers": list(self.phase5_blockers),
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def spatial_spawn_token(name: str) -> str:
    """Single-token SpatialLang spawn name for a graph cast member.

    SpatialLang statements are whitespace-tokenized, so a cast `name` that
    contains spaces ("Maren Voss") can never appear verbatim in a C spawn or
    an A subject. Every ensemble surface — the Spatial Agent contract, the
    BUILD validator, and the Beat Agent's cast_spawn_map — shares this
    deterministic mapping instead.
    """
    token = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
    if not token:
        raise ValueError(f"cast name has no spawnable token: {name!r}")
    return token


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _declared_text_sources(config: dict[str, Any]) -> list[str]:
    """Declared ``sourceFiles`` narrowed to readable narrative documents.

    ``onboarding_config.json:sourceFiles`` is not a pure text-document list.
    ``core.visual_references.apply_visual_references_to_onboarding`` appends
    every operator-supplied visual-reference image to it, and
    ``web/routes/concept.py`` appends every upload before it checks whether the
    file is an image.  So a project onboarded with reference images declares
    ``.png`` (or ``.heic``, ``.mp4``, ...) entries alongside its story documents.

    Binary declarations normalize to empty text rather than being dropped, so
    they stay in the frozen set exactly as before -- this is only used to answer
    "is there any actual story text here?".
    """
    declared = config.get("sourceFiles") or []
    if not isinstance(declared, list):
        return []
    return [
        # `Path(...).as_posix()` alone does NOT rewrite backslashes on POSIX --
        # there a backslash is an ordinary filename character, so a Windows-style
        # declaration would survive verbatim and never match the pipeline's
        # posix-style source names. Normalize the separator explicitly first,
        # the same way core.visual_references._project_relative_path does.
        Path(str(item).replace("\\", "/")).as_posix()
        for item in declared
        if str(item).strip() and is_text_source_document(str(item).replace("\\", "/"))
    ]


def _migrate_checkpoint_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Lift pre-v0.2.1 graph checkpoints into the six-gate contract."""
    migrated = json.loads(json.dumps(payload))
    project = migrated.setdefault("project", {})
    project["pipeline_engine"] = PIPELINE_ENGINE
    project["pipeline_spec_version"] = PIPELINE_SPEC_VERSION
    gates = [item for item in project.get("gates") or [] if isinstance(item, dict)]
    if not any(item.get("name") == "script" for item in gates):
        references = next((item for item in gates if item.get("name") == "references"), {})
        timeline = next((item for item in gates if item.get("name") == "timeline"), {})
        has_frames = bool(migrated.get("frames"))
        approved = has_frames or timeline.get("status") == "approved"
        script_gate = {
            "name": "script",
            "status": "approved" if approved else "pending",
            "revision": 1,
            "approved_by": "v0.2.1-checkpoint-migration" if approved else "",
            "approved_at": str(timeline.get("approved_at") or "") if approved else "",
            "evidence_hash": str(references.get("evidence_hash") or "") if approved else "",
        }
        timeline_index = next(
            (index for index, item in enumerate(gates) if item.get("name") == "timeline"),
            len(gates),
        )
        gates.insert(timeline_index, script_gate)
        project["gates"] = gates
        if not approved and references.get("status") == "approved":
            project["current_gate"] = "script"
    # Strip transient cloud-first UI pointers that must never enter FrameNode.
    # Readiness heals / asset overlays may stamp these; drop before validate.
    for frame in migrated.get("frames") or []:
        if isinstance(frame, dict):
            frame.pop("storage_object_path", None)
            frame.pop("storage_bucket", None)
            frame.pop("video_storage_object_path", None)
            frame.pop("video_storage_bucket", None)
    return migrated


ROLE_PHASES: dict[str, str] = {
    "world": "phase_1_outline",
    "story": "phase_1_outline",
    "scene": "phase_1_outline",
    "cast": "phase_1_outline",
    "prop": "phase_2_writer",
    "spatial": "phase_2_writer",
    "beat": "phase_3_graph",
    "spatial_act": "phase_3_graph",
    "frame_validator": "phase_4_references",
    "trailer_cut": "phase_5_frames",
    "page_batch": "phase_5_frames",
}


class EnsemblePipeline:
    """Run the v0.2.1 graph-first ensemble against one project directory."""

    def __init__(
        self,
        project_dir: Path | str,
        *,
        client: StructuredClient | None = None,
        model: str = "grok-4.3",
        max_workers: int = 4,
        storyatom_engine: StoryAtomEngine | None = None,
    ) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.client = client
        # True only when a caller handed us a client (unit/injected runs).
        # Live runs start with client=None and lazily construct one in
        # _client(), so "self.client is not None" mid-run does NOT mean the
        # run is deterministic — gate test-only behavior on this flag instead.
        self._client_injected = client is not None
        # Injectable story-atom engine (tests/smoke pass the fixture engine;
        # None defers SubprocessStoryAtomEngine construction until the
        # storyatom story engine is actually selected).
        self.storyatom_engine = storyatom_engine
        self.model = model
        self.max_workers = max(1, min(max_workers, 8))
        self.graph_path = self.project_dir / "graph" / "narrative_graph.v5.json"
        self.source_freeze_path = self.project_dir / "source_files" / "source_freeze.v1.json"
        self.report_path = self.project_dir / "reports" / "ensemble_run.json"
        self.artifact_index_path = self.project_dir / "reports" / "ensemble_artifacts.json"
        self.config: dict[str, Any] = {}
        self.sources: dict[str, NormalizedSource] = {}
        self.graph: NarrativeGraphV5 | None = None
        self.agent_calls: list[AgentCall] = []
        self.completed_phases: list[int] = []
        self.continuity_issues: list[ContinuityIssue] = []
        self.phase5_plan: Phase5Plan | None = None
        self._build_documents: dict[str, CompiledSpatialDocument] = {}
        self._call_lock = Lock()
        self._call_sequence = 0
        self._result_call_sequences: dict[int, int] = {}
        self._evidence_sanitized_count = 0

    def run(
        self,
        *,
        from_phase: int = 0,
        through_phase: int = 5,
        auto_approve: bool = False,
        approval_actor: str = "",
        auto_curate_timeline: bool = True,
        multi_frame_r2v_verified: bool = False,
        confirm_media_spend: bool = False,
        sync_ui_approvals: bool = False,
    ) -> EnsembleRunResult:
        """Run M0 onward.  Phase 5 produces a render plan unless spend is confirmed."""
        if from_phase < 0 or from_phase > 5 or through_phase < from_phase or through_phase > 5:
            raise ValueError("phase range must satisfy 0 <= from_phase <= through_phase <= 5")
        if from_phase == 0:
            self.phase0_freeze_sources()
        else:
            self.load_existing()
        if sync_ui_approvals:
            self.sync_ui_approvals(approval_actor or "frontend-user")
        if from_phase <= 1 <= through_phase:
            self.phase1_outline()
            if auto_approve:
                self.approve_gate("outline", approval_actor or "automatic-validation")
        if from_phase <= 2 <= through_phase:
            self._require_gate("outline")
            self.phase2_entities_and_spatial()
            if auto_approve:
                # The entity rung is the interactive reference-upload park;
                # unattended runs approve straight through it.
                self.approve_gate("entity", approval_actor or "automatic-validation")
                self.approve_gate("references", approval_actor or "automatic-validation")
        if from_phase <= 3 <= through_phase:
            self._require_gate("references")
            self.phase3_beats_and_acts()
            if auto_approve:
                self.approve_gate("script", approval_actor or "automatic-validation")
        if from_phase <= 4 <= through_phase:
            self._require_gate("script")
            self.phase4_frames(
                auto_curate_timeline=auto_curate_timeline,
                run_validator=(
                    str(self.config.get("enableFrameValidator") or "").lower() in {"1", "true", "yes"}
                    or os.getenv("MORPHEUSWIRE_ENABLE_FRAME_VALIDATOR") == "1"
                ),
            )
            if auto_approve:
                self.approve_gate("timeline", approval_actor or "automatic-validation")
        if from_phase <= 5 <= through_phase:
            self._require_gate("timeline")
            self.phase5_scope_plan(
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                confirm_media_spend=confirm_media_spend,
            )
        self._write_report()
        self._write_artifact_index()
        assert self.graph is not None
        return EnsembleRunResult(
            project_dir=str(self.project_dir),
            graph_path=str(self.graph_path),
            graph_hash=self.graph.content_hash,
            report_path=str(self.report_path),
            artifact_index_path=str(self.artifact_index_path),
            completed_phases=tuple(self.completed_phases),
            agent_calls=tuple(self.agent_calls),
            continuity_issues=tuple(self.continuity_issues),
            phase5_blockers=tuple(self.phase5_plan.blockers if self.phase5_plan else ()),
        )

    def load_existing(self) -> NarrativeGraphV5:
        """Load a validated checkpoint and re-verify every frozen source hash."""
        config_path = self.project_dir / "source_files" / "onboarding_config.json"
        if not config_path.is_file() or not self.source_freeze_path.is_file():
            raise FileNotFoundError("resume requires onboarding_config.json and source_freeze.v1.json")
        self.config = _read_json(config_path)
        freeze = _read_json(self.source_freeze_path)
        freeze_by_path = {
            str(item.get("sourcePath") or ""): item
            for item in freeze.get("sources") or []
            if isinstance(item, dict)
        }
        source_context: list[dict[str, str]] = []
        for relative in self.config.get("sourceFiles") or []:
            rel = Path(str(relative)).as_posix()
            record = freeze_by_path.get(rel)
            if record is None:
                raise RuntimeError(f"source is not in the frozen set: {rel}")
            source_path = (self.project_dir / rel).resolve()
            text = read_source_document_text(source_path)
            normalized = NormalizedSource.create(
                str(record.get("document_id") or ""), text, name=source_path.name
            )
            if (
                normalized.original_sha256 != str(record.get("original_sha256") or "")
                or normalized.normalized_sha256 != str(record.get("normalized_sha256") or "")
            ):
                raise RuntimeError(f"frozen source changed after project initialization: {rel}")
            self.sources[normalized.document_id] = normalized
            source_context.append(
                {"document_id": normalized.document_id, "name": normalized.name, "text": normalized.text}
            )
        if set(freeze_by_path) != {Path(str(item)).as_posix() for item in self.config.get("sourceFiles") or []}:
            raise RuntimeError("frozen source set differs from onboarding declaration")
        self._source_context = source_context
        from pipeline.storyatom.legacy_v5 import story_atom_owns_project

        if story_atom_owns_project(self.project_dir) or self._story_engine() == STORY_ENGINE_STORYATOM:
            # Leftover narrative_graph.v5.json is debris even when it still
            # validates. Resume from Story Atom reports / the in-memory holder.
            self.graph = self._memory_scaffold_from_config()
            self._load_existing_call_ledger()
            self.completed_phases = self._storyatom_resume_phases()
            return self.graph
        if not self.graph_path.is_file():
            raise FileNotFoundError(f"resume requires graph checkpoint: {self.graph_path}")
        checkpoint = _migrate_checkpoint_payload(_read_json(self.graph_path))
        self.graph = NarrativeGraphV5.model_validate(checkpoint)
        self._load_existing_call_ledger()
        phases = [0]
        if self.graph.scenes:
            phases.append(1)
        if self.graph.spatial_world.status in {"built", "failed"}:
            phases.append(2)
        if self.graph.beats and all(
            item.act.status == "compiled"
            or (self.graph.spatial_world.status == "failed" and item.act.status == "failed")
            for item in self.graph.beats
        ):
            phases.append(3)
        if self.graph.frames:
            phases.append(4)
        if (self.project_dir / "reports" / "phase5_plan.json").is_file():
            phases.append(5)
        self.completed_phases = phases
        return self.graph

    def _load_existing_call_ledger(self) -> None:
        """Append to persisted call artifacts when resuming a checkpoint."""
        root = self.project_dir / "reports" / "agent_outputs"
        calls: dict[int, AgentCall] = {}
        if root.is_dir():
            field_names = set(AgentCall.__dataclass_fields__)
            for path in sorted(root.glob("*.json")):
                try:
                    envelope = _read_json(path)
                    raw = envelope.get("call")
                    if not isinstance(raw, dict):
                        continue
                    if "accepted" in raw and "contract_accepted" not in raw:
                        raw = {**raw, "contract_accepted": raw.get("accepted")}
                    values = {key: value for key, value in raw.items() if key in field_names}
                    call = AgentCall(**values)
                except (OSError, ValueError, TypeError, json.JSONDecodeError):
                    continue
                calls[call.sequence] = call
        self.agent_calls = [calls[key] for key in sorted(calls)]
        self._call_sequence = max(calls, default=0)
        # Resume after a Story Atom stage: re-harvest usage.json into the ledger
        # when agent_outputs were never written (pre-observability runs).
        if self._story_engine() == STORY_ENGINE_STORYATOM:
            self._harvest_storyatom_observability(stage="resume")

    def phase0_freeze_sources(self) -> NarrativeGraphV5:
        config_path = self.project_dir / "source_files" / "onboarding_config.json"
        if not config_path.is_file():
            raise FileNotFoundError(f"missing onboarding config: {config_path}")
        self.config = _read_json(config_path)
        raw_declared = self.config.get("sourceFiles") or []
        if not isinstance(raw_declared, list) or not raw_declared:
            raise ValueError("onboarding sourceFiles must declare at least one source")
        declared = raw_declared
        # Binary declarations normalize to empty text, so an image-only project
        # would freeze successfully with nothing to write about and then fail
        # deeper in phase 1 with no hint of why. Say it here instead.
        if not _declared_text_sources(self.config):
            raise ValueError(
                "onboarding sourceFiles declares no readable narrative source "
                f"({len(raw_declared)} entry/entries are all binary media). "
                "Add a story document (.md/.txt/.pdf/.docx) -- visual reference "
                "images alone cannot seed the outline."
            )
        prior_freeze = (
            _read_json(self.source_freeze_path) if self.source_freeze_path.is_file() else {}
        )
        prior_by_path = {
            str(item.get("sourcePath") or ""): item
            for item in prior_freeze.get("sources") or []
            if isinstance(item, dict)
        }
        references: list[SourceDocumentRef] = []
        freeze_records: list[dict[str, str]] = []
        source_context: list[dict[str, str]] = []
        for relative in declared:
            source_path = (self.project_dir / str(relative)).resolve()
            try:
                source_path.relative_to(self.project_dir)
            except ValueError as exc:
                raise ValueError(f"source escapes project directory: {relative}") from exc
            if not source_path.is_file():
                raise FileNotFoundError(f"declared source does not exist: {source_path}")
            text = read_source_document_text(source_path)
            record = persist_normalized_source(self.project_dir, source_path, text)
            relative_path = source_path.relative_to(self.project_dir).as_posix()
            prior = prior_by_path.get(relative_path)
            if prior and (
                str(prior.get("original_sha256") or "") != str(record["original_sha256"])
                or str(prior.get("normalized_sha256") or "")
                != str(record["normalized_sha256"])
            ):
                raise RuntimeError(
                    f"frozen source changed after project initialization: {relative_path}"
                )
            normalized = NormalizedSource.create(
                str(record["document_id"]), text, name=source_path.name
            )
            self.sources[normalized.document_id] = normalized
            references.append(
                normalized.reference(normalized_path=str(record["normalized_path"]))
            )
            source_context.append(
                {"document_id": normalized.document_id, "name": normalized.name, "text": normalized.text}
            )
            freeze_records.append(
                {
                    "sourcePath": relative_path,
                    "document_id": normalized.document_id,
                    "original_sha256": normalized.original_sha256,
                    "normalized_sha256": normalized.normalized_sha256,
                }
            )
        if prior_by_path and set(prior_by_path) != {
            item["sourcePath"] for item in freeze_records
        }:
            raise RuntimeError("frozen source set changed after project initialization")
        self.source_freeze_path.write_text(
            json.dumps(
                {"schemaVersion": 1, "frozenAt": prior_freeze.get("frozenAt") or _utc_now(), "sources": freeze_records},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        self.config["normalizedSources"] = [item.model_dump(mode="json") for item in references]
        config_path.write_text(
            json.dumps(self.config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        scopes = project_scopes_from_config(self.config)
        for item in scopes:
            if item not in SUPPORTED_PROJECT_SCOPES:
                raise ValueError(f"unsupported project scope: {item}")
        # The strict graph keeps a scalar primary scope; the full active list
        # stays in onboarding_config and is re-read at execution time (a new
        # defaulted model field would break stored content hashes on restamp).
        scope = scopes[0]
        creativity = str(self.config.get("creativeFreedom") or "balanced")
        if creativity not in {"strict", "balanced", "creative"}:
            raise ValueError(f"unsupported creative freedom: {creativity}")
        registry = load_registry()
        stacks = [self._stack(role) for role in ROLE_CONTRACTS]
        prompt_hash = _sha([stack.stack_hash for stack in stacks])
        project = ProjectNode(
            project_id=str(self.config.get("projectId") or self.project_dir.name),
            title=str(self.config.get("projectName") or self.project_dir.name),
            pipeline_engine=PIPELINE_ENGINE,
            pipeline_spec_version=PIPELINE_SPEC_VERSION,
            scope=scope,
            creativity=creativity,
            media_style=str(self.config.get("mediaStyle") or "live_clear"),
            # Resolve onboarding prefix → table → live_clear at graph build so
            # every downstream image prompt lane sees a non-empty prefix.
            media_style_prefix=resolve_media_style_prefix(
                str(self.config.get("mediaStylePrefix") or ""),
                str(self.config.get("mediaStyle") or "live_clear"),
            ),
            frame_budget=self.config.get("frameBudget", "auto"),
            aspect_ratio=str(self.config.get("aspectRatio") or "16:9"),
            output_size=str(self.config.get("outputSize") or "landscape_16_9"),
            derived_from=str(self.config.get("derivedFrom") or ""),
            trailer_mode=str(self.config.get("trailerMode") or ""),
            trailer_narrator_voice=str(self.config.get("trailerNarratorVoice") or ""),
            audio_track=str(self.config.get("audioTrack") or ""),
            spatial_registry_hash=registry.sha256,
            prompt_stack_hash=prompt_hash,
        )
        self.graph = NarrativeGraphV5(project=project, sources=references)
        self._source_context = source_context
        self._save_graph(phase=0)
        return self.graph

    def phase1_outline(self) -> NarrativeGraphV5:
        if self._story_engine() == STORY_ENGINE_STORYATOM:
            return self._phase1_storyatom()
        graph = self._graph()
        base = {"sources": self._source_context, "project": graph.project.model_dump(mode="json")}
        with ThreadPoolExecutor(max_workers=min(2, self.max_workers)) as pool:
            world_future = pool.submit(self._call, "world", base)
            story_future = pool.submit(self._call, "story", base)
            world = world_future.result()
            story = story_future.result()

        world_data = world.model_dump(mode="json")
        story_data = story.model_dump(mode="json")
        phase_context = {
            **base,
            "approved_world": world_data,
            "approved_story": story_data,
        }
        cast = self._call("cast", phase_context)
        cast_data = cast.model_dump(mode="json")
        parent_context = {
            **phase_context,
            "approved_cast": cast_data,
            "approved_locations": world_data.get("locations") or [],
        }
        prop = self._call("prop", parent_context)
        prop_attempt_limit = self._attempt_limit(3)
        prop_nodes: list[PropNode] = []
        for prop_attempt in range(1, prop_attempt_limit + 1):
            prop_nodes = self._prop_nodes_from_output(prop)
            prop_errors: list[str] = []
            if any(not item.states for item in prop_nodes):
                prop_errors.append("every prop requires at least one explicit state")
            if len({item.prop_id for item in prop_nodes}) != len(prop_nodes):
                prop_errors.append("prop IDs must be unique")
            if any(not re.fullmatch(r"prop_[a-z0-9_]+", item.prop_id) for item in prop_nodes):
                prop_errors.append("every prop ID must be a lowercase prop_* ID")
            if not prop_errors:
                break
            error = ValueError("Prop Agent: " + "; ".join(prop_errors))
            self._mark_call_downstream(prop, "failed", error)
            if prop_attempt >= prop_attempt_limit:
                raise error
            prop = self._call_targeted_repair(
                "prop",
                parent_context,
                prop,
                self._prop_repair_diagnostics(prop),
                attempt=prop_attempt,
                directive_path="shared/G_directives/prop_repair.md",
            )
        self._mark_call_downstream(prop, "passed")
        parent_context = {
            **parent_context,
            "approved_props": prop.model_dump(mode="json"),
        }
        scene = self._call("scene", parent_context)

        scene_errors = self._phase1_scene_reference_errors(
            scene.model_dump(mode="json"),
            cast_data,
            world_data,
            story_data,
            prop.model_dump(mode="json"),
        )
        if scene_errors:
            if self._single_call_quality_check():
                error = ValueError(
                    "Scene Agent first-call validation failed: " + "; ".join(scene_errors)
                )
                self._mark_call_downstream(scene, "failed", error)
                raise error
            scene = self._call_targeted_repair(
                "scene",
                {**phase_context, **parent_context},
                scene,
                self._scene_repair_diagnostics(scene.model_dump(mode="json"), scene_errors),
                attempt=1,
                directive_path="shared/G_directives/scene_reference_repair.md",
            )
            remaining = self._phase1_scene_reference_errors(
                scene.model_dump(mode="json"),
                cast_data,
                world_data,
                story_data,
                prop.model_dump(mode="json"),
            )
            if remaining:
                raise ValueError("Scene Agent cross-reference repair failed: " + "; ".join(remaining))

        events = [
            EventNode(
                event_id=item.id,
                ordinal=index,
                summary=item.summary,
                source_spans=self._spans(item.evidence, inferred=False),
            )
            for index, item in enumerate(story.key_events, 1)  # type: ignore[attr-defined]
        ]
        narratives = [
            NarrativeNode(narrative_id=item.id, description=item.description, event_ids=item.events)
            for item in story.narratives  # type: ignore[attr-defined]
        ]
        story_node = StoryNode(
            synopsis=story.synopsis,  # type: ignore[attr-defined]
            key_events=[item.event_id for item in events],
            possible_narratives=[item.description for item in narratives],
            narratives=narratives,
            source_spans=[span for item in events for span in item.source_spans],
        )
        locations = [
            LocationNode(
                location_id=item.id,
                name=item.name,
                description=item.description,
                classification=item.classification,
                implied=item.classification == "implied",
                source_spans=self._spans(item.evidence, inferred=item.inferred),
            )
            for item in world.locations  # type: ignore[attr-defined]
        ]
        world_node = WorldNode(
            era=world.world.era,  # type: ignore[attr-defined]
            advancements=world.world.advancements,  # type: ignore[attr-defined]
            principles=[
                WorldPrinciple(principle_id=item.tag, description=item.description)
                for item in world.world.principles  # type: ignore[attr-defined]
            ],
            species_records=[item.model_dump(mode="json") for item in world.world.species_records],  # type: ignore[attr-defined]
            source_spans=[span for item in locations for span in item.source_spans],
        )
        cast_nodes = [
            CastNode(
                cast_id=item.id,
                name=item.name,
                tier=item.tier,
                age=item.age,
                genotype=item.genotype.model_dump(mode="json"),
                phenotype=item.phenotype.model_dump(mode="json"),
                states=[
                    EntityState(
                        state_id=state.tag,
                        label=state.tag,
                        description=state.description,
                        trigger=state.trigger,
                        wardrobe=state.wardrobe.model_dump(mode="json"),
                    )
                    for state in item.states
                ],
                source_spans=self._spans(item.evidence, inferred=item.inferred),
            )
            for item in cast.cast  # type: ignore[attr-defined]
        ]
        if any(not node.states for node in cast_nodes):
            raise ValueError("every cast member requires at least one explicit state")
        graph_entity_ids = {
            *(item.location_id for item in locations),
            *(item.id for item in cast.cast),  # type: ignore[attr-defined]
        }
        collisions = sorted(item.name for item in cast_nodes if item.name in graph_entity_ids)
        if collisions:
            raise ValueError("cast spawn names collide with graph entity IDs: " + ", ".join(collisions))

        dialogue: list[DialogueLine] = []
        scenes: list[SceneNode] = []
        sublocations: dict[str, SubLocationNode] = {}
        for item in scene.scenes:  # type: ignore[attr-defined]
            for line in item.dialogue:
                spans = self._spans(line.evidence, inferred=line.invented)
                dialogue.append(
                    DialogueLine(
                        dialogue_id=line.id,
                        speaker_id=line.speaker_id,
                        text=line.text,
                        delivery=line.delivery,
                        source_span=spans[0] if spans else None,
                    )
                )
            for prop_id in item.props_present:
                if prop_id not in {prop.prop_id for prop in prop_nodes}:
                    raise ValueError(f"scene {item.id} references undeclared prop {prop_id}")
            parent = item.locations[0] if item.locations else ""
            for sublocation_id in item.sublocations:
                if not parent:
                    raise ValueError(f"scene {item.id} has a sublocation without a parent location")
                sublocations.setdefault(
                    sublocation_id,
                    SubLocationNode(
                        location_id=sublocation_id,
                        parent_location_id=parent,
                        name=sublocation_id,
                    ),
                )
            scenes.append(
                SceneNode(
                    scene_id=item.id,
                    ordinal=item.number,
                    number=item.number,
                    title=item.title,
                    summary=item.summary,
                    start=item.start,
                    event_ids=item.events,
                    end_fulfillment=item.end_fulfillment,
                    cast_ids=item.cast_present,
                    location_ids=item.locations,
                    sublocation_ids=item.sublocations,
                    prop_ids=item.props_present,
                    dialogue_ids=[line.id for line in item.dialogue],
                    narrative_id=item.narrative,
                    source_spans=[
                        span
                        for line in item.dialogue
                        for span in self._spans(line.evidence, inferred=line.invented)
                    ],
                )
            )
        self.graph = graph.model_copy(
            update={
                "story": story_node,
                "events": events,
                "world": world_node,
                "locations": locations,
                "cast": cast_nodes,
                "props": prop_nodes,
                "sublocations": list(sublocations.values()),
                "dialogue": dialogue,
                "scenes": scenes,
                "spatial_world": SpatialWorldNode(),
                "beats": [],
                "frames": [],
                "video_clips": [],
                "pages": [],
                # Kind-filtered carry-over: a phase rerun clears only the
                # records it superseded; user edits on untouched kinds survive.
                "dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[1]),
            }
        )
        self._save_graph(phase=1)
        # Same Studio surface as Story Atom atom_outline: outline from graph.
        from pipeline.storyatom.outline_artifacts import materialize_atom_outline_artifacts

        materialize_atom_outline_artifacts(self.project_dir, self._graph())
        return self._graph()

    # ------------------------------------------------------------------
    # Story-atom engine delegation (REBUILD_PLAN Tranche 1, decisions 1-3)
    # ------------------------------------------------------------------

    def _story_engine(self) -> str:
        """``storyatom`` (product default) or ``ensemble``; env key overrides config."""
        return story_engine_from_config(self.config)

    def _storyatom_engine(self) -> StoryAtomEngine:
        if self.storyatom_engine is None:
            self.storyatom_engine = SubprocessStoryAtomEngine()
        return self.storyatom_engine

    def _carry_forward(
        self,
        translated: NarrativeGraphV5,
        previous: NarrativeGraphV5,
        *,
        phase: int,
        **extra: Any,
    ) -> NarrativeGraphV5:
        """Re-authoring replaces Story Atom's output. It must not replace OURS.

        A translated checkpoint is a fresh graph built from vendor output, so
        every repo-owned field on it is empty. Each stage remembered to carry
        ``dirty`` and none of them carried ``injects`` — the word appeared
        nowhere in this module or in translate.py. So a phase re-run silently
        destroyed every agent edit on the project, which is the exact failure
        the inject model exists to prevent, and worse than an in-place edit:
        that would at least have been visibly overwritten.

        Centralised rather than repeated at each ``model_copy`` site, because
        the bug was three stages independently forgetting the same field, and a
        fourth stage would have forgotten it too.

        Injects whose target no longer exists after re-authoring are harmless —
        ``resolve_injects`` skips an inject it cannot locate — so they are
        carried unconditionally rather than filtered against the new id set.
        """
        return translated.model_copy(
            update={
                "injects": list(previous.injects),
                "dirty": carry_over_dirty(previous, REBUILT_KINDS_BY_PHASE[phase]),
                **extra,
            }
        )

    @staticmethod
    def _storyatom_stage1_is_hollow(graph: NarrativeGraphV5) -> bool:
        """True when translate produced nothing Studio outline can show."""
        has_cast = bool(graph.cast)
        has_scenes = bool(graph.scenes)
        has_synopsis = bool(str(graph.story.synopsis or "").strip())
        has_narratives = bool(graph.story.narratives)
        return not (has_cast or has_scenes or has_synopsis or has_narratives)

    def _ensure_storyatom_project_graph(
        self, sandbox_dir: Path, project_id: str
    ) -> None:
        """Force package export if waves left only store.db (no project_graph)."""
        sandbox = Path(sandbox_dir)
        graph_path = sandbox / "graph" / "project_graph.json"
        store_path = sandbox / "store.db"
        if graph_path.is_file() and graph_path.stat().st_size > 2:
            try:
                from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead

                refresh_project_graph_if_store_ahead(sandbox)
            except Exception:  # noqa: BLE001 - translate still reads whatever is on disk
                logger.warning(
                    "storyatom_store_projection_refresh_failed sandbox=%s",
                    sandbox,
                    exc_info=True,
                )
            return
        # Legacy / fixture sandboxes ship coalesced v1 JSON (world/entities/scenes)
        # without project_graph.json or store.db. Translate still prefers those
        # files, so do not force a package pass that the fixture cannot perform.
        legacy_markers = (
            sandbox / "graph" / "world.json",
            sandbox / "graph" / "entities.json",
            sandbox / "graph" / "scenes.json",
            sandbox / "graph" / "story.json",
        )
        if any(path.is_file() for path in legacy_markers):
            return
        if not store_path.is_file() and not graph_path.is_file():
            raise StoryAtomError(
                f"story-atom stage 1 sandbox missing store.db and project_graph.json "
                f"at {sandbox}; cannot translate"
            )
        if not store_path.is_file() and graph_path.is_file():
            # Tiny/corrupt graph without a store — still unusable for re-package.
            if graph_path.stat().st_size <= 2:
                raise StoryAtomError(
                    f"story-atom stage 1 project_graph.json is empty at {graph_path}"
                )
            return

        # Best-effort package via the same engine instance as the stage run.
        # STORYATOM_SANDBOX_ROOT is the parent of the per-project sandbox folder.
        engine = self._storyatom_engine()
        sa_id = str(project_id or sandbox.name).strip() or sandbox.name
        try:
            export = engine.package(
                sandbox_root=sandbox.parent,
                project_id=sa_id,
            )
        except Exception as exc:  # noqa: BLE001 - surface as stage error
            raise StoryAtomError(
                f"story-atom package export after stage 1 raised: {exc}"
            ) from exc
        if not graph_path.is_file() or graph_path.stat().st_size <= 2:
            raise StoryAtomError(
                "story-atom package export after stage 1 failed and "
                f"project_graph.json is still missing/empty at {graph_path}; "
                f"ok={getattr(export, 'ok', None)} "
                f"{getattr(export, 'stderr_tail', '') or getattr(export, 'stdout_tail', '') or ''}"
            )

    def _assert_stage1_graph_persisted(self, expected: NarrativeGraphV5) -> None:
        """Re-read disk after save; refuse a hollow file after a full translate."""
        path = self.graph_path
        if not path.is_file():
            raise StoryAtomError(
                f"story-atom stage 1 save did not create {path}"
            )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            on_disk = NarrativeGraphV5.model_validate(payload)
        except Exception as exc:  # noqa: BLE001
            raise StoryAtomError(
                f"story-atom stage 1 wrote unreadable graph at {path}: {exc}"
            ) from exc
        if self._storyatom_stage1_is_hollow(on_disk) and not self._storyatom_stage1_is_hollow(
            expected
        ):
            # Attempt one repair write of the in-memory graph.
            self._save_graph(phase=1)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                on_disk = NarrativeGraphV5.model_validate(payload)
            except Exception as exc:  # noqa: BLE001
                raise StoryAtomError(
                    f"story-atom stage 1 repair re-read failed at {path}: {exc}"
                ) from exc
            if self._storyatom_stage1_is_hollow(on_disk):
                raise StoryAtomError(
                    "story-atom stage 1 on-disk narrative_graph.v5.json is hollow "
                    f"after save+repair (cast={len(on_disk.cast)} scenes="
                    f"{len(on_disk.scenes)}); refusing empty Outline state"
                )

    def _phase1_storyatom(self) -> NarrativeGraphV5:
        """Atom outline: Story Atom phases 1–4 (world/story/enrich/scenes).

        Product operation name: ``atom_outline``. Runs the vendor Story Atom
        plan through scenes, translates into graph-v5, then materializes Studio
        outline artifacts (markdown + bible) from that graph only — no separate
        legacy skeleton authoring path.

        The translated checkpoint preserves the phase-0 project node (gates,
        registry/prompt-stack hashes, engine id) via ``existing_graph`` and is
        persisted through the runner's canonical validate + stamp + atomic
        writer with the same kind-filtered dirty carry-over as the inline
        ensemble. Engine failure raises — never a silent ensemble fallback.
        """
        from pipeline.storyatom.outline_artifacts import materialize_atom_outline_artifacts

        graph = self._graph()
        result = run_stage1(self.project_dir, self._storyatom_engine())
        if not result.ok:
            self._record_storyatom_failure_observability(stage="stage1", result=result)
            raise StoryAtomError(
                # The plan is per-scope now (a trailer stops after `enrich`),
                # so name the phases that actually ran rather than the film one.
                "story-atom stage 1 (atom_outline) failed "
                f"with returncode {result.returncode} "
                f"(phases: {', '.join(result.phases) or 'intake'}); "
                f"{_vendor_context(result)}"
                f"stderr tail: {result.stderr_tail.strip() or '(empty)'}"
            )
        # Package export must exist before harvest — waves alone leave store.db
        # without project_graph.json and MW harvests empty.
        sa_project_id = str(
            getattr(result, "project_id", "") or Path(result.sandbox_dir).name
        )
        self._ensure_storyatom_project_graph(result.sandbox_dir, sa_project_id)
        if self._storyatom_authored_ready():
            self._harvest_storyatom_packages(stage="stage1")
            self._harvest_storyatom_observability(stage="stage1")
            self._mark_phase_complete(1)
            return self._graph()
        translated = translate_stage1(
            result.sandbox_dir,
            project_name=graph.project.title,
            project_id=graph.project.project_id,
            existing_graph=graph,
        )
        if self._storyatom_stage1_is_hollow(translated):
            raise StoryAtomError(
                "story-atom stage 1 returned an empty graph-v5 harvest "
                "(no cast, scenes, or synopsis) after a successful vendor run; "
                "refusing to persist a hollow narrative_graph.v5.json that would "
                "blank Outline/Script. "
                f"sandbox={result.sandbox_dir}"
            )
        self.graph = self._carry_forward(translated, graph, phase=1)
        # Store the checkpoint COMPLETE. Story Atom's cast, ages, states, props
        # and locations are written into the authored graph here, once, before
        # it is saved — so every later reader gets a whole graph off disk
        # instead of each one reconstructing the same entities on every read.
        #
        # It belongs on the authored graph, not on the render-side copy: that
        # one has injects resolved, and persisting from there would bake an
        # agent's override into the authored base and stop it being reversible.
        try:
            hydrated = hydrate_entities_from_storyatom(self.graph, self.project_dir)
            if any(hydrated.values()):
                logger.info(
                    "stage1_graph_hydrated_from_storyatom cast=%d ages=%d locations=%d props=%d",
                    hydrated["cast"],
                    hydrated["ages"],
                    hydrated["locations"],
                    hydrated["props"],
                )
        except Exception:  # noqa: BLE001 - never fail a good authoring run on this
            logger.warning("stage1_graph_hydrate_failed", exc_info=True)
        self._save_graph(phase=1)
        # Post-save guard: never leave the on-disk file thinner than memory.
        self._assert_stage1_graph_persisted(translated)
        # Studio outline/review UI: always project Story Atom 1–4 graph facts.
        materialize_atom_outline_artifacts(self.project_dir, self._graph())
        self._harvest_storyatom_observability(stage="stage1")
        return self._graph()

    def _phase3_storyatom(self) -> NarrativeGraphV5:
        """Delegate stage 3 (beats) to story-atom.

        Story-atom authors no SpatialLang acts. When Phase 2 already built a
        native spatial world, that BUILD is preserved (beat acts still start
        as ``failed`` until Act repair). Otherwise the translated checkpoint
        takes the documented degraded-spatial handoff (REBUILD_PLAN decision
        2) and ``reports/spatial_degraded.json`` is written for evidence.
        """
        graph = self._graph()
        prior_spatial = graph.spatial_world
        result = run_stage3(self.project_dir, self._storyatom_engine())
        if not result.ok:
            self._record_storyatom_failure_observability(stage="stage3", result=result)
            raise StoryAtomError(
                "story-atom stage 3 failed with returncode "
                f"{result.returncode} (phases: {', '.join(result.phases) or 'run'}); "
                f"{_vendor_context(result)}"
                f"stderr tail: {result.stderr_tail.strip() or '(empty)'}"
            )
        if self._storyatom_authored_ready():
            self._harvest_storyatom_packages(stage="stage3")
            self._harvest_storyatom_observability(stage="stage3")
            self._report_storyatom_dialogue_coverage(result.sandbox_dir, stage="stage3")
            self._package_storyatom_wiki()
            self._mark_phase_complete(3)
            return self._graph()
        translated = translate_stage3(result.sandbox_dir, graph)
        preserve_native = (
            prior_spatial.status == "built" and bool(prior_spatial.construct_ref_map)
        )
        if not preserve_native:
            write_spatial_degraded_report(self.project_dir, translated)
        self._build_documents = {}
        spatial_world = translated.spatial_world
        if preserve_native:
            spatial_world = prior_spatial
        elif not spatial_world.registry_hash:
            spatial_world = spatial_world.model_copy(
                update={"registry_hash": load_registry().sha256}
            )
        # Same carry-over as the inline phase 3: scene/beat/act/frame records
        # clear with the rerun; entity records survive to drive a scoped
        # reference re-render.
        self.graph = self._carry_forward(
            translated, graph, phase=3, spatial_world=spatial_world
        )
        self._save_graph(phase=3)
        self._harvest_storyatom_observability(stage="stage3")
        self._report_storyatom_dialogue_coverage(result.sandbox_dir, stage="stage3")
        self._package_storyatom_wiki()
        return self._graph()

    def _phase4_storyatom(self) -> NarrativeGraphV5:
        """Delegate stage 4 (frames) to Story Atom after script approval."""
        graph = self._graph()
        prior_spatial = graph.spatial_world
        result = run_stage4(self.project_dir, self._storyatom_engine())
        if not result.ok:
            self._record_storyatom_failure_observability(stage="stage4", result=result)
            raise StoryAtomError(
                "story-atom stage 4 failed with returncode "
                f"{result.returncode} (phases: {', '.join(result.phases) or 'run'}); "
                f"{_vendor_context(result)}"
                f"stderr tail: {result.stderr_tail.strip() or '(empty)'}"
            )
        if self._storyatom_authored_ready():
            self._harvest_storyatom_packages(stage="stage4")
            self._harvest_storyatom_observability(stage="stage4")
            self._report_storyatom_dialogue_coverage(result.sandbox_dir, stage="stage4")
            self._mark_phase_complete(4)
            return self._graph()
        translated = translate_stage4(result.sandbox_dir, graph)
        # Film/trailer need frame records. Comic pictures are panels (projected
        # as frames) or page geometry — empty frames with authored pages is OK.
        from pipeline.storyatom.adapter import (
            project_scope as _sa_project_scope,
            scope_authors_film_frames,
            scope_authors_pages,
        )

        sa_scope = _sa_project_scope(self.project_dir, self.config)
        if translated.beats and not translated.frames:
            if scope_authors_pages(sa_scope) and translated.pages:
                pass  # comic: pages carry panel lettering without film frames
            elif scope_authors_film_frames(sa_scope) or not translated.pages:
                raise StoryAtomError(
                    "story-atom stage 4 completed without authored frame records; "
                    "refusing to continue with synthetic camera slots"
                )
        spatial_world = translated.spatial_world
        if prior_spatial.status == "built" and prior_spatial.construct_ref_map:
            spatial_world = prior_spatial
        elif not spatial_world.registry_hash:
            spatial_world = spatial_world.model_copy(
                update={"registry_hash": load_registry().sha256}
            )
        self.graph = self._carry_forward(
            translated, graph, phase=4, spatial_world=spatial_world
        )
        self._save_graph(phase=4)
        self._harvest_storyatom_observability(stage="stage4")
        self._report_storyatom_dialogue_coverage(result.sandbox_dir, stage="stage4")
        return self._graph()

    def _record_storyatom_failure_observability(self, *, stage: str, result) -> None:
        """Persist usage/status and harvest billing rows after a vendor fail.

        Success harvest used to be the only rollup. A SIGKILL timeout left
        ``usage.json`` at 0 calls and skipped token-usage rows, so
        ``settle_failed_job`` released the hold.
        """
        try:
            from pipeline.storyatom.observability import (
                persist_storyatom_failure_artifacts,
            )

            persist_storyatom_failure_artifacts(
                self.project_dir,
                error=str(
                    getattr(result, "stderr_tail", "")
                    or getattr(result, "stdout_tail", "")
                    or f"{stage} failed"
                )[:1000],
            )
        except Exception as exc:  # noqa: BLE001 - failure harvest is best-effort
            logger.warning(
                "story-atom failure artifact persist failed for %s: %s",
                stage,
                exc,
            )
        self._harvest_storyatom_observability(stage=stage)

    def _harvest_storyatom_observability(self, *, stage: str) -> None:
        """Pull Story Atom usage.json into ensemble agent_calls + agent_outputs."""
        from pipeline.storyatom.observability import attach_harvest_to_pipeline

        try:
            summary = attach_harvest_to_pipeline(self, stage=stage)
        except Exception as exc:  # noqa: BLE001 - observability must not fail authoring
            logger.warning("story-atom usage harvest failed for %s: %s", stage, exc)
            return
        logger.info(
            "story-atom usage harvest %s: harvested=%s skipped=%s path=%s",
            stage,
            summary.get("harvested"),
            summary.get("skipped"),
            summary.get("usagePath") or summary.get("status"),
        )

    def _report_storyatom_dialogue_coverage(
        self, sandbox_dir: Path, *, stage: str
    ) -> None:
        """Say what Story Atom's line count found, and write it down.

        Every other authoring fault leaves something visibly wrong in the
        artifact. A dropped line does not: a silent panel and a panel that lost
        its balloon are the same picture, so the run finishes green and the
        piece reads quieter than it was written. Story Atom counts the lines hop
        by hop for exactly that reason, and the count only does its job if
        somebody is told — so this logs it and persists it beside the other
        stage evidence.

        Never fatal. A coverage number is a report about the authoring, not a
        gate on it, and a run that has already produced its beats should not die
        over the arithmetic that describes them.
        """
        try:
            coverage = load_dialogue_coverage(sandbox_dir)
            if not coverage:
                return
            losses = dialogue_coverage_losses(coverage)
            stages = ", ".join(
                f"{item.get('name')}={item.get('lines')}"
                for item in coverage.get("stages") or []
                if isinstance(item, dict)
            )
            logger.info(
                "story-atom dialogue coverage (%s, %s phase): %s",
                stage,
                coverage.get("phase") or "unknown",
                stages or "no stages reported",
            )
            for loss in losses:
                logger.warning("story-atom dialogue coverage %s: %s", stage, loss)
            report_path = (
                self.project_dir / "reports" / "storyatom_dialogue_coverage.json"
            )
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(
                    {"schemaVersion": 1, "stage": stage, "losses": losses, **coverage},
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except Exception as exc:  # noqa: BLE001 - a count must not fail the phase
            logger.warning(
                "story-atom dialogue coverage report failed for %s: %s", stage, exc
            )

    def _package_storyatom_wiki(self) -> None:
        """Best-effort wiki harvest: a wiki failure never fails the phase."""
        try:
            result = package_wiki(self.project_dir, self._storyatom_engine())
        except Exception as exc:  # noqa: BLE001 - wiki harvest is best-effort by contract
            logger.warning("story-atom wiki packaging failed; continuing: %s", exc)
            return
        if not result.ok:
            logger.warning(
                "story-atom package exited with returncode %s; continuing without a project wiki",
                result.returncode,
            )
        elif result.wiki_pdf is None:
            logger.warning("story-atom package produced no wiki PDF; continuing")
        else:
            logger.info("story-atom project wiki harvested to %s", result.wiki_pdf)

    def phase2_entities_and_spatial(self) -> NarrativeGraphV5:
        """Build Spatial3D when preferred spatial is on; otherwise skip (optional).

        Northstar: SpatialLang is optional and defaults off. When disabled,
        commit the description-backed degraded spatial checkpoint immediately
        so location references use the non-spatial bypass path.
        """
        try:
            from pipeline.spatial.preferred_path import preferred_spatial_enabled

            if not preferred_spatial_enabled():
                return self._phase2_descriptive_fallback(
                    RuntimeError(
                        "spatial optional and disabled "
                        "(MORPHEUSWIRE_PREFERRED_SPATIAL=0 / location_reference_handler bypass)"
                    )
                )
        except Exception:  # noqa: BLE001 - never block phase2 on flag import
            pass
        try:
            return self._phase2_native_spatial()
        except Exception as exc:  # noqa: BLE001 - this is the explicit product fallback boundary
            return self._phase2_descriptive_fallback(exc)

    def _phase2_native_spatial(self) -> NarrativeGraphV5:
        graph = self._canonicalize_checkpoint_prop_ids(self._graph())
        spatial_graph_slice = build_spatial_world_slice(graph)
        context = {
            "spatial_graph_slice": spatial_graph_slice.model_dump(mode="json"),
            "spatial_graph_slice_hash": spatial_graph_slice.content_hash,
            "input_files": self._spatial_input_files(graph),
            "cast_spawn_tokens": {
                cast.cast_id: spatial_spawn_token(cast.name) for cast in graph.cast
            },
        }
        spatial_output = self._call("spatial", context)
        records: list[Any] = []
        documents: dict[str, CompiledSpatialDocument] = {}
        # Whole-graph spatial authoring is the least reliable contract at
        # multi-location scale; give the repair loop more headroom than the
        # single-shot contracts get.
        max_spatial_attempts = self._attempt_limit(5)
        for attempt in range(1, max_spatial_attempts + 1):
            try:
                records, documents = self._validate_spatial_output(spatial_output, graph)
                self._mark_call_downstream(spatial_output, "passed")
                break
            except (ValueError, SpatialLangCompileError) as exc:
                self._mark_call_downstream(spatial_output, "failed", exc)
                if attempt >= max_spatial_attempts:
                    raise
                diagnostics = (
                    [asdict(item) for item in exc.diagnostics]
                    if isinstance(exc, SpatialLangCompileError)
                    else [{"message": str(exc)}]
                )
                repair_registry = load_registry()
                spatial_output = self._call_targeted_repair(
                    "spatial",
                    {
                        **context,
                        "valid_object_codes": sorted(repair_registry.objects),
                        "valid_assembly_rules": sorted(repair_registry.rules),
                        "valid_materials": sorted(repair_registry.materials),
                    },
                    spatial_output,
                    self._spatial_repair_diagnostics(spatial_output, graph, diagnostics),
                    attempt=attempt,
                    directive_path="shared/G_directives/spatial_build_repair.md",
                )
        refs = {}
        updated_locations: list[LocationNode] = []
        record_by_id = {item.location_id: item for item in records}
        for location in graph.locations:
            item = record_by_id[location.location_id]
            compiled = documents[location.location_id]
            ref = persist_compiled_location(self.project_dir, location.location_id, compiled)
            refs[location.location_id] = ref
            construct = compile_location_construct(location.location_id, compiled)
            views = build_walkthrough_views(location.location_id, construct, label=location.name)
            updated_locations.append(
                location.model_copy(
                    update={
                        "spatial": LocationSpatialSpec(
                            structures=list(item.map.structures),
                            navigable_areas=list(item.map.navigable_areas),
                            build_source=compiled.canonical_source,
                        ),
                        "spatial_construct": ref,
                        "camera_views": views,
                        "critical_prop_ids": [placement.prop_id for placement in item.prop_placements],
                    }
                )
            )
        world_path, _serialization_hash = persist_world_serialization(
            self.project_dir, documents.items()
        )
        registry_hash = load_registry().sha256
        construct_hashes = {key: value.construct_hash for key, value in refs.items()}
        updated_sublocations: list[SubLocationNode] = []
        for sublocation in graph.sublocations:
            parent_document = documents[sublocation.parent_location_id]
            ref = persist_compiled_location(
                self.project_dir,
                sublocation.location_id,
                parent_document,
                parent_location_id=sublocation.parent_location_id,
            )
            refs[sublocation.location_id] = ref
            construct_hashes[sublocation.location_id] = ref.construct_hash
            construct = compile_location_construct(
                sublocation.location_id,
                parent_document,
                parent_location_id=sublocation.parent_location_id,
            )
            updated_sublocations.append(
                sublocation.model_copy(
                    update={
                        "spatial_construct": ref,
                        "camera_views": build_walkthrough_views(
                            sublocation.location_id,
                            construct,
                            label=sublocation.name,
                        ),
                    }
                )
            )
        spatial_world = SpatialWorldNode(
            world_version=1,
            world_hash=world_hash(construct_hashes, registry_hash),
            registry_hash=registry_hash,
            construct_hashes=construct_hashes,
            construct_ref_map=refs,
            canonical_serialization_path=world_path,
            status="built",
        )
        self._build_documents = documents
        self.graph = graph.model_copy(
            update={
                "props": graph.props,
                "locations": updated_locations,
                "sublocations": updated_sublocations,
                "spatial_world": spatial_world,
                "beats": [],
                "frames": [],
                "video_clips": [],
                "pages": [],
                "dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[2]),
            }
        )
        self._save_graph(phase=2)
        return self._graph()

    def _phase2_descriptive_fallback(self, error: Exception) -> NarrativeGraphV5:
        """Preserve graph authoring when BUILD/compile/native construction fails."""

        graph = self._canonicalize_checkpoint_prop_ids(self._graph())
        scenes_by_location = {
            location.location_id: [
                scene for scene in graph.scenes if location.location_id in scene.location_ids
            ]
            for location in graph.locations
        }
        locations: list[LocationNode] = []
        refs: dict[str, Any] = {}
        for location in graph.locations:
            scenes = scenes_by_location[location.location_id]
            prop_ids = list(dict.fromkeys(value for scene in scenes for value in scene.prop_ids))
            failed_ref = location.spatial_construct.model_copy(
                update={
                    "construct_id": f"degraded:{location.location_id}",
                    "construct_hash": "",
                    "canonical_path": "",
                    "status": "failed",
                }
            )
            refs[location.location_id] = failed_ref
            locations.append(
                location.model_copy(
                    update={
                        "spatial": LocationSpatialSpec(
                            navigable_areas=["description_backed_unsolved"],
                            build_source="",
                        ),
                        "spatial_construct": failed_ref,
                        "camera_views": build_descriptive_views(
                            location.location_id,
                            label=location.name or location.location_id,
                            description=location.description,
                        ),
                        "critical_prop_ids": prop_ids,
                    }
                )
            )
        diagnostic = str(error)
        report = {
            "schemaVersion": 1,
            "mode": "description_fallback",
            "errorType": type(error).__name__,
            "diagnosticSha256": hashlib.sha256(diagnostic.encode("utf-8")).hexdigest(),
            "locationIds": [item.location_id for item in locations],
            "continued": True,
            "failedAt": "phase2_build",
            "generatedAt": _utc_now(),
        }
        report_path = self.project_dir / "reports" / "spatial_degraded.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        self._build_documents = {}
        self.graph = graph.model_copy(
            update={
                "locations": locations,
                "spatial_world": SpatialWorldNode(
                    registry_hash=load_registry().sha256,
                    construct_ref_map=refs,
                    status="failed",
                ),
                "beats": [],
                "frames": [],
                "video_clips": [],
                "pages": [],
                "dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[2]),
            }
        )
        self._save_graph(phase=2)
        return self._graph()

    @staticmethod
    def _beat_world_graph(
        graph: NarrativeGraphV5,
        documents: dict[str, CompiledSpatialDocument],
        scene: SceneNode,
    ) -> dict[str, Any]:
        """Expose the existing spatial world as a structured Beat input."""
        locations: list[dict[str, Any]] = []
        for location_id in scene.location_ids:
            location = next(
                item for item in graph.locations if item.location_id == location_id
            )
            document = documents.get(location_id)
            if document is None:
                locations.append(
                    {
                        "location": location.model_dump(mode="json"),
                        "build_source": "",
                        "world_hash": "",
                        "registry_hash": graph.spatial_world.registry_hash,
                        "entities": [
                            {"id": item.prop_id, "source": "location_description_fallback"}
                            for item in graph.props
                            if item.prop_id in scene.prop_ids
                        ],
                        "cast_spawns": [
                            {"name": spatial_spawn_token(item.name), "source": "graph_cast_fallback"}
                            for item in graph.cast
                            if item.cast_id in scene.cast_ids
                        ],
                        "rules": [],
                        "degraded": True,
                    }
                )
                continue
            scene_ir = document.scene_ir
            locations.append(
                {
                    "location": location.model_dump(mode="json"),
                    "build_source": document.canonical_source,
                    "world_hash": document.world_hash,
                    "registry_hash": document.registry_hash,
                    "entities": list(scene_ir.get("entities") or []),
                    "cast_spawns": list(scene_ir.get("cast") or []),
                    "rules": list(scene_ir.get("rules") or []),
                }
            )
        return {
            "mode": "existing_build_cast_only_acts",
            "world": graph.world.model_dump(mode="json"),
            "locations": locations,
        }

    @staticmethod
    def _spatial_input_files(graph: NarrativeGraphV5) -> list[dict[str, Any]]:
        """Build the ordered graph/story inputs for the Spatial Agent.

        Spatial authoring needs a compact, location-scoped handoff rather than
        the full mixed graph. The first input is the mechanical world/location/
        prop graph slice; the second is the approved story narrative. Scene
        requirements remain in the first input so prop coverage can be traced
        without making the story responsible for graph identity.
        """
        spatial_slice = build_spatial_world_slice(graph).model_dump(mode="json")
        # Preserve the pre-contract field name for existing prompt caches while
        # the typed slice uses the canonical ``cast`` collection internally.
        for location_slice in spatial_slice["location_slices"]:
            location_slice["visible_cast"] = location_slice.pop("cast")
        return [
            {
                "name": "world_location_props_graph.json",
                "role": "approved_world_location_props_graph",
                "content": spatial_slice,
            },
            {
                "name": "story.json",
                "role": "approved_story",
                "content": graph.story.model_dump(mode="json"),
            },
        ]

    def phase3_beats_and_acts(self) -> NarrativeGraphV5:
        """Author beats and ACTS, retaining prose beats if ACTS cannot compile."""

        if self._story_engine() == STORY_ENGINE_STORYATOM:
            return self._phase3_storyatom()
        try:
            return self._phase3_beats_and_acts_impl()
        except (SpatialLangCompileError, SpatialContractError) as exc:
            self._degrade_existing_spatial(exc, failed_at="phase3_acts")
            return self._phase3_beats_and_acts_impl()

    def _phase3_beats_and_acts_impl(self) -> NarrativeGraphV5:
        graph = self._graph()
        degraded_spatial = graph.spatial_world.status == "failed"
        documents: dict[str, CompiledSpatialDocument] = dict(self._build_documents)
        for location in graph.locations:
            if location.location_id not in documents and location.spatial.build_source:
                documents[location.location_id] = compile_build(location.spatial.build_source)

        numeric_beat_budget: int | None = None
        raw_beat_budget = self.config.get("beatBudget")
        if isinstance(raw_beat_budget, int) and not isinstance(raw_beat_budget, bool):
            numeric_beat_budget = raw_beat_budget
        elif isinstance(graph.project.frame_budget, int) and not isinstance(graph.project.frame_budget, bool):
            if graph.project.frame_budget > 0 and graph.project.frame_budget % 6 == 0:
                numeric_beat_budget = graph.project.frame_budget // 6

        scene_contexts = []
        scene_count = len(graph.scenes)
        allocations = allocate_scene_beat_counts(numeric_beat_budget, scene_count)
        effective_beat_budget = sum(allocations) if allocations else numeric_beat_budget
        for index, scene in enumerate(graph.scenes):
            target_beats_for_scene = allocations[index] if allocations else None
            cast_spawn_map = {
                item.cast_id: spatial_spawn_token(item.name)
                for item in graph.cast
                if item.cast_id in scene.cast_ids
            }
            spatial_scene_slice = build_spatial_scene_acts_slice(
                graph,
                scene,
                documents,
                cast_spawn_map=cast_spawn_map,
            )
            parent_nodes = {
                "project": graph.project.model_dump(mode="json"),
                "story": graph.story.model_dump(mode="json"),
                "events": [item.model_dump(mode="json") for item in graph.events],
                "world": graph.world.model_dump(mode="json"),
                "cast": [item.model_dump(mode="json") for item in graph.cast],
                "props": [item.model_dump(mode="json") for item in graph.props],
                "locations": [item.model_dump(mode="json") for item in graph.locations],
                "sublocations": [item.model_dump(mode="json") for item in graph.sublocations],
            }
            scene_contexts.append({
                "scene": scene.model_dump(mode="json"),
                "parent_nodes": parent_nodes,
                "scope": graph.project.scope,
                "beat_budget": effective_beat_budget,
                "frame_budget": (
                    effective_beat_budget * 6
                    if effective_beat_budget is not None
                    else graph.project.frame_budget
                ),
                "configured_beat_budget": numeric_beat_budget,
                "target_total_beats": effective_beat_budget,
                "target_beats_for_scene": target_beats_for_scene,
                "events": [
                    item.model_dump(mode="json") for item in graph.events if item.event_id in scene.event_ids
                ],
                "cast": [
                    item.model_dump(mode="json") for item in graph.cast if item.cast_id in scene.cast_ids
                ],
                "props": [
                    item.model_dump(mode="json") for item in graph.props if item.prop_id in scene.prop_ids
                ],
                "locations": [
                    item.model_dump(mode="json")
                    for item in graph.locations
                    if item.location_id in scene.location_ids
                ],
                "dialogue": [
                    item.model_dump(mode="json")
                    for item in graph.dialogue
                    if item.dialogue_id in scene.dialogue_ids
                ],
                "cast_spawn_map": cast_spawn_map,
                "spatial_acts_slice": spatial_scene_slice.model_dump(mode="json"),
                "spatial_acts_slice_hash": spatial_scene_slice.content_hash,
                "world_graph": self._beat_world_graph(graph, documents, scene),
                "world_serializations": {
                    location_id: (
                        documents[location_id].canonical_source
                        if location_id in documents
                        else ""
                    )
                    for location_id in scene.location_ids
                },
            })
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(scene_contexts) or 1)) as pool:
            outputs = list(pool.map(lambda value: self._call("beat", value), scene_contexts))
        repaired_outputs: list[tuple[ContractModel, dict[str, CompiledSpatialDocument]]] = []
        scene_context_by_id = {
            str(item["scene"]["scene_id"]): item for item in scene_contexts
        }
        beat_attempt_limit = self._attempt_limit(3)
        for scene_context, initial_output in zip(scene_contexts, outputs, strict=True):
            output = initial_output
            for repair_attempt in range(1, beat_attempt_limit + 1):
                errors = self._beat_output_reference_errors(output, graph)
                target_count = scene_context.get("target_beats_for_scene")
                if isinstance(target_count, int) and len(output.beats) != target_count:  # type: ignore[attr-defined]
                    errors.append(
                        f"scene {scene_context['scene']['scene_id']} must contain exactly "
                        f"{target_count} beats for the effective {effective_beat_budget}-beat budget; "
                        f"received {len(output.beats)}"
                    )
                compiled_acts: dict[str, CompiledSpatialDocument] = {}
                for beat in output.beats:  # type: ignore[attr-defined]
                    source = "\n".join(str(line).strip() for line in beat.act.lines if str(line).strip())
                    invalid_prefixes = [
                        line
                        for line in source.splitlines()
                        if line.strip() and not line.lstrip().startswith("A ")
                    ]
                    if invalid_prefixes:
                        errors.append(
                            f"beat {beat.id} act may contain A statements only: "
                            + ", ".join(invalid_prefixes)
                        )
                        continue
                    document = documents.get(beat.location_id)
                    if document is None:
                        if not degraded_spatial:
                            errors.append(
                                f"beat {beat.id} has no canonical world for {beat.location_id}"
                            )
                        continue
                    try:
                        compiled_acts[beat.id] = compile_acts(
                            source,
                            canonical_world=document.canonical_source,
                        )
                    except SpatialLangCompileError as exc:
                        # Beat owns dramatic intent, while spatial_act owns
                        # executable cast staging.  Beat output may therefore
                        # contain prop interaction shorthand (for example
                        # ``gra=prop_*``) that is not valid ACTS.  Keep the
                        # diagnostic for fallback clients, but do not reject a
                        # production run before spatial_act gets its chance to
                        # emit the authoritative cast-only tableau.
                        continue
                if not errors:
                    self._mark_call_downstream(output, "passed")
                    break
                self._mark_call_downstream(
                    output,
                    "failed",
                    ValueError("; ".join(errors)),
                )
                if repair_attempt >= beat_attempt_limit:
                    raise ValueError(
                        "Beat Agent contract repair failed: " + "; ".join(errors)
                    )
                output = self._call_targeted_repair(
                    "beat",
                    scene_context,
                    output,
                    self._beat_repair_diagnostics(output, errors),
                    attempt=repair_attempt,
                    directive_path="shared/G_directives/beat_repair.md",
                )
            # Beat owns the dramatic description and state bindings. The
            # spatial_act agent owns the executable cast staging against the
            # already-built SpatialLang world. Keep the Beat act as a
            # compatibility fallback for old clients/checkpoints, but make a
            # successful spatial_act result authoritative.
            scene_context = scene_context_by_id[str(output.scene_id)]  # type: ignore[attr-defined]
            scene_slice = SpatialSceneActsSlice.model_validate(scene_context["spatial_acts_slice"])
            for beat in output.beats:  # type: ignore[attr-defined]
                if degraded_spatial:
                    continue
                beat_payload = beat.model_dump(mode="json")
                spatial_beat_slice = build_spatial_beat_acts_slice(scene_slice, beat_payload)
                act_context = {
                    "beat": beat_payload,
                    "scene": scene_context["scene"],
                    "world_graph": self._beat_world_graph(
                        graph, documents, next(
                            item for item in graph.scenes
                            if item.scene_id == output.scene_id  # type: ignore[attr-defined]
                        ),
                    ),
                    "world_serialization": documents[beat.location_id].canonical_source,
                    "cast_spawn_map": scene_context["cast_spawn_map"],
                    "existing_act": {
                        "t": beat.act.t,
                        "lines": list(beat.act.lines),
                    },
                    "spatial_acts_slice": spatial_beat_slice.model_dump(mode="json"),
                    "spatial_acts_slice_hash": spatial_beat_slice.content_hash,
                }
                try:
                    spatial_act = self._call("spatial_act", act_context)
                except KeyError as exc:
                    # Older injected test clients and already-written local
                    # checkpoints do not know the new role. Their validated
                    # Beat A-lines remain a safe compatibility fallback; the
                    # production client always has the active contract.
                    if "spatial_act" not in str(exc):
                        raise
                    if beat.id not in compiled_acts:
                        raise SpatialContractError(
                            f"Beat act for {beat.id} is not valid ACTS and the client "
                            "does not provide spatial_act fallback"
                        ) from exc
                    continue

                act_attempt_limit = self._attempt_limit(3)
                for act_attempt in range(1, act_attempt_limit + 1):
                    assert isinstance(spatial_act, SpatialActOutput)
                    if spatial_act.beat_id != beat.id:  # type: ignore[attr-defined]
                        errors = [
                            f"spatial act beat_id {spatial_act.beat_id} does not match {beat.id}"
                        ]
                        repair_paths = ["/beat_id"]
                    else:
                        errors = [
                            f"beat {beat.id} spatial_act may contain A statements only: {line}"
                            for line in spatial_act.lines
                            if line.strip() and not line.lstrip().startswith("A ")
                        ]
                        repair_paths = ["/lines"] * len(errors)
                    compiled_act: CompiledSpatialDocument | None = None
                    if not errors:
                        try:
                            compiled_act = compile_acts(
                                "\n".join(spatial_act.lines),
                                canonical_world=documents[beat.location_id].canonical_source,
                            )
                        except SpatialLangCompileError as exc:
                            errors = [
                                f"beat {beat.id} SpatialLang ACTS: "
                                + ("; ".join(str(item.message) for item in exc.diagnostics) or str(exc))
                            ]
                            repair_paths = ["/lines"]
                    if not errors and compiled_act is not None:
                        compiled_acts[beat.id] = compiled_act
                        self._mark_call_downstream(spatial_act, "passed")
                        break
                    self._mark_call_downstream(
                        spatial_act,
                        "failed",
                        ValueError("; ".join(errors)),
                    )
                    if act_attempt >= act_attempt_limit:
                        raise SpatialContractError(
                            "Spatial Act contract repair failed: " + "; ".join(errors)
                        )
                    repair_diagnostics = [
                        {"message": error, "path": repair_paths[index] if index < len(repair_paths) else "/lines"}
                        for index, error in enumerate(errors)
                    ]
                    spatial_act = self._call_targeted_repair(
                        "spatial_act",
                        act_context,
                        spatial_act,
                        repair_diagnostics,
                        attempt=act_attempt,
                        directive_path="shared/G_directives/spatial_act_repair.md",
                    )
            repaired_outputs.append((output, compiled_acts))
        beats: list[BeatNode] = []
        seen_beat_ids: set[str] = set()
        for output, compiled_acts in repaired_outputs:
            for item in output.beats:  # type: ignore[attr-defined]
                compiled = compiled_acts.get(item.id)
                document = documents.get(item.location_id)
                # Beat agents run one call per scene with no shared id
                # namespace; de-collide mechanically so one scene's minted id
                # cannot invalidate the whole graph at save time.
                beat_id = item.id
                if beat_id in seen_beat_ids:
                    beat_id = f"{output.scene_id}__{item.id}"  # type: ignore[attr-defined]
                serial = 2
                while beat_id in seen_beat_ids:
                    beat_id = f"{output.scene_id}__{item.id}_{serial}"  # type: ignore[attr-defined]
                    serial += 1
                seen_beat_ids.add(beat_id)
                beats.append(
                    BeatNode(
                        beat_id=beat_id,
                        scene_id=output.scene_id,  # type: ignore[attr-defined]
                        ordinal=item.order,
                        location_id=item.location_id,
                        sublocation_id=item.sublocation_id,
                        time_of_day=item.time_of_day,
                        initial_action=item.initial_action,
                        resolving_action=item.resolving_action,
                        performance=[
                            PerformanceNote(cast_id=note.cast_id, note=note.note)
                            for note in item.performance
                        ],
                        dialogue_ids=item.dialogue_ids,
                        cast_states=[
                            EntityStateBinding(
                                entity_id=binding.entity_id,
                                state_id=binding.state_tag,
                                base_reset=binding.base_reset,
                            )
                            for binding in item.cast_states
                        ],
                        prop_states=[
                            EntityStateBinding(
                                entity_id=binding.entity_id,
                                state_id=binding.state_tag,
                                base_reset=binding.base_reset,
                            )
                            for binding in item.prop_states
                        ],
                        duration_target=item.duration_target,
                        narration=item.narration,
                        act=(
                            ActRef(
                                timestamp=item.act.t,
                                lines=list(compiled.statements),
                                source=compiled.canonical_source,
                                source_hash=compiled.source_hash,
                                act_hash=compiled.world_hash,
                                construct_hash=graph.spatial_world.construct_hashes[
                                    item.sublocation_id or item.location_id
                                ],
                                world_hash=graph.spatial_world.world_hash,
                                world_version=graph.spatial_world.world_version,
                                status="compiled",
                            )
                            if compiled is not None and document is not None
                            else ActRef(
                                timestamp=item.act.t,
                                lines=list(item.act.lines),
                                source="\n".join(item.act.lines) + "\n",
                                source_hash=hashlib.sha256(
                                    ("\n".join(item.act.lines) + "\n").encode("utf-8")
                                ).hexdigest(),
                                status="failed",
                            )
                        ),
                    )
                )
        scene_entities = {
            scene.scene_id: {*scene.cast_ids, *scene.prop_ids} for scene in graph.scenes
        }
        beats, issues = apply_state_continuity(
            beats,
            cast=graph.cast,
            props=graph.props,
            scene_entities=scene_entities,
        )
        self.continuity_issues = issues
        errors = [item for item in issues if item.severity == "error"]
        if errors:
            raise ValueError("mechanical continuity validation failed: " + "; ".join(item.message for item in errors))

        project = graph.project
        if (
            effective_beat_budget is not None
            and isinstance(project.frame_budget, int)
            and project.frame_budget < effective_beat_budget * 6
        ):
            project = project.model_copy(
                update={"frame_budget": effective_beat_budget * 6}
            )
        self.graph = graph.model_copy(
            update={
                "project": project,
                "beats": beats,
                "frames": [],
                "video_clips": [],
                "pages": [],
                # scene/beat/act records MUST clear here or direct_script_status
                # wedges in generating_script; entity records survive to drive
                # a scoped reference re-render.
                "dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[3]),
            }
        )
        self._save_graph(phase=3)
        return self._graph()

    def phase4_frames(
        self,
        *,
        auto_curate_timeline: bool = True,
        run_validator: bool = False,
    ) -> NarrativeGraphV5:
        """Author frames, then render them natively, with spatial fallback."""

        if self._story_engine() == STORY_ENGINE_STORYATOM:
            return self._phase4_storyatom()

        try:
            return self._phase4_frames_impl(
                auto_curate_timeline=auto_curate_timeline,
                run_validator=run_validator,
            )
        except (SpatialContractError, OSError) as exc:
            self._degrade_existing_spatial(exc, failed_at="phase4_native_solve")
            return self._phase4_frames_impl(
                auto_curate_timeline=auto_curate_timeline,
                run_validator=False,
            )

    def _degrade_existing_spatial(self, error: Exception, *, failed_at: str) -> None:
        graph = self._graph()
        refs: dict[str, Any] = {}
        locations: list[LocationNode] = []
        for location in graph.locations:
            failed_ref = location.spatial_construct.model_copy(
                update={"construct_hash": "", "canonical_path": "", "status": "failed"}
            )
            refs[location.location_id] = failed_ref
            descriptive_views = build_descriptive_views(
                location.location_id,
                label=location.name or location.location_id,
                description=location.description,
            )
            # If references were already rendered before a later native solve
            # failed, retain their cell attachments on the semantic slots.
            for index, view in enumerate(descriptive_views):
                if index < len(location.camera_views):
                    view.asset_path = location.camera_views[index].asset_path
                    view.untagged_asset_path = location.camera_views[index].untagged_asset_path
            locations.append(
                location.model_copy(
                    update={
                        "spatial_construct": failed_ref,
                        "camera_views": descriptive_views,
                    }
                )
            )
        diagnostic = str(error)
        report_path = self.project_dir / "reports" / "spatial_degraded.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(
                {
                    "schemaVersion": 1,
                    "mode": "description_fallback",
                    "errorType": type(error).__name__,
                    "diagnosticSha256": hashlib.sha256(diagnostic.encode("utf-8")).hexdigest(),
                    "locationIds": [item.location_id for item in locations],
                    "continued": True,
                    "failedAt": failed_at,
                    "generatedAt": _utc_now(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        self.graph = graph.model_copy(
            update={
                "locations": locations,
                "spatial_world": graph.spatial_world.model_copy(
                    update={
                        "world_hash": "",
                        "construct_hashes": {},
                        "construct_ref_map": refs,
                        "canonical_serialization_path": "",
                        "status": "failed",
                    }
                ),
                "frames": [],
            }
        )
        self._save_graph()

    def _phase4_frames_impl(
        self,
        *,
        auto_curate_timeline: bool = True,
        run_validator: bool = False,
    ) -> NarrativeGraphV5:
        self._ensure_project_cover_at_frame_generation_start()
        graph = self._graph()
        degraded_spatial = graph.spatial_world.status == "failed"
        # Six-camera ensemble is a Spatial previz feature only. On spatial
        # bypass / failed spatial, author one editorial frame per beat from
        # prose (never invent six mechanical cameras).
        use_six_camera = (
            not degraded_spatial and graph.spatial_world.status == "built"
        )
        locations = {item.location_id: item for item in graph.locations}
        frames: list[FrameNode] = []
        updated_beats: list[BeatNode] = []
        for beat in narrative_beat_order(graph):
            entity_ids = list(
                dict.fromkeys(
                    [
                        *(item.cast_id for item in beat.performance),
                        *(item.entity_id for item in beat.cast_states),
                        *(item.entity_id for item in beat.prop_states),
                    ]
                )
            )
            if use_six_camera:
                candidates = solve_six_camera_ensemble(beat.beat_id, entity_ids=entity_ids)
            else:
                candidates = ()
            beat_frames: list[FrameNode] = []
            location = locations.get(beat.location_id) or (
                graph.locations[0] if graph.locations else None
            )
            performance_detail = "; ".join(
                f"{item.cast_id}: {item.note}" for item in beat.performance
            )
            if not use_six_camera:
                # Single-frame bypass path (product frame_handler cardinality).
                frame_id = f"frame_{beat.beat_id}_01"
                location_name = location.name if location else ""
                location_desc = location.description if location else ""
                frame = FrameNode(
                    frame_id=frame_id,
                    beat_id=beat.beat_id,
                    scene_id=beat.scene_id,
                    camera_ordinal=None,
                    camera=None,
                    source_ordinal=1,
                    location_id=beat.location_id,
                    sublocation_id=beat.sublocation_id,
                    visible_entity_ids=entity_ids,
                    bound_states=[*beat.cast_states, *beat.prop_states],
                    image_prompt=(
                        f"{graph.project.media_style_prefix} {beat.initial_action} "
                        f"Then: {beat.resolving_action}. "
                        f"{location_name}: {location_desc}. "
                        f"Performance: {performance_detail or 'follow the beat action'}."
                    ).strip(),
                )
                beat_frames.append(frame)
                frames.append(frame)
                selections = (
                    [
                        TimelineFrameSelection(
                            frame_id=frame.frame_id,
                            duration_seconds=min(15.0, max(1.0, beat.duration_target / 2)),
                        )
                    ]
                    if auto_curate_timeline
                    else []
                )
                updated_beats.append(
                    beat.model_copy(
                        update={
                            "timeline_slot": TimelineSlot(
                                frames=selections,
                                frame_ids=[frame.frame_id],
                            )
                        }
                    )
                )
                continue
            if location is None:
                raise SpatialContractError(
                    f"Phase 4 requires a location for beat {beat.beat_id}"
                )
            for candidate in candidates:
                selected = select_location_views(
                    candidate.role,
                    location.camera_views,
                    visible_surface_ids=entity_ids,
                    max_k=4,
                )
                frame_id = f"frame_{beat.beat_id}_{candidate.ordinal:02d}"
                frame = FrameNode(
                    frame_id=frame_id,
                    beat_id=beat.beat_id,
                    scene_id=beat.scene_id,
                    camera_ordinal=candidate.ordinal,
                    camera=CameraIntent(
                        role=candidate.role,  # type: ignore[arg-type]
                        shot_scale=candidate.shot_scale,
                        elevation=candidate.elevation,
                        azimuth_degrees=candidate.azimuth_degrees,
                        target_entity_ids=list(candidate.target_entity_ids),
                        framing_notes=f"mechanical 2x4 cell {candidate.grid_row},{candidate.grid_column}",
                    ),
                    location_id=beat.location_id,
                    visible_entity_ids=entity_ids,
                    bound_states=[*beat.cast_states, *beat.prop_states],
                    annotations=[],
                    selected_location_view_ids=[item.view.view_id for item in selected],
                    image_prompt=(
                        f"{graph.project.media_style_prefix} {beat.initial_action} "
                        f"Then: {beat.resolving_action}. {location.name}: {location.description}. "
                        f"Performance: {performance_detail or 'follow the beat action'}. "
                        f"Camera: {candidate.shot_scale} {candidate.role}, "
                        f"{candidate.elevation} elevation, azimuth {candidate.azimuth_degrees:g} degrees."
                    ).strip(),
                )
                if degraded_spatial:
                    # The six camera intents remain useful editorial coverage,
                    # but are explicitly prose-level rather than solved native
                    # geometry. Location-grid and entity refs drive rendering.
                    beat_frames.append(frame)
                    frames.append(frame)
                    continue
                construct_ref = location.spatial_construct
                construct = load_location_construct(
                    self.project_dir,
                    location_id=location.location_id,
                    ref={
                        "location_id": location.location_id,
                        "construct_id": construct_ref.construct_id,
                        "construct_path": construct_ref.canonical_path,
                        "construct_hash": construct_ref.construct_hash,
                        "revision": construct_ref.revision,
                        "status": construct_ref.status,
                    },
                )
                if construct is None:
                    raise SpatialContractError(
                        f"Phase 4 requires native construct {construct_ref.canonical_path!r} "
                        f"for {location.location_id}"
                    )
                spatial_frame_slice = build_spatial_frame_acts_slice(
                    graph,
                    beat,
                    frame,
                    construct_hash=construct.construct_hash,
                )
                scene = resolve_graph_v5_frame_scene(
                    construct,
                    graph,
                    beat,
                    frame,
                    spatial_slice=spatial_frame_slice.model_dump(mode="json"),
                )
                rendered = render_native_frame_artifacts(
                    self.project_dir,
                    frame_id=frame_id,
                    scene=scene,
                )
                artifacts = dict(rendered["artifacts"])
                clean = artifacts["clean_pov"]
                review = artifacts["review_pov"]
                plan_artifact = artifacts["plan"]
                canonical_camera = dict(scene["canonical_camera"])
                eye = canonical_camera.get("eye") or {}
                look_at = canonical_camera.get("look_at") or {}
                up = canonical_camera.get("up") or {}
                labels: dict[str, str] = {
                    item.cast_id: str(item.name or item.cast_id) for item in graph.cast
                }
                labels.update({item.prop_id: str(item.name or item.prop_id) for item in graph.props})
                states = {item.entity_id: item.state_id for item in frame.bound_states}
                performance = {item.cast_id: item.note for item in beat.performance}
                annotations: list[FrameAnnotation] = []
                for placement in scene["placements"]:
                    projection = placement.get("screen_projection") or {}
                    if projection.get("off_screen"):
                        continue
                    x_norm = projection.get("x_norm")
                    screen_x = 0.5 if x_norm is None else max(0.02, min(0.98, (float(x_norm) + 1.0) / 2.0))
                    vertical = str(projection.get("vertical_screen") or "level")
                    screen_y = 0.28 if vertical == "high" else 0.72 if vertical == "low" else 0.52
                    entity_id = str(placement["entity_id"])
                    detail = labels.get(entity_id, entity_id)
                    if states.get(entity_id):
                        detail += f" · state={states[entity_id]}"
                    if performance.get(entity_id):
                        detail += f" · {performance[entity_id]}"
                    annotations.append(
                        FrameAnnotation(
                            entity_id=entity_id,
                            text=detail,
                            screen_x=round(screen_x, 4),
                            screen_y=screen_y,
                            leader_line=len(entity_ids) > 2,
                        )
                    )
                act_payload = {
                    "schema_version": 2,
                    "frame_id": frame_id,
                    "beat_id": beat.beat_id,
                    "scene_id": beat.scene_id,
                    "world_version": graph.spatial_world.world_version,
                    "world_hash": graph.spatial_world.world_hash,
                    "location_id": location.location_id,
                    "location_construct_path": construct_ref.canonical_path,
                    "location_construct_hash": construct.construct_hash,
                    "act_hash": beat.act.act_hash,
                    "intent_hash": scene["intent_hash"],
                    "solve_hash": scene["solve_hash"],
                    "camera": canonical_camera,
                    "placements": scene["placements"],
                    "annotations": [item.model_dump(mode="json") for item in annotations],
                    "clean_pov_path": clean["path"],
                    "review_pov_path": review["path"],
                    "plan_path": plan_artifact["path"],
                    "artifacts": artifacts,
                    "validation": scene["validation"],
                    "source": "native3d_graph_v5",
                    "spatial_acts_slice": spatial_frame_slice.model_dump(mode="json"),
                    "spatial_acts_slice_hash": spatial_frame_slice.content_hash,
                }
                act_target = act_frame_path(
                    self.project_dir,
                    scene_id=beat.scene_id,
                    beat_id=beat.beat_id,
                    frame_id=frame_id,
                )
                act_target.parent.mkdir(parents=True, exist_ok=True)
                act_target.write_text(
                    json.dumps(act_payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                act_rel = act_target.relative_to(self.project_dir).as_posix()
                act_hash = hashlib.sha256(act_target.read_bytes()).hexdigest()
                frame = frame.model_copy(
                    update={
                        "annotations": annotations,
                        "previs_artifact_id": clean["path"],
                        "act_frame": ActFrameRef(
                            world_version=graph.spatial_world.world_version,
                            construct_hash=construct.construct_hash,
                            intent_hash=scene["intent_hash"],
                            solve_hash=scene["solve_hash"],
                            act_hash=beat.act.act_hash,
                            artifact_id=act_rel,
                            content_hash=act_hash,
                            clean_pov_artifact_id=clean["path"],
                            clean_pov_hash=clean["sha256"],
                            review_pov_artifact_id=review["path"],
                            review_pov_hash=review["sha256"],
                            plan_artifact_id=plan_artifact["path"],
                            plan_hash=plan_artifact["sha256"],
                            camera=CameraPose(
                                eye=(float(eye.get("x") or 0.0), float(eye.get("y") or 0.0), float(eye.get("z") or 0.0)),
                                target=(float(look_at.get("x") or 0.0), float(look_at.get("y") or 0.0), float(look_at.get("z") or 0.0)),
                                fov_degrees=float(canonical_camera.get("fov_deg") or 48.0),
                                basis=(float(up.get("x") or 0.0), float(up.get("y") or 1.0), float(up.get("z") or 0.0)),
                            ),
                            frustum=CameraFrustum(
                                near=0.1,
                                far=1000.0,
                                horizontal_fov_degrees=float(canonical_camera.get("fov_deg") or 48.0),
                                vertical_fov_degrees=float(canonical_camera.get("fov_deg") or 48.0) * 9.0 / 16.0,
                            ),
                            validation=dict(scene["validation"]),
                            status="validated",
                        ),
                        "act_frame_hash": act_hash,
                        "image_prompt": (
                            frame.image_prompt
                            + "\nNative blocking annotations: "
                            + "; ".join(item.text for item in annotations)
                        ).strip(),
                    }
                )
                beat_frames.append(frame)
                frames.append(frame)
            selections = (
                [
                    TimelineFrameSelection(
                        frame_id=item.frame_id,
                        duration_seconds=min(15.0, max(1.0, beat.duration_target / 2)),
                    )
                    for item in beat_frames[:2]
                ]
                if auto_curate_timeline
                else []
            )
            updated_beats.append(
                beat.model_copy(
                    update={
                        "timeline_slot": TimelineSlot(
                            frames=selections,
                            frame_ids=[item.frame_id for item in beat_frames],
                        )
                    }
                )
            )
        self.graph = graph.model_copy(
            update={
                "beats": updated_beats,
                "frames": frames,
                "video_clips": [],
                "frame_grids": [],
                "exports": [],
                "pages": [],
                "dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[4]),
            }
        )
        self._save_graph(phase=4)
        if run_validator and not degraded_spatial:
            output = self._call(
                "frame_validator",
                {
                    "graph": self._phase_context(self._graph()),
                    "approved_beats": [
                        item.model_dump(mode="json") for item in self._graph().beats
                    ],
                    "mechanical_frames": [
                        item.model_dump(mode="json") for item in self._graph().frames
                    ],
                },
            )
            assert isinstance(output, FrameValidatorOutput)
            if not output.valid or output.errors:
                error = ValueError(
                    "frame validator rejected mechanical plan: "
                    + "; ".join(output.errors or ["valid=false"])
                )
                self._mark_call_downstream(output, "failed", error)
                raise error
            self._mark_call_downstream(output, "passed")
        return self._graph()

    def _ensure_project_cover_at_frame_generation_start(self) -> None:
        """Ensure the project poster exists before any frame work begins.

        Primary cover generation runs at the end of reference_build (stage 2 /
        entity-reference media). This is a safety net for older projects that
        reached frame generation without a poster.
        """
        skills_dir = Path(__file__).resolve().parents[1] / "agent" / "skills"
        pipeline_run_id = str(
            self.config.get("runId")
            or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
            or f"ensemble-cover-{self.project_dir.name}"
        )

        def stream_subprocess(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            # Unit/injected-client runs must remain deterministic and must not
            # attempt a real image-generation sidecar. The cover module then
            # takes its existing local fallback path. Live runs lazily set
            # self.client, so gate on injection rather than presence — the
            # presence check forced every production cover to the fallback.
            if self._client_injected:
                command = args[0] if args else kwargs.get("cmd", [])
                return subprocess.CompletedProcess(command, 1, "", "injected client")
            return run_project_cover_subprocess(*args, **kwargs)

        context = build_project_cover_context(
            skills_dir=skills_dir,
            pipeline_run_id=pipeline_run_id,
            phase="phase_4_frames",
            stream_subprocess=stream_subprocess,
            log=lambda message, *_args: None,
            log_ok=lambda message: None,
            log_warn=lambda message: None,
        )
        if self._client_injected:
            # Same determinism contract as stream_subprocess above: injected-
            # client runs must not construct a live LLM client for the cover
            # summary either (the attempt trips the process-wide xai.chat
            # breaker in test runs). The deterministic fallback payload is
            # byte-identical to what a failed live call produces.
            context = replace(
                context,
                build_project_cover_summary=lambda project_dir: build_project_cover_summary(
                    project_dir,
                    log_warn=lambda message: None,
                    use_llm=False,
                ),
            )
        ensure_project_cover_art(
            self.project_dir,
            dry_run=False,
            reason="frame_generation_start",
            context=context,
        )

    def _active_scopes(self) -> tuple[str, ...]:
        """Active scope passes: the graph's primary scope plus config extras."""
        return active_project_scopes(self.config, self._graph().project.scope)

    def phase5_scope_plan(
        self,
        *,
        multi_frame_r2v_verified: bool,
        confirm_media_spend: bool,
    ) -> Phase5Plan:
        graph = self._graph()
        scopes = self._active_scopes()
        plan = build_phase5_plan(
            graph, multi_frame_r2v_verified=multi_frame_r2v_verified, scopes=scopes
        )
        authoring: dict[str, Any] = {}
        if "comic" in scopes:
            plan = replace(plan, pages=self._comic_page_layout(graph, authoring))
        if "trailer" in scopes:
            selected_beats = self._trailer_selected_beats(graph, authoring)
            clips_by_beat = {item.beat_id: item for item in plan.clips}
            trailer_clips = tuple(clips_by_beat[beat_id] for beat_id in selected_beats)
            plan = replace(plan, trailer_clips=trailer_clips)
            if "film" not in scopes:
                # No film pass: only the selected cut is rendered/exported.
                plan = replace(plan, clips=trailer_clips)
        if not confirm_media_spend:
            plan = replace(
                plan,
                blockers=(*plan.blockers, "media generation awaits explicit cost confirmation"),
                requires_cost_confirmation=True,
            )
        target = self.project_dir / "reports" / "phase5_plan.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized_plan = asdict(plan)
        serialized_plan["pages"] = [
            page.model_dump(mode="json") for page in plan.pages
        ]
        target.write_text(
            json.dumps(serialized_plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        authoring_target = self.project_dir / "reports" / "scope_authoring.json"
        authoring_target.write_text(
            json.dumps(authoring, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        if "comic" in scopes:
            self.graph = graph.model_copy(update={"pages": list(plan.pages)})
        self.phase5_plan = plan
        self._save_graph(phase=5)
        return plan

    def _comic_page_layout(
        self, graph: NarrativeGraphV5, authoring: dict[str, Any]
    ) -> tuple[PageNode, ...]:
        """The pages this issue is made of.

        Story Atom's `pages` phase IS the comic's layout pass, and deliberately
        a single one: panel count, panel size and the page turn are one
        decision taken over the whole issue, because deciding them per unit
        produced an issue that was 49% undrawable (vendor pipeline.phase_pages).
        It authors the panels, places the dialogue, and writes the result as the
        scenes, beats and frames the comic is made of.

        The wire's own `page_batch` agent predates that — it was the layout back
        when the wire authored its own story — so running it afterwards lays the
        issue out twice, exactly as `trailer_cut` cut a trailer twice (see
        :meth:`_trailer_selected_beats`). It re-derives pages scene by scene
        from a graph that already has them, and its own validator then rejects
        the result: live 2026-08-05, `Interknotted ep 1` died at

            ValueError: page page_scene_003_2 frame frame_beat_scene_003_01_...
            is not attached to one of its beats

        after three repair attempts, taking the whole video_generation job with
        it. The page ids in that error are the tell — the graph's pages were
        page_001..page_030 from the vendor, and nothing on the graph is named
        page_scene_003_2.

        Under the Story Atom engine the authored pages ARE the layout. The
        retained in-process ensemble lane keeps its own page_batch pass, which
        is still the right answer when the wire did the authoring.

        Leaving ``authoring`` without a "comic" key is deliberate and matches
        the trailer: nothing reads it (only the "trailer" selection is consumed,
        by media_plan.scoped_render_plan and
        workspace_progress_v5._clip_selection_beat_ids).

        The engine alone is NOT the question, which is why this asks
        ``storyatom_authors_pages`` rather than whether comic is an active
        scope. The vendor's phase plan comes from the PRIMARY ``projectScope``
        (adapter.project_scope), so a film+comic mix runs the film plan and
        never runs `pages` at all -- its graph carries no vendor layout, and
        short-circuiting on the engine alone would hand the render an empty
        issue. Those pages are the wire's to lay out, from the beats and frames
        the film plan authored.
        """
        if self._story_engine() == STORY_ENGINE_STORYATOM and storyatom_authors_pages(
            self.project_dir
        ):
            return tuple(graph.pages)
        return self._phase5_comic_pass(graph, authoring)

    def _phase5_comic_pass(
        self, graph: NarrativeGraphV5, authoring: dict[str, Any]
    ) -> tuple[PageNode, ...]:
        page_outputs: list[PageBatchOutput] = []
        with ThreadPoolExecutor(max_workers=min(4, self.max_workers)) as pool:
            futures = {
                pool.submit(
                    self._call,
                    "page_batch",
                    self._phase5_page_context(graph, scene.scene_id),
                ): scene.scene_id
                for scene in sorted(graph.scenes, key=lambda item: item.ordinal)
            }
            for future, scene_id in futures.items():
                output = future.result()
                assert isinstance(output, PageBatchOutput)
                page_attempt_limit = self._attempt_limit(3)
                for attempt in range(1, page_attempt_limit + 1):
                    try:
                        self._validate_page_batch_output(output, graph, scene_id)
                        self._mark_call_downstream(output, "passed")
                        break
                    except ValueError as exc:
                        self._mark_call_downstream(output, "failed", exc)
                        if attempt >= page_attempt_limit:
                            raise
                        output = self._call_targeted_repair(
                            "page_batch",
                            self._phase5_page_context(graph, scene_id),
                            output,
                            self._page_repair_diagnostics(output, exc),
                            attempt=attempt,
                            directive_path="shared/G_directives/page_batch_repair.md",
                        )
                page_outputs.append(output)
                authoring.setdefault("comic", {})[scene_id] = output.model_dump(mode="json")
        return tuple(
            page
            for output in sorted(page_outputs, key=lambda item: next(
                scene.ordinal for scene in graph.scenes if scene.scene_id == item.scene_id
            ))
            for page in self._page_nodes_from_output(output)
        )

    def _trailer_selected_beats(
        self, graph: NarrativeGraphV5, authoring: dict[str, Any]
    ) -> tuple[str, ...]:
        """The beats a trailer renders clips for.

        Story Atom's `cut` phase IS the trailer's editorial pass: at stage 3 it
        selects shots across the finished graph and orders them for effect,
        writing the result as the very scenes and beats the trailer is made of.

        The wire's own `trailer_cut` agent predates that — it was the selection
        back when the wire authored its own story — so running it afterwards cut
        the piece twice: it threw away what the vendor had chosen and capped
        every trailer at exactly three clips, because
        :meth:`_validate_trailer_cut_output` requires one hook, one escalation
        and one button and nothing else. Live 2026-08-04: a cut of 12 beats and
        19 frames rendered 3 clips.

        Under the Story Atom engine the authored beat order IS the selection.
        The retained in-process ensemble lane keeps its own trailer_cut pass,
        which is still the right answer when the wire did the authoring.

        Leaving ``authoring`` without a "trailer" key is deliberate: every
        reader of ``reports/scope_authoring.json`` treats an absent selection as
        "no narrowing applies" and falls back to the full beat set — which is
        now exactly the truth (media_plan.scoped_render_plan returns the plan
        unchanged; workspace_progress_v5._clip_selection_beat_ids returns None).
        """
        if self._story_engine() == STORY_ENGINE_STORYATOM:
            return tuple(beat.beat_id for beat in narrative_beat_order(graph))
        return self._phase5_trailer_pass(graph, authoring)

    def _phase5_trailer_pass(
        self, graph: NarrativeGraphV5, authoring: dict[str, Any]
    ) -> tuple[str, ...]:
        output = self._call("trailer_cut", self._phase5_trailer_context(graph))
        assert isinstance(output, TrailerCutOutput)
        trailer_attempt_limit = self._attempt_limit(3)
        for trailer_attempt in range(1, trailer_attempt_limit + 1):
            try:
                selected_beats = self._validate_trailer_cut_output(output, graph)
                self._mark_call_downstream(output, "passed")
                break
            except ValueError as exc:
                self._mark_call_downstream(output, "failed", exc)
                if trailer_attempt >= trailer_attempt_limit:
                    raise
                output = self._call_targeted_repair(
                    "trailer_cut",
                    self._phase5_trailer_context(graph),
                    output,
                    self._trailer_repair_diagnostics(output, exc),
                    attempt=trailer_attempt,
                    directive_path="shared/G_directives/trailer_cut_repair.md",
                )
        authoring["trailer"] = output.model_dump(mode="json")
        return selected_beats

    def _phase5_authoring_context(self, graph: NarrativeGraphV5) -> dict[str, Any]:
        return {
            "graph": self._phase_context(graph),
            "approved_beats": [item.model_dump(mode="json") for item in narrative_beat_order(graph)],
            "approved_frames": [item.model_dump(mode="json") for item in graph.frames],
            "dialogue": [item.model_dump(mode="json") for item in graph.dialogue],
        }

    def _phase5_page_context(self, graph: NarrativeGraphV5, scene_id: str) -> dict[str, Any]:
        scene = next(item for item in graph.scenes if item.scene_id == scene_id)
        context = self._phase5_authoring_context(graph)
        context.update(
            {
                "approved_scene": scene.model_dump(mode="json"),
                "scene_beats": [
                    item.model_dump(mode="json")
                    for item in narrative_beat_order(graph)
                    if item.scene_id == scene_id
                ],
            }
        )
        return context

    def _phase5_trailer_context(self, graph: NarrativeGraphV5) -> dict[str, Any]:
        context = self._phase5_authoring_context(graph)
        context["selection_constraints"] = {
            "required_roles": ["hook", "escalation", "button"],
            "project_id": graph.project.project_id,
            "frame_range_target": graph.project.frame_budget,
            "ending_policy": "withhold the ending event from the button when possible",
            "coverage_policy": (
                "select only the few strongest story points; preserve awareness of the full film "
                "but do not reproduce every beat"
            ),
            "dialogue_policy": (
                "when a selected beat has approved dialogue, cite its exact dialogue ID and use "
                "the approved wording in the slot narration or dialogue intent"
            ),
        }
        return context

    @staticmethod
    def _validate_page_batch_output(
        output: PageBatchOutput,
        graph: NarrativeGraphV5,
        scene_id: str,
    ) -> tuple[str, ...]:
        if output.scene_id != scene_id:
            raise ValueError(f"page batch returned scene {output.scene_id}; expected {scene_id}")
        scene_beats = {
            item.beat_id for item in graph.beats if item.scene_id == scene_id
        }
        frame_by_id = {item.frame_id: item for item in graph.frames}
        seen_beats: list[str] = []
        numbers = [page.number for page in output.pages]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"page batch {scene_id} page numbers must be contiguous from 1")
        for page in output.pages:
            for beat_id in page.beats:
                if beat_id not in scene_beats:
                    raise ValueError(f"page {page.id} references unknown scene beat {beat_id}")
                seen_beats.append(beat_id)
            for frame_id in page.frames:
                frame = frame_by_id.get(frame_id)
                if frame is None or frame.scene_id != scene_id:
                    raise ValueError(f"page {page.id} references unknown scene frame {frame_id}")
                if frame.beat_id not in page.beats:
                    raise ValueError(
                        f"page {page.id} frame {frame_id} is not attached to one of its beats"
                    )
        if set(seen_beats) != scene_beats or len(seen_beats) != len(set(seen_beats)):
            raise ValueError(f"page batch {scene_id} must represent each scene beat exactly once")
        return tuple(seen_beats)

    @staticmethod
    def _page_repair_diagnostics(output: PageBatchOutput, error: Exception) -> list[dict[str, Any]]:
        payload = output.model_dump(mode="json")
        message = str(error)
        match = re.search(r"page ([a-z0-9_]+)", message, flags=re.IGNORECASE)
        page_index = next(
            (
                index for index, item in enumerate(payload.get("pages") or [])
                if isinstance(item, dict) and str(item.get("id") or "") == (match.group(1) if match else "")
            ),
            None,
        )
        lowered = message.lower()
        if "number" in lowered or "order" in lowered:
            field = "number"
        elif "frame" in lowered:
            field = "frames"
        elif "beat" in lowered:
            field = "beats"
        else:
            field = "pages"
        return [
            {
                "path": f"/pages/{page_index}/{field}" if page_index is not None else "/pages",
                "node_id": match.group(1) if match else "page_collection",
                "field": field,
                "problem": message,
                "expected": "Preserve valid page assignments and cover every approved scene beat exactly once.",
            }
        ]

    @staticmethod
    def _page_nodes_from_output(output: PageBatchOutput) -> tuple[PageNode, ...]:
        return tuple(
            PageNode(
                page_id=f"page_{output.scene_id}_{page.number:02d}",
                scene_id=output.scene_id,
                number=page.number,
                beat_ids=list(page.beats),
                frame_ids=list(page.frames),
                dialogue_map=list(page.dialogue_map),
                onomatopoeia_cues=list(page.onomatopoeia_cues),
            )
            for page in output.pages
        )

    @staticmethod
    def _validate_trailer_cut_output(
        output: TrailerCutOutput,
        graph: NarrativeGraphV5,
    ) -> tuple[str, ...]:
        if output.source_project != graph.project.project_id:
            raise ValueError(
                f"trailer cut source_project {output.source_project} does not match "
                f"{graph.project.project_id}"
            )
        beats = {item.beat_id: item for item in graph.beats}
        frames = {item.frame_id: item for item in graph.frames}
        roles = [slot.role for slot in output.slots]
        if set(roles) != {"hook", "escalation", "button"} or len(roles) != 3:
            raise ValueError("trailer cut must contain exactly one hook, escalation, and button")
        if [slot.order for slot in output.slots] != [1, 2, 3]:
            raise ValueError("trailer cut slot order must be 1, 2, 3")
        selected: list[str] = []
        for slot in output.slots:
            beat = beats.get(slot.beat)
            if beat is None:
                raise ValueError(f"trailer slot {slot.role} references unknown beat {slot.beat}")
            for frame_id in slot.reuse_frames:
                frame = frames.get(frame_id)
                if frame is None or frame.beat_id != beat.beat_id:
                    raise ValueError(
                        f"trailer slot {slot.role} references frame {frame_id} outside beat {beat.beat_id}"
                    )
            for dialogue_id in slot.dialogue_ids:
                if dialogue_id not in {item.dialogue_id for item in graph.dialogue}:
                    raise ValueError(
                        f"trailer slot {slot.role} references unknown dialogue {dialogue_id}"
                    )
            if beat.dialogue_ids and not set(slot.dialogue_ids).intersection(beat.dialogue_ids):
                raise ValueError(
                    f"trailer slot {slot.role} must carry approved dialogue from beat {beat.beat_id}"
                )
            selected.append(beat.beat_id)
        return tuple(selected)

    @staticmethod
    def _trailer_repair_diagnostics(output: TrailerCutOutput, error: Exception) -> list[dict[str, Any]]:
        payload = output.model_dump(mode="json")
        message = str(error)
        match = re.search(r"slot ([a-z0-9_]+)", message, flags=re.IGNORECASE)
        slot_index = next(
            (
                index for index, item in enumerate(payload.get("slots") or [])
                if isinstance(item, dict) and str(item.get("role") or "") == (match.group(1) if match else "")
            ),
            None,
        )
        lowered = message.lower()
        if "dialogue" in lowered:
            field = "dialogue_ids"
        elif "frame" in lowered:
            field = "reuse_frames"
        elif "beat" in lowered:
            field = "beat"
        elif "source_project" in lowered:
            field = "source_project"
        else:
            field = "slots"
        return [
            {
                "path": f"/slots/{slot_index}/{field}" if slot_index is not None else "/slots",
                "node_id": match.group(1) if match else "slot_collection",
                "field": field,
                "problem": message,
                "expected": "Preserve approved beat/frame/dialogue IDs and the required three trailer roles.",
            }
        ]

    def approve_gate(self, name: str, actor: str) -> None:
        graph = self._graph()
        if not actor:
            raise ValueError("gate approval actor is required")
        order = list(GATE_ORDER)
        if name not in order:
            raise ValueError(f"unknown gate: {name}")
        position = order.index(name)
        for prior in order[:position]:
            gate = next(item for item in graph.project.gates if item.name == prior)
            if gate.status != "approved":
                raise RuntimeError(f"gate {prior} must be approved before {name}")
        gates = []
        for gate in graph.project.gates:
            if gate.name == name:
                gates.append(
                    gate.model_copy(
                        update={
                            "status": "approved",
                            "approved_by": actor,
                            "approved_at": _utc_now(),
                            "evidence_hash": graph.content_hash,
                        }
                    )
                )
            else:
                gates.append(gate)
        current = order[min(position + 1, len(order) - 1)]
        self.graph = graph.model_copy(
            update={"project": graph.project.model_copy(update={"gates": gates, "current_gate": current})}
        )
        self._save_graph()

    def sync_ui_approvals(self, actor: str) -> tuple[str, ...]:
        """Mirror the Studio approval ladder, including explicit revocations."""
        state_path = self.project_dir / "logs" / "ui_workspace_state.json"
        # A resumed worker may have persisted graph approvals before the UI has
        # written its first workspace snapshot.  Absence of that snapshot is
        # not an explicit revocation; preserve the graph's approval ladder.
        if not state_path.is_file():
            return ()
        state = _read_json(state_path)
        approvals = state.get("approvals") if isinstance(state.get("approvals"), dict) else {}
        mapping = (
            ("skeletonApprovedAt", "outline"),
            ("preAssetsApprovedAt", "entity"),
            ("referencesApprovedAt", "references"),
            ("scriptApprovedAt", "script"),
            ("timelineApprovedAt", "timeline"),
            ("videoApprovedAt", "video"),
        )
        graph = self._graph()
        existing = {gate.name: gate for gate in graph.project.gates}
        mirrored: list[str] = []
        gates: list[ApprovalGate] = []
        prefix_approved = True
        for ui_key, gate_name in mapping:
            gate = existing[gate_name]
            should_approve = bool(approvals.get(ui_key)) and prefix_approved
            prefix_approved = prefix_approved and should_approve
            if should_approve:
                if gate.status != "approved":
                    mirrored.append(gate_name)
                    gate = gate.model_copy(
                        update={
                            "status": "approved",
                            "approved_by": actor,
                            "approved_at": str(approvals.get(ui_key) or _utc_now()),
                            "evidence_hash": graph.content_hash,
                        }
                    )
            elif gate.status != "pending" or gate.approved_at or gate.approved_by:
                mirrored.append(f"{gate_name}:revoked")
                gate = gate.model_copy(
                    update={
                        "status": "pending",
                        "revision": gate.revision + 1,
                        "approved_by": "",
                        "approved_at": "",
                        "evidence_hash": "",
                    }
                )
            gates.append(gate)
        current = next((gate.name for gate in gates if gate.status != "approved"), "video")
        self.graph = graph.model_copy(
            update={"project": graph.project.model_copy(update={"gates": gates, "current_gate": current})}
        )
        self._save_graph()
        return tuple(mirrored)

    def _require_gate(self, name: str) -> None:
        graph = self._graph()
        gate = next(item for item in graph.project.gates if item.name == name)
        if gate.status != "approved":
            raise RuntimeError(f"approval gate is not approved: {name}")

    def _single_call_quality_check(self) -> bool:
        configured = self.config.get("singleCallQualityCheck")
        if configured is not None:
            return str(configured).strip().lower() in {"1", "true", "yes", "on", "enabled"}
        return str(os.getenv("MORPHEUSWIRE_SINGLE_CALL_QC") or "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
            "enabled",
        }

    def _attempt_limit(self, normal_limit: int) -> int:
        return 1 if self._single_call_quality_check() else normal_limit

    # Phase-5 scope passes always carry their own A_scope module: page_batch
    # only ever authors the comic pass and trailer_cut the trailer pass, even
    # when the project's primary scope differs under multi-scope onboarding.
    _ROLE_SCOPE_OVERRIDES = {"page_batch": "comic", "trailer_cut": "trailer"}

    def _stack(self, role: str) -> PromptStack:
        project = self.graph.project if self.graph is not None else None
        config = self.config
        role_scope = self._ROLE_SCOPE_OVERRIDES.get(role)
        return assemble_prompt_stack(
            role,
            scope=str(role_scope or (project.scope if project else config.get("projectScope") or "film")),
            creativity=str(project.creativity if project else config.get("creativeFreedom") or "balanced"),
            media_style=str(project.media_style if project else config.get("mediaStyle") or "live_clear"),
            media_style_prefix=str(
                project.media_style_prefix if project else config.get("mediaStylePrefix") or ""
            ),
        )

    @staticmethod
    def _context_prompt_paths(value: Any) -> tuple[str, ...]:
        paths: list[str] = []

        def visit(item: Any) -> None:
            if isinstance(item, dict):
                for key, nested in item.items():
                    if key in {"directive_path", "repair_directive_path"}:
                        path = str(nested or "").strip()
                        if path:
                            paths.append(path)
                    else:
                        visit(nested)
            elif isinstance(item, list):
                for nested in item:
                    visit(nested)

        visit(value)
        return tuple(dict.fromkeys(paths))

    def _client(self) -> StructuredClient:
        if self.client is None:
            from pipeline.llm.xai_client import SyncXAIClient

            self.client = SyncXAIClient(provider="xai")
        return self.client

    @staticmethod
    def _evidence_repair_diagnostics(payload: dict[str, Any], error: Exception) -> list[dict[str, Any]]:
        requested_document = re.search(r"source ([A-Za-z0-9_.:-]+)", str(error))
        diagnostics: list[dict[str, Any]] = []

        def visit(value: Any, path: str) -> None:
            if isinstance(value, dict):
                if "document_id" in value and "excerpt" in value:
                    document_id = str(value.get("document_id") or "")
                    if requested_document is None or document_id == requested_document.group(1):
                        diagnostics.append(
                            {
                                "path": f"{path}/excerpt",
                                "node_id": document_id,
                                "field": "excerpt",
                                "problem": str(error),
                                "expected": "An exact contiguous substring of the frozen source document.",
                            }
                        )
                for key, nested in value.items():
                    token = str(key).replace("~", "~0").replace("/", "~1")
                    visit(nested, f"{path}/{token}")
            elif isinstance(value, list):
                for index, nested in enumerate(value):
                    visit(nested, f"{path}/{index}")

        visit(payload, "")
        return diagnostics

    def _call(self, role: str, context: dict[str, Any]) -> ContractModel:
        stack = self._stack(role)
        request_context = context
        last_error: ValueError | None = None
        attempt_limit = self._attempt_limit(3)
        for attempt in range(1, attempt_limit + 1):
            with self._call_lock:
                self._call_sequence += 1
                sequence = self._call_sequence
            artifact_relative = (
                f"reports/agent_outputs/{sequence:03d}_{role}_attempt-{attempt}.json"
            )
            usage: dict[str, Any] = {}
            extra_prompt_paths = self._context_prompt_paths(request_context)
            call_stack_hash = _sha(
                {
                    "base": stack.stack_hash,
                    "extraModules": [
                        (path, prompt_module_hash(path)) for path in extra_prompt_paths
                    ],
                }
            )

            def capture_usage(value: dict[str, Any]) -> None:
                usage.update(value)

            phase = ROLE_PHASES[role]
            project = self._graph().project
            with activate_usage_context(
                project_id=project.project_id,
                team_id=str(self.config.get("teamId") or os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID") or "") or None,
                user_id=str(self.config.get("ownerUserId") or os.getenv("MORPHEUSWIRE_CURRENT_USER_ID") or "") or None,
                run_id=str(self.config.get("runId") or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID") or "") or None,
                phase=phase,
                handler=f"ensemble.{role}",
                tier=project.creativity,
            ), generation_ledger(
                output_asset_path=artifact_relative,
                phase=phase,
            ):
                try:
                    payload = self._client().generate_json(
                        schema=stack.schema,
                        prompt=(
                            f"{stack.context_preamble}\n\n"
                            "<context_json>\n"
                            f"{json.dumps(request_context, ensure_ascii=False, separators=(',', ':'))}\n"
                            "</context_json>\n\n"
                            f"{stack.directive}"
                        ),
                        system_prompt=stack.system_prompt,
                        model=self.model,
                        task_hint=f"ensemble.{role}",
                        temperature=0.0,
                        max_tokens=16384,
                        cache_key=(
                            f"{project.project_id}:{role}:"
                            f"{stack.stack_hash[:16]}:attempt-{attempt}"
                        ),
                        schema_name=stack.contract_name,
                        usage_callback=capture_usage,
                    )
                except (StructuredOutputValidationError, ValueError) as exc:
                    # Provider responses can be truncated or malformed even
                    # when the request itself succeeded.  Treat that as a
                    # failed, retryable agent attempt so the phase remains
                    # resumable and observability records the failure.
                    last_error = exc
                    self._record_call(
                        stack,
                        sequence=sequence,
                        artifact_relative=artifact_relative,
                        role=role,
                        attempt=attempt,
                        accepted=False,
                        payload={},
                        usage=usage,
                        call_stack_hash=call_stack_hash,
                        extra_prompt_paths=extra_prompt_paths,
                    )
                    if attempt >= attempt_limit:
                        raise
                    continue
            self._repair_source_evidence_whitespace(payload)
            result = validate_contract(stack.contract_name, payload)
            try:
                self._validate_source_evidence(result.model_dump(mode="json"))
            except ValueError as exc:
                last_error = exc
                self._record_call(
                    stack,
                    sequence=sequence,
                    artifact_relative=artifact_relative,
                    role=role,
                    attempt=attempt,
                    accepted=False,
                    payload=payload,
                    usage=usage,
                    call_stack_hash=call_stack_hash,
                    extra_prompt_paths=extra_prompt_paths,
                )
                if attempt >= attempt_limit:
                    continue
                diagnostics = self._evidence_repair_diagnostics(payload, exc)
                if diagnostics:
                    return self._call_targeted_repair(
                        role,
                        context,
                        result,
                        diagnostics,
                        attempt=attempt,
                        directive_path="shared/G_directives/evidence_repair.md",
                    )
                request_context = {
                    **context,
                    "rejected_output": payload,
                    "contract_repair": {
                        "attempt": attempt,
                        "error": str(exc),
                        "directive_path": "shared/G_directives/evidence_repair.md",
                        "directive": read_prompt_module(
                            "shared/G_directives/evidence_repair.md"
                        ),
                    },
                }
                continue
            self._record_call(
                stack,
                sequence=sequence,
                artifact_relative=artifact_relative,
                role=role,
                attempt=attempt,
                accepted=True,
                payload=payload,
                usage=usage,
                call_stack_hash=call_stack_hash,
                extra_prompt_paths=extra_prompt_paths,
            )
            with self._call_lock:
                self._result_call_sequences[id(result)] = sequence
            return result
        assert last_error is not None
        raise last_error

    @staticmethod
    def _json_pointer_tokens(path: str) -> list[str]:
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError(f"repair path must be an absolute JSON Pointer: {path!r}")
        return [token.replace("~1", "/").replace("~0", "~") for token in path[1:].split("/")]

    @classmethod
    def _json_pointer_get(cls, value: Any, path: str) -> Any:
        current = value
        for token in cls._json_pointer_tokens(path):
            if isinstance(current, list):
                current = current[int(token)]
            elif isinstance(current, dict):
                current = current[token]
            else:
                raise KeyError(path)
        return current

    @classmethod
    def _apply_targeted_repair_patches(
        cls,
        original: dict[str, Any],
        repair: TargetedRepairOutput,
        diagnostics: list[dict[str, Any]],
    ) -> dict[str, Any]:
        allowed_paths = {
            str(item.get("path") or "")
            for item in diagnostics
            if str(item.get("path") or "").startswith("/")
        }
        if not allowed_paths:
            raise ValueError("targeted repair has no machine-addressable field paths")
        result = json.loads(json.dumps(original, ensure_ascii=False))
        for patch in repair.patches:
            if patch.path not in allowed_paths:
                raise ValueError(
                    f"targeted repair path {patch.path!r} was not listed in the repair sheet"
                )
            tokens = cls._json_pointer_tokens(patch.path)
            if not tokens:
                raise ValueError("targeted repair cannot replace the entire output")
            parent: Any = result
            for token in tokens[:-1]:
                if isinstance(parent, list):
                    parent = parent[int(token)]
                elif isinstance(parent, dict) and token in parent:
                    parent = parent[token]
                else:
                    raise ValueError(f"targeted repair parent path is missing: {patch.path}")
            leaf = tokens[-1]
            if patch.operation == "replace":
                if isinstance(parent, list):
                    parent[int(leaf)] = patch.value
                elif isinstance(parent, dict) and leaf in parent:
                    parent[leaf] = patch.value
                else:
                    raise ValueError(f"targeted repair replace path is missing: {patch.path}")
            elif patch.operation == "add":
                if isinstance(parent, list):
                    if leaf == "-":
                        parent.append(patch.value)
                    else:
                        parent.insert(int(leaf), patch.value)
                elif isinstance(parent, dict):
                    parent[leaf] = patch.value
                else:
                    raise ValueError(f"targeted repair add parent is invalid: {patch.path}")
            elif patch.operation == "remove":
                if isinstance(parent, list):
                    parent.pop(int(leaf))
                elif isinstance(parent, dict) and leaf in parent:
                    del parent[leaf]
                else:
                    raise ValueError(f"targeted repair remove path is invalid: {patch.path}")
        return result

    @classmethod
    def _repair_sheet(
        cls,
        output: ContractModel,
        diagnostics: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        serialized = output.model_dump(mode="json")
        sheet: list[dict[str, Any]] = []
        for item in diagnostics:
            entry = dict(item)
            path = str(entry.get("path") or "")
            if path.startswith("/"):
                try:
                    entry["current_value"] = cls._json_pointer_get(serialized, path)
                except (KeyError, IndexError, TypeError, ValueError):
                    entry["current_value"] = None
            sheet.append(entry)
        return sheet

    def _call_targeted_repair(
        self,
        role: str,
        base_context: dict[str, Any],
        output: ContractModel,
        diagnostics: list[dict[str, Any]],
        *,
        attempt: int,
        directive_path: str,
    ) -> ContractModel:
        """Ask for and apply only explicitly diagnosed JSON-pointer edits."""
        if not diagnostics:
            raise ValueError("targeted repair requires at least one diagnostic")
        stack = self._stack(role)
        repair_contract = "targeted_repair_schema"
        repair_schema = schema_for(repair_contract)
        repair_directive = read_prompt_module("shared/G_directives/targeted_field_repair.md")
        stage_directive = read_prompt_module(directive_path)
        request_context = {
            **base_context,
            "targeted_repair": {
                "attempt": attempt,
                "original_contract": stack.contract_name,
                "directive_path": directive_path,
                "directive": stage_directive,
                "repair_protocol_path": "shared/G_directives/targeted_field_repair.md",
                "repair_sheet": self._repair_sheet(output, diagnostics),
            },
        }
        with self._call_lock:
            self._call_sequence += 1
            sequence = self._call_sequence
        artifact_relative = f"reports/agent_outputs/{sequence:03d}_{role}_targeted-repair-{attempt}.json"
        usage: dict[str, Any] = {}
        extra_prompt_paths = self._context_prompt_paths(request_context) + (
            "shared/G_directives/targeted_field_repair.md",
        )
        extra_prompt_paths = tuple(dict.fromkeys(extra_prompt_paths))
        call_stack_hash = _sha(
            {
                "base": stack.stack_hash,
                "contract": repair_contract,
                "extraModules": [
                    (path, prompt_module_hash(path)) for path in extra_prompt_paths
                ],
            }
        )

        def capture_usage(value: dict[str, Any]) -> None:
            usage.update(value)

        project = self._graph().project
        with activate_usage_context(
            project_id=project.project_id,
            team_id=str(self.config.get("teamId") or os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID") or "") or None,
            user_id=str(self.config.get("ownerUserId") or os.getenv("MORPHEUSWIRE_CURRENT_USER_ID") or "") or None,
            run_id=str(self.config.get("runId") or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID") or "") or None,
            phase=ROLE_PHASES[role],
            handler=f"ensemble.{role}.targeted_repair",
            tier=project.creativity,
        ), generation_ledger(output_asset_path=artifact_relative, phase=ROLE_PHASES[role]):
            payload = self._client().generate_json(
                schema=repair_schema,
                prompt=(
                    f"{stack.context_preamble}\n\n"
                    "<context_json>\n"
                    f"{json.dumps(request_context, ensure_ascii=False, separators=(',', ':'))}\n"
                    "</context_json>\n\n"
                    f"{repair_directive}\n\n{stage_directive}"
                ),
                system_prompt=(
                    f"{stack.system_prompt}\n\n"
                    "The original response contract remains the authority for field values, "
                    "but this call must emit only targeted_repair_schema patches."
                ),
                model=self.model,
                task_hint=f"ensemble.{role}.targeted_repair",
                temperature=0.0,
                max_tokens=8192,
                cache_key=f"{project.project_id}:{role}:targeted-repair:{attempt}:{_sha(diagnostics)[:16]}",
                schema_name=repair_contract,
                usage_callback=capture_usage,
            )
        repair = validate_contract(repair_contract, payload)
        assert isinstance(repair, TargetedRepairOutput)
        try:
            patched_payload = self._apply_targeted_repair_patches(
                output.model_dump(mode="json"), repair, diagnostics
            )
            patched = validate_contract(stack.contract_name, patched_payload)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            # A provider can satisfy targeted_repair_schema while proposing a
            # value that violates the original contract (for example replacing
            # `/beats` with null).  Record and reject that surgical attempt,
            # then request one complete contract repair.  Invalid patches must
            # never escape as a phase-ending Pydantic ValidationError.
            self._record_call(
                stack,
                sequence=sequence,
                artifact_relative=artifact_relative,
                role=role,
                attempt=attempt,
                accepted=False,
                payload=payload,
                usage=usage,
                call_stack_hash=call_stack_hash,
                extra_prompt_paths=extra_prompt_paths,
                schema_name=repair_contract,
            )
            self._mark_latest_call_downstream(
                role,
                "failed",
                exc,
                sequence=sequence,
            )
            return self._call(
                role,
                {
                    **base_context,
                    "rejected_output": output.model_dump(mode="json"),
                    "contract_repair": {
                        "attempt": attempt,
                        "error": (
                            "The targeted patch did not validate against the original "
                            f"{stack.contract_name}; return a complete corrected response."
                        ),
                        "failed_paths": sorted(
                            {
                                str(item.get("path") or "")
                                for item in diagnostics
                                if str(item.get("path") or "")
                            }
                        ),
                        "directive_path": directive_path,
                        "directive": stage_directive,
                    },
                },
            )
        self._validate_source_evidence(patched.model_dump(mode="json"))
        self._record_call(
            stack,
            sequence=sequence,
            artifact_relative=artifact_relative,
            role=role,
            attempt=attempt,
            accepted=True,
            payload=payload,
            usage=usage,
            call_stack_hash=call_stack_hash,
            extra_prompt_paths=extra_prompt_paths,
            schema_name=repair_contract,
        )
        with self._call_lock:
            self._result_call_sequences[id(patched)] = sequence
        return patched

    def _record_call(
        self,
        stack: PromptStack,
        *,
        sequence: int,
        artifact_relative: str,
        role: str,
        attempt: int,
        accepted: bool,
        payload: dict[str, Any],
        usage: dict[str, Any],
        call_stack_hash: str,
        extra_prompt_paths: tuple[str, ...],
        schema_name: str | None = None,
    ) -> None:
        recorded_schema = schema_name or stack.contract_name
        call = AgentCall(
            sequence=sequence,
            role=role,
            schema=recorded_schema,
            stack_hash=call_stack_hash,
            model=str(usage.get("model") or self.model),
            attempt=attempt,
            contract_accepted=accepted,
            output_artifact_path=artifact_relative,
            output_sha256=_sha(payload),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            reasoning_tokens=int(usage.get("reasoning_tokens") or 0),
            cached_input_tokens=int(usage.get("cached_input_tokens") or 0),
            total_tokens=int(usage.get("total_tokens") or 0),
            estimated_cost_usd=float(usage.get("estimated_cost_usd") or 0),
            provider_reported_cost_usd=usage.get("provider_reported_cost_usd"),
            cost_source=str(usage.get("cost_source") or "unavailable"),
            response_id=str(usage.get("response_id") or ""),
        )
        with self._call_lock:
            self.agent_calls.append(call)
            target = self.project_dir / artifact_relative
            target.parent.mkdir(parents=True, exist_ok=True)
            serialized_output = json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            retain_exact_output = full_pipeline_observability_enabled()
            artifact_payload: dict[str, Any] = {
                "schemaVersion": 1,
                "call": asdict(call),
                "promptModules": [
                    {
                        "path": path,
                        "sha256": (
                            stack.source_hashes[path]
                            if path in stack.source_hashes
                            else prompt_module_hash(path)
                        ),
                    }
                    for path in (*stack.source_paths, *extra_prompt_paths)
                ],
                "validation": {
                    "schema": recorded_schema,
                    "contractAccepted": accepted,
                    "exactSourceEvidenceChecked": True,
                },
                "outputRetention": (
                    "consent_backed_exact"
                    if retain_exact_output
                    else "content_free_metrics"
                ),
                "outputMetrics": {
                    "sha256": call.output_sha256,
                    "serializedBytes": len(serialized_output),
                    "topLevelKeys": sorted(payload),
                },
            }
            if retain_exact_output:
                artifact_payload["output"] = payload
            target.write_text(
                json.dumps(artifact_payload, indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )

    def _mark_latest_call_downstream(
        self,
        role: str,
        status: str,
        error: Exception | None = None,
        *,
        sequence: int | None = None,
    ) -> None:
        """Record mechanical acceptance without persisting diagnostic content."""
        if status not in {"passed", "failed"}:
            raise ValueError(f"unsupported downstream validation status: {status}")
        with self._call_lock:
            index = next(
                (
                    item_index
                    for item_index in range(len(self.agent_calls) - 1, -1, -1)
                    if self.agent_calls[item_index].role == role
                    and self.agent_calls[item_index].downstream_validation == "not_recorded"
                    and (
                        sequence is None
                        or self.agent_calls[item_index].sequence == sequence
                    )
                ),
                None,
            )
            if index is None:
                return
            call = replace(self.agent_calls[index], downstream_validation=status)
            self.agent_calls[index] = call
            target = self.project_dir / call.output_artifact_path
            if not target.is_file():
                return
            try:
                envelope = _read_json(target)
            except (OSError, ValueError, json.JSONDecodeError):
                return
            raw_call = envelope.get("call")
            if isinstance(raw_call, dict):
                raw_call.pop("accepted", None)
                raw_call.update(asdict(call))
            validation = envelope.setdefault("validation", {})
            if isinstance(validation, dict):
                downstream: dict[str, Any] = {"status": status}
                if error is not None:
                    diagnostic = str(error)
                    downstream.update(
                        {
                            "errorType": type(error).__name__,
                            "diagnosticSha256": hashlib.sha256(
                                diagnostic.encode("utf-8")
                            ).hexdigest(),
                        }
                    )
                validation["downstream"] = downstream
            target.write_text(
                json.dumps(envelope, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

    def _mark_call_downstream(
        self,
        output: ContractModel,
        status: str,
        error: Exception | None = None,
    ) -> None:
        """Mark the exact call that produced an output, including concurrent roles."""
        with self._call_lock:
            sequence = self._result_call_sequences.get(id(output))
            role = next(
                (item.role for item in self.agent_calls if item.sequence == sequence),
                None,
            )
        if role is None:
            return
        self._mark_latest_call_downstream(
            role,
            status,
            error,
            sequence=sequence,
        )

    def _repair_source_evidence_whitespace(self, value: Any) -> None:
        """Canonicalize only whitespace when an evidence quote otherwise matches.

        Models commonly flatten source line breaks into spaces. This maps those
        quotes back to the exact frozen-source substring while leaving every
        non-whitespace character unchanged; the normal fail-closed validator
        still rejects paraphrases and fabricated evidence.
        """
        if isinstance(value, dict):
            if "document_id" in value and "excerpt" in value:
                document_id = str(value.get("document_id") or "")
                excerpt = str(value.get("excerpt") or "")
                source = self.sources.get(document_id)
                if source is not None and excerpt:
                    try:
                        source.locate(excerpt)
                    except ValueError:
                        # Some provider responses carry UTF-8 bytes that were
                        # decoded once as Latin-1 (for example ``ō`` becomes
                        # ``Å``).  Accept the repair only when the corrected
                        # value is present verbatim in the frozen source; this
                        # keeps evidence fail-closed while avoiding needless
                        # contract retries for a transport-level encoding
                        # artifact.
                        try:
                            repaired_encoding = excerpt.encode("latin-1").decode("utf-8")
                        except (UnicodeEncodeError, UnicodeDecodeError):
                            repaired_encoding = ""
                        if repaired_encoding and source.text.find(repaired_encoding) >= 0:
                            value["excerpt"] = repaired_encoding
                            excerpt = repaired_encoding
                        if source.text.find(excerpt) < 0:
                            case_match = re.search(re.escape(excerpt), source.text, re.IGNORECASE)
                            if case_match is not None:
                                value["excerpt"] = case_match.group(0)
                                excerpt = case_match.group(0)
                        if source.text.find(excerpt) < 0 and re.search(r"(?:\.{3}|…)", excerpt):
                            # Grok occasionally joins two otherwise grounded
                            # spans with an ellipsis.  Keep the longest exact
                            # contiguous segment rather than accepting a
                            # composite quote that the frozen source never
                            # contained.
                            segments = sorted(
                                (segment.strip() for segment in re.split(r"(?:\.{3}|…)", excerpt)),
                                key=len,
                                reverse=True,
                            )
                            for segment in segments:
                                if len(segment) < 20:
                                    continue
                                variants = [segment]
                                try:
                                    repaired_segment = segment.encode("latin-1").decode("utf-8")
                                except (UnicodeEncodeError, UnicodeDecodeError):
                                    repaired_segment = ""
                                if repaired_segment and repaired_segment not in variants:
                                    variants.append(repaired_segment)
                                matched_segment = None
                                for variant in variants:
                                    match = re.search(re.escape(variant), source.text)
                                    if match is None:
                                        match = re.search(re.escape(variant), source.text, re.IGNORECASE)
                                    if match is not None:
                                        matched_segment = match.group(0)
                                        break
                                if matched_segment is not None:
                                    value["excerpt"] = matched_segment
                                    excerpt = matched_segment
                                    break
                        tokens = re.split(r"\s+", excerpt.strip())
                        if tokens and all(tokens):
                            match = re.search(
                                r"\s+".join(re.escape(token) for token in tokens),
                                source.text,
                            )
                            if match is not None:
                                value["excerpt"] = match.group(0)
                        try:
                            source.locate(str(value.get("excerpt") or ""))
                        except ValueError:
                            # The prompt contract permits empty evidence when
                            # exact copying is uncertain.  Clear an invalid
                            # excerpt rather than accepting a paraphrase or
                            # spending two more retries on an unusable quote.
                            value["excerpt"] = ""
                            self._evidence_sanitized_count += 1
            for item in value.values():
                self._repair_source_evidence_whitespace(item)
        elif isinstance(value, list):
            for item in value:
                self._repair_source_evidence_whitespace(item)

    def _validate_source_evidence(self, value: Any) -> None:
        if isinstance(value, dict):
            if "document_id" in value and "excerpt" in value:
                document_id = str(value.get("document_id") or "")
                excerpt = str(value.get("excerpt") or "")
                source = self.sources.get(document_id)
                if source is None:
                    raise ValueError(f"evidence references unknown frozen source {document_id}")
                try:
                    source.locate(excerpt)
                except ValueError as exc:
                    raise ValueError(
                        f"evidence for {document_id} is not an exact frozen-source substring"
                    ) from exc
            for item in value.values():
                self._validate_source_evidence(item)
        elif isinstance(value, list):
            for item in value:
                self._validate_source_evidence(item)

    def _canonicalize_checkpoint_prop_ids(self, graph: NarrativeGraphV5) -> NarrativeGraphV5:
        """Upgrade pre-validator checkpoints that stored a bare scene prop label."""
        mapping: dict[str, str] = {}
        for prop in graph.props:
            if re.fullmatch(r"prop_[a-z0-9_]+", prop.prop_id):
                continue
            slug = re.sub(r"[^a-z0-9]+", "_", prop.prop_id.lower()).strip("_")
            if not slug:
                raise ValueError(f"cannot canonicalize scene prop ID: {prop.prop_id!r}")
            mapping[prop.prop_id] = f"prop_{slug}"
        if not mapping:
            return graph
        if len(set(mapping.values())) != len(mapping):
            raise ValueError("scene prop ID canonicalization is ambiguous")
        props = [
            prop.model_copy(
                update={
                    "prop_id": mapping.get(prop.prop_id, prop.prop_id),
                    "name": prop.name if prop.name != prop.prop_id else prop.prop_id,
                }
            )
            for prop in graph.props
        ]
        scenes = [
            scene.model_copy(
                update={"prop_ids": [mapping.get(item, item) for item in scene.prop_ids]}
            )
            for scene in graph.scenes
        ]
        self.graph = graph.model_copy(update={"props": props, "scenes": scenes})
        self._save_graph()
        return self._graph()

    def _prop_nodes_from_output(self, output: ContractModel) -> list[PropNode]:
        return [
            PropNode(
                prop_id=item.id,
                name=item.name,
                appearance=item.appearance,
                function=item.function,
                states=[
                    EntityState(
                        state_id=state.tag,
                        label=state.tag,
                        appearance_delta=state.appearance_delta,
                        trigger=state.trigger,
                    )
                    for state in item.states
                ],
                source_spans=self._spans(item.evidence, inferred=item.inferred),
            )
            for item in output.props  # type: ignore[attr-defined]
        ]

    @staticmethod
    def _validate_spatial_output(
        output: ContractModel,
        graph: NarrativeGraphV5,
    ) -> tuple[list[Any], dict[str, CompiledSpatialDocument]]:
        records = list(output.locations_3d)  # type: ignore[attr-defined]
        expected_locations = {item.location_id for item in graph.locations}
        received_locations = {item.location_id for item in records}
        if received_locations != expected_locations:
            raise ValueError(
                "Spatial Agent output must exactly fulfill approved location IDs; "
                f"expected={sorted(expected_locations)!r}; "
                f"received={sorted(received_locations)!r}"
            )
        documents: dict[str, CompiledSpatialDocument] = {}
        built_cast_by_location: dict[str, set[str]] = {}
        placed_props_by_location: dict[str, set[str]] = {}
        built_entities_by_location: dict[str, set[str]] = {}
        for record in records:
            compiled = compile_build(record.build_source)
            documents[record.location_id] = compiled
            built_cast_by_location[record.location_id] = {
                str(entry.get("name") or "") for entry in compiled.scene_ir.get("cast") or []
            }
            placed_props_by_location[record.location_id] = {
                item.prop_id for item in record.prop_placements
            }
            built_entities_by_location[record.location_id] = {
                str(item.get("id") or "") for item in compiled.scene_ir.get("entities") or []
            }
        # A scene may span several locations; each scene cast member and each
        # scene-critical prop must be producible at one of THAT SCENE's
        # locations, not duplicated into every location the scene touches.
        problems: list[str] = []
        for scene in graph.scenes:
            scene_locations = [
                location_id
                for location_id in scene.location_ids
                if location_id in documents
            ]
            if not scene_locations:
                continue
            for cast in graph.cast:
                if cast.cast_id not in scene.cast_ids:
                    continue
                token = spatial_spawn_token(cast.name)
                if not any(
                    token in built_cast_by_location[location_id]
                    for location_id in scene_locations
                ):
                    problems.append(
                        f"scene {scene.scene_id} cast spawn token {token} is missing "
                        f"from every scene location BUILD ({', '.join(scene_locations)})"
                    )
            for prop_id in scene.prop_ids:
                placed = any(
                    prop_id in placed_props_by_location[location_id]
                    and prop_id in built_entities_by_location[location_id]
                    for location_id in scene_locations
                )
                if not placed:
                    problems.append(
                        f"scene {scene.scene_id} critical prop {prop_id} has no "
                        f"P entity + placement in any scene location BUILD "
                        f"({', '.join(scene_locations)})"
                    )
        if problems:
            raise ValueError("Spatial BUILD coverage: " + "; ".join(problems))
        return records, documents

    @staticmethod
    def _prop_repair_diagnostics(output: PropAgentOutput) -> list[dict[str, Any]]:
        payload = output.model_dump(mode="json")
        props = payload.get("props") if isinstance(payload.get("props"), list) else []
        diagnostics: list[dict[str, Any]] = []
        ids = [str(item.get("id") or "") for item in props if isinstance(item, dict)]
        for index, item in enumerate(props):
            if not isinstance(item, dict):
                continue
            prop_id = str(item.get("id") or f"props[{index}]")
            if not item.get("states"):
                diagnostics.append({
                    "path": f"/props/{index}/states",
                    "node_id": prop_id,
                    "field": "states",
                    "problem": "Every prop requires at least one explicit state.",
                    "expected": "A non-empty list of PropStateOutput objects.",
                })
            if ids.count(str(item.get("id") or "")) > 1 or not re.fullmatch(r"prop_[a-z0-9_]+", str(item.get("id") or "")):
                diagnostics.append({
                    "path": f"/props/{index}/id",
                    "node_id": prop_id,
                    "field": "id",
                    "problem": "Prop ID must be unique and match prop_[a-z0-9_]+.",
                    "expected": "A unique lowercase prop_* ID.",
                })
        return diagnostics

    @staticmethod
    def _scene_repair_diagnostics(
        output: dict[str, Any],
        errors: list[str],
    ) -> list[dict[str, Any]]:
        scenes = output.get("scenes") if isinstance(output.get("scenes"), list) else []
        diagnostics: list[dict[str, Any]] = []
        for error in errors:
            lowered = error.lower()
            match = re.search(r"(scene_[a-z0-9_]+)", error)
            index = next(
                (
                    position
                    for position, item in enumerate(scenes)
                    if isinstance(item, dict) and str(item.get("id") or "") == (match.group(1) if match else "")
                ),
                None,
            )
            if "dialogue speaker" in lowered:
                field = "dialogue"
            elif "sublocation" in lowered:
                field = "sublocations"
            elif "location" in lowered:
                field = "locations"
            elif "event" in lowered:
                field = "events"
            elif "narrative" in lowered:
                field = "narrative"
            elif "prop" in lowered:
                field = "props_present"
            elif "cast" in lowered:
                field = "cast_present"
            else:
                field = "events" if "coverage" in lowered else "narrative"
            path = f"/scenes/{index}/{field}" if index is not None else "/scenes"
            diagnostics.append({
                "path": path,
                "node_id": match.group(1) if match else "scene_collection",
                "field": field,
                "problem": error,
                "expected": "Use only approved IDs and preserve valid neighboring fields.",
            })
        return diagnostics

    @staticmethod
    def _beat_repair_diagnostics(output: BeatAgentOutput, errors: list[str]) -> list[dict[str, Any]]:
        payload = output.model_dump(mode="json")
        beats = payload.get("beats") if isinstance(payload.get("beats"), list) else []
        diagnostics: list[dict[str, Any]] = []
        for error in errors:
            lowered = error.lower()
            beat_match = re.search(r"beat ([a-z0-9_]+)", error, flags=re.IGNORECASE)
            beat_id = beat_match.group(1) if beat_match else ""
            index = next(
                (
                    position for position, item in enumerate(beats)
                    if isinstance(item, dict) and str(item.get("id") or "") == beat_id
                ),
                None,
            )
            if "spatiallang" in lowered or "act" in lowered:
                field = "act/lines"
            elif "dialogue" in lowered:
                field = "dialogue_ids"
            elif "cast" in lowered:
                field = "cast_states"
            elif "prop" in lowered:
                field = "prop_states"
            elif "sublocation" in lowered:
                field = "sublocation_id"
            elif "location" in lowered:
                field = "location_id"
            elif "order" in lowered:
                field = "order"
            else:
                field = "beats"
            path = f"/beats/{index}/{field.replace('/', '/') }" if index is not None else "/beats"
            diagnostics.append({
                "path": path,
                "node_id": beat_id or "beat_collection",
                "field": field,
                "problem": error,
                "expected": "Preserve approved scene scope, IDs, and compilable A statements.",
            })
        return diagnostics

    @staticmethod
    def _spatial_repair_diagnostics(
        output: ContractModel,
        graph: NarrativeGraphV5,
        diagnostics: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        records = output.model_dump(mode="json").get("locations_3d") or []
        result: list[dict[str, Any]] = []
        for diagnostic in diagnostics:
            message = str(diagnostic.get("message") or diagnostic.get("error") or diagnostic)
            location_id = next(
                (
                    location.location_id
                    for location in graph.locations
                    if location.location_id in message
                ),
                "",
            )
            index = next(
                (
                    position for position, item in enumerate(records)
                    if isinstance(item, dict) and str(item.get("location_id") or "") == location_id
                ),
                None,
            )
            if "critical prop" in message.lower() and index is not None:
                prop_match = re.search(r"critical prop ([a-z0-9_]+)", message, flags=re.IGNORECASE)
                prop_id = prop_match.group(1) if prop_match else "critical_prop"
                result.extend(
                    [
                        {
                            "path": f"/locations_3d/{index}/prop_placements/-",
                            "node_id": location_id,
                            "field": "prop_placements",
                            "problem": message,
                            "expected": f"Add a placement for approved prop {prop_id}.",
                        },
                        {
                            "path": f"/locations_3d/{index}/build_source",
                            "node_id": location_id,
                            "field": "build_source",
                            "problem": message,
                            "expected": f"Declare a P entity for approved prop {prop_id} in the BUILD source.",
                        },
                    ]
                )
            elif index is not None:
                result.append(
                    {
                        "path": f"/locations_3d/{index}/build_source",
                        "node_id": location_id,
                        "field": "build_source",
                        "problem": message,
                        "expected": "A compilable BUILD source using the approved graph IDs.",
                    }
                )
            else:
                result.append(
                    {
                        "path": "/locations_3d",
                        "node_id": "location_collection",
                        "field": "locations_3d",
                        "problem": message,
                        "expected": "Exactly one valid record for every approved location.",
                    }
                )
        return result

    @staticmethod
    def _phase1_scene_reference_errors(
        scene_payload: dict[str, Any],
        cast_payload: dict[str, Any],
        world_payload: dict[str, Any],
        story_payload: dict[str, Any],
        prop_payload: dict[str, Any] | None = None,
    ) -> list[str]:
        cast_ids = {str(item.get("id") or "") for item in cast_payload.get("cast") or []}
        location_ids = {str(item.get("id") or "") for item in world_payload.get("locations") or []}
        event_ids = {str(item.get("id") or "") for item in story_payload.get("key_events") or []}
        narrative_ids = {str(item.get("id") or "") for item in story_payload.get("narratives") or []}
        prop_ids = {
            str(item.get("id") or "") for item in (prop_payload or {}).get("props") or []
        }
        errors: list[str] = []
        sublocation_parents: dict[str, str] = {}
        assigned_event_ids: set[str] = set()
        for scene in scene_payload.get("scenes") or []:
            scene_id = str(scene.get("id") or "<unknown>")
            scene_locations = {
                str(item) for item in scene.get("locations") or [] if str(item)
            }
            scene_sublocations = {
                str(item) for item in scene.get("sublocations") or [] if str(item)
            }
            if not scene_locations:
                errors.append(f"{scene_id} requires at least one approved location")
            if scene_sublocations and not scene_locations:
                errors.append(
                    f"{scene_id} sublocations require at least one parent location"
                )
            location_sublocation_overlap = sorted(scene_sublocations & scene_locations)
            if location_sublocation_overlap:
                errors.append(
                    f"{scene_id} sublocations must be distinct from locations: "
                    f"{', '.join(location_sublocation_overlap)}"
                )
            parent_location = next(iter(scene_locations), "")
            for sublocation_id in sorted(scene_sublocations):
                prior_parent = sublocation_parents.get(sublocation_id)
                if prior_parent and prior_parent != parent_location:
                    errors.append(
                        f"{scene_id} sublocation {sublocation_id} changes parent "
                        f"from {prior_parent} to {parent_location}"
                    )
                else:
                    sublocation_parents[sublocation_id] = parent_location
            assigned_event_ids.update(
                str(item) for item in scene.get("events") or [] if str(item)
            )
            checks = (
                ("cast", set(scene.get("cast_present") or []), cast_ids),
                ("locations", scene_locations, location_ids),
                ("events", set(scene.get("events") or []), event_ids),
                ("narrative", {str(scene.get("narrative") or "")}, narrative_ids),
            )
            for label, values, allowed in checks:
                missing = sorted(str(item) for item in values - allowed if item)
                if missing:
                    errors.append(f"{scene_id} invalid {label}: {', '.join(missing)}")
            for line in scene.get("dialogue") or []:
                speaker = str(line.get("speaker_id") or "")
                if speaker and speaker not in cast_ids:
                    errors.append(f"{scene_id} invalid dialogue speaker: {speaker}")
            invalid_props = sorted(
                str(item)
                for item in scene.get("props_present") or []
                if not re.fullmatch(r"prop_[a-z0-9_]+", str(item))
            )
            if invalid_props:
                errors.append(
                    f"{scene_id} props must be prop_* IDs: {', '.join(invalid_props)}"
                )
            if prop_payload is not None:
                undeclared_props = sorted(
                    str(item)
                    for item in scene.get("props_present") or []
                    if str(item) not in prop_ids
                )
                if undeclared_props:
                    errors.append(
                        f"{scene_id} references undeclared props: "
                        + ", ".join(undeclared_props)
                    )
        missing_events = sorted(event_ids - assigned_event_ids)
        if missing_events:
            errors.append(
                "scene coverage missing approved events: " + ", ".join(missing_events)
            )
        return errors

    @staticmethod
    def _beat_output_reference_errors(
        output: ContractModel,
        graph: NarrativeGraphV5,
    ) -> list[str]:
        scenes = {item.scene_id: item for item in graph.scenes}
        cast_states = {
            item.cast_id: {state.state_id for state in item.states} for item in graph.cast
        }
        prop_states = {
            item.prop_id: {state.state_id for state in item.states} for item in graph.props
        }
        scene_id = str(getattr(output, "scene_id", ""))
        scene = scenes.get(scene_id)
        if scene is None:
            return [f"unknown scene_id {scene_id}"]
        errors: list[str] = []
        beat_orders = [int(beat.order) for beat in output.beats]  # type: ignore[attr-defined]
        if beat_orders != list(range(1, len(beat_orders) + 1)):
            errors.append(
                f"scene {scene_id} beat orders must be contiguous from 1; received {beat_orders}"
            )
        approved_dialogue_ids = set(scene.dialogue_ids)
        covered_dialogue_ids: set[str] = set()
        for beat in output.beats:  # type: ignore[attr-defined]
            if beat.location_id not in scene.location_ids:
                errors.append(
                    f"beat {beat.id} uses location {beat.location_id}; "
                    f"allowed={sorted(scene.location_ids)!r}"
                )
            if beat.sublocation_id and beat.sublocation_id not in scene.sublocation_ids:
                errors.append(
                    f"beat {beat.id} uses sublocation {beat.sublocation_id}; "
                    f"allowed={sorted(scene.sublocation_ids)!r}"
                )
            for binding in beat.cast_states:
                allowed = cast_states.get(binding.entity_id)
                if allowed is None or binding.entity_id not in scene.cast_ids:
                    errors.append(
                        f"beat {beat.id} binds unknown scene cast {binding.entity_id}"
                    )
                elif binding.state_tag not in allowed and binding.state_tag != "base_reset":
                    errors.append(
                        f"beat {beat.id} cast {binding.entity_id} uses state "
                        f"{binding.state_tag}; allowed={sorted(allowed)!r}"
                    )
            for binding in beat.prop_states:
                allowed = prop_states.get(binding.entity_id)
                if allowed is None or binding.entity_id not in scene.prop_ids:
                    errors.append(
                        f"beat {beat.id} binds unknown scene prop {binding.entity_id}"
                    )
                elif binding.state_tag not in allowed and binding.state_tag != "base_reset":
                    errors.append(
                        f"beat {beat.id} prop {binding.entity_id} uses state "
                        f"{binding.state_tag}; allowed={sorted(allowed)!r}"
                    )
            for dialogue_id in beat.dialogue_ids:
                if dialogue_id not in approved_dialogue_ids:
                    errors.append(
                        f"beat {beat.id} references dialogue {dialogue_id} outside scene {scene_id}"
                    )
                covered_dialogue_ids.add(dialogue_id)
        missing_dialogue_ids = sorted(approved_dialogue_ids - covered_dialogue_ids)
        if missing_dialogue_ids:
            errors.append(
                f"scene {scene_id} beat coverage missing dialogue: "
                + ", ".join(missing_dialogue_ids)
            )
        return errors

    def _spans(self, evidence: list[Any], *, inferred: bool) -> list[SourceSpan]:
        spans: list[SourceSpan] = []
        for item in evidence:
            document_id = str(item.document_id)
            source = self.sources.get(document_id)
            if source is None:
                raise ValueError(f"evidence references unknown source: {document_id}")
            excerpt = str(item.excerpt)
            try:
                spans.append(source.locate(excerpt))
            except ValueError as exc:
                raise ValueError(
                    f"evidence excerpt is not an exact frozen-source span: {document_id}"
                ) from exc
        if not spans and not inferred and self._graph().project.creativity == "strict":
            raise ValueError("strict-fidelity fact is missing frozen-source evidence")
        return spans

    def _phase_context(self, graph: NarrativeGraphV5) -> dict[str, Any]:
        return {
            "project": graph.project.model_dump(mode="json"),
            "story": graph.story.model_dump(mode="json"),
            "events": [item.model_dump(mode="json") for item in graph.events],
            "world": graph.world.model_dump(mode="json"),
            "cast": [item.model_dump(mode="json") for item in graph.cast],
            "locations": [item.model_dump(mode="json") for item in graph.locations],
            "sublocations": [item.model_dump(mode="json") for item in graph.sublocations],
            "props": [item.model_dump(mode="json") for item in graph.props],
            "scenes": [item.model_dump(mode="json") for item in graph.scenes],
        }

    def _graph(self) -> NarrativeGraphV5:
        if self.graph is None:
            raise RuntimeError("phase 0 has not initialized the graph")
        return self.graph

    def _save_graph(self, *, phase: int | None = None) -> None:
        import tempfile

        from pipeline.storyatom.legacy_v5 import (
            SOURCE_STORY_ATOM,
            LegacyV5ReadOnlyError,
            assert_v5_writable,
            classify_story_source,
            story_atom_owns_project,
        )

        if (
            story_atom_owns_project(self.project_dir)
            or self._story_engine() == STORY_ENGINE_STORYATOM
            or classify_story_source(self.project_dir) == SOURCE_STORY_ATOM
        ):
            self._mark_phase_complete(phase)
            return
        try:
            assert_v5_writable(self.project_dir)
        except LegacyV5ReadOnlyError:
            self._mark_phase_complete(phase)
            return

        # NEVER rebind self.graph here.
        #
        # This used to be `self.graph = stamp_content_hash(model_validate(
        # model_dump(...)))`, which deep-reconstructs every child node
        # (CastNode/PropNode/LocationNode/FrameNode/...). Render loops hold
        # direct references to those nodes and stamp artifact ids onto them as
        # each item finishes; `_publish_live_media` calls this method per item.
        # So the first item's stamp was serialized, the rebind detached every
        # held reference, and items 2..N wrote into an orphaned tree that was
        # never written again -- exactly one item survived.
        #
        # Observed live on railway-dev 2026-07-24: 1 of 2 props stamped, and
        # 1 of 114 frames stamped while all 114 images sat in Storage. The gate
        # facts in web/workspace_progress_v5.py are all-must-pass, so a single
        # lost stamp wedges the project forever while the job reports complete.
        #
        # The file still gets the validated+stamped snapshot (identical bytes to
        # before); only the live object's identity is preserved.
        live = self._graph()
        snapshot = stamp_content_hash(
            NarrativeGraphV5.model_validate(live.model_dump(mode="json"))
        )
        live.authoring_hash = snapshot.authoring_hash
        live.content_hash = snapshot.content_hash
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        # Same atomic tempfile+os.replace discipline as the web-side
        # _write_graph_v5 so a render-side save can never tear the stamped
        # file under a concurrent reader.
        descriptor, temporary = tempfile.mkstemp(
            dir=str(self.graph_path.parent), prefix="graph_v5_", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(
                    json.dumps(
                        snapshot.model_dump(mode="json"), indent=2, ensure_ascii=False
                    )
                    + "\n"
                )
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.graph_path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        self._mark_phase_complete(phase)

    def _mark_phase_complete(self, phase: int | None) -> None:
        if phase is not None and phase not in self.completed_phases:
            self.completed_phases.append(phase)

    def _memory_scaffold_from_config(self) -> NarrativeGraphV5:
        """In-memory project holder for Story Atom resume without a v5 file."""
        scopes = project_scopes_from_config(self.config)
        scope = scopes[0] if scopes else "film"
        creativity = str(self.config.get("creativeFreedom") or "balanced")
        if creativity not in {"strict", "balanced", "creative"}:
            creativity = "balanced"
        registry = load_registry()
        stacks = [self._stack(role) for role in ROLE_CONTRACTS]
        prompt_hash = _sha([stack.stack_hash for stack in stacks])
        project = ProjectNode(
            project_id=str(self.config.get("projectId") or self.project_dir.name),
            title=str(self.config.get("projectName") or self.project_dir.name),
            pipeline_engine=PIPELINE_ENGINE,
            pipeline_spec_version=PIPELINE_SPEC_VERSION,
            scope=scope,
            creativity=creativity,
            media_style=str(self.config.get("mediaStyle") or "live_clear"),
            media_style_prefix=resolve_media_style_prefix(
                str(self.config.get("mediaStylePrefix") or ""),
                str(self.config.get("mediaStyle") or "live_clear"),
            ),
            frame_budget=self.config.get("frameBudget", "auto"),
            aspect_ratio=str(self.config.get("aspectRatio") or "16:9"),
            output_size=str(self.config.get("outputSize") or "landscape_16_9"),
            derived_from=str(self.config.get("derivedFrom") or ""),
            trailer_mode=str(self.config.get("trailerMode") or ""),
            trailer_narrator_voice=str(self.config.get("trailerNarratorVoice") or ""),
            audio_track=str(self.config.get("audioTrack") or ""),
            spatial_registry_hash=registry.sha256,
            prompt_stack_hash=prompt_hash,
        )
        return NarrativeGraphV5(project=project)

    def _storyatom_resume_phases(self) -> list[int]:
        """Completed rungs for a Story Atom project, without reading v5 debris."""
        phases = [0]
        reports = self.project_dir / "reports"
        if (reports / "storyatom_usage_stage1.json").is_file() or self._storyatom_authored_ready():
            phases.append(1)
        if (reports / "storyatom_usage_stage3.json").is_file():
            phases.append(3)
        if (reports / "storyatom_usage_stage4.json").is_file():
            phases.append(4)
        if (reports / "phase5_plan.json").is_file():
            phases.append(5)
        return phases

    def _storyatom_authored_ready(self) -> bool:
        from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

        sandbox = find_sandbox_dir(self.project_dir)
        if sandbox is None:
            return False
        graph = load_project_graph(sandbox)
        return bool(isinstance(graph, dict) and (graph.get("nodes") or []))

    def _harvest_storyatom_packages(self, *, stage: str) -> None:
        from pipeline.storyatom.adapter import load_generation_packages

        registry = load_generation_packages(self.project_dir)
        if registry is None:
            logger.info("storyatom_%s has no generation_packages handoff yet", stage)
            return
        logger.info(
            "storyatom_%s_package_handoff packages=%d gaps=%d",
            stage,
            len(registry.order),
            len(registry.gaps()),
        )

    def _write_report(self) -> None:
        graph = self._graph()
        calls = sorted(self.agent_calls, key=lambda item: item.sequence)
        cost_total = sum(
            item.provider_reported_cost_usd
            if item.provider_reported_cost_usd is not None
            else item.estimated_cost_usd
            for item in calls
        )
        token_totals = {
            "input": sum(item.input_tokens for item in calls),
            "output": sum(item.output_tokens for item in calls),
            "reasoning": sum(item.reasoning_tokens for item in calls),
            "cachedInput": sum(item.cached_input_tokens for item in calls),
            "total": sum(item.total_tokens for item in calls),
        }
        stacks = [self._stack(role) for role in ROLE_CONTRACTS]
        prompt_modules = {
            path: stack.source_hashes[path]
            for stack in stacks
            for path in stack.source_paths
        }
        for call in calls:
            path = self.project_dir / call.output_artifact_path
            if not path.is_file():
                continue
            try:
                envelope = _read_json(path)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            for item in envelope.get("promptModules") or []:
                if isinstance(item, dict) and item.get("path") and item.get("sha256"):
                    prompt_modules[str(item["path"])] = str(item["sha256"])
        if self.phase5_plan and self.phase5_plan.clips:
            clip_template = "shared/R_templates/video_beat.md"
            prompt_modules[clip_template] = prompt_module_hash(clip_template)
        report = {
            "schemaVersion": 2,
            "pipeline": "morpheus_wire_v0.2.1_graph_v5",
            "pipelineSpecVersion": PIPELINE_SPEC_VERSION,
            "directingGraph": pipeline_graph_payload(),
            "executionMode": (
                "studio_pre_release_bridge"
                if os.getenv("MORPHEUSWIRE_ENSEMBLE_BRIDGE_ACTIVE") == "1"
                else "direct"
            ),
            "mediaCompatibilityAdapter": (
                "retained_legacy_renderer"
                if os.getenv("MORPHEUSWIRE_ENSEMBLE_BRIDGE_ACTIVE") == "1"
                else None
            ),
            "model": self.model,
            "storyEngine": self._story_engine(),
            "completedPhases": self.completed_phases,
            "graphHash": graph.content_hash,
            "agentCalls": [asdict(item) for item in calls],
            "usage": {
                "tokens": token_totals,
                "costUsd": round(cost_total, 6),
                "costPolicy": "provider-reported charge when supplied; otherwise rate-card estimate",
                "providerReportedCalls": sum(
                    item.provider_reported_cost_usd is not None for item in calls
                ),
                "estimatedCalls": sum(item.cost_source == "rate_card_estimate" for item in calls),
                "unpricedCalls": sum(item.cost_source == "unavailable" for item in calls),
            },
            "storyAtomObservability": list(getattr(self, "_storyatom_harvests", []) or []),
            "promptInventory": {
                "root": "agent_prompts",
                "stackHash": graph.project.prompt_stack_hash,
                "loadedModuleHash": _sha(sorted(prompt_modules.items())),
                "modules": sorted(prompt_modules.items()),
            },
            "continuity": [asdict(item) for item in self.continuity_issues],
            "sourceEvidenceSanitized": self._evidence_sanitized_count,
            "spatialExecution": {
                "mode": (
                    "native3d"
                    if graph.spatial_world.status == "built"
                    else "description_fallback"
                    if graph.spatial_world.status == "failed"
                    else "pending"
                ),
                "status": graph.spatial_world.status,
                "degradedReport": (
                    "reports/spatial_degraded.json"
                    if graph.spatial_world.status == "failed"
                    else ""
                ),
            },
            "phase5Blockers": list(self.phase5_plan.blockers if self.phase5_plan else ()),
            "generatedAt": _utc_now(),
        }
        self.report_path.parent.mkdir(parents=True, exist_ok=True)
        self.report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def _write_artifact_index(self) -> None:
        """Hash and measure every graph-v5 output artifact for reconciliation."""
        artifacts: list[dict[str, Any]] = []
        for root_name in ("graph", "reports", "spatial"):
            root = self.project_dir / root_name
            if not root.is_dir():
                continue
            for path in sorted(item for item in root.rglob("*") if item.is_file()):
                if path == self.artifact_index_path:
                    continue
                content = path.read_bytes()
                relative = path.relative_to(self.project_dir).as_posix()
                artifacts.append(
                    {
                        "path": relative,
                        "bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "kind": (
                            "llm_output"
                            if relative.startswith("reports/agent_outputs/")
                            else "graph"
                            if relative.startswith("graph/")
                            else "spatial"
                            if relative.startswith("spatial/")
                            else "report"
                        ),
                    }
                )
        payload = {
            "schemaVersion": 1,
            "pipeline": "morpheus_wire_v0.2.1_graph_v5",
            "pipelineSpecVersion": PIPELINE_SPEC_VERSION,
            "projectId": self._graph().project.project_id,
            "artifactCount": len(artifacts),
            "totalBytes": sum(item["bytes"] for item in artifacts),
            "artifacts": artifacts,
            "generatedAt": _utc_now(),
        }
        self.artifact_index_path.parent.mkdir(parents=True, exist_ok=True)
        self.artifact_index_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


__all__ = ["AgentCall", "EnsemblePipeline", "EnsembleRunResult", "StructuredClient"]
