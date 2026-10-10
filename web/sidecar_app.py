"""
MorpheusWire AI — FastAPI Core Engine (MVP single-file server)
Headless pipeline backend: manifest reconciliation, file sentinel,
agent process management, and Layer 1 programmatic gateways.
"""

import asyncio
import atexit
import contextvars
import hmac
import json
import logging
import os
import re
import shutil
import signal
import sys
import time
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any, Sequence

from dotenv import load_dotenv
import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from web import sidecar_agent_process as _sidecar_agent_process
from web import sidecar_approval_runtime as _sidecar_approval_runtime
from web import sidecar_asset_runtime as _sidecar_asset_runtime
from web import sidecar_asset_overlay as _sidecar_asset_overlay
from web import sidecar_asset_events as _sidecar_asset_events
from web import sidecar_chat_runtime as _sidecar_chat_runtime
from web import sidecar_dirty_markers as _sidecar_dirty_markers
from web import sidecar_generation_helpers as _sidecar_generation_helpers
from web import sidecar_image_tagging as _sidecar_image_tagging
from web import sidecar_internal_generation as _sidecar_internal_generation
from web import sidecar_manifest_reconciler as _sidecar_manifest_reconciler
from web import sidecar_manifest_heal as _sidecar_manifest_heal
from web import sidecar_parent_watchdog as _sidecar_parent_watchdog
from web import sidecar_pipeline_gates as _sidecar_pipeline_gates
from web import sidecar_pipeline_jobs as _sidecar_pipeline_jobs
from web import sidecar_queue_jobs as _sidecar_queue_jobs
from web import sidecar_replicate_runtime as _sidecar_replicate_runtime
from web import sidecar_review_runtime as _sidecar_review_runtime
from web import sidecar_r2v_helpers as _sidecar_r2v_helpers
from web import sidecar_scaffold_refresh as _sidecar_scaffold_refresh
from web import sidecar_sentinel as _sidecar_sentinel
from web import sidecar_state_runtime as _sidecar_state_runtime
from web import sidecar_timeline_runtime as _sidecar_timeline_runtime
from web import sidecar_ui_jobs as _sidecar_ui_jobs
from web import sidecar_video_preflight as _sidecar_video_preflight
from web import sidecar_worker_runtime as _sidecar_worker_runtime
from web import sidecar_worker_payloads as _sidecar_worker_payloads
from web.sidecar_workspace_snapshot import WorkspaceSnapshotExecutor
from web.ui_route_audit import UiRouteAuditScheduler
from pipeline.ensemble.spec import uses_ensemble_engine
from pipeline.runtime.processes import isolated_process_kwargs
from pipeline.kernel.workflow_ledger import (
    record_latest_approval_revocations,
    record_latest_timeline_selection,
)
from pipeline.llm.xai_client import DEFAULT_REASONING_MODEL, XAIClient
from media.paths import (
    cast_id_from_composite_path,
    entity_descriptor_from_relative_path,
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    frame_image_path,
    frame_video_path,
)
from core.logging import configure_logging, log_event, log_exception
from core.project_paths import default_projects_root
from core.correlation import (
    bind_correlation_id,
    current_correlation_id,
    install_correlation_log_filter,
    reset_correlation_id,
    trace_fields as _trace_fields,
)
from core.telemetry import activate_run_context, current_phase, current_run_id, emit_event
from core.visual_references import normalize_visual_references
from web.workspace_api import (
    append_ui_event,
    build_frame_context,
    build_workspace_snapshot,
    classify_ui_gate,
    detect_schema_staleness,
    refresh_schema,
    clear_pipeline_invalidations,
    clear_review_entity_changes,
    create_graph_node,
    delete_graph_node,
    dirty_pipeline_phases,
    frame_upload_path,
    get_graph_node,
    graph_collection_name,
    load_pipeline_invalidations,
    load_review_entity_changes,
    load_json,
    _status_from_phase_files,
    pipeline_runtime_progress,
    load_ui_phase_report,
    load_workspace_state,
    mark_pipeline_invalidation,
    mark_project_file_change,
    pipeline_artifact_progress,
    rewind_manifest_phases,
    attach_entity_image,
    attach_entity_state_image,
    patch_graph_node,
    is_phase_artifact_complete,
    phase_completion_state,
    save_workspace_state,
    write_context_review_from_graph,
    write_ui_phase_report,
)
from web.workspace_sources import _build_source_documents, _read_source_document_text
from persistence import (
    get_assets_persistence,
    get_graph_snapshots_persistence,
    get_economy_persistence,
    get_persistence_bundle,
    get_pipeline_events_persistence,
    get_pipeline_jobs_persistence,
    get_projects_persistence,
)
from persistence.assets import should_persist_rel_path
from persistence.pipeline_events import PipelineEvents, MORPHEUSWIRE_PIPELINE_EVENTS_TABLE
from persistence.pipeline_jobs import MORPHEUSWIRE_PIPELINE_JOBS_TABLE
from persistence.runtime import (
    get_events_dropped_count,
    schedule_manifest_sync,
)
from web.routes.agents import AgentRouteDependencies, create_agent_router
from web.routes.chat import ChatRouteDependencies, create_chat_router
from web.routes.concept import ConceptRouteDependencies, create_concept_router
from web.routes.context_review import (
    ContextReviewRouteDependencies,
    create_context_review_router,
)
from web.routes.cover import CoverRouteDependencies, create_cover_router
from web.routes.current_project import (
    CurrentProjectRouteDependencies,
    create_current_project_router,
)
from web.routes.entities import EntityRouteDependencies, create_entity_router
from web.routes.frame_review import FrameReviewRouteDependencies, create_frame_review_router
from web.routes.graph import GraphRouteDependencies, create_graph_router
from web.routes.health import HealthRouteDependencies, create_health_router
from web.routes.images import ImageRouteDependencies, create_image_router
from web.routes.internal import (
    BatchGenerateFrameRequest,
    BatchGenerateImageRequest,
    BatchGenerateLocationGridRequest,
    BatchGenerateVideoRequest,
    EditImageRequest,
    ExtendVideoRequest,
    FreshGenerationRequest,
    GenerateFrameRequest,
    GenerateImageRequest,
    GenerateLocationGridRequest,
    GenerateVideoTransitionRequest,
    GenerateVideoRequest,
    InternalGenerationRouteDependencies,
    UploadToReplicateRequest,
    XAIImageRequest,
    create_internal_generation_router,
)
from web.routes.observability import (
    ObservabilityRouteDependencies,
    create_observability_router,
)
from web.routes.output import OutputRouteDependencies, create_output_router
from web.routes.media_spend import (
    MediaSpendRouteDependencies,
    create_media_spend_router,
)
from web.routes.project_files import (
    ProjectFileRouteDependencies,
    create_project_file_router,
)
from web.routes.project_ws import ProjectWebSocketDependencies, create_project_ws_router
from web.routes.r2v import R2VRouteDependencies, create_r2v_router
from web.routes.reports import ReportRouteDependencies, create_report_router
from web.routes.schema import SchemaRouteDependencies, create_schema_router
from web.routes.skeleton import SkeletonRouteDependencies, create_skeleton_router
from web.routes.static import mount_static_web
from web.routes.timeline import TimelineRouteDependencies, create_timeline_router
from web.checkpoint_edit_runtime import (CheckpointEditRuntime, checkpoint_actor_middleware,
    explicit_sidecar_actor, project_refresh_lock, serialize_workspace_snapshot)
from web.routes.transactional_runs import (
    TransactionalRunRouteDependencies,
    create_transactional_run_router,
)
from web.routes.production_runs import ProductionRunRouteDependencies, create_production_run_router
from web.routes.workspace import WorkspaceRouteDependencies, create_workspace_router
from web.routes.workers import WorkerRouteDependencies, create_worker_router
from web.sidecar_audit_middleware import (
    SidecarAuditMiddlewareDependencies,
    create_ui_route_audit_middleware,
)
from web.sidecar_identity_context import (
    _SPAWN_OWNER_USER_ID,
    _request_user_var,
    current_request_user,
    current_request_user_ctx,
)
from web.sidecar_logging import (
    SidecarLoggingDependencies,
    create_sidecar_log_helpers,
    replicate_trace_fields as _replicate_trace_fields,
    tail_text as _tail_text,
)
from web.sidecar_project_context import (
    ProjectDirProxy,
    current_project_dir as _context_current_project_dir,
    default_project_dir as _context_default_project_dir,
    extract_project_id_from_path as _context_extract_project_id_from_path,
    iter_local_project_dirs as _context_iter_local_project_dirs,
    optional_current_project_dir as _context_optional_current_project_dir,
    sanitize_project_id as _context_sanitize_project_id,
    set_project_context as _context_set_project_context,
)
# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

APP_DIR = Path(__file__).resolve().parents[1]
SKILLS_DIR = APP_DIR / "pipeline" / "agent" / "skills"
# Only load .env(.local) when the parent process hasn't already done it.
# The gateway spawns this sidecar with a fully-populated env (including
# per-request overrides like MORPHEUSWIRE_PROJECTS_ROOT pointing at the
# owner-scoped subtree), and a second override=True load here would
# clobber those overrides back to the repo-wide defaults.
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

# identity_context is imported above (before dotenv). Re-resolve spawn owner
# so a blank import-time snapshot can still pick up env/layout after dotenv
# or after gateway-stamped values that arrived via the process environment
# but were empty when the module first evaluated.
from web.sidecar_identity_context import resolve_spawn_owner_user_id as _resolve_spawn_owner

_SPAWN_OWNER_USER_ID = _resolve_spawn_owner()
import web.sidecar_identity_context as _sidecar_identity_context

_sidecar_identity_context._SPAWN_OWNER_USER_ID = _SPAWN_OWNER_USER_ID

# The legacy MORPHEUSWIRE_* env-var compat layer was retired in C.1 step 5.
# Downstream sidecar imports read canonical MORPHEUSWIRE_* names directly.

LOGGER = configure_logging("morpheuswire-web")

# Pillar 1.3 — Cross-service tracing. The filter stamps every stdout record
# with [cid=<uuid>] whenever a request/job has bound a correlation_id via
# bind_correlation_id() (set by ui_route_audit_middleware below). Operators
# grep the same ID from a pipeline_events JSONB row straight into Railway
# stdout. See docs/01-architecture/Observability.md section 1.3.
install_correlation_log_filter(logging.getLogger())

_project_dir_env = str(os.getenv("PROJECT_DIR") or "").strip()
SINGLE_PROJECT_DIR = Path(_project_dir_env).resolve() if _project_dir_env else None
PROJECTS_ROOT = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT") or default_projects_root()).resolve()
DEFAULT_PROJECT_ID = str(os.getenv("MORPHEUSWIRE_DEFAULT_PROJECT_ID") or "").strip()
HOSTED_MODE = SINGLE_PROJECT_DIR is None
WEB_DIST_DIR = Path(os.getenv("MORPHEUSWIRE_WEB_DIST_DIR") or (APP_DIR / "apps" / "morpheus-studio" / "dist")).resolve()

# REP-round cap version stamped onto Phase 2 manifests. Bumped each time the
# Phase-2 integrated creative/schema REP ceiling is raised. The
# server-side catch-up self-heal compares this against the
# `rep_round_cap_version` stamped into a stale `rep_did_not_converge`
# block to decide whether to clear the block and re-enqueue Phase 2
# under the new ceiling.
#   1 = 7-round cap, 2 = 12-round cap, 3 = 22-round cap (current)
CURRENT_REP_ROUND_CAP_VERSION = 3

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("morpheuswire_request_id", default=None)
_project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("morpheuswire_project_dir", default=SINGLE_PROJECT_DIR)
_registered_claim_request_var: contextvars.ContextVar[tuple[Any, Any, Path, str] | None] = contextvars.ContextVar(
    "morpheuswire_registered_claim_request", default=None)


def _sanitize_project_id(project_id: str) -> str:
    return _context_sanitize_project_id(project_id)


def _iter_local_project_dirs() -> list[Path]:
    return _context_iter_local_project_dirs(SINGLE_PROJECT_DIR, PROJECTS_ROOT)


def _default_project_dir() -> Path | None:
    return _context_default_project_dir(SINGLE_PROJECT_DIR, PROJECTS_ROOT, DEFAULT_PROJECT_ID)


def _current_project_dir() -> Path:
    binding = _registered_claim_request_var.get()
    if binding is not None:
        from web.registered_internal_claim import assert_claim_tree
        assert_claim_tree(PROJECTS_ROOT, _project_dir_var.get())
    return _context_current_project_dir(_project_dir_var, _default_project_dir)


def _assert_registered_path_at_use(path: Path) -> None:
    binding = _registered_claim_request_var.get()
    if binding is None:
        return
    from web.registered_internal_claim import assert_claim_tree, assert_registered_path
    project_dir = binding[2]
    assert_claim_tree(PROJECTS_ROOT, project_dir)
    assert_registered_path(path, project_dir)


async def _reauthorize_registered_claim() -> None:
    binding = _registered_claim_request_var.get()
    if binding is None:
        return
    from web.registered_internal_claim import (
        RegisteredInternalClaimError, resolve_registered_internal_claim,
    )
    headers, body, project_dir = binding[:3]
    from web.reference_purchase_admission import resolve_reference_or_registered_claim
    accepted = await resolve_reference_or_registered_claim(
        headers, body, path=binding[3] if len(binding) > 3 else "",
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        projects_root=PROJECTS_ROOT, internal_secret_verified=True,
        server_project_dir=SINGLE_PROJECT_DIR,
        require_server_authority=_REQUIRE_INTERNAL_SHARED_SECRET)
    if accepted != project_dir:
        raise RegisteredInternalClaimError("registered callback claim changed")


async def _registered_provider_request_hook(_request: httpx.Request) -> None:
    # The provider client is distinct from the Supabase client. This hook is
    # immediately before each outbound provider/upload/poll request, including
    # waits inside handler.generate(), and cannot recursively call itself.
    from pipeline.media.reference_purchase import authorized_recovery_request
    if authorized_recovery_request(_request):
        return
    await _reauthorize_registered_claim()


def _optional_current_project_dir() -> Path | None:
    return _context_optional_current_project_dir(_project_dir_var, _default_project_dir)


def _current_project_id() -> str:
    return _current_project_dir().name


def _set_project_context(project_dir: Path) -> contextvars.Token[Path | None]:
    return _context_set_project_context(
        _project_dir_var,
        project_dir,
        owner_user_id=_SPAWN_OWNER_USER_ID or None,
        logger=LOGGER,
    )


PROJECT_DIR = ProjectDirProxy(_current_project_dir)

REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")
XAI_API_KEY = os.getenv("XAI_API_KEY", "")
ENABLE_MANIFEST_QUEUE = os.getenv("MORPHEUSWIRE_ENABLE_MANIFEST_QUEUE", "").strip().lower() in {"1", "true", "yes", "on"}
LOCAL_PIPELINE_EXECUTION = str(
    os.getenv("MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION", "1") or "1"
).strip().lower() in {"1", "true", "yes", "on"}
LOCAL_PIPELINE_SYNC_TO_SUPABASE = str(
    os.getenv("MORPHEUSWIRE_LOCAL_PIPELINE_SYNC_TO_SUPABASE", "0") or "0"
).strip().lower() in {"1", "true", "yes", "on"}
QUEUE_EXECUTION_MODE_LABEL = "local_subprocess" if LOCAL_PIPELINE_EXECUTION else "queue"
_PROJECT_WORKERS_READ_TIMEOUT_SECONDS = max(
    0.1,
    float(os.getenv("MORPHEUSWIRE_PROJECT_WORKERS_READ_TIMEOUT_SECONDS", "3") or 3),
)
_PIPELINE_CATCHUP_READ_TIMEOUT_SECONDS = max(
    0.1,
    float(os.getenv("MORPHEUSWIRE_PIPELINE_CATCHUP_READ_TIMEOUT_SECONDS", "8") or 8),
)
# Approve/enqueue must not hang the HTTP response on workspace assembly.
# Live Orchid E2E (2026-08-21): timelineApprovedAt was durable while
# /timeline/approve timed out waiting on _workspace_snapshot_async, and the
# video_generation row was missing until manual recovery.
_GATE_APPROVE_SNAPSHOT_TIMEOUT_SECONDS = max(
    2.0,
    float(os.getenv("MORPHEUSWIRE_GATE_APPROVE_SNAPSHOT_TIMEOUT_SECONDS", "12") or 12),
)
# Approve reads Story Atom gate facts on this pod. The worker's latest graph
# lives in Storage; a TTL-skipped hydrate left script approve measuring
# beats_compiled against the pre-script disk and 409'ing while the job was
# already complete (ops_ready_proof, 2026-09-02). Gate clicks can wait longer
# than a workspace poll.
_GATE_APPROVE_HYDRATE_TIMEOUT_SECONDS = max(
    5.0,
    float(os.getenv("MORPHEUSWIRE_GATE_APPROVE_HYDRATE_TIMEOUT_SECONDS", "45") or 45),
)
_APPROVAL_FRONTIER_REPAIR_TIMEOUT_SECONDS = max(
    5.0,
    float(os.getenv("MORPHEUSWIRE_APPROVAL_FRONTIER_REPAIR_TIMEOUT_SECONDS", "45") or 45),
)

# Two-tier safety hold for prelaunch jobs (frame_generation / video_generation).
# These jobs run a background prelaunch coroutine (applying review edits, rebuilding
# prompts) BEFORE a worker may claim them. The claim RPC gates only on
# ``next_eligible_at``, so that timestamp is the sole guard against a worker
# claiming the row mid-prelaunch.
#
# The hold is set in two tiers so a lost prelaunch task (e.g. sidecar restart
# between enqueue and the prelaunch's clearing write) recovers quickly instead of
# stranding the job for the full hold:
#   * _PRELAUNCH_LOST_TASK_FALLBACK_SECONDS — short initial hold stamped at enqueue.
#     If the prelaunch task never runs, the job becomes claimable after this.
#   * _PRELAUNCH_HOLD_SECONDS — full protection the prelaunch task re-stamps as its
#     first action, so a genuinely-running prelaunch is never claimed mid-flight.
# On success the prelaunch clears next_eligible_at to NULL (immediately claimable).
_PRELAUNCH_HOLD_SECONDS = max(30, int(os.getenv("MORPHEUSWIRE_PRELAUNCH_HOLD_SECONDS") or "600"))
_PRELAUNCH_LOST_TASK_FALLBACK_SECONDS = max(
    15, int(os.getenv("MORPHEUSWIRE_PRELAUNCH_LOST_TASK_FALLBACK_SECONDS") or "90")
)


def _parse_allowed_origins() -> list[str]:
    raw = str(os.getenv("MORPHEUSWIRE_ALLOWED_ORIGINS") or "").strip()
    if not raw:
        # Legacy env name kept as a fallback after the SCREENWIRE_*→
        # MORPHEUSWIRE_* callsite migration (8d07a2f3); mirrors gateway_app.
        raw = str(os.getenv("SCREENWIRE_ALLOWED_ORIGINS") or "").strip()
        if raw:
            logging.getLogger("morpheuswire-runtime").warning(
                "SCREENWIRE_ALLOWED_ORIGINS is deprecated; rename it to MORPHEUSWIRE_ALLOWED_ORIGINS"
            )
    if raw:
        # Trailing slashes never appear in the browser Origin header; mirror
        # gateway_app's normalization + order-preserving de-duplication.
        origins = list(
            dict.fromkeys(
                item.strip().rstrip("/") for item in raw.split(",") if item.strip().rstrip("/")
            )
        )
    else:
        origins = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            "http://host.docker.internal:3000",
            # Keep production fallbacks aligned with gateway_app.py so the
            # two services never diverge if the sidecar is ever exposed.
            "https://app.morpheuswire.io",
            "https://web-production-8fa2c.up.railway.app",
        ]
    public_domain = str(os.getenv("RAILWAY_PUBLIC_DOMAIN") or "").strip().rstrip("/")
    if public_domain:
        self_origin = f"https://{public_domain.removeprefix('https://').removeprefix('http://')}"
        if self_origin not in origins:
            origins.append(self_origin)
    return origins


ALLOWED_ORIGINS = _parse_allowed_origins()
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS


# Pillar 1.3: shadow the bare `log_event` / `log_exception` imports so direct
# call sites in this module automatically pick up correlation_id,
# service_origin, and timestamp_utc without a mass migration.
_raw_log_event = log_event
_raw_log_exception = log_exception
_sidecar_log_helpers = create_sidecar_log_helpers(
    SidecarLoggingDependencies(
        request_id_var=_request_id_var,
        project_dir_var=_project_dir_var,
        trace_fields=_trace_fields,
        raw_log_event=_raw_log_event,
        raw_log_exception=_raw_log_exception,
    )
)
_inject_trace_fields = _sidecar_log_helpers.inject_trace_fields
log_event = _sidecar_log_helpers.log_event
log_exception = _sidecar_log_helpers.log_exception
log = _sidecar_log_helpers.log
log_exception_with_context = _sidecar_log_helpers.log_exception_with_context


async def _ensure_project_dir_async(project_id: str) -> Path:
    normalized = _sanitize_project_id(project_id)
    if SINGLE_PROJECT_DIR is not None:
        if normalized != SINGLE_PROJECT_DIR.name:
            raise HTTPException(status_code=404, detail=f"Project '{normalized}' is not active in this backend session")
        return SINGLE_PROJECT_DIR

    project_dir = (PROJECTS_ROOT / normalized).resolve()
    if project_dir.exists():
        return project_dir

    persistence = get_persistence_bundle(supabase_http_client)
    if persistence is not None:
        row = await persistence.projects.fetch_project(normalized)
        if row is not None:
            # CONCURRENCY_ROADMAP A4 — scaffold-only hydrate.
            #
            # Previously this called hydrate_project_tree without
            # scaffold_only, which pulled every frame composite, video
            # clip, and reference image off Supabase Storage on first
            # access. On a mid-pipeline project that's 30-45s of bulk
            # downloads before the workspace GET could even start. The
            # client's per-attempt timeout fired first → infinite
            # PageLoader.
            #
            # Scaffold-only fetches just the small coordination files
            # (graph JSONs, onboarding config, manifest). Bulk media
            # stays on Supabase Storage and reaches the browser via
            # signed URLs direct from the CDN. The handful of sidecar
            # paths that genuinely need the bytes locally (prompt
            # assembly reading reference image dimensions, etc.) hit
            # download_storage_object on demand.
            hydrated = await persistence.assets.hydrate_project_tree(
                normalized,
                PROJECTS_ROOT,
                scaffold_only=True,
            )
            log(
                "ProjectResolver",
                "Hydrated project scaffold from Supabase storage",
                project_id=normalized,
                path=str(hydrated),
                scaffold_only=True,
            )
            return hydrated.resolve()

    raise HTTPException(status_code=404, detail=f"Project '{normalized}' was not found")


async def _ensure_default_project_dir_async() -> Path:
    project_dir = _default_project_dir()
    if project_dir is None:
        raise HTTPException(status_code=503, detail="No default project is configured for this backend session")
    if SINGLE_PROJECT_DIR is None and not project_dir.exists():
        return await _ensure_project_dir_async(project_dir.name)
    return project_dir.resolve()


def _extract_project_id_from_path(path: str) -> str | None:
    return _context_extract_project_id_from_path(path)


def _queue_execution_enabled() -> bool:
    if LOCAL_PIPELINE_EXECUTION:
        return False
    return get_pipeline_jobs_persistence(supabase_http_client) is not None


def _service_build_revision() -> str:
    return _sidecar_worker_payloads.service_build_revision()


def _resolve_worker_origin() -> str:
    return _sidecar_worker_payloads.resolve_worker_origin()


DEPLOY_WORKER_ORIGIN_ALIASES = _sidecar_worker_payloads.DEPLOY_WORKER_ORIGIN_ALIASES
WORKER_HEALTH_TABLE = _sidecar_worker_payloads.WORKER_HEALTH_TABLE


def _queue_job_matches_current_worker_origin(job: dict[str, Any]) -> bool:
    return _sidecar_worker_payloads.queue_job_matches_worker_origin(job, _resolve_worker_origin())


async def _current_worker_queue_capacity(persistence: Any) -> int:
    return await _sidecar_worker_payloads.current_worker_queue_capacity(
        persistence,
        log_exception=log_exception_with_context,
    )


def _compute_queue_positions(
    running_rows: list[dict[str, Any]],
    queued_rows: list[dict[str, Any]],
    *,
    worker_capacity: int,
) -> dict[str, int]:
    return _sidecar_worker_payloads.compute_queue_positions(
        running_rows,
        queued_rows,
        worker_capacity=worker_capacity,
    )


def _parse_asset_event(path: Path) -> dict[str, Any] | None:
    return _sidecar_asset_events.parse_asset_event(PROJECT_DIR, _project_file_url, path)


def _record_project_asset_event(path: Path) -> None:
    global project_asset_revision, project_asset_event
    project_asset_revision, project_asset_event = _sidecar_asset_events.record_project_asset_event(
        PROJECT_DIR,
        _project_file_url,
        path,
        current_revision=project_asset_revision,
    )


def _notify_project_asset_event(path: Path) -> None:
    _sidecar_asset_events.notify_project_asset_event(server_loop, _record_project_asset_event, path)


# ---------------------------------------------------------------------------
# Module A: ManifestReconciler
# ---------------------------------------------------------------------------

ManifestReconciler = _sidecar_manifest_reconciler.ManifestReconciler


# ---------------------------------------------------------------------------
# Module B: Sentinel (simplified MVP — logging only)
# ---------------------------------------------------------------------------

Sentinel = _sidecar_sentinel.Sentinel


# ---------------------------------------------------------------------------
# Module C: Agent Process Manager
# ---------------------------------------------------------------------------

AgentProcessManager = _sidecar_agent_process.AgentProcessManager


# ---------------------------------------------------------------------------
# Singletons
# ---------------------------------------------------------------------------

reconciler = ManifestReconciler(SINGLE_PROJECT_DIR, log=log) if SINGLE_PROJECT_DIR is not None else None
sentinel = (
    Sentinel(SINGLE_PROJECT_DIR, log=log, notify_project_asset_event=_notify_project_asset_event)
    if SINGLE_PROJECT_DIR is not None
    else None
)
agent_mgr = AgentProcessManager(app_dir=APP_DIR, default_model=DEFAULT_REASONING_MODEL, log=log)
http_client: httpx.AsyncClient | None = None  # initialized in lifespan


def _sb_pool_int(name: str, default: int) -> int:
    try:
        value = int(str(os.getenv(name) or "").strip() or default)
    except ValueError:
        return default
    return value if value > 0 else default


def _sb_pool_float(name: str, default: float) -> float:
    try:
        value = float(str(os.getenv(name) or "").strip() or default)
    except ValueError:
        return default
    return value if value > 0 else default


# Same env knobs as persistence/client.py so ops tunes one set of names.
_SUPABASE_MAX_CONNECTIONS = _sb_pool_int("SUPABASE_HTTP_MAX_CONNECTIONS", 100)
_SUPABASE_MAX_KEEPALIVE = _sb_pool_int("SUPABASE_HTTP_MAX_KEEPALIVE", 20)
_SUPABASE_POOL_ACQUIRE_TIMEOUT = _sb_pool_float("SUPABASE_HTTP_POOL_TIMEOUT", 15.0)

# Supabase persistence gets its OWN client, never the handler client above.
# Sharing one pool between 300s Replicate/xAI media transfers and short DB
# reads lets a media storm starve every queue/status read queued behind it.
# That starvation surfaced live on railway-dev 2026-07-24 as httpcore
# PoolTimeout -> "Workspace fetch timed out after 75s" and 500s across
# /bridge/*, with /healthz on the same pod timing out too.
supabase_http_client: httpx.AsyncClient | None = None  # initialized in lifespan
ui_pipeline_jobs: dict[str, dict[str, Any]] = {}
_scheduled_job_sync_tasks: set[asyncio.Task[Any]] = set()
_queue_prelaunch_tasks: set[asyncio.Task[Any]] = set()
_catchup_last_run: dict[str, tuple[float, str]] = {}
_CATCHUP_DEBOUNCE_SECONDS = _sb_pool_float("MORPHEUSWIRE_CATCHUP_DEBOUNCE_SECONDS", 5.0)
server_loop: asyncio.AbstractEventLoop | None = None
project_asset_revision = 0
project_asset_event: dict[str, Any] | None = None

_replicate_runtime_deps = _sidecar_replicate_runtime.SidecarReplicateRuntimeDependencies(
    get_http_client=lambda: http_client,
    log=log,
    log_event=log_event,
    log_exception=log_exception,
    log_exception_with_context=log_exception_with_context,
    replicate_trace_fields=_replicate_trace_fields,
    tail_text=_tail_text,
    project_dir=_current_project_dir,
    current_run_id=current_run_id,
    current_phase=current_phase,
    emit_event=emit_event,
)


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    global http_client, supabase_http_client, server_loop
    # Never timeout=None: a black-holed connection must fail the coroutine, not
    # hang it forever. connect is bounded tight (10s is ample for a TLS
    # handshake to Replicate / xAI / Supabase); read/write/pool keep the 300s
    # budget the pipeline handlers were designed around (pipeline/handlers/base.py
    # uses httpx.Timeout(300.0, connect=30.0) for the client it self-creates —
    # this shared client is handed to those same handlers via handler_factory).
    # Replicate create/poll/download apply tighter per-request overrides in
    # web.sidecar_replicate.
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(300.0, connect=10.0),
        event_hooks={"request": [_registered_provider_request_hook]},
    )
    # Dedicated Supabase pool. The 300s budget above is for media transfers and
    # must never govern the pool-acquire wait on DB reads: injecting the handler
    # client into persistence made SupabaseClient treat it as caller-managed
    # (persistence/client.py `_owns_client`), which silently bypassed the
    # deliberate 15s pool timeout there and let a starved read queue for 300s.
    supabase_http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=10.0, pool=_SUPABASE_POOL_ACQUIRE_TIMEOUT),
        limits=httpx.Limits(
            max_connections=_SUPABASE_MAX_CONNECTIONS,
            max_keepalive_connections=_SUPABASE_MAX_KEEPALIVE,
        ),
    )
    server_loop = asyncio.get_running_loop()
    # Morpheus tool bodies run on worker threads; the coroutines they need
    # (job spawn, persistence, plan store) belong to this loop.
    try:
        from pipeline.llm.project_tools import register_host_loop

        register_host_loop(server_loop)
    except Exception:  # pragma: no cover - never block boot  # noqa: bare-except-ok
        LOGGER.warning("project_tools_host_loop_register_failed", exc_info=True)
    persistence = get_projects_persistence(supabase_http_client)
    # Forward every WARNING+ log_event from pipeline/handlers/base, web gateway,
    # server.py, and the pipeline into morpheuswire_pipeline_events so the
    # UI's Recent Failures panel and SQL queries see them all.
    try:
        from persistence.runtime import install_pipeline_event_sink

        install_pipeline_event_sink()
    except Exception:  # pragma: no cover - defensive, should never block boot  # noqa: bare-except-ok
        pass
    try:
        from core.loop_watchdog import install_loop_watchdog

        install_loop_watchdog("runtime")
    except Exception:  # pragma: no cover - a diagnostic must never block boot  # noqa: bare-except-ok
        pass

    # Admin Console usage tracker: drains usage_jobs + token_usage writes
    # on this event loop so /internal/generate-* endpoints and downstream
    # xAI / Replicate calls can fire cost rows without blocking.
    try:
        from core.usage_tracking import install_usage_tracker

        install_usage_tracker()
    except Exception:  # pragma: no cover - tracking is advisory  # noqa: bare-except-ok
        pass

    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    log(
        "Engine",
        "MorpheusWire AI engine starting",
        hosted_mode=HOSTED_MODE,
        projects_root=str(PROJECTS_ROOT),
        single_project_dir=str(SINGLE_PROJECT_DIR) if SINGLE_PROJECT_DIR is not None else None,
        execution_mode=QUEUE_EXECUTION_MODE_LABEL,
    )

    if reconciler is not None:
        reconciler.load_manifest()
        if ENABLE_MANIFEST_QUEUE:
            reconciler.start_watcher()
            await reconciler.start_writer()
            log("Engine", "Manifest queue reconciler enabled", project_id=reconciler.project_dir.name)
        else:
            log("Engine", "Manifest queue reconciler disabled; graph materialization is authoritative", project_id=reconciler.project_dir.name)
    else:
        log("Engine", "Hosted mode enabled; manifest watcher is disabled")

    if sentinel is not None:
        sentinel.start()
    else:
        log("Engine", "Hosted mode enabled; filesystem sentinel is disabled")

    if persistence is not None:
        try:
            bootstrap_dir = _default_project_dir()
            if bootstrap_dir is not None and bootstrap_dir.exists():
                # The worker syncs the Story Atom graph and production state
                # to Storage after every save; the sidecar only registers the
                # project row here and never uploads a graph of its own.
                await persistence.ensure_project(bootstrap_dir, include_graph_snapshot=False)
                log("Engine", "Supabase persistence bootstrap succeeded", project_id=bootstrap_dir.name)
            else:
                log("Engine", "Supabase persistence enabled without a bootstrap project")
        except Exception as exc:
            logging.getLogger("Engine").exception("Supabase persistence bootstrap failed", extra={"event": "supabase_bootstrap_failed"})

    parent_watchdog_task: asyncio.Task[None] | None = None
    gateway_pid = _sidecar_parent_watchdog.parent_pid_from_env()
    if gateway_pid is not None:

        def _exit_orphaned_sidecar(pid: int) -> None:
            log(
                "Engine",
                "Gateway that spawned this sidecar is gone; exiting",
                gateway_pid=pid,
            )
            # SIGTERM ourselves rather than os._exit: uvicorn then runs the
            # shutdown half of this lifespan, so the agent manager, sentinel,
            # and Supabase clients still close. Hand it to the loop instead of
            # raising here — _signal_handler exits by raising SystemExit, and
            # asyncio logs that as an unretrieved task exception before
            # honoring it, so a shutdown we asked for would report as an error.
            asyncio.get_running_loop().call_soon(
                signal.raise_signal, signal.SIGTERM
            )

        parent_watchdog_task = asyncio.create_task(
            _sidecar_parent_watchdog.watch_parent(
                gateway_pid, on_parent_lost=_exit_orphaned_sidecar
            )
        )
        log("Engine", "Parent gateway watchdog armed", gateway_pid=gateway_pid)

    log("Engine", "MorpheusWire AI engine started")

    yield

    if parent_watchdog_task is not None:
        parent_watchdog_task.cancel()
        with suppress(asyncio.CancelledError):
            await parent_watchdog_task

    # Shutdown
    if ENABLE_MANIFEST_QUEUE and reconciler is not None:
        await reconciler.stop()
    if sentinel is not None:
        sentinel.stop()
    await agent_mgr.kill_all()
    for task_set in (_queue_prelaunch_tasks, _scheduled_job_sync_tasks):
        pending = [task for task in task_set if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        task_set.clear()

    if persistence is not None:
        await persistence.aclose()
    await http_client.aclose()
    if supabase_http_client is not None:
        await supabase_http_client.aclose()
    server_loop = None
    log("Engine", "Engine shut down cleanly")


app = FastAPI(title="MorpheusWire AI Engine", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(
    create_health_router(
        HealthRouteDependencies(
            get_pipeline_jobs_persistence=get_pipeline_jobs_persistence,
            get_http_client=lambda: http_client,
            pipeline_jobs_table=MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            hosted_mode=HOSTED_MODE,
            execution_mode_label=QUEUE_EXECUTION_MODE_LABEL,
            replicate_configured=bool(REPLICATE_API_TOKEN),
            xai_configured=bool(XAI_API_KEY),
            internal_secret_required=str(
                os.getenv("MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET")
                or ("1" if os.getenv("RAILWAY_ENVIRONMENT_NAME") else "0")
            ).strip().lower()
            in {"1", "true", "yes", "on"},
            internal_secret_configured=bool(
                str(os.getenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET") or "").strip()
            ),
            worker_origin=_resolve_worker_origin(),
            media_billing_mode=str(
                os.getenv("MORPHEUSWIRE_MEDIA_BILLING_MODE") or "legacy"
            ).strip().lower(),
            local_dev=not bool(
                str(os.getenv("RAILWAY_ENVIRONMENT_NAME") or "").strip()
            ),
            service_role=str(
                os.getenv("MORPHEUSWIRE_SERVICE_ROLE")
                or os.getenv("SCREENWIRE_SERVICE_ROLE")
                or "web"
            ).strip().lower(),
            get_observability_dropped_count=lambda: (
                get_events_dropped_count() + PipelineEvents.events_dropped_count()
            ),
        )
    )
)
app.include_router(
    create_current_project_router(
        CurrentProjectRouteDependencies(
            ensure_default_project_dir=_ensure_default_project_dir_async,
            set_project_context=_set_project_context,
            reset_project_context=_project_dir_var.reset,
            get_reconciler=lambda: reconciler,
            load_json=load_json,
        )
    )
)
# The audit line and the UI phase report are persisted off the event loop and
# coalesced per project (web/ui_route_audit.py). Building the report opens the
# Story Atom package and derives gate facts; doing that inline on every Studio
# request was the ~1 s ``blocking_call_on_loop`` stall the LoopWatchdog logged
# under ``ui_route_audit_middleware`` on 2026-09-04 (AGENTS.md rule 7).
_ui_route_audit = UiRouteAuditScheduler(
    append_event=append_ui_event,
    write_report=write_ui_phase_report,
)


def _record_ui_route_audit(project_dir: Path | None, project_id: str | None, event: dict[str, Any]) -> None:
    _ui_route_audit.record(project_dir, project_id, event)



def _sidecar_audit_middleware_dependencies() -> SidecarAuditMiddlewareDependencies:
    return SidecarAuditMiddlewareDependencies(
        request_id_var=_request_id_var,
        request_user_var=_request_user_var,
        project_dir_var=_project_dir_var,
        current_request_user=current_request_user,
        extract_project_id_from_path=_extract_project_id_from_path,
        ensure_project_dir_async=_ensure_project_dir_async,
        ensure_default_project_dir_async=_ensure_default_project_dir_async,
        set_project_context=_set_project_context,
        bind_correlation_id=bind_correlation_id,
        reset_correlation_id=reset_correlation_id,
        current_correlation_id=current_correlation_id,
        record_ui_route_audit=_record_ui_route_audit,
        classify_ui_gate=classify_ui_gate,
        log=log,
    )


ui_route_audit_middleware = create_ui_route_audit_middleware(
    _sidecar_audit_middleware_dependencies()
)
app.middleware("http")(ui_route_audit_middleware)
app.middleware("http")(checkpoint_actor_middleware)
# Pipeline-run cost rollup: bind the forwarded usage_job id (planted by the
# worker, forwarded by orchestrator internal-API clients) so media cost rows
# written during /internal/* generations carry usage_job_id.
app.middleware("http")(_sidecar_internal_generation.usage_job_binding_middleware)


# Defense-in-depth for the internal generation API. The /internal/* routes
# trust the gateway-forwarded identity headers (X-Morpheuswire-User-*) and are
# only meant to be reached from the orchestrator over loopback. When an
# operator provisions MORPHEUSWIRE_INTERNAL_SHARED_SECRET, require a matching
# X-Morpheuswire-Internal-Secret header on every /internal/* call so a stray
# in-cluster peer cannot drive billable generations. When the secret is unset
# we preserve today's behavior (no hard dependency), so nothing breaks before
# the secret is rolled out to the internal-API callers. Registered last so it
# runs outermost — unauthorized requests are rejected before any project /
# usage context is resolved.
_INTERNAL_SHARED_SECRET = (os.getenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET") or "").strip()
_INTERNAL_SECRET_HEADER = "x-morpheuswire-internal-secret"
_REQUIRE_INTERNAL_SHARED_SECRET = str(
    os.getenv("MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET")
    or ("1" if os.getenv("RAILWAY_ENVIRONMENT_NAME") else "0")
).strip().lower() in {"1", "true", "yes", "on"}


@app.middleware("http")
async def _internal_shared_secret_guard(request: Request, call_next):
    from web.registered_internal_claim import (
        RegisteredInternalClaimError, assert_unique_security_headers,
    )
    internal_request = request.url.path.startswith("/internal/")
    if internal_request:
        try:
            assert_unique_security_headers(request.scope.get("headers", []))
        except RegisteredInternalClaimError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
    trusted_internal_request = False
    if internal_request and _REQUIRE_INTERNAL_SHARED_SECRET and not _INTERNAL_SHARED_SECRET:
        return JSONResponse(
            status_code=503,
            content={"detail": "internal_shared_secret_not_configured"},
        )
    if _INTERNAL_SHARED_SECRET and internal_request:
        provided = (request.headers.get(_INTERNAL_SECRET_HEADER) or "").strip()
        # Constant-time compare so a mismatch length/prefix can't be timed.
        if not hmac.compare_digest(provided, _INTERNAL_SHARED_SECRET):
            return JSONResponse(
                status_code=401,
                content={"detail": "invalid_internal_shared_secret"},
            )
        trusted_internal_request = True

    from contextlib import ExitStack
    from pipeline.handlers.replicate_recovery import ProviderOutcomeUncertain
    reference_scope = ExitStack()
    claim_token = None
    registered_token = None
    if internal_request:
        from web.registered_internal_claim import (
            assert_registered_internal_route_admitted,
            resolve_registered_internal_claim,
        )
        try:
            body = await request.json()
            from core.registered_claim_context import claim_from_headers
            registered_claim = claim_from_headers(request.headers)
            from web.reference_purchase_admission import resolve_reference_or_registered_claim
            claim_dir = await resolve_reference_or_registered_claim(
                request.headers, body, path=request.url.path,
                persistence=get_pipeline_jobs_persistence(supabase_http_client),
                projects_root=PROJECTS_ROOT,
                internal_secret_verified=trusted_internal_request,
                server_project_dir=(SINGLE_PROJECT_DIR if registered_claim is not None
                                    else _default_project_dir()),
                require_server_authority=_REQUIRE_INTERNAL_SHARED_SECRET,
            )
            if claim_dir is not None:
                from web.reference_purchase_admission import reference_callback_lease
                reference_lease = await reference_callback_lease(
                    path=request.url.path, headers=request.headers, body=body,
                    claim=registered_claim,
                    persistence=get_pipeline_jobs_persistence(supabase_http_client),
                )
                reference_scope.enter_context(reference_lease.usage_context())
                claim_token = _project_dir_var.set(claim_dir)
                registered_token = _registered_claim_request_var.set((request.headers, body, claim_dir, request.url.path))
        except (RegisteredInternalClaimError, ProviderOutcomeUncertain, ValueError) as exc:
            reference_scope.close()
            return JSONResponse(status_code=409, content={"detail": str(exc)})

    try:
        if trusted_internal_request and request.headers.get(
            "X-MorpheusWire-Improvement-Capture"
        ) == "1":
            user_id = str(request.headers.get("X-MorpheusWire-User-Id") or "").strip()
            consent_event_id = str(
                request.headers.get("X-MorpheusWire-Improvement-Consent-Event") or ""
            ).strip()
            policy_version = str(
                request.headers.get("X-MorpheusWire-Improvement-Policy") or ""
            ).strip()
            if user_id and consent_event_id and policy_version == "improvement-v1":
                from observability.api_call_logger import activate_full_pipeline_observability

                with activate_full_pipeline_observability(
                    True,
                    project_id=str(
                        request.headers.get("X-MorpheusWire-Project-Id") or ""
                    ).strip()
                    or None,
                    run_id=str(request.headers.get("X-MorpheusWire-Run-Id") or "").strip()
                    or None,
                    user_id=user_id,
                    consent_event_id=consent_event_id,
                    policy_version=policy_version,
                ):
                    response = await call_next(request)
                    if registered_token is not None:
                        await _reauthorize_registered_claim()
                    return response
        response = await call_next(request)
        if registered_token is not None:
            await _reauthorize_registered_claim()
        return response
    except (RegisteredInternalClaimError, ProviderOutcomeUncertain) as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
    finally:
        reference_scope.close()
        if registered_token is not None:
            _registered_claim_request_var.reset(registered_token)
        if claim_token is not None:
            _project_dir_var.reset(claim_token)


# ---------------------------------------------------------------------------
# Graceful shutdown helpers
# ---------------------------------------------------------------------------

def _sync_shutdown() -> None:
    """atexit handler — best-effort cleanup."""
    return None


atexit.register(_sync_shutdown)


def _signal_handler(sig, frame) -> None:
    log("Engine", f"Received signal {sig}, shutting down")
    sys.exit(0)


signal.signal(signal.SIGINT, _signal_handler)
signal.signal(signal.SIGTERM, _signal_handler)


# ---------------------------------------------------------------------------
# Helper: resolve output paths relative to PROJECT_DIR
# ---------------------------------------------------------------------------

def _resolve_output(output_path: str) -> Path:
    _assert_registered_path_at_use(Path(output_path))
    return _sidecar_generation_helpers.resolve_output(PROJECT_DIR, output_path)


def _project_aspect_ratio(project_dir: Path | None = None) -> str:
    return _sidecar_generation_helpers.project_aspect_ratio(project_dir or PROJECT_DIR)


def _infer_xai_image_aspect_ratio(
    output: Path,
    *,
    size: str = "auto",
    frame_id: str = "",
    asset_id: str = "",
) -> str:
    return _sidecar_generation_helpers.infer_xai_image_aspect_ratio(
        PROJECT_DIR,
        output,
        size=size,
        frame_id=frame_id,
        asset_id=asset_id,
    )


def _publish_handler_output(
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> Path:
    _assert_registered_path_at_use(requested_output)
    if generated_path is not None:
        _assert_registered_path_at_use(generated_path)
    return _sidecar_generation_helpers.publish_handler_output(
        generated_path,
        requested_output,
        handler=handler,
        asset_id=asset_id,
    )


LOCKED_ENTITY_IMAGE_STATUSES = _sidecar_generation_helpers.LOCKED_ENTITY_IMAGE_STATUSES


def _entity_type_for_asset_kind(asset_kind: str) -> str:
    return _sidecar_generation_helpers.entity_type_for_asset_kind(asset_kind)


def _entity_reference_status(project_dir: Path, entity_type: str, entity_id: str) -> tuple[str, str]:
    return _sidecar_generation_helpers.entity_reference_status(project_dir, entity_type, entity_id)


def _entity_reference_is_locked(project_dir: Path, entity_type: str, entity_id: str, output: Path) -> bool:
    return _sidecar_generation_helpers.entity_reference_is_locked(project_dir, entity_type, entity_id, output)


def _temp_handler_output_dir(project_dir: Path, category: str, entity_id: str) -> Path:
    _assert_registered_path_at_use(project_dir / ".tmp" / "handler_outputs")
    return _sidecar_generation_helpers.temp_handler_output_dir(project_dir, category, entity_id)


def _publish_batch_handler_output(
    entry: dict[str, Any],
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> bool:
    _assert_registered_path_at_use(requested_output)
    if generated_path is not None:
        _assert_registered_path_at_use(generated_path)
    return _sidecar_generation_helpers.publish_batch_handler_output(
        entry,
        generated_path,
        requested_output,
        handler=handler,
        asset_id=asset_id,
    )


def _batch_response(results: list[dict[str, Any]]) -> dict[str, Any]:
    return _sidecar_generation_helpers.batch_response(results)


def _internal_generation_handler_deps() -> _sidecar_internal_generation.InternalGenerationHandlerDependencies:
    return _sidecar_internal_generation.InternalGenerationHandlerDependencies(
        project_dir=_current_project_dir,
        current_project_dir=_current_project_dir,
        get_http_client=lambda: http_client,
        replicate_api_token=lambda: REPLICATE_API_TOKEN,
        xai_api_key=lambda: XAI_API_KEY,
        resolve_output=_resolve_output,
        infer_xai_image_aspect_ratio=_infer_xai_image_aspect_ratio,
        upload_to_replicate=_upload_to_replicate,
        generate_with_fallback=_generate_with_fallback,
        replicate_predict=_replicate_predict,
        poll_replicate_prediction=_poll_replicate_prediction,
        download_file=_download_file,
        entity_type_for_asset_kind=_entity_type_for_asset_kind,
        entity_reference_is_locked=_entity_reference_is_locked,
        temp_handler_output_dir=_temp_handler_output_dir,
        publish_handler_output=_publish_handler_output,
        publish_batch_handler_output=_publish_batch_handler_output,
        batch_response=_batch_response,
        normalize_video_request_duration=_normalize_video_request_duration,
        emit_event=emit_event,
        log=log,
    )


def _assert_project(project_id: str) -> Path:
    normalized = _sanitize_project_id(project_id)
    project_dir = _current_project_dir()
    if normalized != project_dir.name:
        if SINGLE_PROJECT_DIR is not None:
            raise HTTPException(
                status_code=404,
                detail=f"Project '{normalized}' is not active in this backend session",
            )
        candidate = (PROJECTS_ROOT / normalized).resolve()
        if candidate.exists():
            _set_project_context(candidate)
            return candidate
        raise HTTPException(status_code=404, detail=f"Project '{normalized}' was not found")
    return project_dir


@serialize_workspace_snapshot(_assert_project)
def _workspace_snapshot(project_id: str, workers: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    project_dir = _assert_project(project_id)
    snapshot = build_workspace_snapshot(project_id, project_dir)
    if workers is None:
        workers = _local_project_workers_payload()
    snapshot["workers"] = workers

    active_workers = [
        worker
        for worker in workers
        if str(worker.get("status") or "") in {"running", "idle"}
    ]
    if active_workers:
        active_worker = max(
            active_workers,
            key=lambda worker: int(worker.get("targetPhase") or worker.get("activePhase") or 0),
        )
        target_phase = int(active_worker.get("targetPhase") or active_worker.get("activePhase") or 0)
        project = dict(snapshot.get("project") or {})
        project["status"] = _sidecar_pipeline_jobs.pipeline_status_for_phase(
            target_phase,
            str(active_worker.get("id") or ""),
        )
        project["progress"] = max(
            int(project.get("progress") or 0),
            int(active_worker.get("progress") or 0),
        )
        snapshot["project"] = project

    # `build_workspace_snapshot` derives execution before sidecar workers are
    # attached. Recompute after both the live worker list and the active-phase
    # project overlay so sidecar and gateway choose the same gate/replan/
    # failure precedence from the same typed DTOs.
    try:
        from web.workspace_snapshot import derive_workspace_execution_state

        snapshot["executionState"] = derive_workspace_execution_state(
            snapshot.get("project") if isinstance(snapshot.get("project"), dict) else None,
            snapshot.get("recovery") if isinstance(snapshot.get("recovery"), dict) else None,
            snapshot.get("pipelineBlocked")
            if isinstance(snapshot.get("pipelineBlocked"), dict)
            else None,
            workers,
        )
    except Exception:  # noqa: BLE001 - state decoration must not hide workspace
        LOGGER.warning(
            "workspace_execution_state_attach_failed project_id=%s",
            project_id,
            exc_info=True,
        )

    return snapshot


def _creative_concept_payload(project_id: str) -> dict[str, Any]:
    project_dir = _assert_project(project_id)
    manifest = load_json(project_dir / "project_manifest.json", {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name

    pitch_md = ""
    pitch_path = project_dir / "source_files" / "pitch.md"
    if pitch_path.exists():
        try:
            pitch_md = pitch_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:  # noqa: bare-except-ok
            pitch_md = ""

    source_summary = onboarding.get("extraDetails") or pitch_md.strip()
    first_line = next((line.strip() for line in str(source_summary).splitlines() if line.strip()), "")
    genres = onboarding.get("genre") or onboarding.get("genres") or []
    if isinstance(genres, str):
        genre_text = genres
    else:
        genre_text = ", ".join(str(item) for item in genres if str(item).strip())

    moods = onboarding.get("mood") or []
    if isinstance(moods, str):
        tone = moods
    else:
        tone = ", ".join(str(item) for item in moods if str(item).strip())

    visual_references = []
    for ref in normalize_visual_references(onboarding.get("visualReferences"), project_dir=project_dir):
        visual_references.append(
            {
                **ref,
                "imageUrl": _project_file_url(ref.get("path")),
            }
        )

    # The rest of the onboarding form. The wizard collects these and nothing
    # ever showed them again, so the Outline panel had no way to tell the user
    # what their project was actually set to -- least of all the media style,
    # which decides how every image in the project is drawn.
    scopes = onboarding.get("projectScopes")
    if not isinstance(scopes, list):
        scopes = [scopes] if isinstance(scopes, str) and scopes.strip() else []
    project_scopes = [str(item).strip() for item in scopes if str(item).strip()]
    if not project_scopes and str(onboarding.get("projectScope") or "").strip():
        project_scopes = [str(onboarding["projectScope"]).strip()]

    return {
        "title": project_name,
        "logline": first_line or f"{project_name} concept",
        "synopsis": source_summary,
        "tone": tone,
        "genre": genre_text,
        "sourceText": source_summary,
        "sourceDocuments": _build_source_documents(project_dir),
        "visualReferences": visual_references,
        "mediaStyle": str(onboarding.get("mediaStyle") or ""),
        "mediaStylePrefix": str(onboarding.get("mediaStylePrefix") or ""),
        "projectScopes": project_scopes,
        "frameBudget": onboarding.get("frameBudget") or "auto",
        "expandPrompt": bool(onboarding.get("expandPrompt") or onboarding.get("expand_prompt")),
        "creativityLevel": str(onboarding.get("creativeFreedom") or ""),
        "conceptSubmittedAt": str(onboarding.get("conceptSubmittedAt") or ""),
    }


_workspace_snapshot_executor = WorkspaceSnapshotExecutor()

# One durable approvals read per project per window. The WS loop rebuilds the
# snapshot on a 1 s / 5 s cadence, so an unguarded reconcile would put a
# Supabase round trip in front of every frame of that loop.
_DURABLE_APPROVAL_RECONCILE_TTL_SECONDS = max(
    0.5,
    float(
        os.environ.get("MORPHEUSWIRE_DURABLE_APPROVAL_RECONCILE_TTL_SECONDS", "10") or 10
    ),
)
_durable_approval_reconciled_at: dict[str, float] = {}


async def _reconcile_durable_approvals(project_id: str, *, force: bool = False) -> None:
    """Align this replica's approval cache with the durable project row.

    The approval ladder decides which review gate Studio offers. Its durable
    home is ``user_projects``; the local ``logs/ui_workspace_state.json`` is a
    replica-local cache that is never uploaded, so a replica that did not serve
    the approve has no way to learn about it except by reading the row. The
    gateway's own workspace read reconciles the same way
    (``_overlay_durable_workspace_checkpoint``) — this keeps the sidecar read,
    which Studio falls back to whenever a gateway read fails, from disagreeing
    with it.
    """
    now = time.monotonic()
    last = _durable_approval_reconciled_at.get(project_id)
    if (
        not force
        and last is not None
        and (now - last) < _DURABLE_APPROVAL_RECONCILE_TTL_SECONDS
    ):
        return
    _durable_approval_reconciled_at[project_id] = now
    await _reconcile_checkpoint_state_for_read(project_id, _workspace_state())


async def _workspace_snapshot_async(project_id: str) -> dict[str, Any]:
    # Pull the latest coordination files from Supabase Storage before
    # computing the snapshot so the WS loop + every workspace GET see
    # the worker's most recent manifest / graph writes. Per-project TTL
    # makes this safe to call on the 1 s / 5 s WS cadence — see
    # _refresh_project_scaffold docstring for the rationale.
    await _refresh_project_scaffold(project_id)
    # Ordered after the scaffold refresh: the hydrate can restore an older
    # ui_workspace_state.json from Storage, and the ladder the snapshot reads
    # must be the durable one, not whichever copy landed on this disk.
    await _reconcile_durable_approvals(project_id)
    workers = await _project_workers_payload_async(project_id)
    snapshot = await _workspace_snapshot_executor.build(
        _workspace_snapshot,
        project_id,
        workers=workers,
    )
    if _queue_execution_enabled():
        try:
            snapshot["approvalAuthority"] = await _checkpoint_review(project_id)
        except HTTPException as exc:
            # A read can remain useful while grants fail closed. Never reuse a
            # pod-local command/revision when the canonical read is unavailable.
            snapshot["approvalAuthority"] = {
                "gates": {}, "reconciliationNeeded": exc.detail,
            }
    from pipeline.production.output import apply_production_projection
    try:
        return apply_production_projection(snapshot, await _production_output(project_id))
    except Exception:  # noqa: BLE001 - Studio open must not fail closed on output projection
        LOGGER.warning(
            "workspace_production_output_failed project_id=%s",
            project_id,
            exc_info=True,
        )
        return snapshot


async def _output_workspace_snapshot_async(project_id: str) -> dict[str, Any]:
    """Refresh durable files and build Output without a redundant worker query."""
    await _refresh_project_scaffold(project_id)
    return await _workspace_snapshot_executor.build(
        _workspace_snapshot,
        project_id,
        workers=[],
    )


async def _production_output(project_id: str) -> dict | None:
    from pipeline.production.runs import production_director_enabled
    if not production_director_enabled():
        return None
    from web.production_output import project_production_output
    bundle = get_persistence_bundle(http_client)
    return await project_production_output(bundle.client if bundle else None, project_id=project_id,
        user_id=str(current_request_user_ctx().get("id") or ""),
        authoring_revision=await _production_run_authoring_revision(project_id))


async def _production_export(project_id: str, kind: str, scope: str | None) -> dict | None:
    from pipeline.production.runs import production_director_enabled
    if not production_director_enabled():
        return None
    from web.production_output import export_production_output
    bundle = get_persistence_bundle(http_client)
    return await export_production_output(bundle.client if bundle else None, project_id=project_id,
        user_id=str(current_request_user_ctx().get("id") or ""), kind=kind, scope=scope,
        authoring_revision=await _production_run_authoring_revision(project_id))


_timeline_runtime = _sidecar_timeline_runtime.SidecarTimelineRuntime(
    project_dir=lambda: PROJECT_DIR,
    load_json=load_json,
    workspace_snapshot=_workspace_snapshot,
)
_timeline_overrides = _timeline_runtime.timeline_overrides
_save_timeline_overrides = _timeline_runtime.save_timeline_overrides
_timeline_helper_context = _timeline_runtime.helper_context
_timeline_prompt_path = _timeline_runtime.timeline_prompt_path
_normalize_timeline_duration = _timeline_runtime.normalize_timeline_duration
_normalize_video_request_duration = _timeline_runtime.normalize_video_request_duration
_normalize_timeline_trim = _timeline_runtime.normalize_timeline_trim
_timeline_image_rel_from_url = _timeline_runtime.timeline_image_rel_from_url
_set_timeline_frame_duration = _timeline_runtime.set_timeline_frame_duration
_set_timeline_frame_dialogue = _timeline_runtime.set_timeline_frame_dialogue
_set_timeline_frame_trim = _timeline_runtime.set_timeline_frame_trim
_set_timeline_frame_image = _timeline_runtime.set_timeline_frame_image
_set_timeline_frame_prompt = _timeline_runtime.set_timeline_frame_prompt
_set_timeline_dialogue_override = _timeline_runtime.set_timeline_dialogue_override
_redistribute_dialogue_frames = _timeline_runtime.redistribute_dialogue_frames


_asset_runtime = _sidecar_asset_runtime.SidecarAssetRuntime(
    project_dir=_current_project_dir,
    get_assets_persistence=get_assets_persistence,
    get_http_client=lambda: http_client,
    should_persist_rel_path=should_persist_rel_path,
    log_exception=log_exception_with_context,
)
_project_file_url = _asset_runtime.project_file_url


def _save_entity_upload_as_png(
    project_dir: Path,
    entity_id: str,
    entity_type: str,
    raw_bytes: bytes,
) -> tuple[Path, list[str]]:
    return _asset_runtime.save_entity_upload_as_png(project_dir, entity_id, entity_type, raw_bytes)


def _save_cover_upload_as_png(project_dir: Path, raw_bytes: bytes) -> Path:
    return _asset_runtime.save_cover_upload_as_png(project_dir, raw_bytes)


def _save_entity_state_upload_as_png(
    project_dir: Path,
    rel_path: str,
    raw_bytes: bytes,
) -> Path:
    from web.sidecar_upload_helpers import save_entity_state_upload_as_png

    return save_entity_state_upload_as_png(project_dir, rel_path, raw_bytes)


def _resolve_entity_state_upload(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
) -> tuple[str, str] | None:
    from web.workspace_graph import resolve_story_atom_state_upload

    return resolve_story_atom_state_upload(
        project_dir, entity_type, entity_id, state_tag
    )


def _record_cover_upload_meta(project_dir: Path) -> None:
    _asset_runtime.record_cover_upload_meta(project_dir)


async def _delete_stale_project_assets_if_needed(project_dir: Path, rel_paths: list[str]) -> None:
    await _asset_runtime.delete_stale_project_assets_if_needed(project_dir, rel_paths)


async def _sync_project_asset_if_needed(project_dir: Path, rel_path: str | Path) -> dict[str, Any] | None:
    return await _asset_runtime.sync_project_asset_if_needed(project_dir, rel_path)


async def _sync_story_atom_graph_edit(project_dir: Path) -> None:
    from web.storyatom_durability import publish_story_atom_graph_edit

    await publish_story_atom_graph_edit(project_dir, _sync_project_asset_if_needed)


_state_runtime = _sidecar_state_runtime.SidecarStateRuntime(
    project_dir=_current_project_dir,
    load_json=load_json,
    sync_project_asset_if_needed=_sync_project_asset_if_needed,
    get_graph_snapshots_persistence=get_graph_snapshots_persistence,
    get_http_client=lambda: http_client,
    log_exception=log_exception_with_context,
)
_chat_history_path = _state_runtime.chat_history_path
_conversations_dir = _state_runtime.conversations_dir
_conversations_index_path = _state_runtime.conversations_index_path
_conversation_path = _state_runtime.conversation_path
_new_conversation_id = _state_runtime.new_conversation_id
_load_conversations_index = _state_runtime.load_conversations_index
_save_conversations_index = _state_runtime.save_conversations_index
_load_conversation_history = _state_runtime.load_conversation_history
_save_conversation_history = _state_runtime.save_conversation_history
_conversation_preview = _state_runtime.conversation_preview
_touch_conversation_in_index = _state_runtime.touch_conversation_in_index
_ensure_default_conversation = _state_runtime.ensure_default_conversation
_resolve_conversation_id = _state_runtime.resolve_conversation_id
_load_chat_history = _state_runtime.load_chat_history
_save_chat_history = _state_runtime.save_chat_history
_chat_focus_path = _state_runtime.chat_focus_path
_save_chat_focus = _state_runtime.save_chat_focus
_workspace_state = _state_runtime.workspace_state
_save_workspace_state_file = _state_runtime.save_workspace_state_file
_coordination_file_signature = _state_runtime.coordination_file_signature
_sync_changed_chat_coordination_files = _state_runtime.sync_changed_chat_coordination_files


async def _project_file_response(project_dir: Path, requested_path: str):
    return await _asset_runtime.project_file_response(project_dir, requested_path)


def _thumbnail_response(
    project_dir: Path,
    requested_path: str,
    *,
    width: int | None,
    height: int | None,
    fit: str,
    fmt: str,
    quality: int | None = None,
) -> Any:
    return _asset_runtime.thumbnail_response(
        project_dir,
        requested_path,
        width=width,
        height=height,
        fit=fit,
        fmt=fmt,
        quality=quality,
    )


app.include_router(
    create_project_file_router(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=_ensure_default_project_dir_async,
            assert_project=_assert_project,
            set_project_context=_set_project_context,
            reset_project_context=_project_dir_var.reset,
            project_file_response=_project_file_response,
            get_assets_persistence=get_assets_persistence,
            get_http_client=lambda: http_client,
            should_persist_rel_path=should_persist_rel_path,
            thumbnail_response=_thumbnail_response,
        )
    )
)


def _pipeline_status_for_phase(phase_number: int) -> str:
    return _sidecar_pipeline_jobs.pipeline_status_for_phase(phase_number)


def _default_job_name(job_name: str, target_phase: int) -> str:
    return _sidecar_pipeline_jobs.default_job_name(job_name, target_phase)


def _default_job_running_message(job_name: str, target_phase: int, active_phase: int) -> str:
    return _sidecar_pipeline_jobs.default_job_running_message(job_name, target_phase, active_phase)


def _default_job_complete_message(job_name: str, target_phase: int) -> str:
    return _sidecar_pipeline_jobs.default_job_complete_message(job_name, target_phase)


def _pipeline_spawn_kwargs(job_name: str, target_phase: int) -> dict[str, Any]:
    if job_name in {"atom_outline", "skeleton_generation"}:
        # atom_outline = Story Atom stages 1–4 only (stop after scene outline).
        return {"skeleton_only": True}
    if job_name == "script_generation":
        return {}
    if job_name == "frame_generation" or target_phase == 5:
        try:
            from pipeline.storyatom.progression import uses_legacy_prelaunch

            if not uses_legacy_prelaunch(PROJECT_DIR):
                return {}
        except Exception:
            pass
        return {
            "prelaunch": _finalize_review_and_resume_phase4,
            "prelaunch_message": "Applying review updates before frame generation...",
        }
    if job_name == "video_generation" or target_phase == 6:
        try:
            from pipeline.storyatom.progression import uses_legacy_prelaunch

            if not uses_legacy_prelaunch(PROJECT_DIR):
                return {}
        except Exception:
            pass
        return {
            "prelaunch": _finalize_entity_edits_before_phase5,
            "prelaunch_message": "Rebuilding prompts before clip generation...",
        }
    return {}


def _phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    return is_phase_artifact_complete(PROJECT_DIR, manifest, phase_number)


def _manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    return _sidecar_pipeline_gates.manifest_phase_complete(manifest, phase_number)


def _heal_manifest_phase_complete_from_artifacts(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    phase_number: int,
    next_phase_number: int,
    *,
    reason: str,
) -> dict[str, Any]:
    return _sidecar_manifest_heal.heal_manifest_phase_complete_from_artifacts(
        project_id=project_id,
        phase_number=phase_number,
        next_phase_number=next_phase_number,
        project_dir=project_dir,
        manifest=manifest,
        reason=reason,
        manifest_phase_complete=_manifest_phase_complete,
        is_phase_artifact_complete=is_phase_artifact_complete,
        log_exception=log_exception_with_context,
        log_event=log_event,
        schedule_manifest_sync=schedule_manifest_sync,
    )


def _phase_ready_for_downstream(manifest: dict[str, Any], phase_number: int) -> bool:
    return _sidecar_pipeline_gates.phase_ready_for_downstream(
        manifest,
        phase_number,
        phase_complete=_phase_complete,
    )


def _phases_complete_through(manifest: dict[str, Any], target_phase: int) -> bool:
    return _sidecar_pipeline_gates.phases_complete_through(
        manifest,
        target_phase,
        phase_complete=_phase_complete,
    )


def _phase_blocked(manifest: dict[str, Any], phase_number: int) -> bool:
    return _sidecar_pipeline_gates.phase_blocked(manifest, phase_number)


def _next_pipeline_target(
    manifest: dict[str, Any],
    approvals: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
    invalidations: dict[str, Any] | None = None,
) -> tuple[str, int] | None:
    return _sidecar_pipeline_gates.next_pipeline_target(
        PROJECT_DIR,
        manifest,
        approvals,
        artifact_progress,
        invalidations,
        phase_complete=_phase_complete,
    )


def _build_pipeline_job_command(
    target_phase: int,
    *,
    operation: str = "",
    skeleton_only: bool = False,
) -> list[str]:
    return _sidecar_pipeline_jobs.build_pipeline_job_command(
        executable=sys.executable,
        project_id=_current_project_id(),
        target_phase=target_phase,
        operation=operation,
        skeleton_only=skeleton_only,
        project_dir=_current_project_dir(),
    )


def _dirty_preproduction_start_phase(target_phase: int) -> int | None:
    if target_phase > 4:
        return None
    dirty = [phase for phase in dirty_pipeline_phases(PROJECT_DIR) if 1 <= phase <= target_phase]
    return min(dirty) if dirty else None


def _job_checkpoint_progress(target_phase: int) -> tuple[int, int]:
    active_phase, progress, _ = _job_progress_details(target_phase)
    return active_phase, progress


def _pipeline_job_status_from_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return _sidecar_pipeline_jobs.pipeline_job_status_from_row(row)


def _job_progress_details(
    target_phase: int,
    pipeline_job_status: dict[str, Any] | None = None,
) -> tuple[int, int, str]:
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
    details = pipeline_runtime_progress(
        PROJECT_DIR,
        manifest,
        target_phase,
        pipeline_job_status=pipeline_job_status,
    )
    return (
        int(details.get("activePhase") or target_phase),
        int(details.get("progress") or 0),
        str(details.get("message") or f"Running pipeline phase {target_phase}"),
    )


def _job_sub_progress(
    target_phase: int,
    pipeline_job_status: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return the structured {kind, done, expected} sub-progress for
    the current pipeline target_phase, or None when the active phase
    isn't enumerable. CONCURRENCY_ROADMAP F3 — lets worker rows +
    workspace snapshot carry a structured counter alongside the
    opaque message string.

    When `pipeline_job_status` is provided (a cached pipeline_jobs row
    projected via `_pipeline_job_status_from_row`) the returned dict may
    carry `kind="failure"` or `kind="stalled"` sentinels per
    workflow ledger observability contract, so the UI can render a
    red failure badge or an amber stalled indicator instead of a frozen
    progress bar."""
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
    details = pipeline_runtime_progress(
        PROJECT_DIR,
        manifest,
        target_phase,
        pipeline_job_status=pipeline_job_status,
    )
    sub = details.get("subProgress")
    if isinstance(sub, dict) and "kind" in sub:
        # Disk is deliberately eventually consistent while a live worker is
        # uploading frame media.  Its durable queue row, however, is updated
        # for every successfully composed item.  Prefer that monotonic worker
        # count for the live strip so it never says "0/24" after the worker
        # has already reported completed frames; keep the on-disk count as the
        # source of truth once the job is terminal.
        payload = (
            pipeline_job_status.get("payload")
            if isinstance(pipeline_job_status, dict)
            and isinstance(pipeline_job_status.get("payload"), dict)
            else {}
        )
        if str(pipeline_job_status.get("status") if isinstance(pipeline_job_status, dict) else "").lower() in {
            "running",
            "idle",
        }:
            try:
                reported_done = max(0, int(payload.get("completedCount") or 0))
                expected = max(0, int(sub.get("expected") or 0))
            except (TypeError, ValueError):
                reported_done = 0
                expected = 0
            # Some legacy/local runners publish the current count in the
            # durable message before their payload counter catches up.  That
            # message is still transactionally owned by the worker, so it is
            # a safe secondary source during the upload window.
            message_match = re.search(
                r"\((\d+)\s+of\s+(\d+)\)",
                str(pipeline_job_status.get("message") or "")
                if isinstance(pipeline_job_status, dict)
                else "",
                flags=re.IGNORECASE,
            )
            if message_match:
                message_done, message_expected = map(int, message_match.groups())
                if message_expected == expected:
                    reported_done = max(reported_done, message_done)
            if expected and reported_done > int(sub.get("done") or 0):
                sub = {**sub, "done": min(reported_done, expected)}
        return sub
    return None


_worker_runtime = _sidecar_worker_runtime.SidecarWorkerRuntime(
    ui_pipeline_jobs=ui_pipeline_jobs,
    scheduled_job_sync_tasks=_scheduled_job_sync_tasks,
    current_project_id=lambda: _current_project_id(),
    queue_execution_enabled=lambda: _queue_execution_enabled(),
    get_pipeline_jobs_persistence=lambda client: get_pipeline_jobs_persistence(client),
    get_http_client=lambda: http_client,
    queue_job_matches_current_worker_origin=_queue_job_matches_current_worker_origin,
    current_worker_queue_capacity=_current_worker_queue_capacity,
    default_job_name=_default_job_name,
    pipeline_job_status_from_row=_pipeline_job_status_from_row,
    job_sub_progress=_job_sub_progress,
    log_exception=log_exception_with_context,
    pipeline_jobs_table=MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
    assert_project=_assert_project,
    current_request_user_ctx=current_request_user_ctx,
    current_correlation_id=current_correlation_id,
    resolve_worker_origin=_resolve_worker_origin,
    service_build_revision=_service_build_revision,
)
_local_project_workers_payload = _worker_runtime.local_project_workers_payload
_supabase_job_to_worker_payload = _worker_runtime.supabase_job_to_worker_payload
_sync_job_state_to_supabase = _worker_runtime.sync_job_state_to_supabase
_schedule_job_sync = _worker_runtime.schedule_job_sync


async def _project_workers_payload_async(project_id: str) -> list[dict[str, Any]]:
    try:
        return await asyncio.wait_for(
            _worker_runtime.project_workers_payload_async(
                project_id,
                local_project_workers_payload=_local_project_workers_payload,
            ),
            timeout=_PROJECT_WORKERS_READ_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        # Worker rows are status decoration on a workspace snapshot, not a
        # reason to deny the project itself. The next WS/poll pass retries;
        # meanwhile return any attached local workers and keep every control
        # request within the Studio's finite startup budget.
        log_event(
            LOGGER,
            logging.WARNING,
            "project_workers_read_timeout",
            project_id=project_id,
            timeout_seconds=_PROJECT_WORKERS_READ_TIMEOUT_SECONDS,
        )
        return _local_project_workers_payload()


def _video_generation_preflight_error() -> str | None:
    return _sidecar_video_preflight.video_generation_preflight_error(PROJECT_DIR)


async def _clear_invalid_video_generation_state(
    reason: str,
    *,
    source: str,
    preserve_approval: bool = False,
) -> None:
    await _sidecar_ui_jobs.clear_invalid_video_generation_state(
        reason,
        project_dir=PROJECT_DIR,
        ui_pipeline_jobs=ui_pipeline_jobs,
        mark_pipeline_invalidation=mark_pipeline_invalidation,
        mark_timeline_video_dirty=_mark_timeline_video_dirty,
        log=log,
        source=source,
        preserve_approval=preserve_approval,
    )


def _job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    target_phase = int(job.get("targetPhase") or 0)
    return _sidecar_pipeline_jobs.stop_phase_and_approvals_for_target_phase(
        target_phase,
        str(job.get("id") or ""),
    )


def _job_is_user_stoppable(job: dict[str, Any]) -> bool:
    """Whether Stop applies to one local job. A local job's id is its operation."""
    return _sidecar_pipeline_jobs.target_phase_is_user_stoppable(
        int(job.get("targetPhase") or 0),
        str(job.get("id") or ""),
    )


async def _terminate_job_process(job: dict[str, Any]) -> None:
    await _sidecar_ui_jobs.terminate_job_process(job)


async def _cancel_ui_pipeline_job(
    job: dict[str, Any],
    *,
    reason: str = "Stopped by user",
    invalidate: bool = True,
) -> None:
    await _sidecar_ui_jobs.cancel_ui_pipeline_job(
        job,
        project_dir=PROJECT_DIR,
        ui_pipeline_jobs=ui_pipeline_jobs,
        schedule_job_sync=_schedule_job_sync,
        mark_pipeline_invalidation=mark_pipeline_invalidation,
        job_stop_phase_and_approvals=_job_stop_phase_and_approvals,
        log=log,
        reason=reason,
        invalidate=invalidate,
    )


def _running_cancellable_jobs() -> list[dict[str, Any]]:
    return _sidecar_ui_jobs.running_cancellable_jobs(
        ui_pipeline_jobs,
        job_is_user_stoppable=_job_is_user_stoppable,
    )


async def _active_queue_jobs(project_id: str) -> list[dict[str, Any]] | None:
    return await _sidecar_queue_jobs.active_queue_jobs(
        project_id,
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        queue_job_matches_current_worker_origin=_queue_job_matches_current_worker_origin,
        log_exception=log_exception_with_context,
    )


async def _active_project_jobs_for_mutation(
    project_id: str,
) -> list[dict[str, Any]] | None:
    """All active project jobs, independent of this deployment's worker origin."""
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    if persistence is None:
        return None
    try:
        return await persistence.list_pipeline_jobs(
            project_id, include_terminal=False
        )
    except Exception as exc:  # noqa: BLE001 - caller must fail closed
        log_exception_with_context(
            "SupabasePersistence",
            "project_mutation_queue_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        return None


async def _failed_queue_job(project_id: str, job_key: str) -> dict[str, Any] | None:
    return await _sidecar_queue_jobs.failed_queue_job(
        project_id,
        job_key,
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        log_exception=log_exception_with_context,
    )


# Downstream jobs that refuse to start while a named producer is still
# error/active. When that producer later completes, the consumer error is
# stale and catch-up must re-queue it — otherwise the ladder stays on
# generating_* with no Retry (The Gambit Demo, 2026-08-25).
_CATCHUP_PRODUCER_KEYS: dict[str, tuple[str, ...]] = {
    "script_generation": ("reference_build",),
    "frame_generation": ("script_generation",),
    "video_generation": ("script_generation", "frame_generation"),
}

# Package-readiness fences. These fail the job when Story Atom has not
# finished authoring, then stay ``error`` even after the package lands
# (Orchids Gambit references, Strangers frames/export, 2026-08-24).
_CATCHUP_PACKAGE_LANES: dict[str, tuple[str, ...]] = {
    "reference_build": ("references",),
    "frame_generation": ("frames", "pages"),
    "video_generation": ("clips", "pages"),
    "export": ("exports",),
}
_PACKAGE_READINESS_CAUSES = frozenset(
    {
        "waiting_for_story_atom",
        "storyatom_package_incomplete",
    }
)


def _failure_cause_and_message(failed_job: dict[str, Any]) -> tuple[str, str]:
    payload = failed_job.get("payload") if isinstance(failed_job.get("payload"), dict) else {}
    cause = str(payload.get("failure_cause") or "").strip().lower()
    message = str(failed_job.get("message") or "")
    return cause, message


def _is_package_readiness_failure(cause: str, message: str) -> bool:
    joined = f"{cause} {message}".lower()
    return any(token in joined for token in _PACKAGE_READINESS_CAUSES)


# Failure causes whose error row means "the authored revision moved under this
# job; retrace it" rather than "something is broken". The worker's own
# pre-execution refusal and the exit-75 transition both land here.
_AUTO_REPLAN_CAUSES: frozenset[str] = frozenset(
    {"authoring_revision_mismatch", "authoring_revision_replan_required"}
)
# Automatic replans per (project, job) for the life of this process. Two is
# "replan once" plus one more for a job whose first replan itself moved the
# revision again; beyond that the row stays for an operator.
_AUTO_REPLAN_LIMIT = 2
_auto_replan_counts: dict[tuple[str, str], int] = {}
# Set by the worker router at wiring time (WorkerRouteDependencies.register_retry_worker).
_retry_worker_impl: Callable[[str, str], Awaitable[dict[str, Any]]] | None = None


def _register_retry_worker(impl: Callable[[str, str], Awaitable[dict[str, Any]]]) -> None:
    global _retry_worker_impl
    _retry_worker_impl = impl


def _payload_replan_required(failed_job: dict[str, Any]) -> bool:
    payload = failed_job.get("payload") if isinstance(failed_job.get("payload"), dict) else {}
    if bool(payload.get("replanRequired") or payload.get("replan_required")):
        return True
    action = str(payload.get("resolutionAction") or payload.get("resolution_action") or "").strip()
    return action in {"retry_current_revision", "replan_retry"}


async def _auto_replan_revision_mismatch(
    project_id: str,
    job_key: str,
    failed_job: dict[str, Any],
) -> bool:
    """Requeue a revision-mismatch row against the current authored revision.

    Returns True when a replan was dispatched. Uses the worker router's retry
    implementation so the spend rebinding, retry-target scoping and circuit
    breaker reset are exactly the ones the Studio's Retry button gets.
    """
    key = (project_id, job_key)
    count = _auto_replan_counts.get(key, 0)
    if count >= _AUTO_REPLAN_LIMIT:
        log_event(
            logging.getLogger("PipelineCatchup"),
            logging.WARNING,
            "auto_replan_budget_exhausted",
            project_id=project_id,
            job_key=job_key,
            replans=count,
            limit=_AUTO_REPLAN_LIMIT,
        )
        return False
    impl = _retry_worker_impl
    if impl is None:
        return False
    _auto_replan_counts[key] = count + 1
    try:
        result = await impl(project_id, job_key)
    except HTTPException as exc:
        log_event(
            logging.getLogger("PipelineCatchup"),
            logging.WARNING,
            "auto_replan_refused",
            project_id=project_id,
            job_key=job_key,
            status_code=exc.status_code,
            detail=str(exc.detail)[:300],
        )
        return False
    except Exception as exc:  # noqa: BLE001 - catch-up must not take the read down
        log_exception_with_context(
            "PipelineCatchup",
            "auto_replan_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return False
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.INFO,
        "auto_replan_requeued",
        project_id=project_id,
        job_key=job_key,
        replans=count + 1,
        status=str((result or {}).get("status") or ""),
        revision_state=str((result or {}).get("revisionState") or ""),
    )
    return True


async def _repair_media_authorization_handoff(
    project_id: str,
    job_key: str,
    failed_job: dict[str, Any],
) -> bool:
    """Recreate a missing wrapper authorization from a durable user gate.

    This is deliberately narrower than a retry button. A missing authorization
    proves the provider fence stopped the job before its first unapproved call,
    but we still verify that no item for this operation settled and that the
    corresponding approval remains present. Story Atom output is left intact;
    Morpheus repairs only its own handoff record.
    """
    job_gate = {
        "reference_build": ("pre_assets", "preAssetsApprovedAt"),
        "frame_generation": ("script", "scriptApprovedAt"),
        "video_generation": ("timeline", "timelineApprovedAt"),
    }
    gate_and_approval = job_gate.get(job_key)
    if gate_and_approval is None:
        return False
    payload = (
        failed_job.get("payload")
        if isinstance(failed_job.get("payload"), dict)
        else {}
    )
    breaker = (
        payload.get("circuit_breaker")
        if isinstance(payload.get("circuit_breaker"), dict)
        else {}
    )
    if int(breaker.get("total_count") or breaker.get("same_count") or 1) > 1:
        return False
    gate_name, approval_key = gate_and_approval
    approvals = dict((_workspace_state().get("approvals") or {}))
    if not str(approvals.get(approval_key) or "").strip():
        return False
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    if persistence is None:
        return False
    try:
        settled = await persistence.select_rows(
            "morpheuswire_media_item_charges",
            filters={
                "project_id": f"eq.{project_id}",
                "pipeline_job_id": f"eq.{project_id}:{job_key}",
                "status": "eq.settled",
                "limit": "1",
            },
            columns="id",
        )
    except Exception as exc:  # noqa: BLE001 - fail closed; keep the error visible
        log_exception_with_context(
            "PipelineCatchup",
            "media_authorization_repair_settlement_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return False
    if settled:
        return False
    retry_targets = [
        str(item).strip()
        for item in payload.get("retryTargets") or payload.get("retry_targets") or ()
        if str(item).strip()
    ]
    from pipeline.media.items import paid_stage_scopes_for_job

    stage_scopes = paid_stage_scopes_for_job(
        PROJECT_DIR,
        job_key,
        only=retry_targets or None,
    )
    if not stage_scopes:
        return False
    try:
        for stage, stage_only in stage_scopes:
            await _authorize_paid_stage_spend(
                PROJECT_DIR,
                stage,
                gate_name=gate_name,
                only=stage_only,
                defer_authoring_binding=False,
            )
    except Exception as exc:  # noqa: BLE001 - catch-up must not erase original evidence
        log_exception_with_context(
            "PipelineCatchup",
            "media_authorization_handoff_repair_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return False
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.WARNING,
        "media_authorization_handoff_repaired",
        project_id=project_id,
        job_key=job_key,
        stages=[stage for stage, _only in stage_scopes],
        retry_target_count=len(retry_targets),
        authoring_revision=str(
            (failed_job.get("expected_authoring_revision") or "")
        ).strip()
        or None,
    )
    return True


def _package_readiness_has_recovered(job_key: str) -> bool:
    """True when the failed package fence now has work that can run.

    A still-blocked authored-invalid package must keep catch-up off: retrying
    will not change Story Atom. Missing/retryable ids mean the package later
    became provider-ready, or the lane finished by another path.
    """
    lanes = _CATCHUP_PACKAGE_LANES.get(job_key, ())
    if not lanes:
        return False
    try:
        from pipeline.storyatom.recovery import reconcile_storyatom_production

        recovery = reconcile_storyatom_production(PROJECT_DIR)
    except Exception as exc:  # noqa: BLE001 - fail closed, keep the skip
        log_exception_with_context(
            "PipelineCatchup",
            "recovered_package_lookup_failed",
            exc,
            level=logging.WARNING,
            job_key=job_key,
        )
        return False
    if not isinstance(recovery, dict):
        return False
    for lane in lanes:
        row = recovery.get(lane)
        if not isinstance(row, dict):
            continue
        if row.get("ready"):
            return True
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        decisions = (
            details.get("decisions")
            if isinstance(details.get("decisions"), list)
            else []
        )
        if any(
            str(item.get("reasonCode") or "") == "authored_package_contract_invalid"
            for item in decisions
            if isinstance(item, dict)
        ):
            continue
        if row.get("retryTargets") or row.get("recoverable"):
            return True
    return False


async def _failed_job_still_blocks_catchup(
    project_id: str,
    job_key: str,
    failed_job: dict[str, Any],
) -> bool:
    """True when an error row must keep catch-up from auto-spawning.

    Ordinary failures stay operator-retry only. Timing fences are different:
    a ``worker_prerequisite_incomplete`` row, or a package-readiness wait,
    becomes a permanent stall if catch-up keeps treating it as a hard stop
    after the producer or package later becomes ready.
    """
    cause, message = _failure_cause_and_message(failed_job)
    if cause == "media_authorization_missing":
        return not await _repair_media_authorization_handoff(
            project_id, job_key, failed_job
        )
    if cause in _AUTO_REPLAN_CAUSES and _payload_replan_required(failed_job):
        # Live Bauxum 2026-09-04 13:48: video attempt 1 changed the authored
        # revision and failed on an unreadable authoring response; attempt 2
        # refused before execution (`authoring_revision_mismatch`,
        # resolutionAction `retry_current_revision`). The Studio rendered the
        # row as "replanning: wait" with Retry hidden, and nothing retraced
        # the revision — the project stalled at "produce" until an operator
        # called the retry route by hand. Reliability Contract rule 4 says a
        # revision change replans; do it here, through the same retry
        # implementation the button uses (it rebinds spend to the current
        # revision), bounded per job so a pathological A->B->A cannot loop.
        await _auto_replan_revision_mismatch(project_id, job_key, failed_job)
        return True
    if _is_package_readiness_failure(cause, message):
        return not _package_readiness_has_recovered(job_key)
    from core.replicate_retry_window import (
        is_provider_transient_text,
        replicate_retry_window_allows_requeue,
        row_is_provider_transient,
    )

    if cause == "provider_transient" or row_is_provider_transient(failed_job) or is_provider_transient_text(message):
        return not replicate_retry_window_allows_requeue(failed_job)
    if cause == "project_path_too_long":
        # Morpheus transports Story Atom sandboxes through the Windows
        # extended-length namespace. A terminal row created before that
        # wrapper repair (or by a stale worker during rollout) is safe to
        # resume from the vendor checkpoint exactly once. Bound this with the
        # durable breaker total so a different path defect cannot loop on
        # every workspace poll.
        payload = (
            failed_job.get("payload")
            if isinstance(failed_job.get("payload"), dict)
            else {}
        )
        breaker = (
            payload.get("circuit_breaker")
            if isinstance(payload.get("circuit_breaker"), dict)
            else {}
        )
        failure_total = int(breaker.get("total_count") or 1)
        return failure_total >= 2
    if (
        cause != "worker_prerequisite_incomplete"
        and "worker_prerequisite_incomplete" not in message
    ):
        return True
    producers = _CATCHUP_PRODUCER_KEYS.get(job_key, ())
    if not producers:
        return True
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    if persistence is None:
        return True
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return True
    from web.sidecar_pipeline_jobs import parse_utc_datetime

    failed_at = parse_utc_datetime(failed_job.get("updated_at"))
    recovered = False
    for producer_key in producers:
        try:
            row = await get_pipeline_job(project_id, producer_key)
        except Exception as exc:  # noqa: BLE001 - fail closed, keep the skip
            log_exception_with_context(
                "PipelineCatchup",
                "recovered_prerequisite_lookup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                producer_key=producer_key,
            )
            return True
        if not isinstance(row, dict):
            return True
        status = str(row.get("status") or "").strip().lower()
        if status != "complete":
            return True
        completed_at = parse_utc_datetime(
            row.get("updated_at") or row.get("completed_at")
        )
        if failed_at is None or completed_at is None or completed_at <= failed_at:
            return True
        recovered = True
    return not recovered


async def _paused_queue_job(project_id: str, job_key: str) -> dict[str, Any] | None:
    return await _sidecar_queue_jobs.paused_queue_job(
        project_id,
        job_key,
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        log_exception=log_exception_with_context,
    )


async def _any_paused_queue_job(project_id: str) -> dict[str, Any] | None:
    return await _sidecar_queue_jobs.any_paused_queue_job(
        project_id,
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        log_exception=log_exception_with_context,
    )


async def _maybe_heal_stale_rep_converge_block(
    project_id: str,
    manifest: dict[str, Any],
    persistence: Any,
    *,
    force: bool = False,
) -> dict[str, Any] | None:
    return await _sidecar_manifest_heal.maybe_heal_stale_rep_converge_block(
        project_id,
        PROJECT_DIR,
        manifest,
        persistence,
        current_rep_round_cap_version=CURRENT_REP_ROUND_CAP_VERSION,
        queue_execution_enabled=_queue_execution_enabled,
        resolve_worker_origin=_resolve_worker_origin,
        log_exception=log_exception_with_context,
        log_event=log_event,
        schedule_manifest_sync=schedule_manifest_sync,
        force=force,
    )


async def _completed_queue_job_covers_dirty_state(
    project_id: str,
    job_key: str,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
) -> dict[str, Any] | None:
    return await _sidecar_queue_jobs.completed_queue_job_covers_dirty_state(
        project_id,
        job_key,
        target_phase=target_phase,
        invalidations=invalidations,
        persistence=get_pipeline_jobs_persistence(supabase_http_client),
        log_exception=log_exception_with_context,
    )


# How stale a `complete` row must be before catch-up calls it a contradiction.
# The graph sync that satisfies a gate fact lands moments after the queue row
# flips, and catch-up runs on every /workers poll, so a young completion that
# the ladder has not caught up with yet is a race, not a fault.
_GATE_CONTRADICTION_MIN_AGE_SECONDS = 180.0


async def _flag_completed_job_that_missed_its_gate(
    project_id: str,
    row: dict[str, Any],
    *,
    job_key: str,
    target_phase: int,
) -> None:
    """A `complete` row for the job the ladder is still asking for is a fault.

    `next_pipeline_target` is `ensemble_next_operation`, which is driven purely
    by gate facts. If it names a job, that job's fact is still false. A queue row
    saying the same job already completed is therefore not "the target is
    covered" -- it is a job that claimed success without delivering what it
    exists to deliver, and idling on it is permanent.

    That combination wedged `Interknotted Issue 1` for twelve hours: phase 5
    reported complete on a comic with zero panels, `frames_rendered` stayed
    false, the ladder kept asking for `frame_generation`, and this branch kept
    declining to run it. No job, no gate, no failure, and so no RETRY in the
    Studio either -- the whole recovery surface keys on a row in `error`.

    So put the row where the truth already is. `error` is the state the phase-5
    gate contract should have written at completion; from there catch-up's own
    `_failed_queue_job` branch requires an explicit operator retry (no re-queue
    loop) and the Studio offers the button that triggers it. Idempotent: the
    flip leaves the row in `error`, so this branch stops being reached.
    """
    from web.sidecar_pipeline_jobs import parse_utc_datetime

    completed_at = parse_utc_datetime(
        row.get("updated_at") or row.get("completed_at") or row.get("created_at")
    )
    if completed_at is None:
        return
    age = (datetime.now(timezone.utc) - completed_at).total_seconds()
    if age < _GATE_CONTRADICTION_MIN_AGE_SECONDS:
        return
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    if persistence is None:
        return
    payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
    payload["gate_contradiction"] = {
        "job_key": job_key,
        "target_phase": target_phase,
        "detected_at": datetime.now(timezone.utc).isoformat(),
    }
    message = (
        f"{job_key} reported complete but the gate it owes is still closed, so "
        "the project could not advance. Retry the step."
    )
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.ERROR,
        "pipeline_completion_did_not_satisfy_gate",
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        completed_at=completed_at.isoformat(),
        age_seconds=round(age, 1),
        message=message,
    )
    try:
        await persistence.update_pipeline_job(
            project_id=project_id,
            job_key=job_key,
            status="error",
            progress=100,
            message=message,
            active_phase=target_phase,
            target_phase=target_phase,
            payload=payload,
        )
    except Exception as exc:  # noqa: BLE001 - recovery must not break the poll
        log_exception_with_context(
            "PipelineCatchup",
            "gate_contradiction_mark_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )


async def _restore_resolved_gate_contradiction(
    project_id: str,
    *,
    job_key: str = "export",
    target_phase: int = 7,
) -> None:
    """Put a false export contradiction back to complete once the gate is open.

    Native video export stamps ``complete`` without a stored MP4. The old
    ``exports_done`` test required ``artifact_id``, so catch-up flagged a
    healthy export as a gate contradiction (Expand story proof 0824). After
    the gate accepts the browser-assembly stamp, the error row would still
    pin the home card on Needs attention.
    """
    failed = await _failed_queue_job(project_id, job_key)
    if failed is None:
        return
    payload = failed.get("payload") if isinstance(failed.get("payload"), dict) else {}
    if not payload.get("gate_contradiction"):
        return
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    if persistence is None:
        return
    restored = dict(payload)
    restored.pop("gate_contradiction", None)
    try:
        await persistence.update_pipeline_job(
            project_id=project_id,
            job_key=job_key,
            status="complete",
            progress=100,
            message="Pipeline job completed",
            active_phase=target_phase,
            target_phase=target_phase,
            payload=restored,
        )
    except Exception as exc:  # noqa: BLE001 - recovery must not break the poll
        log_exception_with_context(
            "PipelineCatchup",
            "gate_contradiction_restore_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )


async def _clear_queue_invalidations_covered_by_completion(
    project_id: str,
    row: dict[str, Any],
    *,
    target_phase: int,
) -> None:
    await _sidecar_queue_jobs.clear_queue_invalidations_covered_by_completion(
        project_id,
        row,
        target_phase=target_phase,
        project_dir=PROJECT_DIR,
        assets_persistence=get_assets_persistence(supabase_http_client),
        clear_pipeline_invalidations=clear_pipeline_invalidations,
        log_exception=log_exception_with_context,
    )


def _queue_job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    return _sidecar_queue_jobs.queue_job_stop_phase_and_approvals(job)


async def _cancel_queue_job(
    job: dict[str, Any],
    *,
    reason: str = "Stopped by user",
    request: Request | WebSocket | None = None,
    invalidate: bool = True,
) -> None:
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    project_id = str(job.get("project_id") or job.get("projectId") or _current_project_id())
    project_dir = _assert_project(project_id)
    requester = current_request_user(request) if request is not None else {"id": "", "email": ""}
    await _sidecar_queue_jobs.cancel_queue_job(
        job,
        project_id=project_id,
        project_dir=project_dir,
        persistence=persistence,
        requester=requester,
        mark_pipeline_invalidation=mark_pipeline_invalidation,
        log=log,
        reason=reason,
        invalidate=invalidate,
    )


_SCAFFOLD_REFRESH_TTL_SECONDS = _sidecar_scaffold_refresh.SCAFFOLD_REFRESH_TTL_SECONDS
_scaffold_refresh_state = _sidecar_scaffold_refresh.ScaffoldRefreshState()


_AUTHORING_REVISION_JOB_KEYS = (
    "atom_outline",
    "preproduction_build",
    "reference_build",
    "script_generation",
    "frame_generation",
    "video_generation",
)


async def _authoring_revision_from_completed_jobs(project_id: str) -> str:
    """Use a worker-stamped fingerprint when the local vendor cannot hash."""
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    get_job = getattr(persistence, "get_pipeline_job", None) if persistence is not None else None
    best = ""
    best_updated = ""
    if get_job is not None:
        for job_key in _AUTHORING_REVISION_JOB_KEYS:
            try:
                row = await get_job(project_id, job_key)
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(row, dict):
                continue
            if str(row.get("status") or "").strip().lower() not in {
                "complete",
                "completed",
                "success",
                "succeeded",
            }:
                continue
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            revision = str(
                row.get("expected_authoring_revision")
                or row.get("expectedAuthoringRevision")
                or row.get("authoring_revision")
                or row.get("authoringRevision")
                or payload.get("output_authoring_revision")
                or payload.get("outputAuthoringRevision")
                or payload.get("current_authoring_revision")
                or payload.get("currentAuthoringRevision")
                or payload.get("expected_authoring_revision")
                or payload.get("expectedAuthoringRevision")
                or ""
            ).strip()
            updated = str(row.get("updated_at") or "")
            if revision and updated >= best_updated:
                best, best_updated = revision, updated
    if not best:
        try:
            projects = get_projects_persistence(supabase_http_client)
            if projects is not None:
                rows = await projects.select_rows(
                    "morpheuswire_checkpoint_publications",
                    filters={"project_id": f"eq.{project_id}", "order": "published_at.desc", "limit": "1"},
                    columns="output_revision",
                )
                if rows and isinstance(rows[0], dict):
                    best = str(rows[0].get("output_revision") or "").strip()
        except Exception:  # noqa: BLE001
            pass
    return best


async def _refresh_project_scaffold(
    project_id: str,
    *,
    force: bool = False,
    hydrate_timeout_seconds: float | None = None,
) -> None:
    kwargs: dict[str, Any] = {}
    if hydrate_timeout_seconds is not None:
        kwargs["hydrate_timeout_seconds"] = hydrate_timeout_seconds
    async with project_refresh_lock(_assert_project(project_id)):
        runtime = CheckpointEditRuntime(lambda: get_assets_persistence(supabase_http_client))
        if await runtime.refresh_registered_cache_locked(project_id=project_id,
            actor_user_id=str(current_request_user_ctx().get("id") or _SPAWN_OWNER_USER_ID or ""),
            project_dir=_assert_project(project_id)):
            return
        await _sidecar_scaffold_refresh.refresh_project_scaffold(
            project_id,
            state=_scaffold_refresh_state,
            single_project_dir=SINGLE_PROJECT_DIR,
            spawn_owner_user_id=_SPAWN_OWNER_USER_ID,
            projects_root=PROJECTS_ROOT,
            get_assets_persistence=get_assets_persistence,
            http_client=http_client,
            overlay_asset_index_onto_local_graph=_overlay_asset_index_onto_local_graph,
            ttl_seconds=_SCAFFOLD_REFRESH_TTL_SECONDS,
            force=force,
            **kwargs,
        )


async def _overlay_asset_index_onto_local_graph(
    project_id: str,
    persistence: Any,
    projects_root: Path,
) -> None:
    await _sidecar_asset_overlay.overlay_asset_index_onto_local_graph(
        project_id,
        persistence,
        projects_root,
        log_event=log_event,
    )


def _catchup_signature_from_disk() -> str:
    """Debounce key for catch-up, from LOCAL state only (no network).

    Both inputs are local file reads, which is what lets the debounce gate sit
    ahead of every Supabase call in `_ensure_pipeline_catchup`.
    """
    return json.dumps(
        {
            "approvals": dict(load_workspace_state(PROJECT_DIR).get("approvals") or {}),
            "invalidations": load_pipeline_invalidations(PROJECT_DIR),
        },
        sort_keys=True,
        default=str,
    )


# 402 reasons the catch-up path may absorb. Each one is separately evented
# before it is raised, so swallowing it still leaves the user an explanation.
_ABSORBABLE_SPEND_BLOCKS = {
    "insufficient_credits",
    "team_quota_exceeded",
    "economy_preflight_blocked",
    "authoring_spend_binding_unavailable",
}


def _spend_block_reason(exc: HTTPException) -> str | None:
    """Structured spend/authority block behind a catch-up 402/409, or None.

    Status code alone is NOT enough: `_spawn_pipeline_phase_job` raises 402 for
    BOTH the wallet refusal and `team_quota_exceeded`. Treating every 402 as
    "insufficient credits" logged the wrong cause for a quota stall, and --
    because the two are raised from different guards -- could absorb a block
    that had emitted no event at all, leaving the events feed blank.

    Catch-up is a background continuation invoked from ordinary reads
    (/workers, /workspace, entity PATCH), so an unaffordable auto-chain used to
    answer those requests with 402 and break the very panel the user needed to
    see why nothing was progressing. A 409 from Story Atom pricing has the
    same shape: it must not blank the workspace. Absorbing is right;
    absorbing blindly is not.

    Anything else -- a queue outage, a bug, an unrecognised 402 -- returns None
    and keeps propagating.
    """
    if exc.status_code == 409:
        detail = exc.detail
        text = (
            str(detail.get("error") or detail.get("message") or "")
            if isinstance(detail, dict)
            else str(detail or "")
        ).strip()
        if "Cannot price the complete" in text or text in _ABSORBABLE_SPEND_BLOCKS:
            return "storyatom_plan_unpriceable"
        return None
    if exc.status_code != 402:
        return None
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    reason = str(detail.get("error") or "").strip()
    return reason if reason in _ABSORBABLE_SPEND_BLOCKS else None


async def _initial_outline_command_allows_catchup(project_id: str) -> bool:
    """Catch-up repairs an accepted command; source submission is not a command."""
    if not project_id.startswith("project_"):
        return True
    owner_user_id = str(current_request_user_ctx().get("id") or "")
    persistence = get_pipeline_jobs_persistence(supabase_http_client)
    read = getattr(persistence, "get_initial_storyatom_launch_intent", None)
    if not owner_user_id or not callable(read):
        return False
    try:
        intent = await read(project_id=project_id, owner_user_id=owner_user_id)
    except Exception as exc:
        log("PipelineCatchup", "Initial launch command could not be confirmed; no job scheduled",
            project_id=project_id, error_type=type(exc).__name__)
        return False
    # Claimed/invoked commands already belong to the worker recovery contract.
    # A read or a source edit must not mint another paid attempt.
    return isinstance(intent, dict) and intent.get("state") == "accepted"


async def _ensure_pipeline_catchup(project_id: str) -> None:
    _assert_project(project_id)
    # Debounce FIRST. This gate used to sit ~100 lines lower, after
    # fetch_user_project_approvals and the REP-converge heal had already made
    # their Supabase round-trips, so a debounced call still cost network on
    # every request -- and catch-up runs on every /workspace and /workers poll.
    # A project parked in a generating_* status with no active queue row hits
    # the full body, so this was a per-request multiplier on the load that
    # exhausted the connection pool live on railway-dev 2026-07-24.
    _catchup_entry_signature = _catchup_signature_from_disk()
    _catchup_now = time.monotonic()
    _catchup_last = _catchup_last_run.get(project_id)
    if _catchup_last is not None:
        _last_at, _last_signature = _catchup_last
        if (
            _catchup_now - _last_at < _CATCHUP_DEBOUNCE_SECONDS
            and _last_signature == _catchup_entry_signature
        ):
            log_event(
                logging.getLogger("PipelineCatchup"),
                logging.INFO,
                "catchup_debounced",
                project_id=project_id,
                seconds_since_last=round(_catchup_now - _last_at, 2),
            )
            return
    # Claim the window NOW, before the first await. Stamping only at the end of
    # the body left every concurrent poll that arrived while the first one was
    # in flight passing the gate together -- exactly the stampede the debounce
    # exists to stop, and this coroutine is re-entered from several routes at
    # once. The end-of-body stamp below refreshes the signature after the body's
    # own mutations; this one bounds concurrency.
    _catchup_last_run[project_id] = (_catchup_now, _catchup_entry_signature)
    # Hydrate gate approvals from the durable user_projects DB row before
    # any local-file derivation runs. The local ui_workspace_state.json
    # can lag the DB after a fresh hydrate-from-Storage (scaffold-only A4)
    # because the snapshot doesn't include the most recent checkpoint
    # writes. Without this overlay, _status_from_phase_files returns a
    # status one or two phases behind what the gateway derives from the
    # same project_id, surfacing as a HomeScreen card → ProjectWorkspace
    # status disagreement (e.g. "Video Generation" vs "Reference Image Populate"
    # observed live on `frame_budget_test_1777170848233`, 2026-04-28).
    # Replace, including an empty row after withdrawal. This is a projection
    # read only; downstream admission still checks the durable command in SQL.
    invalidations = load_pipeline_invalidations(PROJECT_DIR)
    persistence_bundle = get_persistence_bundle(supabase_http_client)
    if persistence_bundle is not None:
        try:
            db_approvals = await persistence_bundle.projects.fetch_user_project_approvals(project_id)
        except Exception as exc:
            log_exception_with_context("PipelineCatchup", "fetch_user_project_approvals_failed", exc,
                                       project_id=project_id)
            return
        if db_approvals is None:
            return
        local_state = load_workspace_state(PROJECT_DIR)
        local_state["approvals"] = dict(db_approvals)
        save_workspace_state(PROJECT_DIR, local_state)
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})

    # Phase-2 REP self-heal. If the manifest carries a stale
    # `rep_did_not_converge` block produced under an older REP round
    # cap, clear it so the rest of catch-up can re-enqueue Phase 2
    # under the current ceiling. Idempotent — `manifest.autoResolved`
    # tagging keeps a second tick from re-firing the heal at the same
    # cap version.
    try:
        heal_result = await _maybe_heal_stale_rep_converge_block(
            project_id,
            manifest,
            persistence_bundle.pipeline_events if persistence_bundle is not None else None,
        )
    except Exception as exc:
        log_exception_with_context(
            "PipelineCatchup",
            "rep_converge_heal_unexpected_failure",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        heal_result = None
    if heal_result is not None:
        # Reload from disk so downstream derivations see the cleared
        # phase_2.status + bumped manifest.version, and reset the debounce
        # signature so the just-cleared invalidation does not no-op us.
        manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
        _catchup_last_run.pop(project_id, None)

    workspace_state = _workspace_state()
    approvals = dict((workspace_state.get("approvals") or {}))
    # The debounce gate itself now runs at the top of this function, before any
    # Supabase call. Stamp it here using the SAME disk-derived basis the entry
    # check reads, so the next call compares like with like -- the previous
    # implementation stamped a post-hydration in-memory signature that the
    # entry read could never reproduce, so the debounce rarely matched.
    _catchup_last_run[project_id] = (time.monotonic(), _catchup_signature_from_disk())
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.INFO,
        "catchup_entered",
        project_id=project_id,
    )

    artifact_progress = await asyncio.to_thread(pipeline_artifact_progress, PROJECT_DIR, manifest)
    dirty_phases = {
        int(str(key).split("_", 1)[1])
        for key in invalidations
        if re.fullmatch(r"phase_\d+", str(key))
    }
    expected_frames = int(artifact_progress.get("expectedFrameCount") or 0)
    composed_frames = int(artifact_progress.get("composedFrameCount") or 0)
    frames_incomplete = expected_frames > 0 and composed_frames < expected_frames

    if _queue_execution_enabled():
        active_jobs = await _active_queue_jobs(project_id)
        if active_jobs is None:
            log(
                "PipelineCatchup",
                "Skipped catch-up because queue state is unavailable",
                project_id=project_id,
            )
            return
    else:
        active_jobs = [
            job
            for job in ui_pipeline_jobs.values()
            if job.get("status") == "running"
            and (job.get("process") is None or job["process"].returncode is None)
        ]
    if active_jobs:
        log("PipelineCatchup", "Skipped catch-up because active jobs are already running", project_id=project_id, active_job_count=len(active_jobs))
        return

    if approvals.get("timelineApprovedAt") and not frames_incomplete and 5 not in dirty_phases:
        preflight_error = _video_generation_preflight_error()
        if preflight_error:
            # Story Atom has no repair lane: an unreadable graph is a story
            # problem, not a prompt-assembly problem the sidecar can patch.
            log(
                "PipelineCatchup",
                "Skipped catch-up because the Story Atom clip preflight is blocking",
                project_id=project_id,
                reason=preflight_error,
            )
            return

    # Storage-pointer self-heal. The most common cause of "manifest says
    # phase N is complete but `_phase_complete(N)` disagrees" is the graph
    # missing `storage_object_path` on entity / frame / clip nodes — which
    # was the root cause of the references-gate loop. Phase A (worker side)
    # patches storage pointers on every fresh sync, but existing live
    # projects whose worker ran before that fix shipped still need a
    # back-fill pass. The asset-index overlay reconciles the on-disk graph
    # from `morpheuswire_project_assets`; running it here means a stale web
    # pod no longer needs a phase rerun or scaffold-refresh hit to recover.
    # Cheap when the graph is fresh (overlay only patches missing fields).
    phase_status_map = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    completion_state = phase_completion_state(PROJECT_DIR, manifest)
    # Skip phases that are terminally stuck — manifest says complete but the
    # missing artifacts will never materialize via overlay (e.g. Phase-5 with
    # 0 composed frames or Phase-6 with 0 clips). The UI already surfaces
    # this via `WorkspaceSnapshot.pipelineBlocked`, so re-running the
    # asset-index overlay every poll just wastes a Supabase round-trip and
    # fires a WARNING into `morpheuswire_pipeline_events` once per minute for
    # the lifetime of the stuck project.
    #
    # `derive_pipeline_blocked` returns only the *highest* inferred-blocked
    # phase (so the UI banner picks the most-recent failure point), but for
    # noise suppression we need to filter *every* inferred-blocked phase —
    # otherwise a project with both Phase-4 and Phase-5 stuck still trips
    # the WARNING on whichever one `derive_pipeline_blocked` didn't return.
    # Use the same predicate `derive_pipeline_blocked` uses for the inferred
    # branch so the two stay in lockstep.
    inferred_blocked_phases: set[int] = set()
    if int(artifact_progress.get("expectedFrameCount") or 0) > 0:
        if (
            str((phase_status_map.get("phase_6") or {}).get("status") or "").strip().lower() == "complete"
            and not artifact_progress.get("allClipsReady")
        ):
            inferred_blocked_phases.add(6)
        if (
            str((phase_status_map.get("phase_5") or {}).get("status") or "").strip().lower() == "complete"
            and not artifact_progress.get("allComposedFramesReady")
        ):
            inferred_blocked_phases.add(5)
    desynced_phases = sorted(
        n
        for n in (4, 5, 6)
        if str((phase_status_map.get(f"phase_{n}") or {}).get("status") or "").strip().lower() == "complete"
        and not completion_state.get(n, False)
        and n not in inferred_blocked_phases
    )
    # Persist self-heal entry/exit at WARNING so it lands in
    # `morpheuswire_pipeline_events` (`core.logging.log_event` only writes
    # to the persistent sink at WARNING+). Telemetry-only — no behavior
    # change. Lets us confirm exactly which branch fires for a given run
    # without parsing Railway stdout. Reverted to INFO once Phase A+B+C
    # are observed working in production.
    # Emit at INFO when no desync (steady-state) and at WARNING only
    # when desync detected — that's the actionable signal.
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.WARNING if desynced_phases else logging.INFO,
        "asset_index_overlay_self_heal_check",
        project_id=project_id,
        desynced_phases=desynced_phases,
        manifest_phase_4_status=str((phase_status_map.get("phase_4") or {}).get("status") or ""),
        completion_state_phase_4=bool(completion_state.get(4, False)),
    )
    if desynced_phases:
        persistence = get_assets_persistence(supabase_http_client)
        if persistence is None:
            log_event(
                logging.getLogger("PipelineCatchup"),
                logging.WARNING,
                "asset_index_overlay_self_heal_no_persistence",
                project_id=project_id,
                desynced_phases=desynced_phases,
            )
        else:
            try:
                await _overlay_asset_index_onto_local_graph(
                    project_id,
                    persistence,
                    PROJECTS_ROOT,
                )
                # Re-load both manifest and artifact_progress after the
                # overlay runs — graph nodes may now carry the storage
                # pointers that flip `phase_completion_state(N)` to True.
                manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
                artifact_progress = await asyncio.to_thread(
                    pipeline_artifact_progress, PROJECT_DIR, manifest
                )
                expected_frames = int(artifact_progress.get("expectedFrameCount") or 0)
                composed_frames = int(artifact_progress.get("composedFrameCount") or 0)
                frames_incomplete = expected_frames > 0 and composed_frames < expected_frames
                # Completion logged at INFO; the actionable WARNING came
                # from the desync detection above. Failure path (in the
                # except block below) stays at WARNING.
                log_event(
                    logging.getLogger("PipelineCatchup"),
                    logging.INFO,
                    "asset_index_overlay_self_heal_completed",
                    project_id=project_id,
                    desynced_phases=desynced_phases,
                )
            except Exception as exc:
                log_exception_with_context(
                    "PipelineCatchup",
                    "asset_index_overlay_self_heal_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    desynced_phases=desynced_phases,
                )

    # The heal opens the Story Atom graph to read artifact completion; keep it
    # off the loop like the other derivations here (probe on d785dbb6).
    manifest = await asyncio.to_thread(
        _heal_manifest_phase_complete_from_artifacts,
        project_id,
        PROJECT_DIR,
        manifest,
        4,
        5,
        reason="phase_4_artifact_complete_catchup",
    )
    # Artifact progress, the next-target derivation (which reconciles Story
    # Atom production against the packaged manifests) and the native status
    # all open the package on disk. Catch-up runs on every /workers poll and
    # websocket tick; on the loop these were the ~1 s `blocking_call_on_loop`
    # stalls the LoopWatchdog logged under `get_project_workers` on
    # 2026-09-04 (AGENTS.md rule 7). `to_thread` copies the request context.
    artifact_progress = await asyncio.to_thread(
        pipeline_artifact_progress, PROJECT_DIR, manifest
    )

    next_target = await asyncio.to_thread(
        _next_pipeline_target, manifest, approvals, artifact_progress, invalidations
    )
    if next_target is None:
        log("PipelineCatchup", "No pipeline catch-up needed", project_id=project_id)
        try:
            from web.workspace_progress_storyatom import derive_storyatom_status

            native = await asyncio.to_thread(derive_storyatom_status, PROJECT_DIR, approvals)
            if native and native[0] == "complete":
                await _restore_resolved_gate_contradiction(project_id)
        except Exception:
            LOGGER.warning(
                "restore_resolved_gate_contradiction_failed project_id=%s",
                project_id,
                exc_info=True,
            )
        return

    job_name, target_phase = next_target
    if job_name == "atom_outline" and not await _initial_outline_command_allows_catchup(project_id):
        return
    if _queue_execution_enabled():
        # A user Stop parks the row and waits for an explicit Resume. Checked
        # BEFORE the failed-job guard because a cancel in flight
        # (status='cancel_requested') is not an `error` row and slipped past
        # every guard here — so catch-up re-queued the phase the user had just
        # cancelled, usually on the workspace refresh the Stop button itself
        # fires, and wrote cancel_requested=False over a request the worker had
        # not yet read. Look at every job on the project, not just the next
        # target key: workers were force-resuming a paused video job by
        # spawning a different operation. See sidecar_queue_jobs.
        paused_job = await _any_paused_queue_job(project_id)
        if paused_job is None:
            paused_job = await _paused_queue_job(project_id, job_name)
        if paused_job is not None:
            log(
                "PipelineCatchup",
                "Skipped automatic catch-up because the user stopped a job on this project; waiting for an explicit resume",
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                paused_job_key=str(paused_job.get("job_key") or ""),
                job_status=str(paused_job.get("status") or ""),
                paused_message=str(paused_job.get("message") or ""),
            )
            return
        failed_job = await _failed_queue_job(project_id, job_name)
        if failed_job is not None:
            still_blocks = await _failed_job_still_blocks_catchup(
                project_id, job_name, failed_job
            )
            if still_blocks:
                log(
                    "PipelineCatchup",
                    "Skipped automatic catch-up because the latest queue job failed and requires an explicit retry",
                    project_id=project_id,
                    job_name=job_name,
                    target_phase=target_phase,
                    failure_message=str(failed_job.get("message") or ""),
                )
                return
            recovered_cause, _recovered_message = _failure_cause_and_message(failed_job)
            log(
                "PipelineCatchup",
                (
                    "Retrying leftover references after a provider high-demand pause"
                    if recovered_cause == "provider_transient"
                    else "Retrying a package-readiness refusal after the package recovered"
                    if _is_package_readiness_failure(recovered_cause, _recovered_message)
                    else "Retrying a prerequisite refusal after its producer completed"
                ),
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                failure_message=str(failed_job.get("message") or ""),
            )
        completed_job = await _completed_queue_job_covers_dirty_state(
            project_id,
            job_name,
            target_phase=target_phase,
            invalidations=invalidations,
        )
        if completed_job is not None:
            await _clear_queue_invalidations_covered_by_completion(
                project_id,
                completed_job,
                target_phase=target_phase,
            )
            log(
                "PipelineCatchup",
                "Skipped automatic catch-up because the latest queue job already completed the current target",
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                completed_at=str(
                    completed_job.get("updated_at")
                    or completed_job.get("completed_at")
                    or completed_job.get("created_at")
                    or ""
                ),
            )
            # ...but "already completed the current target" cannot be true. The
            # ladder only names a job whose gate fact is still false, so a
            # `complete` row for it is a contradiction, not coverage. Left
            # alone it is a permanent stall with no failure for the Studio to
            # offer a retry against.
            await _flag_completed_job_that_missed_its_gate(
                project_id,
                completed_job,
                job_key=job_name,
                target_phase=target_phase,
            )
            return
    log("PipelineCatchup", "Scheduling pipeline catch-up", project_id=project_id, job_name=job_name, target_phase=target_phase)
    try:
        await _spawn_pipeline_phase_job(job_name, target_phase, **_pipeline_spawn_kwargs(job_name, target_phase))
    except HTTPException as exc:
        if (job_name == "atom_outline" and exc.status_code == 409
                and isinstance(exc.detail, dict)
                and exc.detail.get("error") == "storyatom_initial_publication_blocked"):
            log("PipelineCatchup", "Initial command is worker-owned or stopped; no new queue row",
                project_id=project_id, reason=exc.detail.get("reason"))
            return
        _blocked_reason = _spend_block_reason(exc)
        if _blocked_reason is None:
            raise
        log(
            "PipelineCatchup",
            f"Catch-up paused: {_blocked_reason}",
            project_id=project_id,
            job_name=job_name,
            target_phase=target_phase,
        )


async def _repair_approval_frontier_if_needed(project_id: str) -> bool:
    """Enqueue the next job when an approval stamp exists without a queue row.

    Approval sync is durable before spawn; if spawn/scaffold hangs or the
    bounded catch-up cancel trips mid-upsert, status can show generating_*
    with no claimable job. This path bypasses debounce and only repairs that
    frontier miss.
    """
    _assert_project(project_id)
    if not _queue_execution_enabled():
        return False
    workspace_state = _workspace_state()
    approvals = dict(workspace_state.get("approvals") or {})
    if not approvals:
        return False
    active_jobs = await _active_queue_jobs(project_id)
    if active_jobs is None:
        return False
    if active_jobs:
        return False
    paused_job = await _any_paused_queue_job(project_id)
    if paused_job is not None:
        return False
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
    invalidations = load_pipeline_invalidations(PROJECT_DIR)
    # Same derivations as catch-up; same reason to keep them off the loop
    # (probe on 228a5721 still logged them here). AGENTS.md rule 7.
    artifact_progress = await asyncio.to_thread(pipeline_artifact_progress, PROJECT_DIR, manifest)
    next_target = await asyncio.to_thread(
        _next_pipeline_target, manifest, approvals, artifact_progress, invalidations
    )
    if next_target is None:
        return False
    job_name, target_phase = next_target
    if job_name == "atom_outline" and not await _initial_outline_command_allows_catchup(project_id):
        return False
    failed_job = await _failed_queue_job(project_id, job_name)
    if failed_job is not None and await _failed_job_still_blocks_catchup(
        project_id, job_name, failed_job
    ):
        return False
    log(
        "PipelineCatchup",
        "Repairing approval frontier miss",
        project_id=project_id,
        job_name=job_name,
        target_phase=target_phase,
    )
    try:
        await _spawn_pipeline_phase_job(
            job_name,
            target_phase,
            **_pipeline_spawn_kwargs(job_name, target_phase),
        )
    except HTTPException as exc:
        if (job_name == "atom_outline" and exc.status_code == 409
                and isinstance(exc.detail, dict)
                and exc.detail.get("error") == "storyatom_initial_publication_blocked"):
            return False
        blocked = _spend_block_reason(exc)
        if blocked is None:
            raise
        log(
            "PipelineCatchup",
            f"Approval frontier repair paused: {blocked}",
            project_id=project_id,
            job_name=job_name,
            target_phase=target_phase,
        )
        return False
    return True


async def _gate_approve_response(
    project_id: str,
    *,
    gate: str,
    job_name: str | None = None,
) -> dict[str, Any]:
    """Return workspace when cheap; never block approve on snapshot hang."""
    try:
        return await asyncio.wait_for(
            _workspace_snapshot_async(project_id),
            timeout=_GATE_APPROVE_SNAPSHOT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        log_event(
            LOGGER,
            logging.WARNING,
            "gate_approve_snapshot_timeout",
            project_id=project_id,
            gate=str(gate or ""),
            job_name=job_name,
            timeout_seconds=_GATE_APPROVE_SNAPSHOT_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 - approve already durable
        log_exception_with_context(
            "WorkflowGate",
            "gate_approve_snapshot_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            gate=str(gate or ""),
            job_name=job_name,
        )
    state = _workspace_state()
    return {
        "projectId": project_id,
        "gate": str(gate or "").strip().lower(),
        "approved": True,
        "jobName": job_name,
        "approvals": dict(state.get("approvals") or {}),
        "executionState": {
            "state": "generating",
            "readiness": "running",
            "reasonCode": "gate_approved_snapshot_deferred",
            "displayMessage": (
                "Approval saved. Workspace snapshot deferred; pipeline continues."
            ),
            "action": "continue",
            "retryable": False,
            "gate": str(gate or "").strip().lower(),
            "source": "gate_approve_ack",
        },
        "snapshotDeferred": True,
    }


async def _ensure_pipeline_catchup_bounded(project_id: str) -> None:
    """Keep opportunistic continuation from blocking workspace control reads."""
    try:
        await asyncio.wait_for(
            _ensure_pipeline_catchup(project_id),
            timeout=_PIPELINE_CATCHUP_READ_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        log_event(
            LOGGER,
            logging.WARNING,
            "pipeline_catchup_timeout",
            project_id=project_id,
            timeout_seconds=_PIPELINE_CATCHUP_READ_TIMEOUT_SECONDS,
        )
    # Frontier repair is independent of the short read budget: approval can be
    # durable while spawn was cancelled mid-flight by the timeout above.
    try:
        await asyncio.wait_for(
            _repair_approval_frontier_if_needed(project_id),
            timeout=_APPROVAL_FRONTIER_REPAIR_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        log_event(
            LOGGER,
            logging.WARNING,
            "approval_frontier_repair_timeout",
            project_id=project_id,
            timeout_seconds=_APPROVAL_FRONTIER_REPAIR_TIMEOUT_SECONDS,
        )


async def _mark_timeline_video_dirty(reason: str, *, source: str, subject_id: str | None = None) -> None:
    await _sidecar_dirty_markers.mark_timeline_video_dirty(
        reason,
        source=source,
        subject_id=subject_id,
        project_dir=PROJECT_DIR,
        current_project_id=_current_project_id,
        workspace_state=_workspace_state,
        mark_pipeline_invalidation=mark_pipeline_invalidation,
        sync_checkpoint_state_to_supabase=_sync_checkpoint_state_to_supabase,
        canonical_authority=_queue_execution_enabled(),
    )


async def _mark_frame_regeneration_dirty(reason: str, *, source: str, subject_id: str | None = None) -> None:
    await _sidecar_dirty_markers.mark_frame_regeneration_dirty(
        reason,
        source=source,
        subject_id=subject_id,
        project_dir=PROJECT_DIR,
        current_project_id=_current_project_id,
        workspace_state=_workspace_state,
        mark_pipeline_invalidation=mark_pipeline_invalidation,
        sync_checkpoint_state_to_supabase=_sync_checkpoint_state_to_supabase,
        canonical_authority=_queue_execution_enabled(),
    )


def _project_entity_by_id(project_id: str, entity_id: str) -> dict[str, Any]:
    entity = next(
        (item for item in _workspace_snapshot(project_id)["entities"] if item["id"] == entity_id),
        None,
    )
    if entity is None:
        raise HTTPException(status_code=404, detail=f"Entity '{entity_id}' not found")
    return entity


_review_runtime = _sidecar_review_runtime.SidecarReviewRuntime(
    project_dir=_current_project_dir,
    skills_dir=SKILLS_DIR,
    app_dir=APP_DIR,
    load_review_entity_changes=load_review_entity_changes,
    load_pipeline_invalidations=load_pipeline_invalidations,
    current_run_id=current_run_id,
    clear_review_entity_changes=clear_review_entity_changes,
    current_project_id=_current_project_id,
    current_request_id=_request_id_var.get,
    tail_text=_tail_text,
    log=log,
    log_event=log_event,
)
_run_project_script = _review_runtime.run_project_script
_review_finalization_deps = _review_runtime.review_finalization_deps
_finalize_review_and_resume_phase4 = _review_runtime.finalize_review_and_resume_phase4
_finalize_entity_edits_before_phase5 = _review_runtime.finalize_entity_edits_before_phase5


_approval_runtime = _sidecar_approval_runtime.SidecarApprovalRuntime(
    save_workspace_state_file=_save_workspace_state_file,
    get_projects_persistence=get_projects_persistence,
    get_http_client=lambda: http_client,
    log_exception=log_exception_with_context,
)
_approval_key = _approval_runtime.approval_key
_current_gate_for_approval_gate = _approval_runtime.current_gate_for_approval_gate
_implied_approval_keys = _approval_runtime.implied_approval_keys
_missing_prior_approval_keys = _approval_runtime.missing_prior_approval_keys
_approval_keys_to_revoke = _approval_runtime.approval_keys_to_revoke
_target_phase_threshold_for_gate_revoke = _approval_runtime.target_phase_threshold_for_gate_revoke
_apply_gate_approval = _approval_runtime.apply_gate_approval
_refresh_checkpoint_state_from_supabase = (
    _approval_runtime.refresh_checkpoint_state_from_supabase
)
_reconcile_checkpoint_state_for_read = (
    _approval_runtime.reconcile_checkpoint_state_for_read
)
_sync_checkpoint_state_to_supabase = _approval_runtime.sync_checkpoint_state_to_supabase

_CANONICAL_APPROVAL_GATE_BY_KEY = {
    "skeletonApprovedAt": "skeleton",
    "preAssetsApprovedAt": "entity",
    "referencesApprovedAt": "references",
    "scriptApprovedAt": "script",
    "timelineApprovedAt": "timeline",
    "videoApprovedAt": "video",
}


_stage_allows_deferred_authoring_spend = (
    _sidecar_queue_jobs.stage_allows_deferred_authoring_spend
)
_job_allows_deferred_authoring_spend = (
    _sidecar_queue_jobs.job_allows_deferred_authoring_spend
)


def _record_checkpoint_approval_revocations(
    project_id: str,
    source_gate: str,
    approval_keys: tuple[str, ...],
    feedback: str,
) -> bool:
    project_dir = _assert_project(project_id)
    gates = tuple(
        _CANONICAL_APPROVAL_GATE_BY_KEY[key]
        for key in approval_keys
        if key in _CANONICAL_APPROVAL_GATE_BY_KEY
    )
    return record_latest_approval_revocations(
        project_dir,
        project_id=project_id,
        gates=gates,
        feedback=feedback,
        source_gate=source_gate,
    )


async def _authorize_paid_stage_spend(
    project_dir: Path,
    stage: str,
    *,
    gate_name: str,
    only: Sequence[str] | None = None,
    expected_authoring_revision: str | None = None,
    defer_authoring_binding: bool = False,
    spend_plan: Any | None = None,
    approval_authority: dict[str, Any] | None = None,
) -> None:
    """Step approval *is* the spend approval for the next paid media stage.

    Writes a gate voucher + plan-bound authorization so auto-chained
    workers (Stage 2 reference_build after preproduction) can re-bind
    when the graph mutates within the approved ceiling. Wallet holds are
    placed later when the job is spawned (economy preflight).

    Both records are uploaded before this returns. They were previously
    left for a later `sync_project_tree`, which for `frame_generation` only
    runs after a successful prelaunch -- so a prelaunch failure stranded the
    voucher on a pod disk that cloud-first hydration can never restore.
    """
    from pipeline.ensemble.spend import (
        SpendAuthorizationError,
        authorization_database_row,
        authorize_spend_for_gate_approval,
        build_spend_plan,
        gate_approval_rel_path,
        spend_authorization_rel_path,
        spend_authorization_required,
    )

    if not spend_authorization_required():
        return

    def _storyatom_plan(stage_name: str):
        """Price this gate from the Story Atom graph — the thing that authored it.

        The translated copy is not a reliable basis for money. On 2026-08-11 the
        comic branch could not approve its entity gate at all: Story Atom had
        written 2 cast, 5 locations and 3 props, the v5 copy carried none of
        them, so the plan had no payable items and the gate 409'd. Pricing what
        Story Atom actually authored gave the same project 13 items.

        Returns ``None`` when there is no readable Story Atom graph, so the
        caller raises rather than treating "cannot tell" as "nothing to pay
        for" — which would authorize a render for free.
        """
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
        if not sa.ready:
            return None
        try:
            # Use the same package-aware planner as the public spend endpoint.
            # It prices the incomplete execution set (and honours an explicit
            # failed-item scope) instead of reserving every historical unit in
            # the stage. This is essential for legacy failures whose payload
            # predates structured failedItems: the production ledger still
            # narrows a 55/56 recovery to the one missing frame.
            return build_spend_plan(
                None,
                stage_name,
                project_dir=project_dir,
                only=only,
            )
        except SpendAuthorizationError:
            raise
        except Exception as exc:  # noqa: BLE001 - active projects must fail closed
            from pipeline.storyatom.packages import pricing_failure_detail

            logging.getLogger("SpendGate").warning(
                "storyatom_gate_pricing_failed project=%s stage=%s error=%s",
                project_dir.name,
                stage_name,
                type(exc).__name__,
                exc_info=True,
            )
            payload = pricing_failure_detail(stage_name, exc)
            error = SpendAuthorizationError(payload["displayMessage"])
            error.payload = payload
            raise error from exc

    from pipeline.media.billing import (
        create_media_execution_authorization,
        per_item_media_billing_enabled,
    )

    if per_item_media_billing_enabled():
        actor_id = str(current_request_user_ctx().get("id") or "").strip()
        if not actor_id:
            raise HTTPException(
                status_code=401,
                detail="Authentication is required to authorize media execution",
            )
        plan = spend_plan
        if plan is None:
            try:
                plan = _storyatom_plan(stage)
            except SpendAuthorizationError as exc:
                # No provider call is currently executable, but deterministic
                # package materialization and gate healing still have to run.
                # Per-item billing reserves at the call boundary, so an empty
                # payable set needs consent, not a fake non-zero plan.
                if "no payable items" not in str(exc).lower():
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                plan = None
        captured_revision = str(expected_authoring_revision or "").strip()
        plan_revision = str(
            getattr(plan, "authoring_revision", "") or ""
        ).strip()
        revision = captured_revision or plan_revision
        if captured_revision and plan_revision and captured_revision != plan_revision:
            raise HTTPException(
                status_code=409,
                detail=(
                    "authoring_revision_mismatch: "
                    f"expected={captured_revision} current={plan_revision}"
                ),
            )
        await create_media_execution_authorization(
            project_dir=project_dir,
            stage=stage,
            actor_id=actor_id,
            idempotency_key=(
                f"gate:{gate_name}:{stage}:{revision or 'deferred'}"
                + (f":{approval_authority['command_id']}" if approval_authority else "")
            ),
            estimated_max_usd=float(
                getattr(plan, "estimated_max_usd", 0.0) or 0.0
            ),
            authoring_revision=revision,
            defer_authoring_binding=defer_authoring_binding,
            metadata={
                "gate": gate_name,
                "plan_hash": str(getattr(plan, "plan_hash", "") or ""),
                "billing_mode": "per_item",
                **({"approval_authority": approval_authority} if approval_authority else {}),
            },
        )
        return

    # The timeline gate only requests clips spend when a video-render
    # scope is active (_video_render_scope_active) and pages spend when
    # the comic scope is active, so an empty selection here is a real
    # conflict (no curated timeline frames / no pageable content), never
    # the inactive-scope skip — build_spend_plan raises and we 409.
    try:
        plan = spend_plan if spend_plan is not None else _storyatom_plan(stage)
        if plan is None:
            raise SpendAuthorizationError(
                f"{stage} cannot be priced: the Story Atom graph is not readable"
            )
        if str(getattr(plan, "stage", "") or "").strip() != str(stage).strip():
            raise SpendAuthorizationError(
                f"spend plan stage mismatch: expected={stage} "
                f"actual={getattr(plan, 'stage', '') or 'missing'}"
            )
        if defer_authoring_binding:
            # A gate may request deferred binding because this operation
            # normally authors before rendering. Existing/current package
            # families are reruns, however, and remain exact-revision bound.
            defer_authoring_binding = _stage_allows_deferred_authoring_spend(
                project_dir,
                stage,
                only=only,
            )
        captured_revision = str(expected_authoring_revision or "").strip()
        plan_revision = str(getattr(plan, "authoring_revision", "") or "").strip()
        if captured_revision and not plan_revision:
            from dataclasses import replace as _replace_plan

            plan = _replace_plan(plan, authoring_revision=captured_revision)
            plan_revision = captured_revision
        if captured_revision and plan_revision != captured_revision:
            raise SpendAuthorizationError(
                f"authoring_revision_mismatch: expected={captured_revision} "
                f"current={plan_revision or 'missing'}"
            )
        actor_id = str(current_request_user_ctx().get("id") or "").strip()
        if not actor_id:
            raise HTTPException(
                status_code=401,
                detail="Authentication is required to authorize media spend",
            )
        record = authorize_spend_for_gate_approval(
            project_dir,
            plan,
            actor_id=actor_id,
            gate=gate_name,
            defer_authoring_binding=defer_authoring_binding,
        )
    except SpendAuthorizationError as exc:
        payload = getattr(exc, "payload", None)
        raise HTTPException(
            status_code=409,
            detail=payload if isinstance(payload, dict) and payload else str(exc),
        ) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    # Fatal on failure: approving the gate and then spawning a job whose
    # spend record never reached Storage is the exact state that burned
    # minutes of authoring before dying on SpendAuthorizationError.
    durable_records = [gate_approval_rel_path(stage)]
    if not defer_authoring_binding:
        durable_records.append(spend_authorization_rel_path(stage, plan.plan_hash))
    for rel in durable_records:
        try:
            published = await _sync_project_asset_if_needed(project_dir, rel)
        except Exception as exc:  # noqa: BLE001 - surfaced as a retryable 503
            published = None
            _upload_error: Exception | None = exc
        else:
            _upload_error = None
        # Check the RESULT, not just for a raised exception:
        # sync_project_asset_if_needed logs and returns None on ANY upload
        # failure (and when persistence is unavailable), so an exception-only
        # guard never fired and this durability promise was not real.
        if not published:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Could not persist the spend authorization ({rel}); "
                    "no provider call was started. Retry the approval."
                ),
            ) from _upload_error

    # The runtime consumes the Storage copy, while finance/audit consumes this
    # central row. Both must exist before the approval can start provider work.
    bundle = get_persistence_bundle(supabase_http_client)
    if bundle is not None and not defer_authoring_binding:
        try:
            await bundle.client.upsert_rows(
                "morpheuswire_media_spend_authorizations",
                authorization_database_row(record),
                on_conflict="project_id,stage,plan_hash",
            )
        except Exception as exc:
            detail = str(exc)
            missing_table = (
                "PGRST205" in detail
                or "morpheuswire_media_spend_authorizations" in detail
                and ("schema cache" in detail or "Could not find the table" in detail)
            )
            if not missing_table:
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Spend authorization audit persistence failed; "
                        "no provider call was started"
                    ),
                ) from exc


async def _authorize_media_restyle_job_spend(
    project_dir: Path,
    *,
    expected_authoring_revision: str,
    target_media_style: str | None = None,
) -> tuple[Any, ...]:
    """Authorize both paid children of one revision-fenced restyle job."""
    try:
        plans = _sidecar_queue_jobs.build_media_restyle_spend_plans(
            project_dir,
            expected_authoring_revision=expected_authoring_revision,
            target_media_style=target_media_style,
        )
    except Exception as exc:  # noqa: BLE001 - no inferred/legacy restyle plan
        raise HTTPException(
            status_code=409,
            detail={
                "error": "media_restyle_spend_unavailable",
                "expectedAuthoringRevision": (
                    str(expected_authoring_revision or "").strip() or None
                ),
                "message": (
                    "The media-style change could not be priced against the "
                    "current authored revision, so no provider work was queued."
                ),
            },
        ) from exc
    for plan in plans:
        await _authorize_paid_stage_spend(
            project_dir,
            str(getattr(plan, "stage", "") or ""),
            gate_name="media_style_change",
            expected_authoring_revision=expected_authoring_revision,
            defer_authoring_binding=False,
            spend_plan=plan,
        )
    return plans


async def _checkpoint_review(project_id: str) -> dict[str, Any]:
    from web.checkpoint_authority import read_authority
    from pipeline.project_runtime_config import read_project_scopes
    from pipeline.production.runs import production_director_enabled
    authority = await read_authority(
        get_projects_persistence(supabase_http_client), project_id,
        str(current_request_user_ctx().get("id") or ""),
    )
    script = (authority.get("gates") or {}).get("script")
    if isinstance(script, dict) and isinstance(script.get("evidence"), dict):
        scopes = await asyncio.to_thread(read_project_scopes, _assert_project(project_id))
        if production_director_enabled() and scopes != ["comic"]:
            dispatch = ["production_prepare", "frame_generation"]
        elif set(scopes) & {"film", "short_story", "trailer", "music_video"}:
            dispatch = ["frame_generation"]
        else:
            dispatch = []
        script["evidence"]["dispatch_jobs"] = dispatch
    return authority


async def _assert_checkpoint_edit_authority(project_id: str) -> None:
    if not _queue_execution_enabled():
        return
    authority = await _checkpoint_review(project_id)
    approvals = authority.get("approvals") or {}
    if any(approvals.get(key) for key in (
        "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt",
    )):
        raise HTTPException(409, detail={
            "error": "checkpoint_edit_requires_withdrawal",
            "message": "Request changes at Script before editing reviewed frames or timing.",
        })


async def _recover_checkpoint_dispatch(project_id: str, command: Any) -> None:
    """Recover durable pending intents without treating a receipt as admission."""
    project_dir = _assert_project(project_id)
    persistence = get_projects_persistence(supabase_http_client)
    actor = str(current_request_user_ctx().get("id") or "")
    authority = await _checkpoint_review(project_id)
    state = _workspace_state()
    state["approvals"] = dict(authority.get("approvals") or {})
    state["approvalRevision"] = authority["approvalRevision"]
    _save_workspace_state_file(state)
    try:
        pending = await persistence.checkpoint_dispatch_pending(project_id, actor)
    except Exception as exc:
        from web.checkpoint_authority import checkpoint_problem
        raise checkpoint_problem(exc) from exc
    selected = [row for row in pending if str(row.get("command_id") or row.get("commandId") or "")
                == str(command.commandId)]
    if not selected:
        return
    await _refresh_project_scaffold(project_id, force=True)
    phases = {"preproduction_build": 2, "reference_build": 4, "script_generation": 5,
              "frame_generation": 5, "page_generation": 6, "video_generation": 6, "export": 7}
    for row in selected:
        job = str(row.get("jobKey") or row.get("job_key") or "")
        # Native prepare is resumed by the same owned run/stage command. This
        # endpoint cannot invent its run identity from a generic phase row.
        if job == "production_prepare":
            continue
        if job not in phases:
            raise HTTPException(409, detail={"error": "checkpoint_dispatch_unknown"})
        await _spawn_pipeline_phase_job(
            job, phases[job], approval_authority=row["admission"],
            **_pipeline_spawn_kwargs(job, phases[job]),
        )


async def _checkpoint_command(
    project_id: str, gate: str, command: Any, *, action: str = "approve", feedback: str = "",
) -> dict[str, Any]:
    from web.checkpoint_authority import commit_command
    _assert_project(project_id)
    return await commit_command(
        get_projects_persistence(supabase_http_client), project_id,
        str(current_request_user_ctx().get("id") or ""), gate, command,
        action=action, feedback=feedback,
    )


def _call_authoring_gate(project_dir: Path, gate: str, completed_job_revision: str | None = None) -> str:
    from web.authoring_gate import require_authoring_gate
    try:
        return require_authoring_gate(project_dir, gate, completed_job_revision=completed_job_revision)
    except TypeError:
        return require_authoring_gate(project_dir, gate)


async def _continue_workflow_gate(
    project_id: str, gate: str, *, command: Any = None, command_only: bool = False,
) -> dict[str, Any]:
    project_dir = _assert_project(project_id)
    canonical_receipt = None
    if _queue_execution_enabled():
        from web.checkpoint_authority import require_command, is_recorded
        command = require_command(command)
        persistence = get_projects_persistence(supabase_http_client)
        if await is_recorded(persistence, project_id, command):
            # Lost acknowledgements replay before current semantic/readiness
            # checks. Later compiler work or withdrawal cannot erase a receipt.
            canonical_receipt = await _checkpoint_command(project_id, gate, command)
            if not command_only:
                await _recover_checkpoint_dispatch(project_id, command)
            snapshot = await _workspace_snapshot_async(project_id)
            snapshot["approvalCommandReplayed"] = True
            snapshot["checkpointCommand"] = canonical_receipt
            if command_only:
                return {"command": canonical_receipt, "workspace": snapshot, "replayed": True}
            return snapshot
    # The worker writes Story Atom to Storage; this web pod is often still on
    # the previous gate's disk. Script/timeline facts (`beats_compiled`,
    # `frames_rendered`) must be measured after a forced scaffold hydrate, or
    # a completed producer job 409s as `approval_gate_producer_incomplete`.
    await _refresh_project_scaffold(
        project_id,
        force=True,
        hydrate_timeout_seconds=_GATE_APPROVE_HYDRATE_TIMEOUT_SECONDS,
    )
    state = _workspace_state()

    # The earliest boundary applies even if a partial graph has enough nodes
    # to make a later review surface visible. Check before approval or pricing.
    normalized_authoring_gate = str(gate or "").strip().lower()
    accepted_revision = None
    if normalized_authoring_gate in {"skeleton", "outline", "entity", "entity_review", "pre_asset", "pre_assets", "references", "reference",
                                     "script", "script_review", "timeline", "video"}:
        completed_revision = await _authoring_revision_from_completed_jobs(project_id)
        accepted_revision = await asyncio.to_thread(
            _call_authoring_gate, project_dir, normalized_authoring_gate, completed_revision or None
        )

    # Active projects have a real human approval ladder. Story Atom's early
    # waves can contain facts (notably movement nodes) that a stale Studio or
    # read model once mistook for a later stage. Fail closed before spend
    # authorization or queue mutation if such a client asks to skip rungs.
    # Retained projects keep the historical high-water/backfill behavior.
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    def approval_graph_facts():
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
        with story_atom_graph_read_scope():
            graph = open_story_atom_graph(project_dir)
            return graph.ready, graph.gate_facts() if graph.ready else {}

    story_ready, approval_facts = await asyncio.to_thread(approval_graph_facts)
    if story_ready:
        if _queue_execution_enabled():
            state = await _refresh_checkpoint_state_from_supabase(project_id, state)
        stored_approvals = state.get("approvals")
        missing_prior = _missing_prior_approval_keys(
            gate,
            dict(stored_approvals) if isinstance(stored_approvals, dict) else None,
        )
        if missing_prior:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "approval_gate_out_of_sequence",
                    "gate": str(gate or "").strip().lower(),
                    "missing_approval_keys": list(missing_prior),
                    "message": (
                        "This project changed while the gate was open. Refresh the "
                        "workspace and approve each review step in order."
                    ),
                },
            )

        # An approval timestamp proves that the operator clicked an earlier
        # gate; it does not prove that the job started by that click has
        # finished mutating the graph.  The old route checked timestamps only,
        # so Script could start frame generation while script_generation was
        # still running, and Timeline could start pages/clips while either
        # upstream job was still rewriting the same Story Atom checkpoint.
        # One job's terminal sync then unlinked reference plates under the
        # other job: page 1 carried cast images and every later page did not.
        if _queue_execution_enabled():
            normalized_for_prerequisite = str(gate or "").strip().lower()
            producer_keys: tuple[str, ...] = ()
            required_fact = ""
            if normalized_for_prerequisite in {"outline", "skeleton"}:
                producer_keys = ("atom_outline",)
                required_fact = "outline_authored"
            elif normalized_for_prerequisite in {"entity", "entity_review", "pre_asset", "pre_assets", "reference", "references"}:
                # preproduction_build is park-only; story prerequisite remains outline.
                producer_keys = ("preproduction_build",)
                required_fact = "outline_authored"
            elif normalized_for_prerequisite in {"script", "script_review"}:
                producer_keys = ("script_generation",)
                required_fact = "beats_compiled"
            elif normalized_for_prerequisite == "timeline":
                producer_keys = ("script_generation", "frame_generation")
                from pipeline.storyatom.adapter import storyatom_authors_pages

                required_fact = (
                    "stage4_packaged"
                    if storyatom_authors_pages(project_dir)
                    else "frames_rendered"
                )

            if producer_keys:
                persistence = get_pipeline_jobs_persistence(supabase_http_client)
                get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
                rows: dict[str, dict[str, Any] | None] = {}
                if get_pipeline_job is not None:
                    for producer_key in producer_keys:
                        rows[producer_key] = await get_pipeline_job(
                            project_id, producer_key
                        )
                facts = approval_facts
                fact_true = bool(facts.get(required_fact))
                blockers = [
                    {
                        "job_key": producer_key,
                        "status": str((rows.get(producer_key) or {}).get("status") or "missing"),
                    }
                    for producer_key in producer_keys
                    if _sidecar_pipeline_jobs.producer_job_blocks_approval(
                        rows.get(producer_key),
                        fact_true=fact_true,
                    )
                ]
                if blockers or not fact_true:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "approval_gate_producer_incomplete",
                        project_id=project_id,
                        gate=normalized_for_prerequisite,
                        required_fact=required_fact,
                        fact_true=fact_true,
                        blockers=blockers,
                    )
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "error": "approval_gate_producer_incomplete",
                            "gate": normalized_for_prerequisite,
                            "required_fact": required_fact,
                            "fact_true": fact_true,
                            "producer_jobs": list(producer_keys),
                            "blockers": blockers,
                            "message": (
                                "The previous generation step is still running or its "
                                "current output is incomplete. Wait for it to finish, "
                                "refresh the workspace, then approve this review step."
                            ),
                        },
                    )

    if _queue_execution_enabled():
        authority = await _checkpoint_review(project_id)
        aliases = {"outline": "skeleton", "entity_review": "pre_assets", "entity": "pre_assets",
                   "pre_asset": "pre_assets", "reference": "references", "script_review": "script"}
        command_gate = aliases.get(str(gate).strip().lower(), str(gate).strip().lower())
        candidate = (authority.get("gates") or {}).get(command_gate) or {}
        if candidate.get("evidence") is not None:
            command_binding = getattr(command, "reviewBinding", None) if command is not None else None
            if isinstance(command, dict):
                command_binding = command.get("reviewBinding")
            if candidate.get("evidence") != command_binding:
                raise HTTPException(409, detail={
                    "error": "checkpoint_evidence_changed",
                    "message": "Reviewed output changed or its producer proof is unavailable. Refresh and reconcile this review.",
                })
            if not accepted_revision or candidate.get("outputRevision") != accepted_revision:
                raise HTTPException(409, detail={
                    "error": "checkpoint_evidence_changed",
                    "message": "The current authored output differs from its reviewed producer publication. Reconcile this stage before approving it.",
                })
            canonical_receipt = await _checkpoint_command(project_id, gate, command)
            state["approvals"] = dict(canonical_receipt.get("approvals") or {})
            state["approvalRevision"] = canonical_receipt["approvalRevision"]
            _save_workspace_state_file(state)
            if command_only:
                snapshot = await _workspace_snapshot_async(project_id)
                return {"command": canonical_receipt, "workspace": snapshot,
                        "replayed": bool(canonical_receipt.get("replayed"))}
            await _recover_checkpoint_dispatch(project_id, command)
            snapshot = await _workspace_snapshot_async(project_id)
            snapshot["checkpointCommand"] = canonical_receipt
            snapshot["approvalCommandReplayed"] = bool(canonical_receipt.get("replayed"))
            return snapshot
        elif command_only:
            raise HTTPException(409, detail={
                "error": "checkpoint_publication_missing",
                "message": "This operation requires a registered checkpoint publication. Refresh the project and try again.",
            })

    def apply_checkpoint_projection(state: dict[str, Any], gate: str) -> dict[str, Any]:
        if canonical_receipt is None:
            return _apply_gate_approval(state, gate)
        state["approvals"] = dict(canonical_receipt["approvals"])
        _save_workspace_state_file(state)
        return state["approvals"]

    async def sync_checkpoint_projection(*args: Any, **kwargs: Any) -> None:
        if canonical_receipt is None:
            await _sync_checkpoint_state_to_supabase(*args, **kwargs)

    async def spawn_checkpoint_job(*args: Any, **kwargs: Any) -> dict[str, Any]:
        if canonical_receipt is not None:
            kwargs["approval_authority"] = canonical_receipt["admission"]
        try:
            return await _spawn_pipeline_phase_job(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as exc:
            from web.checkpoint_authority import checkpoint_problem
            raise checkpoint_problem(exc) from exc

    async def checkpoint_response(*args: Any, **kwargs: Any) -> dict[str, Any]:
        snapshot = await _gate_approve_response(*args, **kwargs)
        if canonical_receipt is not None:
            snapshot["checkpointCommand"] = canonical_receipt
            snapshot["approvalCommandReplayed"] = bool(canonical_receipt.get("replayed"))
        return snapshot

    async def authorize_media_spend_for_gate(
        stage: str,
        *,
        gate_name: str,
        defer_authoring_binding: bool = False,
    ) -> None:
        await _authorize_paid_stage_spend(
            project_dir,
            stage,
            gate_name=gate_name,
            defer_authoring_binding=defer_authoring_binding,
            approval_authority=canonical_receipt["admission"] if canonical_receipt is not None else None,
        )


    # Back-compat alias used by older call sites / tests that still check for
    # a pre-existing plan-bound authorization rather than gate-step approve.
    async def require_media_spend(
        stage: str, *, defer_authoring_binding: bool = False
    ) -> None:
        await authorize_media_spend_for_gate(
            stage,
            gate_name=str(gate or "gate"),
            defer_authoring_binding=defer_authoring_binding,
        )

    # Scope is an onboarding fact, not a graph fact, so these three read the
    # same whether or not the Story Atom graph has been authored yet.
    def _video_render_scope_active() -> bool:
        """Whether the active scope mix renders video via phase 6."""
        from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

        scopes = set(active_project_scopes(read_onboarding_config(project_dir), "film"))
        return bool(scopes & {"film", "short_story", "trailer"})

    def _frame_render_scope_active() -> bool:
        """Whether the active scope mix renders frame images in phase 5."""
        from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

        scopes = set(active_project_scopes(read_onboarding_config(project_dir), "film"))
        return bool(scopes & {"film", "short_story", "trailer", "music_video"})

    def _comic_render_scope_active() -> bool:
        """Whether the active scope mix ships the comic deliverable."""
        from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

        return "comic" in active_project_scopes(read_onboarding_config(project_dir), "film")

    normalized_gate = str(gate or "").strip().lower()
    if normalized_gate == "timeline":
        renders_video = _video_render_scope_active()
        if renders_video:
            await require_media_spend("clips", defer_authoring_binding=True)
        # Comic-active mixes render pages inside the same phase-6 job
        # (worker_bridge --comic-pages), so the spend must be authorized
        # before the job spawns or the render 409s on missing authorization.
        if _comic_render_scope_active():
            await require_media_spend("pages", defer_authoring_binding=True)
        # Validate gate name explicitly (raises HTTPException on unknown gates).
        _approval_key(gate)
        approvals = apply_checkpoint_projection(state, gate)
        await sync_checkpoint_projection(project_id, approvals, current_gate=None)
        if renders_video:
            preflight_error = _video_generation_preflight_error()
            if preflight_error:
                await _clear_invalid_video_generation_state(
                    preflight_error,
                    source="video_generation_preflight",
                    preserve_approval=True,
                )
                return await _workspace_snapshot_async(project_id)
        # Comic-only projects render their authored page packages here. Film
        # scopes use the bound Director clip lane instead.
        await spawn_checkpoint_job(
            "video_generation",
            6,
            display_name="Film Render" if renders_video else "Page Assembly",
            **_pipeline_spawn_kwargs("video_generation", 6),
        )
        return await checkpoint_response(
            project_id,
            gate=normalized_gate,
            job_name="video_generation",
        )

    if normalized_gate in {"skeleton", "outline"}:
        # Outline approve starts the spatial build only (LLM authoring, no
        # paid media). The references spend is authorized by the entity-gate
        # approve below — the click that actually starts reference rendering
        # after the reference-upload window.
        #
        # Both spellings: "outline" is the spec's gate name (GATE_CONTRACTS)
        # and what this server reports as `executionState.gate`, "skeleton" is
        # the stored Studio alias. Matching only the alias let an approve sent
        # under the name we publish validate, fall through to the terminal
        # `else`, and return 200 having recorded nothing and spawned nothing.
        approvals = apply_checkpoint_projection(state, gate)
        await sync_checkpoint_projection(project_id, approvals, current_gate=None)
        await spawn_checkpoint_job(
            "preproduction_build",
            3,
            display_name="Spatial Scene Plan",
            expected_authoring_revision=accepted_revision,
        )
    elif normalized_gate in {"script", "script_review"}:
        # Same inactive-scope skip the timeline gate above applies to clips and
        # pages, and the one this gate was missing. A comic renders no frame
        # images, so `spend._expected` returns () for the stage and
        # build_spend_plan raises "frames plan has no payable items" -- which
        # this route turns into a 409 and the Studio into a failed Accept, with
        # no server-side error event to find it by. Every comic was therefore
        # pinned at Script Approval no matter how often Accept was clicked
        # (`Interknotted ep 1`, live 2026-08-04).
        #
        # PR #280 added this skip to GET /media-spend-plans/{stage}, which the
        # Studio calls best-effort inside a try/catch -- it never unblocked the
        # approve that actually refuses. An ACTIVE frame-rendering scope with
        # nothing to price still 409s below.
        renders_frames = _frame_render_scope_active()
        if renders_frames:
            await require_media_spend("frames", defer_authoring_binding=True)
        approvals = apply_checkpoint_projection(state, gate)
        await sync_checkpoint_projection(project_id, approvals, current_gate=None)
        if renders_frames:
            await spawn_checkpoint_job(
                "frame_generation",
                5,
                display_name="Story Atom Frame Images",
                **_pipeline_spawn_kwargs("frame_generation", 5),
            )
    elif normalized_gate in {"entity", "entity_review", "pre_asset", "pre_assets", "reference", "references"}:
        # Gate approvals are user-driven and should make routing decisions
        # from the freshest worker output available. Force a scaffold refresh
        # here instead of relying on the normal workspace-poll TTL; otherwise
        # a fast references approval can see stale Phase-4 manifest state and
        # re-queue reference generation that already completed.
        await _refresh_project_scaffold(project_id, force=True)
        manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
        pre_asset_gate = normalized_gate in {"entity", "entity_review", "pre_asset", "pre_assets"}
        references_gate = normalized_gate in {"reference", "references"}
        if references_gate:
            manifest = await asyncio.to_thread(
                _heal_manifest_phase_complete_from_artifacts,
                project_id,
                PROJECT_DIR,
                manifest,
                4,
                5,
                reason="phase_4_artifact_complete_reference_gate",
            )
        existing_approvals = state.get("approvals") or {}
        onboarding = load_json(PROJECT_DIR / "source_files" / "onboarding_config.json", {})
        direct_pipeline = uses_ensemble_engine(onboarding)
        completed_script_is_current = False
        from pipeline.storyatom.story_patch import pending_project_asks
        has_pending_edits = bool(await asyncio.to_thread(pending_project_asks, project_dir))
        if (
            direct_pipeline
            and references_gate
            and not has_pending_edits
            and existing_approvals.get("referencesApprovedAt")
            and story_atom.ready
            and bool(story_atom.gate_facts().get("beats_compiled"))
        ):
            completed_script_is_current = bool(
                await _completed_queue_job_covers_dirty_state(
                    project_id,
                    "script_generation",
                    target_phase=5,
                    invalidations=load_pipeline_invalidations(project_dir),
                )
            )
        phase4_manifest_complete = _manifest_phase_complete(manifest, 4)
        if direct_pipeline and not phase4_manifest_complete:
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            story_atom = open_story_atom_graph(PROJECT_DIR)
            if story_atom.ready:
                phase4_manifest_complete = bool(
                    story_atom.gate_facts()["references_complete"]
                )
        # References gate: trust the manifest as the authoritative Phase 4
        # completion signal.  The previous dual-check (manifest AND artifact
        # evidence via _phase_ready_for_downstream) caused approval-gate
        # loops when storage pointers lagged the manifest on cold web pods.
        # Pre-asset gate keeps the legacy spawn behavior because that gate
        # signals the *start* of asset gen, not its completion.
        if pre_asset_gate and phase4_manifest_complete and not direct_pipeline:
            approvals = dict(existing_approvals)
            timestamp = datetime.now(timezone.utc).isoformat()
            for implied_key in _implied_approval_keys("pre_assets"):
                approvals.setdefault(implied_key, timestamp)
            state["approvals"] = approvals
            _save_workspace_state_file(state)
            # Idempotent fast-forward (legacy manifest projects only): if
            # Phase 4 already completed but the project row is still parked on
            # pre_assets, do not re-run reference generation. Move the gate to
            # references so the next user approval starts frame generation.
            # Direct projects deliberately fall through to the reference_build
            # spawn below even when the base references look complete: the
            # entity gate is the reference-upload park, and user uploads can
            # satisfy the base artifacts while state variants, age plates, and
            # sublocation tour grids still need rendering. The render itself
            # skips everything that already exists, so re-running is cheap.
            await sync_checkpoint_projection(
                project_id,
                approvals,
                current_gate="references" if not approvals.get("referencesApprovedAt") else None,
            )
            return await _workspace_snapshot_async(project_id)
        if references_gate and existing_approvals.get("preAssetsApprovedAt") and phase4_manifest_complete:
            approvals = apply_checkpoint_projection(state, gate)
            next_gate = "script" if direct_pipeline else None
            await sync_checkpoint_projection(project_id, approvals, current_gate=next_gate)
            if completed_script_is_current:
                # Replaying an already-recorded References approval must not
                # restore Story Atom to the Stage-3 checkpoint and erase the
                # frames/pages a later step already authored.  This is a true
                # idempotent replay: the current graph fact is present, the
                # completed row post-dates every relevant invalidation, and no
                # queue mutation or provider spend is needed.
                return await _workspace_snapshot_async(project_id)
            await spawn_checkpoint_job(
                "script_generation" if direct_pipeline else "frame_generation",
                5,
                display_name="Script Authoring" if direct_pipeline else "Story Atom Frame Images",
                **_pipeline_spawn_kwargs(
                    "script_generation" if direct_pipeline else "frame_generation",
                    5,
                ),
            )
        elif pre_asset_gate or not phase4_manifest_complete:
            await require_media_spend("references")
            approvals = dict(existing_approvals)
            timestamp = datetime.now(timezone.utc).isoformat()
            for implied_key in _implied_approval_keys("pre_assets"):
                approvals.setdefault(implied_key, timestamp)
            if references_gate:
                approvals.pop("referencesApprovedAt", None)
            state["approvals"] = approvals
            _save_workspace_state_file(state)
            await sync_checkpoint_projection(project_id, approvals, current_gate=None)
            await spawn_checkpoint_job(
                "reference_build",
                4,
                display_name="Entity Reference Rendering",
            )
        else:
            approvals = apply_checkpoint_projection(state, gate)
            next_gate = "script" if direct_pipeline else None
            await sync_checkpoint_projection(project_id, approvals, current_gate=next_gate)
            await spawn_checkpoint_job(
                "script_generation" if direct_pipeline else "frame_generation",
                5,
                display_name="Script Authoring" if direct_pipeline else "Story Atom Frame Images",
                **_pipeline_spawn_kwargs(
                    "script_generation" if direct_pipeline else "frame_generation",
                    5,
                ),
            )
    elif normalized_gate == "video":
        manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
        onboarding = load_json(PROJECT_DIR / "source_files" / "onboarding_config.json", {})
        if uses_ensemble_engine(onboarding):
            # Direct v0.2.1 projects never write legacy manifest phase rows, so
            # the manifest-based readiness check below is false forever and this
            # gate 409'd every time -- the status ladder would park the project
            # at `video_review` (derived from graph-v5 facts) while approval was
            # structurally impossible. Grade the gate on the same graph facts the
            # ladder used to open it. Mirrors the phase-4 branch above.
            approvals_now = dict(state.get("approvals") or {})
            if not approvals_now.get("timelineApprovedAt"):
                raise HTTPException(
                    status_code=409,
                    detail="Timeline approval is required before video approval",
                )
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            story_atom = open_story_atom_graph(PROJECT_DIR)
            if story_atom.ready:
                from pipeline.project_runtime_config import project_scopes_from_config

                facts = story_atom.gate_facts()
                scopes = set(project_scopes_from_config(onboarding))
                deliverable_ready = (
                    not bool(scopes & {"film", "short_story", "trailer"})
                    or bool(facts["clips_complete"])
                ) and ("comic" not in scopes or bool(facts["pages_rendered"]))
            else:
                # An unreadable Story Atom graph is no evidence of a
                # delivered render; the gate stays closed.
                deliverable_ready = False
            if not deliverable_ready:
                raise HTTPException(
                    status_code=409,
                    detail="Video approval is not ready because rendered clip evidence is incomplete",
                )
        else:
            readiness_error = _sidecar_pipeline_gates.video_approval_readiness_error(
                manifest,
                dict(state.get("approvals") or {}),
                phase_complete=_phase_complete,
            )
            if readiness_error:
                raise HTTPException(status_code=409, detail=readiness_error)
        approvals = apply_checkpoint_projection(state, gate)
        await sync_checkpoint_projection(project_id, approvals, current_gate=None)
        # The video gate's spec continuation is export. Enqueue it in the
        # approval request itself so progress does not depend on a later
        # workspace GET happening to run the catch-up router.
        await spawn_checkpoint_job(
            "export",
            7,
            **_pipeline_spawn_kwargs("export", 7),
        )
    else:
        # Raises 400 when the gate name is not a recognized spelling.
        _approval_key(gate)
        # A *recognized* gate reaching here is a dispatch gap, not user error:
        # every alias APPROVAL_KEY_BY_GATE accepts is handled above. Answering
        # 200 from this branch is what hid the outline rung — the spec's own
        # gate name validated, fell through, and returned a snapshot having
        # recorded no approval and queued no job, parking the project at the
        # gate with the UI reporting "Review and approve this step to continue."
        raise HTTPException(
            status_code=500,
            detail={
                "error": "approval_gate_not_dispatched",
                "gate": normalized_gate,
                "message": (
                    "This review step is recognized but has no continuation "
                    "wired. No approval was recorded and nothing was queued."
                ),
            },
        )

    return await checkpoint_response(project_id, gate=normalized_gate)


_chat_runtime = _sidecar_chat_runtime.SidecarChatRuntime(
    project_dir=_current_project_dir,
    app_dir=APP_DIR,
    skills_dir=SKILLS_DIR,
    build_frame_context=build_frame_context,
    frame_image_path=frame_image_path,
    frame_video_path=frame_video_path,
    load_json=load_json,
    workspace_state=_workspace_state,
    status_from_phase_files=_status_from_phase_files,
    xai_api_key=lambda: XAI_API_KEY,
    owner_user_id=lambda: _SPAWN_OWNER_USER_ID or None,
)
_chat_context_deps = _chat_runtime.chat_context_deps
_focus_target_context_summary = _chat_runtime.focus_target_context_summary
_focus_summary = _chat_runtime.focus_summary
_stage_context_summary = _chat_runtime.stage_context_summary
_run_morpheus_chat = _chat_runtime.run_morpheus_chat


def _run_checkpoint_change_request(gate: str, feedback: str) -> Any:
    """Execute a review-gate change request through the agent, then record the
    exchange in the active chat conversation so the user sees what was done."""
    result = _chat_runtime.run_checkpoint_change_request(gate, feedback)
    try:
        conv_id = _resolve_conversation_id(None)
        history = _load_conversation_history(conv_id)
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        now_iso = datetime.now(timezone.utc).isoformat()
        history.append(
            {
                "id": f"user-gate-{now_ms}",
                "role": "user",
                "content": f"[{str(gate).strip().lower() or 'review'} gate change request] {str(feedback).strip()}",
                "timestamp": now_iso,
                "mode": "execute",
            }
        )
        agent_message: dict[str, Any] = {
            "id": f"agent-gate-{now_ms}",
            "role": "agent",
            "content": result.text,
            "timestamp": now_iso,
            "mode": "execute",
            "attachments": result.attachments,
        }
        history.append(agent_message)
        _save_conversation_history(conv_id, history)
        _touch_conversation_in_index(
            conv_id,
            preview=_conversation_preview(history),
            message_count=len(history),
        )
    except Exception as exc:  # noqa: BLE001 — persistence is advisory; the edit already ran
        log_exception_with_context(
            "Chat",
            "gate_change_request_persist_failed",
            exc,
            level=logging.WARNING,
            project_id=PROJECT_DIR.name,
            gate=str(gate),
        )
    return result


async def _release_unattached_spawn_hold(
    hold_id: str | None,
    *,
    project_id: str,
    job_name: str,
    expected_authoring_revision: str | None = None,
) -> None:
    """Compensate a hold that lost the race to an existing queue job.

    The first queue read happens before wallet debit, but a concurrent request
    can publish the same job between that read and the post-preflight double
    check. The losing request owns a brand-new hold which is not attached to
    the existing row, so returning without this release strands credits
    forever. A failed release is surfaced instead of pretending the duplicate
    enqueue was harmless.
    """
    normalized_hold_id = str(hold_id or "").strip()
    if not normalized_hold_id:
        return
    try:
        released = await _sidecar_queue_jobs.release_unattached_spawn_hold(
            normalized_hold_id,
            project_id=project_id,
            job_name=job_name,
            expected_authoring_revision=expected_authoring_revision,
        )
    except Exception as exc:  # noqa: BLE001 - wallet compensation must be explicit
        raise HTTPException(
            status_code=503,
            detail={
                "error": "duplicate_enqueue_hold_release_failed",
                "project_id": project_id,
                "job_key": job_name,
                "hold_id": normalized_hold_id,
                "message": (
                    "Another request queued this worker, but the duplicate credit "
                    "hold could not be released. No second job was queued."
                ),
            },
        ) from exc
    if not released:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "duplicate_enqueue_hold_release_failed",
                "project_id": project_id,
                "job_key": job_name,
                "hold_id": normalized_hold_id,
                "message": (
                    "Another request queued this worker, but the duplicate credit "
                    "hold was not released. No second job was queued."
                ),
            },
        )


async def _spawn_pipeline_phase_job(
    job_name: str,
    phase_numbers: int | list[int],
    *,
    display_name: str | None = None,
    running_message: str | None = None,
    completion_message: str | None = None,
    prelaunch: Any = None,
    prelaunch_message: str | None = None,
    skeleton_only: bool = False,
    force_phase6_regeneration: bool = False,
    retry_targets: Sequence[str] | None = None,
    expected_authoring_revision: str | None = None,
    retry_scope_revision: str | None = None,
    target_media_style: str | None = None,
    pin_dispatch_revision: bool = True,
    production_run_id: str | None = None,
    approval_authority: dict[str, Any] | None = None,
) -> dict[str, Any]:
    retry_targets = tuple(
        dict.fromkeys(
            str(item).strip() for item in retry_targets or () if str(item).strip()
        )
    )
    retry_payload = {"retryTargets": list(retry_targets)} if retry_targets else {}
    retry_payload_drop_keys = (
        frozenset() if retry_targets else frozenset({"retryTargets"})
    )
    requested_job_name = job_name
    phases = [int(phase_numbers)] if isinstance(phase_numbers, int) else [int(phase) for phase in phase_numbers]
    target_phase = max(phases)
    started_at = datetime.now(timezone.utc)
    project_id = _current_project_id()
    project_dir = _assert_project(project_id)
    # Resolve the authored fence only after the cloud-first scaffold is
    # current. Binding from a stale web-pod tree stamps the previous
    # fingerprint; the worker then hydrates the real tree and fails closed
    # with authoring_revision_mismatch. This used to run only for phase 5.
    await _refresh_project_scaffold(project_id, force=True)

    # Bind queue, retry planning, spend reservation and worker execution to one
    # authored Story Atom checkpoint. Legacy/non-Story-Atom projects have no
    # revision and retain their existing behavior; an active Story Atom project
    # whose vendor cannot name a revision fails closed before any hold is placed.
    inherited: str | None = None
    if job_name in {"preproduction_build", "reference_build"}:
        fallback_revision = expected_authoring_revision
        if fallback_revision is None:
            inherited = await _authoring_revision_from_completed_jobs(project_id)
            fallback_revision = inherited
        accepted = await asyncio.to_thread(
            _call_authoring_gate, project_dir,
            "outline" if job_name == "preproduction_build" else "entity_review",
            fallback_revision or None,
        )
        if expected_authoring_revision is None:
            expected_authoring_revision = accepted
    resolved_authoring_revision = str(expected_authoring_revision or "").strip()
    if expected_authoring_revision is None:
        if inherited is None:
            inherited = await _authoring_revision_from_completed_jobs(project_id)
        package_revision = ""
        try:
            from pipeline.storyatom.consumption import resolve_presentation_revision

            package_revision, _source, _available = resolve_presentation_revision(
                project_dir,
                completed_job_revision=inherited or None,
            )
        except Exception:  # noqa: BLE001 - authoring jobs may predate a handoff
            package_revision = ""
        resolved_authoring_revision = str(package_revision or inherited or "").strip()
        # Paid media is fenced to a packaged fingerprint. Outline/entity/script
        # authoring creates that package and may start with no revision yet.
        # Never recompute a web-pod CLI hash here.
        paid_media = job_name in {
            "reference_build",
            "frame_generation",
            "video_generation",
            "export",
        }
        if paid_media and not resolved_authoring_revision:
            packaged = False
            try:
                from pipeline.storyatom.packages.reader import packages_available

                packaged = bool(packages_available(project_dir))
            except Exception:
                packaged = False
            if packaged:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "authoring_revision_unavailable",
                        "projectId": project_id,
                        "jobKey": job_name,
                        "message": (
                            "Story Atom could not provide a stable authored revision, "
                            "so no work or credit hold was started."
                        ),
                    },
                )
    resolved_retry_revision = str(retry_scope_revision or "").strip()
    if retry_targets and not resolved_retry_revision:
        resolved_retry_revision = resolved_authoring_revision
    revision_payload: dict[str, Any] = {
        # A normal enqueue may reuse a prior terminal row that was the
        # media-only half of an A -> B handoff. Reset the one-claim execution
        # mode explicitly so payload preservation cannot skip future authoring.
        # frame_generation is consume-only: pictures were authored in script.
        "mediaOnly": job_name == "frame_generation" and not retry_targets,
        "media_only": job_name == "frame_generation" and not retry_targets,
        "skipAuthoringOnce": False,
        "skip_authoring_once": False,
        # Reused terminal rows must not inherit a previous opt-in run.
        "ms_director": None,
        "ms_director_usage_job_id": None,
    }
    from pipeline.production.runs import ProductionRuns, ProductionRunError, production_director_enabled, stage_grant_matches
    from pipeline.project_runtime_config import read_project_scopes
    comic_page_job = (
        job_name == "video_generation"
        and read_project_scopes(project_dir) == ["comic"]
    )
    if (production_director_enabled() and not comic_page_job) or production_run_id is not None or (
        job_name in {"production_prepare", "frame_generation", "video_generation"}
        and not comic_page_job
    ):
        if not production_director_enabled():
            raise HTTPException(409, "Director runtime is not enabled for this deployment")
        bundle = get_persistence_bundle(http_client)
        if bundle is None:
            raise HTTPException(503, "Production run persistence unavailable")
        try:
            revision_payload["ms_director"] = await ProductionRuns(bundle.client).validate_dispatch(
                project_id=project_id, user_id=str(current_request_user_ctx().get("id") or ""),
                job_key=job_name, authoring_revision=resolved_authoring_revision, run_id=production_run_id)
            if revision_payload["ms_director"] and not _queue_execution_enabled():
                raise ProductionRunError("Director execution requires the durable Supabase queue and worker fence")
            if revision_payload["ms_director"] and job_name != "production_prepare":
                stage = "frames" if job_name == "frame_generation" else "clips"
                active_run = await ProductionRuns(bundle.client).get(project_id=project_id,
                    user_id=str(current_request_user_ctx().get("id") or ""),
                    run_id=revision_payload["ms_director"]["run_id"])
                grant = await bundle.client.get_media_execution_authorization(
                    project_id, stage, authoring_revision=resolved_authoring_revision,
                    production_run_id=active_run["run_id"])
                if not stage_grant_matches(grant, project_id=project_id,
                        user_id=str(current_request_user_ctx().get("id") or ""), stage=stage,
                        authoring_revision=resolved_authoring_revision, run_id=active_run["run_id"],
                        budget_revision=active_run["context"]["revision_stamp"]["budget_revision"]):
                    raise ProductionRunError("Approve this director stage at the current authored revision before rendering")
        except (ValueError, PermissionError, FileNotFoundError) as exc:
            raise HTTPException(409, str(exc)) from exc
    normalized_target_media_style = str(target_media_style or "").strip()
    if normalized_target_media_style:
        media_style_mutation_id = str(uuid.uuid4())
        revision_payload.update(
            {
                "target_media_style": normalized_target_media_style,
                "targetMediaStyle": normalized_target_media_style,
                "media_style_mutation_id": media_style_mutation_id,
                "mediaStyleMutationId": media_style_mutation_id,
                "media_style_mutation_committed": False,
                "mediaStyleMutationCommitted": False,
                "media_style_mutation_state": "pending",
                "mediaStyleMutationState": "pending",
                # A terminal row is reused by job key. Explicit nulls block
                # payload preservation from carrying a historical journal or
                # rollback target into this genuinely new mutation intent.
                "media_style_mutation_journal": None,
                "mediaStyleMutationJournal": None,
                "source_media_style": None,
                "sourceMediaStyle": None,
                "media_style_mutation_mode": None,
                "mediaStyleMutationMode": None,
                "media_style_mutation_rollback": None,
                "mediaStyleMutationRollback": None,
                "media_style_mutation_rolled_back_at": None,
                "mediaStyleMutationRolledBackAt": None,
                "media_style_mutation_committed_at": None,
                "mediaStyleMutationCommittedAt": None,
            }
        )

    def _queued_media_style_target(row: dict[str, Any]) -> str:
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        return str(
            payload.get("target_media_style")
            or payload.get("targetMediaStyle")
            or ""
        ).strip()

    def _raise_media_style_target_conflict(row: dict[str, Any]) -> None:
        if not normalized_target_media_style:
            return
        queued_target = _queued_media_style_target(row)
        if queued_target == normalized_target_media_style:
            return
        raise HTTPException(
            status_code=409,
            detail={
                "error": "media_style_target_conflict",
                "project_id": project_id,
                "job_key": job_name,
                "requestedTargetMediaStyle": normalized_target_media_style,
                "activeTargetMediaStyle": queued_target or None,
                "message": (
                    "A media-style mutation with a different durable target "
                    "already owns this job key. Wait for it to finish."
                ),
            },
        )
    if resolved_authoring_revision:
        revision_payload.update(
            {
                "expected_authoring_revision": resolved_authoring_revision,
                "expectedAuthoringRevision": resolved_authoring_revision,
            }
        )
    if resolved_retry_revision:
        revision_payload.update(
            {
                "retry_scope_revision": resolved_retry_revision,
                "retryScopeRevision": resolved_retry_revision,
            }
        )
    manifest = load_json(project_dir / "project_manifest.json", {})
    if target_phase == 5:
        manifest = await asyncio.to_thread(
            _heal_manifest_phase_complete_from_artifacts,
            project_id,
            project_dir,
            manifest,
            4,
            5,
            reason="phase_4_artifact_complete_frame_spawn",
        )
    references_downstream_ready = _phase_ready_for_downstream(manifest, 4)
    if target_phase == 5 and not references_downstream_ready and not retry_targets:
        # Story Atom projects never write legacy manifest phase rows;
        # references readiness is a Story Atom gate fact.
        onboarding_config = load_json(project_dir / "source_files" / "onboarding_config.json", {})
        if uses_ensemble_engine(onboarding_config):
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            story_atom = open_story_atom_graph(project_dir)
            if story_atom.ready:
                references_downstream_ready = bool(
                    story_atom.gate_facts()["references_complete"]
                )
    approvals = {}
    try:
        state = _workspace_state()
        approvals = state.get("approvals") if isinstance(state.get("approvals"), dict) else {}
    except Exception:
        approvals = {}
    if not revision_payload.get("ms_director") and target_phase == 5 and _sidecar_pipeline_gates.should_route_frames_through_references(
        requested_job_name=requested_job_name,
        references_downstream_ready=references_downstream_ready,
        retry_targets=retry_targets,
        references_approved=bool(approvals.get("referencesApprovedAt")),
        script_approved=bool(approvals.get("scriptApprovedAt")),
    ):
        log(
            "Pipeline",
            "Routing phase 5 request through phase 4 because references are not downstream-ready",
            project_id=project_id,
            requested_job_name=job_name,
            requested_target_phase=target_phase,
        )
        job_name = "reference_build"
        phases = [4]
        target_phase = 4
        display_name = "Entity Reference Rendering"
        running_message = None
        completion_message = None
        prelaunch = None
        prelaunch_message = None
    # A normal Story Atom operation whose package family does not exist yet
    # cannot know which revision its first paid media plan will consume. Its
    # gate voucher and wallet hold may stay unbound through that first
    # authoring claim. An existing/current package family makes this a rerun:
    # voucher and hold remain bound to input A, and an A -> B mutation requires
    # explicit reapproval rather than silently financing new authored work.
    _deferred_candidate = bool(
        not revision_payload.get("ms_director") and resolved_authoring_revision
        and expected_authoring_revision is None
        and not retry_targets
        and job_name in {"frame_generation", "video_generation"}
    )
    _deferred_authoring_spend_binding = False
    if _deferred_candidate:
        try:
            _deferred_authoring_spend_binding = (
                _job_allows_deferred_authoring_spend(project_dir, job_name)
            )
        except Exception as exc:  # noqa: BLE001 - bind the inherited worker revision
            # A drifted web-pod handoff is not "no authority". Script approval
            # already inherited the worker-stamped fingerprint; failing closed
            # here blocked frame_generation after frames were priced (live
            # 2026-08-18 e2e verify 0818). Bind that revision and let the
            # worker verify after hydrate.
            logging.getLogger("Pipeline").warning(
                "deferred_authoring_spend_authority_unreadable project=%s job=%s error=%s",
                project_id,
                job_name,
                type(exc).__name__,
            )
            _deferred_authoring_spend_binding = False
    revision_payload.update(
        {
            "authoringSpendBinding": (
                "deferred" if _deferred_authoring_spend_binding else "bound"
            ),
            "authoring_spend_binding": (
                "deferred" if _deferred_authoring_spend_binding else "bound"
            ),
            "economy_hold_authoring_revision": (
                None
                if _deferred_authoring_spend_binding
                else resolved_authoring_revision or None
            ),
            "economyHoldAuthoringRevision": (
                None
                if _deferred_authoring_spend_binding
                else resolved_authoring_revision or None
            ),
        }
    )
    prelaunch_completed = False
    # Owner attribution captured once at the top of the spawn so every
    # update_pipeline_job call below stamps the same identity. Reads
    # from the per-request contextvar bound by ui_route_audit_middleware
    # — which itself sources from the gateway's forwarded
    # X-Morpheuswire-User-Id/Email headers. Without this, every job lands
    # with owner_user_id=null, breaking RLS, multi-tenant isolation, and
    # any per-user worker routing.
    _owner_ctx = current_request_user_ctx()
    _owner_user_id = _owner_ctx.get("id") or None
    _owner_email = _owner_ctx.get("email") or None
    if _queue_execution_enabled() and job_name not in {"atom_outline", "production_stop"}:
        from web.checkpoint_authority import read_authority
        if approval_authority is None:
            # Recovery/catch-up can consume an existing durable grant. It may
            # never manufacture one from cached timestamps or graph facts.
            authority = await read_authority(
                get_projects_persistence(supabase_http_client), project_id,
                str(_owner_user_id or ""),
            )
            entry = (authority.get("admissions") or {}).get(job_name) or {}
            if entry.get("state") in {"pending", "admitted"}:
                approval_authority = entry.get("admission")
        if approval_authority is None:
            raise HTTPException(409, detail={
                "error": "checkpoint_reconciliation_needed",
                "message": "This operation has no current reviewed approval. Refresh and reconcile its review.",
            })
        revision_payload["approval_authority"] = approval_authority
        queued_persistence = get_pipeline_jobs_persistence(supabase_http_client)
        existing_bound = await queued_persistence.get_pipeline_job(project_id, job_name)
        if isinstance(existing_bound, dict):
            existing_admission = (existing_bound.get("payload") or {}).get("approval_authority") or {}
            if (existing_admission.get("command_id") == approval_authority.get("command_id")
                    and existing_bound.get("status") in {"queued", "running", "complete"}
                    and not existing_bound.get("cancel_requested")):
                # Same approved intent is recovery of the existing job. Return
                # before pricing/reservations; never reset purchased outputs.
                return {
                    "id": existing_bound["id"], "name": job_name,
                    "status": existing_bound["status"],
                    "progress": existing_bound.get("progress") or 0,
                    "message": existing_bound.get("message") or "Approved operation already admitted",
                    "activePhase": existing_bound.get("active_phase") or target_phase,
                    "targetPhase": existing_bound.get("target_phase") or target_phase,
                    "idempotentReplay": True,
                }
            if existing_bound.get("status") == "running" and existing_bound.get("cancel_requested"):
                raise HTTPException(409, detail={
                    "error": "job_cancel_in_progress",
                    "message": "The previous operation is stopping. Retry this command after it finishes.",
                })
            if existing_bound.get("status") == "paused":
                try:
                    # A paused row with an already-admitted outbox entry is
                    # frozen even when this is an exact command replay. Check
                    # before restoring any paid grant so the durable SQL
                    # transition can return a controlled reconciliation result.
                    admitted = await queued_persistence.select_rows(
                        "morpheuswire_checkpoint_dispatch_outbox", filters={
                            "project_id": f"eq.{project_id}",
                            "job_id": f"eq.{existing_bound['id']}",
                            "state": "eq.admitted", "limit": "1",
                        }, columns="command_id",
                    )
                except Exception as exc:
                    from web.checkpoint_authority import checkpoint_problem
                    raise checkpoint_problem(exc) from exc
                if admitted:
                    raise HTTPException(409, detail={
                        "error": "checkpoint_dispatch_pending",
                        "message": "Approval is recorded. Reconcile the previous paused operation before continuing, then retry the same command.",
                    })

    # Queue-state guards run BEFORE the quota and credit gates below, and they
    # have to stay there.
    #
    # Queue-state answers belong before the credit doorway. The doorway no
    # longer moves wallet credits; completed usage rows debit after work lands.
    _queue_persistence: Any = None
    _existing_persisted: dict[str, Any] | None = None
    _existing_payload: dict[str, Any] = {}
    if _queue_execution_enabled():
        _queue_persistence = get_pipeline_jobs_persistence(supabase_http_client)
        if _queue_persistence is None:
            raise RuntimeError("Supabase persistence is required for queue execution mode.")

        _existing_rows = await _active_queue_jobs(project_id)
        if _existing_rows is None:
            # `_active_queue_jobs` answers None on a Supabase read error.
            # Iterating it raised TypeError -> 500, and previously did so with
            # the hold already placed. Refuse cleanly instead: not knowing the
            # queue state is not the same as knowing it is empty.
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "queue_state_unavailable",
                    "job_key": job_name,
                    "project_id": project_id,
                    "message": "Cannot read the job queue right now. Retry shortly.",
                },
            )

        _existing_active = next(
            (row for row in _existing_rows if str(row.get("job_key") or "") == job_name
             and not (approval_authority is not None and row.get("status") == "queued"
                      and row.get("cancel_requested"))),
            None,
        )
        if _existing_active is not None:
            _raise_media_style_target_conflict(_existing_active)
            return {
                "id": str(_existing_active.get("job_key") or job_name),
                "name": display_name or _default_job_name(job_name, target_phase),
                "status": str(_existing_active.get("status") or "queued"),
                "progress": int(_existing_active.get("progress") or 0),
                "message": str(_existing_active.get("message") or ""),
                "phaseNumbers": phases,
                "activePhase": int(_existing_active.get("active_phase") or 0),
                "targetPhase": int(_existing_active.get("target_phase") or target_phase),
                "startedAt": str(
                    _existing_active.get("started_at")
                    or _existing_active.get("created_at")
                    or started_at.isoformat()
                ),
            }

        _get_pipeline_job = getattr(_queue_persistence, "get_pipeline_job", None)
        _existing_persisted = (
            await _get_pipeline_job(project_id, job_name)
            if _get_pipeline_job is not None
            else None
        )
        _existing_payload = (
            _existing_persisted.get("payload")
            if isinstance(_existing_persisted, dict)
            and isinstance(_existing_persisted.get("payload"), dict)
            else {}
        )
        if _existing_persisted is not None:
            _existing_status = str(_existing_persisted.get("status") or "").strip().lower()
            if _existing_status == "cancel_requested":
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "job_cancel_in_progress",
                        "job_key": job_name,
                        "project_id": project_id,
                        "status": _existing_status,
                        "message": (
                            f"Worker '{job_name}' is stopping. Wait for the cancel to "
                            f"finalize, then retry. If it stays stuck, POST "
                            f"/api/projects/{project_id}/workers/{job_name}/clear-failure."
                        ),
                    },
                )
            if _existing_payload.get("dead_lettered"):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "job_dead_lettered",
                        "job_key": job_name,
                        "project_id": project_id,
                        "message": (
                            f"Worker '{job_name}' is dead-lettered. "
                            f"POST /api/projects/{project_id}/workers/{job_name}/clear-failure "
                            "to clear the failure before re-queuing."
                        ),
                        "failure_cause": str(_existing_payload.get("failure_cause") or ""),
                        "attempt_count": int(_existing_payload.get("attempt_count") or 0),
                        "dead_lettered_at": str(_existing_payload.get("dead_lettered_at") or ""),
                    },
                )

    if _queue_execution_enabled() and approval_authority is not None:
        # Every queue entrance, including cold-pod catch-up and exact command
        # replay, establishes the same idempotent paid grant before admission.
        # A receipt can survive a crash between command commit and this step.
        from pipeline.media.items import paid_stage_scopes_for_job
        for paid_stage, paid_only in paid_stage_scopes_for_job(
            PROJECT_DIR, job_name, only=retry_targets or None,
        ):
            await _authorize_paid_stage_spend(
                PROJECT_DIR, paid_stage,
                gate_name=str(approval_authority["required_gate"]), only=paid_only,
                defer_authoring_binding=True, approval_authority=approval_authority,
            )

    # Admin Console quota gate: refuse to spawn a phase job if the owning
    # team is already over its monthly jobs / tokens / cost ceiling. The
    # guard returns allowed=True for un-teamed projects, disabled Supabase
    # environments, and enterprise (null-limit) tiers — so this is safe
    # to keep hot on every queue insert.
    try:
        from core.quotas import check_team_quota, resolve_team_id_for_project

        team_id = await resolve_team_id_for_project(project_id)
        decision = await check_team_quota(
            team_id,
            expected_additional_jobs=1,
        )
        if not decision.allowed:
            # Evented for the same reason as the wallet block below: catch-up
            # absorbs this 402 so it cannot break /workers, which leaves the
            # events feed as the only place the stall is explained.
            log_event(
                logging.getLogger("TierGuard"),
                logging.ERROR,
                "pipeline_job_blocked_team_quota",
                project_id=project_id,
                job_key=job_name,
                target_phase=target_phase,
                reason=decision.reason,
                message=(
                    f"{display_name or _default_job_name(job_name, target_phase)} is blocked: "
                    f"the team quota is exhausted ({decision.reason})."
                ),
            )
            raise HTTPException(
                status_code=402,
                detail={
                    "error": "team_quota_exceeded",
                    "reason": decision.reason,
                    "quota": decision.as_dict(),
                },
            )
    except HTTPException:
        raise
    except Exception as _tg_exc:  # pragma: no cover - best-effort
        log("TierGuard", f"quota_check_failed: {_tg_exc}", project_id=project_id)

    _restyle_spend_plans: tuple[Any, ...] = ()
    if job_name == "media_restyle":
        if not resolved_authoring_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "authoring_revision_unavailable",
                    "project_id": project_id,
                    "job_key": job_name,
                    "message": (
                        "Media restyle requires a stable authored revision; "
                        "no authorization, hold, or provider work was started."
                    ),
                },
            )
        _restyle_spend_plans = await _authorize_media_restyle_job_spend(
            project_dir,
            expected_authoring_revision=resolved_authoring_revision,
            target_media_style=normalized_target_media_style or None,
        )

    # Economy credit gate: solvency doorway only. Completed usage charges later.
    _economy_hold_id: str | None = None
    # Frame/Video Director work is postpaid per completed operation. It must
    # not reserve the whole bundle before the first provider call; the worker
    # charges each settled usage job incrementally after durable completion.
    _director_postpaid = bool(revision_payload.get("ms_director"))
    _prelaunch_only_unbilled = job_name == "media_style_change"
    # A first frame/video claim with no package family is authoring-only.  The
    # bridge exits before any media provider call, the worker persists the new
    # package revision, and the media-only requeue takes an exact hold from
    # that package.  Taking a media hold here prices the graph-floor ceiling
    # (for video, one worst-case clip per frame) and can reject a solvent
    # project before Story Atom has authored the real cut.  No hold is safer:
    # the transition handler is already fail-closed and cannot launch paid
    # media until the exact post-authoring plan is authorized and held.
    _authoring_only_claim_without_media_hold = (
        _sidecar_queue_jobs.is_authoring_only_deferred_claim(
            job_name,
            deferred_authoring_spend_binding=_deferred_authoring_spend_binding,
        )
    )
    if _prelaunch_only_unbilled or _authoring_only_claim_without_media_hold:
        log_event(
            logging.getLogger('EconomyGate'),
            logging.INFO,
            (
                'media_style_change_prelaunch_unbilled'
                if _prelaunch_only_unbilled
                else 'deferred_authoring_claim_without_media_hold'
            ),
            project_id=project_id,
            job_key=job_name,
            target_phase=target_phase,
        )
    if not _prelaunch_only_unbilled and not _authoring_only_claim_without_media_hold and not _director_postpaid:
        try:
            from core.economy import (
                economy_preflight_gate,
                job_preflight_cost_for_phases,
            )
            from pipeline.ensemble.spend import SpendAuthorizationError

            if _owner_user_id:
                _phase_estimate, _min_hold_credits = job_preflight_cost_for_phases(
                    job_name, phases
                )
                _media_estimate = 0.0
                _priced_from_storyatom = False
                _storyatom_active = False
                if revision_payload.get("ms_director"):
                    from pipeline.production.budget import ProductionBudget
                    director_bundle = get_persistence_bundle(http_client)
                    if director_bundle is None:
                        raise RuntimeError("Director budget persistence unavailable")
                    budget = await ProductionBudget(director_bundle.client).snapshot(project_id=project_id,
                        user_id=_owner_user_id, run_id=revision_payload["ms_director"]["run_id"])
                    if budget["state"] != "authorized":
                        raise HTTPException(409, "Production budget requires owner or billing review")
                    _media_estimate = max(0, int(budget["plan"]["authorized_micro_usd"])
                        - int(budget["committed_micro_usd"]) - int(budget["held_micro_usd"])) / 1_000_000
                    _phase_estimate = 0.0
                    _priced_from_storyatom = True
                    _storyatom_active = True
                elif _restyle_spend_plans:
                    _media_estimate = (
                        _sidecar_queue_jobs.combined_spend_plan_ceiling_usd(
                            _restyle_spend_plans
                        )
                    )
                    _priced_from_storyatom = True
                    _storyatom_active = True
                if not revision_payload.get("ms_director") and job_name in {"reference_build", "frame_generation", "video_generation"}:
                    # Price the job's ceiling off Story Atom, which authored the
                    # work. It is the only basis for money: there is no second
                    # graph to price from, so an unreadable one is a 409, never a
                    # cheaper estimate.
                    try:
                        from pipeline.media.items import job_ceiling_usd
                        from pipeline.storyatom.graph_handle import open_story_atom_graph

                        _sa = open_story_atom_graph(project_dir)
                        if _sa.ready:
                            _storyatom_active = True
                            _ceiling = job_ceiling_usd(
                                _sa,
                                project_dir,
                                job_name,
                                only=retry_targets or None,
                            )
                            if _ceiling is None:
                                raise SpendAuthorizationError(
                                    f"{job_name} has no payable Story Atom items"
                                )
                            _media_estimate = _ceiling
                            _priced_from_storyatom = True
                    except SpendAuthorizationError as exc:
                        payload = getattr(exc, "payload", None)
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                payload
                                if isinstance(payload, dict) and payload
                                else f"Cannot price the complete {job_name} plan: {exc}"
                            ),
                        ) from exc
                    except Exception as exc:  # noqa: BLE001 - active projects fail closed
                        from pipeline.storyatom.packages import pricing_failure_detail

                        logging.getLogger("SpendGate").warning(
                            "storyatom_job_ceiling_failed project=%s job=%s error=%s",
                            project_id,
                            job_name,
                            type(exc).__name__,
                            exc_info=True,
                        )
                        if _storyatom_active:
                            payload = pricing_failure_detail(job_name, exc)
                            raise HTTPException(
                                status_code=409,
                                detail=payload,
                            ) from exc
                if not _priced_from_storyatom and job_name in {
                    "reference_build",
                    "frame_generation",
                    "video_generation",
                }:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Cannot price the complete {job_name} plan: "
                            "the Story Atom graph is not readable"
                        ),
                    )
                _job_ceiling = max(_phase_estimate, _media_estimate)
                _econ_result = await economy_preflight_gate(
                    _owner_user_id,
                    f"{project_id}:{job_name}",
                    estimated_base_cost_usd=_job_ceiling,
                    project_profile=None,
                    min_hold_credits=_min_hold_credits,
                    authoring_revision=(
                        None
                        if _deferred_authoring_spend_binding
                        else resolved_authoring_revision or None
                    ),
                )
                if not _econ_result.allowed:
                    _econ_detail = _econ_result.as_dict()
                    _econ_reason = str(_econ_result.reason or "").strip()
                    # Only a balance refusal is a credits problem. The preflight also
                    # denies with `hold_failed`, a persistence fault -- telling that
                    # user to top up sends them to buy credits they already have.
                    _is_credits = _econ_reason == "insufficient_credits"
                    if _is_credits:
                        # Shortfall against what the gate ACTUALLY requires -- the
                        # buffered, floored hold -- not the raw estimate. Quoting the
                        # estimate told a blocked user to top up less than the gate
                        # demands, so their next attempt blocked again at the step.
                        _required = int(
                            _econ_detail.get("required_hold_credits")
                            or 1
                        )
                        _short_credits = max(
                            0, _required - int(_econ_detail.get("balance_credits") or 0)
                        )
                        _error_key = "insufficient_credits"
                        _event_name = "pipeline_job_blocked_insufficient_credits"
                        _message = (
                            f"{display_name or _default_job_name(job_name, target_phase)} needs "
                            f"{_required} credit to start but the wallet holds "
                            f"{_econ_detail.get('balance_credits')}. "
                            f"Top up {_short_credits} more to continue."
                        )
                    else:
                        _required = 0
                        _short_credits = 0
                        _error_key = "economy_preflight_blocked"
                        _event_name = "pipeline_job_blocked_economy_preflight"
                        _message = (
                            f"{display_name or _default_job_name(job_name, target_phase)} could not "
                            f"start: the credit preflight failed ({_econ_reason or 'unknown'}). "
                            "This is not a balance problem; retry shortly."
                        )
                    # Persist the block BEFORE raising. The 402 below only reaches a
                    # user when a request is waiting on it; the automatic catch-up
                    # path (`_ensure_pipeline_catchup`) has no caller, and no job row
                    # is created either way -- so without this the project just stops
                    # advancing with nothing in the workers panel to explain why.
                    # ERROR so core.logging persists it to morpheuswire_pipeline_events,
                    # which the Studio already reads through /api/projects/{id}/events.
                    log_event(
                        logging.getLogger("EconomyGate"),
                        logging.ERROR,
                        _event_name,
                        project_id=project_id,
                        job_key=requested_job_name,
                        effective_job_key=job_name,
                        target_phase=target_phase,
                        reason=_econ_reason,
                        balance_credits=int(_econ_detail.get("balance_credits") or 0),
                        estimated_cost_credits=int(_econ_detail.get("estimated_cost_credits") or 0),
                        required_hold_credits=_required,
                        short_credits=_short_credits,
                        message=_message,
                    )
                    raise HTTPException(
                        status_code=402,
                        detail={
                            "error": _error_key,
                            "reason": _econ_result.reason,
                            "shortCredits": _short_credits,
                            "message": _message,
                            "displayMessage": _message,
                            "economy": _econ_detail,
                        },
                    )
                _economy_hold_id = _econ_result.hold_id
        except HTTPException:
            raise
        except Exception as _econ_exc:
            # NOT best-effort. A wallet read that raises must not queue paid
            # work as if the doorway passed. Completed usage still charges
            # later, but a start with an unreadable wallet hides the 402.
            #
            # Refuse instead, and persist the refusal at ERROR so it reaches
            # morpheuswire_pipeline_events and the Studio, the way every other
            # block on this path does.
            log_event(
                logging.getLogger("EconomyGate"),
                logging.ERROR,
                "pipeline_job_blocked_economy_preflight_error",
                project_id=project_id,
                job_key=requested_job_name,
                effective_job_key=job_name,
                target_phase=target_phase,
                error=f"{type(_econ_exc).__name__}: {_econ_exc}"[:300],
                message=(
                    f"{display_name or _default_job_name(job_name, target_phase)} could not start: "
                    "the credit preflight could not be completed. No work was charged or queued."
                ),
            )
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "economy_preflight_unavailable",
                    "job_key": job_name,
                    "project_id": project_id,
                    "message": (
                        "Cannot verify credits right now, so nothing was started. Retry shortly."
                    ),
                },
            ) from _econ_exc

    if _queue_execution_enabled():
        persistence = get_pipeline_jobs_persistence(supabase_http_client)
        if persistence is None:
            await _release_unattached_spawn_hold(
                _economy_hold_id,
                project_id=project_id,
                job_name=job_name,
                expected_authoring_revision=(
                    None
                    if _deferred_authoring_spend_binding
                    else resolved_authoring_revision or None
                ),
            )
            raise RuntimeError("Supabase persistence is required for queue execution mode.")

        existing_rows = await _active_queue_jobs(project_id)
        if existing_rows is None:
            await _release_unattached_spawn_hold(
                _economy_hold_id,
                project_id=project_id,
                job_name=job_name,
                expected_authoring_revision=(
                    None
                    if _deferred_authoring_spend_binding
                    else resolved_authoring_revision or None
                ),
            )
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "queue_state_unavailable",
                    "job_key": job_name,
                    "project_id": project_id,
                    "message": "Cannot recheck the job queue right now. Retry shortly.",
                },
            )
        existing = next(
            (row for row in existing_rows if str(row.get("job_key") or "") == job_name),
            None,
        )
        if existing is not None:
            await _release_unattached_spawn_hold(
                _economy_hold_id,
                project_id=project_id,
                job_name=job_name,
                expected_authoring_revision=(
                    None
                    if _deferred_authoring_spend_binding
                    else resolved_authoring_revision or None
                ),
            )
            _raise_media_style_target_conflict(existing)
            return {
                "id": str(existing.get("job_key") or job_name),
                "name": display_name or _default_job_name(job_name, target_phase),
                "status": str(existing.get("status") or "queued"),
                "progress": int(existing.get("progress") or 0),
                "message": str(existing.get("message") or ""),
                "phaseNumbers": phases,
                "activePhase": int(existing.get("active_phase") or 0),
                "targetPhase": int(existing.get("target_phase") or target_phase),
                "startedAt": str(existing.get("started_at") or existing.get("created_at") or started_at.isoformat()),
            }

        # Phase-3 loop fix (2026-04-24): refuse to re-queue a dead-lettered
        # row without an explicit `POST /workers/{id}/clear-failure` first.
        # Otherwise, the operational cycle was: catch-up + retry endpoints
        # flipped `status='error'` → `status='queued'` via the upsert in
        # update_pipeline_job but left `attempt_count=5` and
        # `payload.dead_lettered=true` intact. The claim RPC happily picked
        # the queued row, bumped attempt_count to 6, and the worker's
        # reclaim policy dead-lettered it instantly without running the
        # pipeline. Three dead-letter events inside 13 minutes on
        # `interknotted_*` at 08:59 / 09:07 / 09:11 UTC on 2026-04-24 were
        # the live symptom. Force the operator through clear-failure so
        # attempt_count gets reset atomically alongside the status flip.
        get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
        existing_persisted = (
            await get_pipeline_job(project_id, job_name)
            if get_pipeline_job is not None
            else None
        )
        existing_payload = (
            existing_persisted.get("payload")
            if isinstance(existing_persisted, dict)
            and isinstance(existing_persisted.get("payload"), dict)
            else {}
        )
        if existing_persisted is not None:
            existing_status = str(existing_persisted.get("status") or "").strip().lower()
            # Never queue over a cancel the owning worker has not yet observed.
            # This write sets status='queued' + cancel_requested=False, so it
            # silently retracts the user's Stop: the worker's next poll reads a
            # row it no longer owns, aborts via the ownership-lost path without
            # finalizing, and the freshly queued row is claimed and run from the
            # top. To the user, Stop restarted the phase.
            #
            # The catch-up scheduler no longer reaches here for a paused job,
            # but /retry, the internal generation routes and any future caller
            # share this function, so the invariant belongs at the write.
            # Recovery for a genuinely wedged cancel (worker died mid-drain) is
            # /clear-failure, which applies the same worker-liveness test the
            # worker-side sweeper does.
            if existing_status == "cancel_requested":
                await _release_unattached_spawn_hold(
                    _economy_hold_id,
                    project_id=project_id,
                    job_name=job_name,
                    expected_authoring_revision=(
                        None
                        if _deferred_authoring_spend_binding
                        else resolved_authoring_revision or None
                    ),
                )
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "job_cancel_in_progress",
                        "job_key": job_name,
                        "project_id": project_id,
                        "status": existing_status,
                        "message": (
                            f"Worker '{job_name}' is stopping. Wait for the cancel to "
                            f"finalize, then retry. If it stays stuck, POST "
                            f"/api/projects/{project_id}/workers/{job_name}/clear-failure."
                        ),
                    },
                )
            if existing_payload.get("dead_lettered"):
                await _release_unattached_spawn_hold(
                    _economy_hold_id,
                    project_id=project_id,
                    job_name=job_name,
                    expected_authoring_revision=(
                        None
                        if _deferred_authoring_spend_binding
                        else resolved_authoring_revision or None
                    ),
                )
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "job_dead_lettered",
                        "job_key": job_name,
                        "project_id": project_id,
                        "message": (
                            f"Worker '{job_name}' is dead-lettered. "
                            f"POST /api/projects/{project_id}/workers/{job_name}/clear-failure "
                            "to clear the failure before re-queuing."
                        ),
                        "failure_cause": str(existing_payload.get("failure_cause") or ""),
                        "attempt_count": int(existing_payload.get("attempt_count") or 0),
                        "dead_lettered_at": str(existing_payload.get("dead_lettered_at") or ""),
                    },
                )
        requested_force_phase6_regeneration = bool(force_phase6_regeneration)
        force_phase6_regeneration = bool(
            target_phase == 6
            and (
                requested_force_phase6_regeneration
                or 6 in set(dirty_pipeline_phases(project_dir))
                or str((existing_persisted or {}).get("status") or "").strip().lower()
                in {"error", "cancel_requested"}
                or bool(existing_payload.get("cancelRequested") or existing_payload.get("cancel_requested"))
            )
        )

        dirty_preproduction_phase = _dirty_preproduction_start_phase(target_phase)
        if dirty_preproduction_phase is not None:
            rewind_manifest_phases(
                project_dir,
                dirty_preproduction_phase,
                "preproduction_resume_requested",
                source=job_name,
            )

        active_phase, progress, progress_message = _job_progress_details(target_phase)
        job = {
            "id": job_name,
            "projectId": project_id,
            "name": display_name or _default_job_name(job_name, target_phase),
            "status": "queued",
            "progress": progress,
            "message": running_message or progress_message,
            "phaseNumbers": phases,
            "activePhase": active_phase,
            "targetPhase": target_phase,
            "startedAt": started_at.isoformat(),
            "expectedAuthoringRevision": resolved_authoring_revision or None,
            "retryScopeRevision": resolved_retry_revision or None,
        }

        dispatch_correlation_id = current_correlation_id()
        if prelaunch is not None:
            job["progress"] = max(int(job.get("progress") or 0), 10)
            job["message"] = prelaunch_message or f"Preparing {job['name'].lower()}..."
            queue_message = str(job["message"])
            # Repair deadline for a background task lost to sidecar restart.
            # The claim RPC independently excludes prelaunchPending rows, so
            # expiry never makes the job executable without its mutations; the
            # worker's durable orphan repair turns it into an explicit retry.
            hold_until = (
                datetime.now(timezone.utc)
                + timedelta(seconds=_PRELAUNCH_LOST_TASK_FALLBACK_SECONDS)
            ).isoformat()
            await persistence.update_pipeline_job(
                project_id=project_id,
                job_key=job_name,
                status="queued",
                progress=int(job.get("progress") or 0),
                message=queue_message,
                active_phase=int(job.get("activePhase") or active_phase),
                target_phase=target_phase,
                cancel_requested=False,
                payload={
                    "phaseNumbers": phases,
                    **retry_payload,
                    **revision_payload,
                    "cancelRequested": False,
                    "correlation_id": dispatch_correlation_id,
                    "skeletonOnly": bool(skeleton_only),
                    "forcePhase6Regeneration": force_phase6_regeneration,
                    "prelaunchPending": True,
                    "prelaunch_pending": True,
                    # Claim-RPC filter (migration
                    # 20260429030000_claim_rpc_worker_origin_filter.sql):
                    # stamp origin so prod workers don't drain local-dev
                    # queue rows (and vice versa).
                    "worker_origin": _resolve_worker_origin(),
                    "dispatch_revision": _service_build_revision(),
                    "dispatch_revision_pin_released": not pin_dispatch_revision,
                    "economy_hold_id": _economy_hold_id,
                },
                payload_drop_keys=retry_payload_drop_keys,
                worker_name="",
                owner_user_id=_owner_user_id,
                owner_email=_owner_email,
                attempt_count=0,
                next_eligible_at=hold_until,
                expected_authoring_revision=resolved_authoring_revision or None,
                retry_scope_revision=resolved_retry_revision or None,
            )
            job["correlationId"] = dispatch_correlation_id

            async def _run_queue_prelaunch() -> None:
                prelaunch_fence: dict[str, Any] | None = None
                prelaunch_heartbeat_task: asyncio.Task[Any] | None = None
                prelaunch_work_task: asyncio.Task[Any] | None = None
                prelaunch_published = False
                _publish_prelaunch_transition: Any = None
                try:
                    acquire_fence = getattr(
                        persistence, "acquire_project_prelaunch_fence", None
                    )
                    if not callable(acquire_fence):
                        raise RuntimeError(
                            "project execution fence is unavailable for queued prelaunch"
                        )
                    # A different operation may already own the project. Keep
                    # this row queued and retry the durable acquisition; never
                    # run review/entity mutations under a timestamp-only hold.
                    while prelaunch_fence is None:
                        current_row = await persistence.get_pipeline_job(
                            project_id, job_name
                        )
                        if not isinstance(current_row, dict):
                            return
                        current_status = str(
                            current_row.get("status") or ""
                        ).strip().lower()
                        if current_status != "queued" or bool(
                            current_row.get("cancel_requested")
                        ):
                            return
                        prelaunch_fence = await acquire_fence(
                            project_id,
                            job_name,
                            owner_name=(
                                f"{_resolve_worker_origin()}:{_service_build_revision()}"
                            ),
                            ttl_seconds=_PRELAUNCH_HOLD_SECONDS,
                        )
                        if prelaunch_fence is None:
                            await asyncio.sleep(2)

                    heartbeat_fence = getattr(
                        persistence, "heartbeat_project_prelaunch_fence", None
                    )
                    if not callable(heartbeat_fence):
                        raise RuntimeError(
                            "prelaunch_fence_ownership_lost: heartbeat RPC unavailable"
                        )
                    lease_token = str(
                        prelaunch_fence.get("lease_token") or ""
                    )
                    fence_version = int(
                        prelaunch_fence.get("fence_version") or 0
                    )
                    transition_prelaunch = getattr(
                        persistence, "transition_project_prelaunch_if_owned", None
                    )
                    if not callable(transition_prelaunch):
                        raise RuntimeError(
                            "prelaunch_fence_ownership_lost: transition RPC unavailable"
                        )

                    async def _publish_prelaunch_transition(
                        *,
                        status: str,
                        progress: int,
                        message: str,
                        payload: dict[str, Any],
                        next_eligible_at: str | None,
                    ) -> None:
                        nonlocal prelaunch_published
                        transitioned = await transition_prelaunch(
                            project_id,
                            job_name,
                            lease_token=lease_token,
                            fence_version=fence_version,
                            status=status,
                            progress=progress,
                            message=message,
                            active_phase=int(job.get("activePhase") or active_phase),
                            target_phase=target_phase,
                            cancel_requested=False,
                            payload=payload,
                            attempt_count=0,
                            next_eligible_at=next_eligible_at,
                            expected_authoring_revision=(
                                resolved_authoring_revision or None
                            ),
                            retry_scope_revision=resolved_retry_revision or None,
                        )
                        if not transitioned:
                            raise RuntimeError(
                                "prelaunch_fence_ownership_lost: conditional publication rejected"
                            )
                        prelaunch_published = True

                    async def _prelaunch_fence_watch() -> None:
                        while True:
                            await asyncio.sleep(
                                max(2.0, min(10.0, _PRELAUNCH_HOLD_SECONDS / 6))
                            )
                            renewed = await heartbeat_fence(
                                project_id,
                                job_name,
                                lease_token=lease_token,
                                fence_version=fence_version,
                                ttl_seconds=_PRELAUNCH_HOLD_SECONDS,
                            )
                            if not renewed:
                                raise RuntimeError(
                                    "prelaunch_fence_ownership_lost: lease renewal rejected"
                                )

                    async def _prelaunch_sync_heartbeat(
                        _snapshot: dict[str, int],
                    ) -> None:
                        renewed = await heartbeat_fence(
                            project_id,
                            job_name,
                            lease_token=lease_token,
                            fence_version=fence_version,
                            ttl_seconds=_PRELAUNCH_HOLD_SECONDS,
                        )
                        if not renewed:
                            raise RuntimeError(
                                "prelaunch_fence_ownership_lost: sync renewal rejected"
                            )

                    prelaunch_heartbeat_task = asyncio.create_task(
                        _prelaunch_fence_watch()
                    )

                    prelaunch_work_task = asyncio.create_task(prelaunch(job))
                    done, _pending = await asyncio.wait(
                        {prelaunch_work_task, prelaunch_heartbeat_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if prelaunch_heartbeat_task in done:
                        prelaunch_work_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await prelaunch_work_task
                        prelaunch_heartbeat_task.result()
                    await prelaunch_work_task
                    if prelaunch_heartbeat_task.done():
                        prelaunch_heartbeat_task.result()
                    sync_result = await persistence.sync_project_tree(
                        project_dir,
                        heartbeat=_prelaunch_sync_heartbeat,
                    )
                    log(
                        "Queue",
                        "Synced project tree after queued prelaunch",
                        project_id=project_id,
                        job_name=job_name,
                        target_phase=target_phase,
                        synced=sync_result.get("synced", 0),
                        skipped=sync_result.get("skipped", 0),
                    )
                    if resolved_authoring_revision:
                        try:
                            from pipeline.storyatom.adapter import current_authoring_revision

                            post_prelaunch_revision = str(
                                current_authoring_revision(project_dir) or ""
                            ).strip()
                        except Exception:
                            post_prelaunch_revision = ""
                        if post_prelaunch_revision != resolved_authoring_revision:
                            changed_payload = {
                                "phaseNumbers": phases,
                                **retry_payload,
                                **revision_payload,
                                "cancelRequested": False,
                                "correlation_id": dispatch_correlation_id,
                                "prelaunchPending": False,
                                "prelaunch_pending": False,
                                "failure_cause": "authoring_revision_mismatch",
                                "current_authoring_revision": (
                                    post_prelaunch_revision or None
                                ),
                                "currentAuthoringRevision": (
                                    post_prelaunch_revision or None
                                ),
                                "revisionState": (
                                    "stale"
                                    if post_prelaunch_revision
                                    else "unavailable"
                                ),
                                "replanRequired": True,
                                "resolutionAction": "retry_current_revision",
                                "prelaunchRevisionChanged": True,
                                "worker_origin": _resolve_worker_origin(),
                                "dispatch_revision": _service_build_revision(),
                                "dispatch_revision_pin_released": not pin_dispatch_revision,
                                "economy_hold_id": _economy_hold_id,
                            }
                            await _publish_prelaunch_transition(
                                status="error",
                                progress=100,
                                message=(
                                    "Review updates changed the authored revision; "
                                    "retry to replan spend against the new revision."
                                ),
                                payload=changed_payload,
                                next_eligible_at=None,
                            )
                            if _economy_hold_id:
                                from core.economy_settlement import release_hold

                                released = await release_hold(
                                    _economy_hold_id,
                                    f"{project_id}:{job_name}",
                                    expected_authoring_revision=(
                                        resolved_authoring_revision or None
                                    ),
                                )
                                if not released:
                                    raise RuntimeError(
                                        "revision_changed_hold_release_failed"
                                    )
                            return
                    await _publish_prelaunch_transition(
                        status="queued",
                        progress=int(job.get("progress") or 0),
                        message=f"Queued: {running_message or progress_message}",
                        payload={
                            "phaseNumbers": phases,
                            **retry_payload,
                            **revision_payload,
                            "cancelRequested": False,
                            "correlation_id": dispatch_correlation_id,
                            "skeletonOnly": bool(skeleton_only),
                            "forcePhase6Regeneration": force_phase6_regeneration,
                            "prelaunchPending": False,
                            "prelaunch_pending": False,
                            "worker_origin": _resolve_worker_origin(),
                            "dispatch_revision": _service_build_revision(),
                            "dispatch_revision_pin_released": not pin_dispatch_revision,
                            "economy_hold_id": _economy_hold_id,
                        },
                        next_eligible_at=None,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: bare-except-ok
                    if "prelaunch_fence_ownership_lost" in str(exc):
                        log_exception(
                            LOGGER,
                            "sidecar_prelaunch_fence_ownership_lost",
                            exc,
                            project_id=project_id,
                            job_name=job_name,
                        )
                        return
                    if prelaunch_published:
                        log_exception(
                            LOGGER,
                            "sidecar_prelaunch_post_transition_failed",
                            exc,
                            project_id=project_id,
                            job_name=job_name,
                        )
                        return
                    prelaunch_detail = _sidecar_pipeline_jobs.prelaunch_failure_detail(exc)
                    if prelaunch_fence is None or not callable(
                        _publish_prelaunch_transition
                    ):
                        # Acquisition has not established write authority. The
                        # durable orphan repair owns this row after restart or
                        # repeated acquisition failure; do not publish a
                        # timestamp-only error from this task.
                        log_exception(
                            LOGGER,
                            "sidecar_prelaunch_failed_before_fence",
                            exc,
                            project_id=project_id,
                            job_name=job_name,
                        )
                        return
                    await _publish_prelaunch_transition(
                        status="error",
                        progress=100,
                        message=f"Prelaunch failed for {job['name']}: {prelaunch_detail}",
                        payload={
                            "phaseNumbers": phases,
                            **retry_payload,
                            **revision_payload,
                            "cancelRequested": False,
                            "correlation_id": dispatch_correlation_id,
                            "skeletonOnly": bool(skeleton_only),
                            "forcePhase6Regeneration": force_phase6_regeneration,
                            "prelaunchPending": False,
                            "prelaunch_pending": False,
                            "prelaunchError": prelaunch_detail,
                            "worker_origin": _resolve_worker_origin(),
                            "dispatch_revision": _service_build_revision(),
                            "dispatch_revision_pin_released": not pin_dispatch_revision,
                            "economy_hold_id": _economy_hold_id,
                        },
                        next_eligible_at=None,
                    )
                finally:
                    for owned_task in (
                        prelaunch_work_task,
                        prelaunch_heartbeat_task,
                    ):
                        if owned_task is not None and not owned_task.done():
                            owned_task.cancel()
                    await asyncio.gather(
                        *(
                            owned_task
                            for owned_task in (
                                prelaunch_work_task,
                                prelaunch_heartbeat_task,
                            )
                            if owned_task is not None
                        ),
                        return_exceptions=True,
                    )
                    if prelaunch_fence is not None:
                        release_fence = getattr(
                            persistence, "release_project_prelaunch_fence", None
                        )
                        if callable(release_fence):
                            try:
                                await release_fence(
                                    project_id,
                                    job_name,
                                    lease_token=str(
                                        prelaunch_fence.get("lease_token") or ""
                                    ),
                                    fence_version=int(
                                        prelaunch_fence.get("fence_version") or 0
                                    ),
                                )
                            except Exception as release_exc:  # noqa: BLE001
                                log_exception(
                                    LOGGER,
                                    "sidecar_prelaunch_fence_release_failed",
                                    release_exc,
                                    project_id=project_id,
                                    job_name=job_name,
                                )

            task = asyncio.create_task(_run_queue_prelaunch())
            _queue_prelaunch_tasks.add(task)
            task.add_done_callback(_queue_prelaunch_tasks.discard)
            log("Queue", "Queued pipeline job with async prelaunch", project_id=project_id, job_name=job_name, target_phase=target_phase, phases=phases)
            return job

        try:
            sync_result = await persistence.sync_project_tree(project_dir)
            log(
                "Queue",
                "Synced project tree for queued worker hydration",
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                synced=sync_result.get("synced", 0),
                skipped=sync_result.get("skipped", 0),
            )

            initial_launch = (
                job_name == "atom_outline"
                and project_id.startswith("project_")
                and (
                    existing_persisted is None
                    or str(existing_persisted.get("status") or "").strip().lower()
                    not in {"error", "failed"}
                )
            )
            launch_request_id = None
            launch_intent = None
            if initial_launch:
                if not _owner_user_id:
                    raise HTTPException(
                        status_code=401,
                        detail="Authenticated project owner is required for Story Atom launch.",
                    )
                if not callable(getattr(persistence, "create_storyatom_launch_intent", None)):
                    raise HTTPException(
                        status_code=503,
                        detail="Durable Story Atom launch storage is unavailable.",
                    )
                # One stable key identifies this project's initial outline
                # launch. Supabase snapshots the ready project and confirmed
                # assets after scaffold sync; retries reuse the same immutable
                # record and changed inputs conflict instead of replacing it.
                from persistence.pipeline_jobs import initial_storyatom_launch_request_id
                launch_request_id = initial_storyatom_launch_request_id(project_id)
                launch_intent = await persistence.create_storyatom_launch_intent(
                    project_id=project_id,
                    owner_user_id=str(_owner_user_id),
                    launch_request_id=launch_request_id,
                )
                if not isinstance(launch_intent, dict) or not launch_intent.get("id"):
                    raise HTTPException(
                        status_code=503,
                        detail="Supabase did not confirm a durable Story Atom launch intent.",
                    )
                revision_payload["storyatom_launch_intent_id"] = str(launch_intent["id"])
            elif job_name == "atom_outline" and project_id.startswith("project_"):
                existing_intent_id = (
                    existing_payload.get("storyatom_launch_intent_id")
                    or (existing_persisted or {}).get("storyatom_launch_intent_id")
                )
                if not existing_intent_id and _owner_user_id and callable(getattr(persistence, "create_storyatom_launch_intent", None)):
                    from persistence.pipeline_jobs import initial_storyatom_launch_request_id
                    launch_request_id = initial_storyatom_launch_request_id(project_id)
                    fallback_intent = await persistence.create_storyatom_launch_intent(
                        project_id=project_id,
                        owner_user_id=str(_owner_user_id),
                        launch_request_id=launch_request_id,
                    )
                    if isinstance(fallback_intent, dict) and fallback_intent.get("id"):
                        existing_intent_id = str(fallback_intent["id"])
                if existing_intent_id:
                    revision_payload["storyatom_launch_intent_id"] = str(existing_intent_id)

            queue_message = f"Queued: {running_message or progress_message}"
            # Pillar 1.3 — stamp the web->worker boundary with the
            # correlation_id bound on this request. The worker reads it off
            # the job payload in run_claimed_job() and re-binds the same ID
            # into its own ContextVar so the [cid=...] prefix carries
            # through subprocess stdout.
            # Phase-3 loop fix (2026-04-24): every fresh enqueue resets
            # attempt_count and next_eligible_at. Without this, a prior
            # failure's attempt_count/backoff timer carried into the new
            # attempt — the claim RPC would then bump attempt_count past
            # WORKER_MAX_ATTEMPTS and the reclaim policy would dead-letter
            # the job without running it. The dead_lettered guard above
            # ensures we never hit this branch for a dead-lettered row, so
            # a reset here is safe: a new enqueue is by definition a fresh
            # work item regardless of prior history on the same job_key.
            queue_payload = {
                "phaseNumbers": phases,
                **retry_payload,
                **revision_payload,
                "cancelRequested": False,
                "correlation_id": dispatch_correlation_id,
                "skeletonOnly": bool(skeleton_only),
                "forcePhase6Regeneration": force_phase6_regeneration,
                "worker_origin": _resolve_worker_origin(),
                "dispatch_revision": _service_build_revision(),
                "dispatch_revision_pin_released": not pin_dispatch_revision,
                "economy_hold_id": _economy_hold_id,
                "checkpoint_publication_contract": "v1",
            }
            queue_payload.pop("launchRecoveryBlocked", None)
            queue_payload.pop("launch_recovery_blocked", None)
            queue_payload.pop("failure_cause", None)
            queue_payload.pop("failureCause", None)
            queue_payload.pop("dead_lettered", None)
            drop_keys_on_requeue = retry_payload_drop_keys | frozenset({
                "launchRecoveryBlocked",
                "launch_recovery_blocked",
                "failure_cause",
                "failureCause",
                "dead_lettered",
                "dead_lettered_at",
                "dead_lettered_by",
            })
            if initial_launch:
                publish = getattr(persistence, "publish_initial_storyatom_job", None)
                if not callable(publish):
                    raise HTTPException(503, "Atomic Story Atom launch publication is unavailable")
                publication = await publish(
                    project_id=project_id, owner_user_id=str(_owner_user_id),
                    launch_request_id=str(launch_request_id),
                    intent_id=str(launch_intent["id"]), payload=queue_payload,
                    message=queue_message, progress=int(job.get("progress") or 0),
                    active_phase=int(job.get("activePhase") or active_phase),
                    owner_email=_owner_email or None,
                    expected_authoring_revision=resolved_authoring_revision or None,
                )
                outcome = publication.get("outcome") if isinstance(publication, dict) else None
                published_job = publication.get("job") if isinstance(publication, dict) else None
                if outcome not in {"published", "replayed", "worker_owned", "blocked"}:
                    raise HTTPException(503, "Story Atom launch publication was not confirmed")
                if outcome != "published" and _economy_hold_id:
                    await _release_unattached_spawn_hold(
                        _economy_hold_id, project_id=project_id, job_name=job_name,
                        expected_authoring_revision=resolved_authoring_revision or None,
                    )
                if outcome == "blocked" or not isinstance(published_job, dict):
                    raise HTTPException(status_code=409, detail={
                        "error": "storyatom_initial_publication_blocked",
                        "reason": publication.get("reason") or "job_unavailable",
                        "projectId": project_id,
                    })
                if outcome == "worker_owned" and published_job.get("status") == "queued":
                    raise HTTPException(status_code=409, detail={
                        "error": "storyatom_initial_publication_blocked",
                        "reason": publication.get("reason") or "worker_owned",
                        "projectId": project_id,
                    })
                # Read back the winning durable row. A lost ACK or a racing
                # worker must not appear as this request's new queued attempt.
                job.update(
                    status=str(published_job.get("status") or ""),
                    progress=int(published_job.get("progress") or 0),
                    message=str(published_job.get("message") or ""),
                    activePhase=int(published_job.get("active_phase") or 0),
                    targetPhase=int(published_job.get("target_phase") or target_phase),
                )
                winning_payload = published_job.get("payload")
                job["correlationId"] = (
                    winning_payload.get("correlation_id")
                    if isinstance(winning_payload, dict) else None
                )
                log("Queue", "Initial Story Atom command publication reconciled",
                    project_id=project_id, outcome=outcome, status=job["status"])
                return job
            await persistence.update_pipeline_job(
                project_id=project_id, job_key=job_name, status="queued",
                progress=int(job.get("progress") or 0), message=queue_message,
                active_phase=int(job.get("activePhase") or active_phase),
                target_phase=target_phase, cancel_requested=False,
                payload=queue_payload, payload_drop_keys=drop_keys_on_requeue,
                worker_name="", attempt_count=0, next_eligible_at=None,
                expected_authoring_revision=resolved_authoring_revision or None,
                retry_scope_revision=resolved_retry_revision or None,
            )
            # Track the correlation_id on the in-memory job row so subsequent
            # _sync_job_state_to_supabase writes keep the same trace ID.
            job["correlationId"] = dispatch_correlation_id
            log("Queue", "Queued pipeline job", project_id=project_id, job_name=job_name, target_phase=target_phase, phases=phases)
            job["message"] = queue_message
            return job
        except HTTPException:
            raise
        except Exception as exc:
            log_exception_with_context(
                "Queue",
                "queue_enqueue_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                fallback="disabled",
            )
            # Surface the underlying exception's class + message in the 503
            # detail. Without this the user sees a generic "fix Supabase
            # Storage/queue connectivity and retry" toast even when the real
            # cause is a local data-shape bug (the live ValueError on
            # `.gitkeep` uploads, 2026-04-28, looked like a Supabase outage
            # in the UI). The frontend's `fetchApi` already extracts
            # `detail.message` and surfaces it via `error.message`, which the
            # OnboardingWizard / Navigation / toast.error consumers display
            # verbatim — so enriching the message is enough to flow the real
            # diagnostic all the way to the browser.
            error_type = type(exc).__name__
            error_text = str(exc)[:300] or error_type
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "queue_enqueue_failed",
                    "errorType": error_type,
                    "errorMessage": error_text,
                    "message": (
                        f"Pipeline queue handoff failed ({error_type}): {error_text}. "
                        "If the underlying error mentions Supabase or Storage, "
                        "check connectivity and retry; otherwise it's a server-side "
                        "bug — capture the project_id and check pipeline_events."
                    ),
                    "jobKey": job_name,
                    "targetPhase": target_phase,
                },
            ) from exc

    existing = ui_pipeline_jobs.get(job_name)
    if existing and existing.get("status") == "running" and (
        existing.get("process") is None or existing["process"].returncode is None
    ):
        return existing

    if job_name == "atom_outline" and project_id.startswith("project_"):
        raise HTTPException(
            status_code=503,
            detail="Durable Story Atom launch storage is required for this project.",
        )

    # Explicit local execution mode only. Queue mode returns above or raises
    # on handoff failure; it must never fall through to this subprocess path.
    # Persistence is still used opportunistically so manual local runs can sync
    # artifacts, but production/parity runs should use queue mode instead.
    persistence = (
        get_assets_persistence(supabase_http_client)
        if not LOCAL_PIPELINE_EXECUTION or LOCAL_PIPELINE_SYNC_TO_SUPABASE
        else None
    )

    dirty_preproduction_phase = _dirty_preproduction_start_phase(target_phase)
    if dirty_preproduction_phase is not None:
        rewind_manifest_phases(
            PROJECT_DIR,
            dirty_preproduction_phase,
            "preproduction_resume_requested",
            source=job_name,
        )

    active_phase, progress, progress_message = _job_progress_details(target_phase)

    job = {
        "id": job_name,
        "projectId": project_id,
        "name": display_name or _default_job_name(job_name, target_phase),
        "status": "running",
        "progress": progress,
        "message": running_message or progress_message,
        "process": None,
        "task": None,
        "cancelRequested": False,
        "phaseNumbers": phases,
        "activePhase": active_phase,
        "targetPhase": target_phase,
        "startedAt": started_at.isoformat(),
    }
    ui_pipeline_jobs[job_name] = job
    _schedule_job_sync(job)

    async def _watch() -> None:
        cmd: list[str] | None = None
        try:
            if prelaunch is not None and not prelaunch_completed:
                job["progress"] = max(int(job.get("progress") or 0), 10)
                job["message"] = prelaunch_message or f"Preparing {job['name'].lower()}..."
                await prelaunch(job)

            # Sync project tree to Supabase Storage around explicit local
            # execution so manual debugging runs still leave inspectable cloud
            # artifacts. Queue mode does not use this subprocess path.
            try:
                if persistence is not None:
                    sync_result = await persistence.sync_project_tree(project_dir)
                    log(
                        "UIJob",
                        "Synced project tree before local execution",
                        project_id=project_id,
                        job_name=job_name,
                        target_phase=target_phase,
                        synced=sync_result.get("synced", 0),
                        skipped=sync_result.get("skipped", 0),
                    )
            except Exception as sync_exc:
                log_exception_with_context(
                    "UIJob",
                    "local_pre_run_sync_failed",
                    sync_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_name=job_name,
                )

            cmd = _build_pipeline_job_command(
                target_phase,
                operation=job_name,
                skeleton_only=skeleton_only,
            )
            child_env = dict(os.environ)
            current_port = str(os.environ.get("SW_PORT", "8000")).strip() or "8000"
            # All readers are on canonical names after C.1 step 3.
            child_env["MORPHEUSWIRE_SKIP_SERVER_BOOT"] = "1"
            child_env["MORPHEUSWIRE_PROJECTS_ROOT"] = str(PROJECT_DIR.parent)
            child_env["SW_SERVER_URL"] = f"http://127.0.0.1:{current_port}"
            # Owner-scoped PROJECTS_ROOT loses the global-root layout signal;
            # re-stamp OWNER from spawn identity / parent dir so media mirror
            # + cost attribution still see the authenticated owner.
            from core.project_paths import stamp_owner_user_id

            stamp_owner_user_id(
                child_env,
                _SPAWN_OWNER_USER_ID or PROJECT_DIR.parent.name,
            )
            # Explicit local-execution branch: record the real frontend-driven
            # phase process in the per-project shadow ledger.  This does not
            # alter queue/claim authority (queue mode returned above).  Respect
            # an explicit shadow/primary value, but heal unset/off/legacy
            # values to shadow so local Studio testing is observable by
            # default.
            if str(child_env.get("MORPHEUSWIRE_WORKFLOW_LEDGER") or "").strip().lower() not in {
                "shadow",
                "primary",
            }:
                child_env["MORPHEUSWIRE_WORKFLOW_LEDGER"] = "shadow"
            # Force UTF-8 stdout/stderr so the subprocess can print Unicode
            # glyphs (arrows, emojis, box-drawing chars used in banners) even
            # when the host console is cp1252 (Windows default). Without this
            # the pipeline crashes in pipeline.runtime.log.log_header on a
            # Unicode character the console codec can't encode.
            child_env.setdefault("PYTHONIOENCODING", "utf-8")
            child_env.setdefault("PYTHONUTF8", "1")
            log("UIJob", "Launching local pipeline job", project_id=project_id, job_name=job_name, target_phase=target_phase, command=cmd)
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(APP_DIR),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=child_env,
                **isolated_process_kwargs(),
            )
            job["process"] = proc

            communicate_task = asyncio.create_task(proc.communicate())
            while not communicate_task.done():
                active_phase_now, progress_now, progress_message_now = _job_progress_details(target_phase)
                job["activePhase"] = active_phase_now
                job["progress"] = progress_now
                job["message"] = running_message or progress_message_now
                await asyncio.sleep(0.5)

            stdout_data, stderr_data = await communicate_task
            if stdout_data:
                log("UIJob", stdout_data.decode(errors="ignore"))
            if stderr_data:
                log("UIJob", stderr_data.decode(errors="ignore"))

            if job.get("cancelRequested"):
                return
            if proc.returncode != 0:
                job["status"] = "error"
                job["progress"] = 100
                job["message"] = f"{job['name']} failed before phase {target_phase} completed"
                log_event(
                    logging.getLogger("UIJob"),
                    logging.ERROR,
                    "local_pipeline_job_failed",
                    project_id=project_id,
                    job_name=job_name,
                    target_phase=target_phase,
                    return_code=proc.returncode,
                    command=cmd,
                    stdout_tail=_tail_text(stdout_data),
                    stderr_tail=_tail_text(stderr_data),
                )
                _schedule_job_sync(job)
                return

            job["process"] = None
            if not _sidecar_pipeline_jobs.is_style_maintenance_operation(job_name):
                if target_phase <= 3:
                    clear_pipeline_invalidations(
                        PROJECT_DIR, 1, 2, 3, not_after=started_at
                    )
                elif target_phase == 4:
                    clear_pipeline_invalidations(
                        PROJECT_DIR, 1, 2, 3, 4, not_after=started_at
                    )
                else:
                    clear_pipeline_invalidations(
                        PROJECT_DIR, target_phase, not_after=started_at
                    )
            job["status"] = "complete"
            job["progress"] = 100
            job["activePhase"] = target_phase
            job["message"] = completion_message or _default_job_complete_message(job_name, target_phase)
            _schedule_job_sync(job)
            # Post-run sync: push all generated media + manifest to Supabase so
            # local dev behaves identically to Railway. Without this, frames and
            # clips generated during local execution are invisible to the web UI
            # after container restart (ephemeral disk) and never reach the worker.
            try:
                if persistence is not None:
                    sync_result = await persistence.sync_project_tree(project_dir)
                    log(
                        "UIJob",
                        "Post-run project tree sync complete",
                        project_id=project_id,
                        job_name=job_name,
                        synced=sync_result.get("synced", 0),
                        skipped=sync_result.get("skipped", 0),
                    )
            except Exception as sync_exc:
                log_exception_with_context(
                    "UIJob",
                    "local_post_run_sync_failed",
                    sync_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_name=job_name,
                )
            await _ensure_pipeline_catchup(project_id)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            job["process"] = None
            job["status"] = "error"
            job["progress"] = 100
            job["message"] = f"{job['name']} failed: {exc}"
            log_exception_with_context(
                "UIJob",
                "local_pipeline_job_exception",
                exc,
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                command=cmd,
            )
            _schedule_job_sync(job)
            # Best-effort partial sync on failure so operators can inspect
            # whatever frames/clips did generate before the crash.
            try:
                if persistence is not None:
                    await persistence.sync_project_tree(project_dir)
            except Exception as _exc:
                LOGGER.debug("Partial project sync on failure failed: %s", _exc, exc_info=True)

    job["task"] = asyncio.create_task(_watch())
    return job


app.include_router(
    create_workspace_router(
        WorkspaceRouteDependencies(
            ensure_pipeline_catchup=_ensure_pipeline_catchup_bounded,
            workspace_snapshot=_workspace_snapshot_async,
        )
    )
)
app.include_router(
    create_observability_router(
        ObservabilityRouteDependencies(assert_project=_assert_project)
    )
)
app.include_router(
    create_media_spend_router(
        MediaSpendRouteDependencies(
            assert_project=_assert_project,
            current_actor_id=lambda: str(current_request_user_ctx().get("id") or ""),
            get_persistence_bundle=get_persistence_bundle,
            get_http_client=lambda: http_client,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
        )
    )
)
async def _production_run_authoring_revision(project_id: str) -> str:
    await _refresh_project_scaffold(project_id, force=True)
    project_dir = _assert_project(project_id)
    inherited = await _authoring_revision_from_completed_jobs(project_id)

    def read() -> str:
        from pipeline.storyatom.consumption import resolve_presentation_revision
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
        with story_atom_graph_read_scope():
            revision, _source, _available = resolve_presentation_revision(
                project_dir, completed_job_revision=inherited or None)
            return str(revision or inherited or "")

    return await asyncio.to_thread(read)


async def _production_run_bootstrap(project_id: str) -> dict:
    revision = await _production_run_authoring_revision(project_id)
    project_dir = _assert_project(project_id)
    from pipeline.directing.executor_config import executor_bootstrap
    bundle = get_persistence_bundle(http_client)
    settings = await executor_bootstrap(bundle.client if bundle else None, project_id=project_id,
        user_id=str(current_request_user_ctx().get("id") or ""))

    def read() -> dict:
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
        from pipeline.storyatom.graph_handle import open_story_atom_graph
        with story_atom_graph_read_scope():
            graph = open_story_atom_graph(project_dir)
            if not graph.ready:
                return {**settings, "authoring_revision": revision, "scenes": [], "scopes": [],
                        "desired_frame_count": None,
                        "prerequisites": list(settings.get("prerequisites") or []) + ["authored_story"]}
            scopes = sorted({node['scope'] for node in graph.graph.get('nodes', [])
                             if isinstance(node.get('scope'), str) and node['scope']})
            scenes = [{"scene_id": node["cid"], "title": str(node.get("title") or node.get("name") or node["cid"]),
                       "scope": node.get('scope') or (scopes[0] if len(scopes) == 1 else None)}
                      for node in graph.scenes()]
        from pipeline.project_runtime_config import project_frame_budget
        desired = project_frame_budget(project_dir)
        return {**settings, "authoring_revision": revision, "scenes": scenes, "scopes": scopes,
                "desired_frame_count": desired,
                "prerequisites": list(settings.get("prerequisites") or []) + ([] if scenes else ["authored_scenes"])
                    + ([] if scopes else ["canonical_medium_scope"])}

    return await asyncio.to_thread(read)


def _native_dispatch_payload() -> dict[str, Any]:
    from pipeline.production.automatic_policy import cloud_dispatch_revision
    return {"worker_origin": _resolve_worker_origin(), "dispatch_revision": cloud_dispatch_revision(),
        "dispatch_revision_pin_released": False}


app.include_router(create_production_run_router(ProductionRunRouteDependencies(
    canonical_checkpoint_authority=_queue_execution_enabled,
    native_dispatch_payload=_native_dispatch_payload,
    web_build_revision=_service_build_revision,
    assert_project=_assert_project,
    current_actor_id=lambda: str(current_request_user_ctx().get("id") or ""),
    get_client=lambda: (get_persistence_bundle(http_client).client if get_persistence_bundle(http_client) else None),
    current_authoring_revision=_production_run_authoring_revision,
    spawn_pipeline_phase_job=_spawn_pipeline_phase_job,
    bootstrap=_production_run_bootstrap,
)))
app.include_router(
    create_transactional_run_router(
        TransactionalRunRouteDependencies(
            assert_project=_assert_project,
            continue_workflow_gate=_continue_workflow_gate,
            spawn_pipeline_phase_job=_spawn_pipeline_phase_job,
            current_actor_id=lambda: str(current_request_user_ctx().get("id") or ""),
            canonical_checkpoint_authority=True,
        )
    )
)
app.include_router(
    create_schema_router(
        SchemaRouteDependencies(
            assert_project=_assert_project,
            detect_schema_staleness=detect_schema_staleness,
            refresh_schema=refresh_schema,
            get_persistence_bundle=get_persistence_bundle,
            get_http_client=lambda: http_client,
            log_exception=log_exception_with_context,
        )
    )
)
app.include_router(
    create_cover_router(
        CoverRouteDependencies(
            assert_project=_assert_project,
            save_cover_upload_as_png=_save_cover_upload_as_png,
            record_cover_upload_meta=_record_cover_upload_meta,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            project_file_url=_project_file_url,
        )
    )
)

app.include_router(
    create_r2v_router(
        R2VRouteDependencies(
            assert_project=_assert_project,
            downsample_many=_sidecar_r2v_helpers.downsample_many_for_r2v,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
        )
    )
)
app.include_router(
    create_report_router(
        ReportRouteDependencies(
            assert_project=_assert_project,
            write_ui_phase_report=write_ui_phase_report,
            load_ui_phase_report=load_ui_phase_report,
            project_file_url=_project_file_url,
        )
    )
)
app.include_router(
    create_concept_router(
        ConceptRouteDependencies(
            assert_project=_assert_project,
            creative_concept_payload=_creative_concept_payload,
            load_json=load_json,
            mark_project_file_change=mark_project_file_change,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            get_projects_persistence=get_projects_persistence,
            get_http_client=lambda: http_client,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            log_exception=log_exception_with_context,
            read_source_document_text=_read_source_document_text,
            project_file_url=_project_file_url,
            spawn_pipeline_job=_spawn_pipeline_phase_job,
            active_project_jobs=_active_project_jobs_for_mutation,
        )
    )
)


# ---------------------------------------------------------------------------
# Public API Routes
# ---------------------------------------------------------------------------

app.include_router(
    create_skeleton_router(
        SkeletonRouteDependencies(
            assert_project=_assert_project,
            load_json=load_json,
            workspace_snapshot=_workspace_snapshot,
            workspace_snapshot_async=_workspace_snapshot_async,
            spawn_pipeline_phase_job=_spawn_pipeline_phase_job,
            continue_workflow_gate=_continue_workflow_gate,
            workspace_state=_workspace_state,
            refresh_checkpoint_state=_refresh_checkpoint_state_from_supabase,
            save_workspace_state_file=_save_workspace_state_file,
            sync_checkpoint_state_to_supabase=_sync_checkpoint_state_to_supabase,
            approval_key=_approval_key,
            approval_keys_to_revoke=_approval_keys_to_revoke,
            current_gate_for_approval_gate=_current_gate_for_approval_gate,
            target_phase_threshold_for_gate_revoke=_target_phase_threshold_for_gate_revoke,
            mark_pipeline_invalidation=mark_pipeline_invalidation,
            record_approval_revocations=_record_checkpoint_approval_revocations,
            checkpoint_command=_checkpoint_command,
            active_queue_jobs=_active_queue_jobs,
            cancel_queue_job=_cancel_queue_job,
            log_exception=log_exception_with_context,
            log_event=log_event,
            run_checkpoint_change_request=_run_checkpoint_change_request,
        )
    )
)


async def _sync_context_review_if_needed() -> None:
    try:
        path = write_context_review_from_graph(PROJECT_DIR)
        await _sync_project_asset_if_needed(PROJECT_DIR, path.relative_to(PROJECT_DIR))
    except Exception as exc:
        log_exception_with_context(
            "ContextReview",
            "context_review_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=PROJECT_DIR.name,
        )


app.include_router(
    create_context_review_router(
        ContextReviewRouteDependencies(
            assert_project=_assert_project,
            load_json=load_json,
            mark_project_file_change=mark_project_file_change,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            sync_context_review_if_needed=_sync_context_review_if_needed,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            workspace_snapshot=_workspace_snapshot_async,
        )
    )
)


app.include_router(
    create_entity_router(
        EntityRouteDependencies(
            assert_project=_assert_project,
            workspace_snapshot=_workspace_snapshot,
            project_entity_by_id=_project_entity_by_id,
            create_graph_node=create_graph_node,
            patch_graph_node=patch_graph_node,
            delete_graph_node=delete_graph_node,
            save_entity_upload_as_png=_save_entity_upload_as_png,
            save_entity_state_upload_as_png=_save_entity_state_upload_as_png,
            resolve_entity_state_upload=_resolve_entity_state_upload,
            attach_entity_image=attach_entity_image,
            attach_entity_state_image=attach_entity_state_image,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            sync_story_atom_graph_edit=_sync_story_atom_graph_edit,
            delete_stale_project_assets_if_needed=_delete_stale_project_assets_if_needed,
            queue_execution_enabled=_queue_execution_enabled,
            active_queue_jobs=_active_queue_jobs,
            cancel_queue_job=_cancel_queue_job,
            ui_pipeline_jobs=ui_pipeline_jobs,
            cancel_ui_pipeline_job=_cancel_ui_pipeline_job,
            sync_context_review_if_needed=_sync_context_review_if_needed,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            project_file_url=_project_file_url,
            log=log,
            log_exception=log_exception_with_context,
            log_event=log_event,
        )
    )
)


app.include_router(
    create_graph_router(
        GraphRouteDependencies(
            assert_project=_assert_project,
            graph_collection_name=graph_collection_name,
            get_graph_node=get_graph_node,
            build_frame_context=build_frame_context,
            patch_graph_node=patch_graph_node,
            sync_story_atom_graph_edit=_sync_story_atom_graph_edit,
            sync_context_review_if_needed=_sync_context_review_if_needed,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            workspace_snapshot=_workspace_snapshot_async,
        )
    )
)


async def _checkpoint_edit_workspace(project_id: str) -> dict[str, Any]:
    actor = explicit_sidecar_actor(current_request_user_ctx())
    runtime = CheckpointEditRuntime(lambda: get_assets_persistence(supabase_http_client))
    return await runtime.paired_workspace(project_id=project_id, actor_user_id=actor,
        project_dir=_assert_project(project_id))


async def _publish_checkpoint_edit(*, project_id: str, **kwargs) -> dict[str, Any]:
    actor = explicit_sidecar_actor(current_request_user_ctx())
    runtime = CheckpointEditRuntime(lambda: get_assets_persistence(supabase_http_client))
    return await runtime.publish(project_id=project_id, actor_user_id=actor,
        project_dir=_assert_project(project_id), **kwargs)


app.include_router(
    create_frame_review_router(
        FrameReviewRouteDependencies(
            assert_project=_assert_project,
            publish_checkpoint_edit=_publish_checkpoint_edit,
            production_output=_production_output,
            production_export=_production_export,
            refresh_project_scaffold=_refresh_project_scaffold,
            workspace_snapshot=_workspace_snapshot,
            get_assets_persistence=lambda: get_assets_persistence(supabase_http_client),
            should_persist_rel_path=should_persist_rel_path,
            timeline_image_rel_from_url=_timeline_image_rel_from_url,
            continue_workflow_gate=_continue_workflow_gate,
            frame_upload_path=frame_upload_path,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            mark_frame_regeneration_dirty=_mark_frame_regeneration_dirty,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            project_file_url=_project_file_url,
            log_exception=log_exception_with_context,
        )
    )
)


app.include_router(
    create_output_router(
        OutputRouteDependencies(
            assert_project=_assert_project,
            production_output=_production_output,
            workspace_snapshot=_output_workspace_snapshot_async,
        )
    )
)


app.include_router(
    create_timeline_router(
        TimelineRouteDependencies(
            assert_project=_assert_project,
            checkpoint_edit_authority=_checkpoint_edit_workspace,
            publish_checkpoint_edit=_publish_checkpoint_edit,
            production_output=_production_output,
            workspace_snapshot=_workspace_snapshot,
            continue_workflow_gate=_continue_workflow_gate,
            timeline_overrides=_timeline_overrides,
            save_timeline_overrides=_save_timeline_overrides,
            set_timeline_frame_prompt=_set_timeline_frame_prompt,
            set_timeline_frame_dialogue=_set_timeline_frame_dialogue,
            redistribute_dialogue_frames=_redistribute_dialogue_frames,
            set_timeline_frame_duration=_set_timeline_frame_duration,
            set_timeline_frame_trim=_set_timeline_frame_trim,
            timeline_prompt_path=_timeline_prompt_path,
            load_json=load_json,
            frame_image_path=frame_image_path,
            generate_frame_request=lambda **kwargs: GenerateFrameRequest(**kwargs),
            generate_frame=lambda req: generate_frame(req),
            mark_timeline_video_dirty=_mark_timeline_video_dirty,
            timeline_image_rel_from_url=_timeline_image_rel_from_url,
            set_timeline_dialogue_override=_set_timeline_dialogue_override,
            edit_image_request=lambda **kwargs: EditImageRequest(**kwargs),
            edit_image=lambda req: edit_image(req),
            set_timeline_frame_image=_set_timeline_frame_image,
            frame_upload_path=frame_upload_path,
            sync_project_asset_if_needed=_sync_project_asset_if_needed,
            project_file_url=_project_file_url,
            ensure_pipeline_catchup=_ensure_pipeline_catchup,
            record_timeline_selection=lambda **kwargs: record_latest_timeline_selection(
                PROJECT_DIR, **kwargs
            ),
        )
    )
)


app.include_router(
    create_worker_router(
        WorkerRouteDependencies(
            assert_project=_assert_project,
            ensure_pipeline_catchup=_ensure_pipeline_catchup_bounded,
            project_workers_payload=_project_workers_payload_async,
            get_pipeline_events_persistence=lambda: get_pipeline_events_persistence(supabase_http_client),
            get_pipeline_jobs_persistence=lambda: get_pipeline_jobs_persistence(supabase_http_client),
            get_economy_persistence=get_economy_persistence,
            pipeline_events_table=MORPHEUSWIRE_PIPELINE_EVENTS_TABLE,
            log_exception=log_exception_with_context,
            queue_execution_enabled=_queue_execution_enabled,
            active_queue_jobs=_active_queue_jobs,
            queue_job_stop_phase_and_approvals=_queue_job_stop_phase_and_approvals,
            cancel_queue_job=_cancel_queue_job,
            running_cancellable_jobs=_running_cancellable_jobs,
            cancel_ui_pipeline_job=_cancel_ui_pipeline_job,
            ui_pipeline_jobs=ui_pipeline_jobs,
            load_json=load_json,
            maybe_heal_stale_rep_converge_block=_maybe_heal_stale_rep_converge_block,
            catchup_last_run=_catchup_last_run,
            current_request_user_ctx=current_request_user_ctx,
            resolve_worker_origin=_resolve_worker_origin,
            failed_queue_job=_failed_queue_job,
            spawn_pipeline_phase_job=_spawn_pipeline_phase_job,
            pipeline_spawn_kwargs=_pipeline_spawn_kwargs,
            authorize_paid_stage_spend=lambda project_dir, stage, only, expected_revision="": _authorize_paid_stage_spend(
                project_dir,
                stage,
                gate_name="retry",
                only=only,
                expected_authoring_revision=expected_revision,
            ),
            authoring_revision_from_completed_jobs=_authoring_revision_from_completed_jobs,
            register_retry_worker=_register_retry_worker,
        )
    )
)


app.include_router(
    create_chat_router(
        ChatRouteDependencies(
            assert_project=_assert_project,
            resolve_conversation_id=_resolve_conversation_id,
            load_conversation_history=_load_conversation_history,
            save_conversation_history=_save_conversation_history,
            coordination_file_signature=_coordination_file_signature,
            run_morpheus_chat=_run_morpheus_chat,
            sync_changed_chat_coordination_files=_sync_changed_chat_coordination_files,
            logger=LOGGER,
            load_conversations_index=_load_conversations_index,
            touch_conversation_in_index=_touch_conversation_in_index,
            conversation_preview=_conversation_preview,
            save_chat_focus=_save_chat_focus,
            ensure_default_conversation=_ensure_default_conversation,
            new_conversation_id=_new_conversation_id,
            conversation_path=_conversation_path,
            save_conversations_index=_save_conversations_index,
            update_project_context=lambda project_dir, values: __import__(
                "core.local_project", fromlist=["LocalProject"]
            ).LocalProject(project_dir).update_project_context(**values),
        )
    )
)


async def _project_progressive_run_events(
    project_id: str, owner_user_id: str, after_project_sequence: int,
    after_run_sequence: int, cursor_run_id: str
) -> dict[str, Any] | None:
    """Replay owner-scoped project and current-run events.

    The project cursor covers early Story Atom checkpoints. The run cursor is
    scoped to the server-resolved current run; a stale client run id resets it.
    """
    if not owner_user_id or supabase_http_client is None:
        return None
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.production.runs import ProductionRuns

    bundle = get_persistence_bundle(supabase_http_client)
    if bundle is None:
        return None
    # Project authorization is mandatory even before a production run exists.
    await CloudArtifacts(bundle.client, namespace="production").authorize(
        project_id, owner_user_id
    )
    project_rows = await bundle.client.rpc(
        "morpheuswire_read_progressive_project_events",
        {
            "p_project_id": project_id,
            "p_owner_user_id": owner_user_id,
            "p_after_sequence": max(0, int(after_project_sequence)),
            "p_limit": 100,
        },
    )
    run = await ProductionRuns(bundle.client).current(
        project_id=project_id, user_id=owner_user_id
    )
    run_id = str((run or {}).get("run_id") or "").strip()
    run_rows: Any = []
    if run_id:
        run_rows = await bundle.client.rpc(
            "morpheuswire_read_progressive_run_events",
            {
                "p_run_id": run_id,
                "p_after_sequence": max(0, int(after_run_sequence)) if cursor_run_id == run_id else 0,
                "p_limit": 100,
            },
        )
    return {
        "runId": run_id,
        "projectEvents": project_rows if isinstance(project_rows, list) else [],
        "runEvents": run_rows if isinstance(run_rows, list) else [],
    }


app.include_router(
    create_project_ws_router(
        ProjectWebSocketDependencies(
            ensure_project_dir=_ensure_project_dir_async,
            set_project_context=_set_project_context,
            reset_project_context=_project_dir_var.reset,
            log=log,
            workspace_snapshot=_workspace_snapshot_async,
            project_workers_payload=_project_workers_payload_async,
            get_project_asset_revision=lambda: project_asset_revision,
            get_project_asset_event=lambda: project_asset_event,
            bind_user_context=lambda socket: _request_user_var.set(current_request_user(socket)),
            reset_user_context=_request_user_var.reset,
            progressive_run_events=_project_progressive_run_events,
        )
    )
)


app.include_router(
    create_image_router(
        ImageRouteDependencies(
            project_dir=_current_project_dir,
            tag_all_project_images=_sidecar_image_tagging.tag_all_project_images,
        )
    )
)


app.include_router(
    create_agent_router(
        AgentRouteDependencies(
            spawn_agent=agent_mgr.spawn_agent,
            send_directive=agent_mgr.send_directive,
            kill_agent=agent_mgr.kill_agent,
            kill_all=agent_mgr.kill_all,
            get_status=agent_mgr.get_status,
            default_model=DEFAULT_REASONING_MODEL,
        )
    )
)


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-image
# ---------------------------------------------------------------------------

async def generate_image(req: GenerateImageRequest):
    return await _sidecar_internal_generation.generate_image(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-frame
# ---------------------------------------------------------------------------

def _adapt_input_for_model(model: str, base_input: dict[str, Any]) -> dict[str, Any]:
    return _sidecar_replicate_runtime.adapt_input_for_model(model, base_input)


async def _generate_with_fallback(
    pred_input: dict[str, Any],
    headers: dict,
    output: Path,
    prompt: str,
    reference_images: list[str],
    aspect_ratio: str,
    t0: float,
    model_chain: list[str] | None = None,
) -> dict:
    return await _sidecar_replicate_runtime.generate_with_fallback(
        pred_input,
        headers,
        output,
        prompt,
        reference_images,
        aspect_ratio,
        t0,
        deps=_replicate_runtime_deps,
        model_chain=model_chain,
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-frame (nano-banana-2 + fallback chain)
# ---------------------------------------------------------------------------

async def generate_frame(req: GenerateFrameRequest):
    return await _sidecar_internal_generation.generate_frame(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/edit-image (nano-banana-2 image editing)
# ---------------------------------------------------------------------------

async def edit_image(req: EditImageRequest):
    return await _sidecar_internal_generation.edit_image(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/fresh-generation (nano-banana-2 from scratch)
# ---------------------------------------------------------------------------

async def fresh_generation(req: FreshGenerationRequest):
    return await _sidecar_internal_generation.fresh_generation(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-image-xai
# ---------------------------------------------------------------------------

async def generate_image_xai(req: XAIImageRequest):
    return await _sidecar_internal_generation.generate_image_xai(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-video
# ---------------------------------------------------------------------------

async def generate_video(req: GenerateVideoRequest):
    return await _sidecar_internal_generation.generate_video(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-video-transition
# ---------------------------------------------------------------------------

async def generate_video_transition(req: GenerateVideoTransitionRequest):
    return await _sidecar_internal_generation.generate_video_transition(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/extend-video
# ---------------------------------------------------------------------------

async def extend_video(req: ExtendVideoRequest):
    return await _sidecar_internal_generation.extend_video(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-location-grid
# ---------------------------------------------------------------------------

async def generate_location_grid(req: GenerateLocationGridRequest):
    return await _sidecar_internal_generation.generate_location_grid(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Batch Generation Endpoints
#  Semaphore-capped at 10 concurrent. Individual failures are graceful.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


async def batch_generate_image(req: BatchGenerateImageRequest):
    return await _sidecar_internal_generation.batch_generate_image(
        req,
        deps=_internal_generation_handler_deps(),
    )


async def batch_generate_frame(req: BatchGenerateFrameRequest):
    return await _sidecar_internal_generation.batch_generate_frame(
        req,
        deps=_internal_generation_handler_deps(),
    )


async def batch_generate_video(req: BatchGenerateVideoRequest):
    return await _sidecar_internal_generation.batch_generate_video(
        req,
        deps=_internal_generation_handler_deps(),
    )


async def batch_generate_location_grid(req: BatchGenerateLocationGridRequest):
    return await _sidecar_internal_generation.batch_generate_location_grid(
        req,
        deps=_internal_generation_handler_deps(),
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/upload-to-replicate
# ---------------------------------------------------------------------------

async def api_upload_to_replicate(req: UploadToReplicateRequest):
    return await _sidecar_internal_generation.upload_to_replicate(
        req,
        deps=_sidecar_internal_generation.InternalGenerationUtilityDependencies(
            project_dir=_current_project_dir,
            upload_to_replicate=_upload_to_replicate,
        ),
    )


app.include_router(
    create_internal_generation_router(
        InternalGenerationRouteDependencies(
            generate_image=generate_image,
            generate_frame=generate_frame,
            edit_image=edit_image,
            fresh_generation=fresh_generation,
            generate_image_xai=generate_image_xai,
            generate_video=generate_video,
            generate_video_transition=generate_video_transition,
            extend_video=extend_video,
            generate_location_grid=generate_location_grid,
            batch_generate_image=batch_generate_image,
            batch_generate_frame=batch_generate_frame,
            batch_generate_video=batch_generate_video,
            batch_generate_location_grid=batch_generate_location_grid,
            upload_to_replicate=api_upload_to_replicate,
        )
    )
)


def _extract_replicate_error_code(error_msg: str) -> str:
    return _sidecar_replicate_runtime.extract_replicate_error_code(error_msg)


def _classify_replicate_error(error_msg: str, logs: str) -> dict:
    return _sidecar_replicate_runtime.classify_replicate_error(error_msg, logs)


def _is_retryable_prediction_failure(error_detail: dict, error_msg: str) -> bool:
    return _sidecar_replicate_runtime.is_retryable_prediction_failure(error_detail, error_msg)


def _can_use_pro_capacity_rescue(model: str, pred_input: dict[str, Any], error_detail: dict) -> bool:
    return _sidecar_replicate_runtime.can_use_pro_capacity_rescue(model, pred_input, error_detail)


def _build_pro_capacity_rescue_input(pred_input: dict[str, Any]) -> dict[str, Any]:
    return _sidecar_replicate_runtime.build_pro_capacity_rescue_input(pred_input)


def _log_composition(
    output_path: str,
    prompt: str,
    model: str,
    prediction_id: str,
    reference_images: list[str],
    success: bool,
    aspect_ratio: str = "",
    seed: Any = None,
    error: str | None = None,
    duration_ms: int | None = None,
) -> None:
    _sidecar_replicate_runtime.log_composition(
        output_path=output_path,
        prompt=prompt,
        model=model,
        prediction_id=prediction_id,
        reference_images=reference_images,
        success=success,
        deps=_replicate_runtime_deps,
        aspect_ratio=aspect_ratio,
        seed=seed,
        error=error,
        duration_ms=duration_ms,
    )


def _build_prediction_error(pred_data: dict, original_prompt: str) -> dict:
    return _sidecar_replicate_runtime.build_prediction_error(
        pred_data,
        original_prompt,
        deps=_replicate_runtime_deps,
    )


async def _replicate_predict(model: str, pred_input: dict, headers: dict) -> dict:
    return await _sidecar_replicate_runtime.replicate_predict(
        model,
        pred_input,
        headers,
        deps=_replicate_runtime_deps,
    )


async def _upload_to_replicate(file_path: Path) -> str:
    _assert_registered_path_at_use(file_path)
    await _reauthorize_registered_claim()
    return await _sidecar_replicate_runtime.upload_to_replicate(
        file_path,
        deps=_replicate_runtime_deps,
    )


async def _poll_replicate_prediction(prediction_id: str, headers: dict) -> dict:
    return await _sidecar_replicate_runtime.poll_replicate_prediction(
        prediction_id,
        headers,
        deps=_replicate_runtime_deps,
    )


async def _download_file(url: str, output: Path) -> None:
    _assert_registered_path_at_use(output)
    await _reauthorize_registered_claim()
    await _sidecar_replicate_runtime.download_file(
        url,
        output,
        deps=_replicate_runtime_deps,
    )


mount_static_web(app, WEB_DIST_DIR)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    # Worker/hosted-mode entry: the orchestrator reaches this sidecar over
    # loopback (127.0.0.1), so bind loopback by default and only expose on all
    # interfaces when an operator explicitly opts in (e.g. a container that must
    # accept off-host traffic). Gateway-spawned per-project sidecars bind
    # 127.0.0.1 via their own launch path and are unaffected.
    _bind_all = (os.getenv("MORPHEUSWIRE_SIDECAR_BIND_ALL") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    _bind_host = "0.0.0.0" if _bind_all else "127.0.0.1"  # noqa: S104 - 0.0.0.0 is opt-in only
    from core.service_ports import sidecar_port as _sidecar_port

    from core.logging import uvicorn_logging_config
    uvicorn.run(app, host=_bind_host, port=_sidecar_port(),
                log_config=uvicorn_logging_config("web-sidecar"))
