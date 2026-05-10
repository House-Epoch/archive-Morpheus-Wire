"""
ScreenWire AI — FastAPI Core Engine (MVP single-file server)
Headless pipeline backend: manifest reconciliation, file sentinel,
agent process management, and Layer 1 programmatic gateways.
"""

import asyncio
import atexit
import base64
import contextvars
import hashlib
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import signal
import sys
import tempfile
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from tenacity import (
    retry,
    retry_if_exception,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from llm.morpheus_agent import MorpheusAgent, extract_approval_plan, extract_visual_references
from llm.xai_client import DEFAULT_REASONING_MODEL, XAIClient
from media_paths import (
    cast_composites_dir,
    cast_id_from_composite_path,
    entity_image_candidates,
    entity_descriptor_from_relative_path,
    frame_composed_dir,
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    frame_image_path,
    frame_video_path,
    location_primary_dir,
    prop_generated_dir,
    video_clips_dir,
)
from runtime_logging import configure_logging, log_event, log_exception
from graph.api import (
    bind_correlation_id,
    current_correlation_id,
    install_correlation_log_filter,
    reset_correlation_id,
    trace_fields as _trace_fields,
)
from telemetry import activate_run_context, current_phase, current_run_id, emit_event
from workspace_api import (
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
    entity_upload_path,
    frame_upload_path,
    get_graph_node,
    graph_collection_name,
    load_pipeline_invalidations,
    load_review_entity_changes,
    load_json,
    _build_source_documents,
    _status_from_phase_files,
    pipeline_runtime_progress,
    load_timeline_overrides,
    load_ui_phase_report,
    load_workspace_state,
    mark_pipeline_invalidation,
    mark_project_file_change,
    pipeline_artifact_progress,
    rewind_manifest_phases,
    attach_entity_image,
    _read_source_document_text,
    patch_graph_node,
    is_phase_artifact_complete,
    phase_completion_state,
    save_timeline_overrides,
    save_workspace_state,
    write_context_review_from_graph,
    write_ui_phase_report,
)
from supabase_persistence import (
    SCREENWIRE_PIPELINE_EVENTS_TABLE,
    SCREENWIRE_PIPELINE_JOBS_TABLE,
    get_supabase_persistence,
    prefer_remote_graph_source,
    should_persist_rel_path,
    sync_graph_snapshot_to_local,
)

from handlers import (
    get_handler,
    CastImageInput,
    CastImageOutput,
    FrameInput,
    FrameOutput,
    VideoClipInput,
    VideoClipOutput,
    XAIImageInput,
    LocationGridInput,
    LocationGridOutput,
    StoryboardInput,
    StoryboardOutput,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

APP_DIR = Path(__file__).resolve().parent
# Only load .env(.local) when the parent process hasn't already done it.
# The gateway spawns this sidecar with a fully-populated env (including
# per-request overrides like SCREENWIRE_PROJECTS_ROOT pointing at the
# owner-scoped subtree), and a second override=True load here would
# clobber those overrides back to the repo-wide defaults.
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

LOGGER = configure_logging("screenwire-web")

# Pillar 1.3 — Cross-service tracing. The filter stamps every stdout record
# with [cid=<uuid>] whenever a request/job has bound a correlation_id via
# bind_correlation_id() (set by ui_route_audit_middleware below). Operators
# grep the same ID from a pipeline_events JSONB row straight into Railway
# stdout. See AGENT_READ_HERE_FIRST/OBSERVABILITY.md section 1.3.
install_correlation_log_filter(logging.getLogger())

_project_dir_env = str(os.getenv("PROJECT_DIR") or "").strip()
SINGLE_PROJECT_DIR = Path(_project_dir_env).resolve() if _project_dir_env else None
PROJECTS_ROOT = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT") or (APP_DIR / "projects")).resolve()
DEFAULT_PROJECT_ID = str(os.getenv("SCREENWIRE_DEFAULT_PROJECT_ID") or "").strip()
HOSTED_MODE = SINGLE_PROJECT_DIR is None
WEB_DIST_DIR = Path(os.getenv("SCREENWIRE_WEB_DIST_DIR") or (APP_DIR / "apps" / "morpheus-studio" / "dist")).resolve()

# Mirrors run_pipeline.REP_ROUND_CAP_VERSION. Bumped each time the
# Phase-2 integrated creative/schema REP ceiling is raised. The
# server-side catch-up self-heal compares this against the
# `rep_round_cap_version` stamped into a stale `rep_did_not_converge`
# block to decide whether to clear the block and re-enqueue Phase 2
# under the new ceiling.
#   1 = 7-round cap, 2 = 12-round cap, 3 = 22-round cap (current)
CURRENT_REP_ROUND_CAP_VERSION = 3

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("screenwire_request_id", default=None)
_project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("screenwire_project_dir", default=SINGLE_PROJECT_DIR)
# Per-request authenticated user identity, set by ui_route_audit_middleware
# from the gateway's forwarded `X-Screenwire-User-*` headers. Background
# tasks created via asyncio.create_task automatically inherit the calling
# context, so _sync_job_state_to_supabase can read this without explicit
# request threading. Default is an empty-string pair so call sites can
# treat missing identity uniformly without None checks.
_request_user_var: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar(
    "screenwire_request_user", default={"id": "", "email": ""}
)

# Forwarded-identity headers set by web_gateway.py::proxy_runtime_http on
# every request it proxies to this sidecar. The gateway has already
# resolved the caller's Supabase user via /auth/v1/user and stamps these
# headers so handlers here don't need to re-authenticate or re-fetch the
# email from Supabase.
_FORWARDED_USER_ID_HEADER = "x-screenwire-user-id"
_FORWARDED_USER_EMAIL_HEADER = "x-screenwire-user-email"

# Env-var fallback: the gateway also sets SCREENWIRE_OWNER_USER_ID on the
# sidecar process at spawn time. That was the only identity source before
# the header-forwarding change; we preserve it as a fallback so direct
# worker invocations (supabase_pipeline_worker subprocesses, tests) keep
# working.
_SPAWN_OWNER_USER_ID = str(os.getenv("SCREENWIRE_OWNER_USER_ID") or "").strip()


def current_request_user_ctx() -> dict[str, str]:
    """Return the authenticated user identity bound to the current request
    via the ui_route_audit_middleware contextvar. Used by background tasks
    (e.g. _sync_job_state_to_supabase) that don't have a Request handle but
    still need to stamp owner attribution onto persisted rows. Returns a
    dict with `id` and `email` keys; both are empty strings when no
    request context is active or the request was not gateway-proxied.
    """
    return dict(_request_user_var.get() or {"id": "", "email": ""})


def current_request_user(request: Request | WebSocket) -> dict[str, str]:
    """Return the authenticated user identity for the current request.

    Resolution order:
      1. Forwarded identity headers from the web gateway
         (`X-Screenwire-User-Id` / `X-Screenwire-User-Email`) — present
         on every gateway-proxied request.
      2. `SCREENWIRE_OWNER_USER_ID` env var set at sidecar spawn time.
      3. Empty strings — the request was not made through the gateway
         (direct worker invocation, test) and no env override was set.
         Callers that need a non-empty id must raise their own error.

    Returning a dict with `id` and `email` keys mirrors the shape the
    gateway's `require_authenticated_user` returns, so the same
    persistence helpers can be fed identity from either side without a
    conditional shape check.
    """
    user_id = ""
    email = ""
    try:
        headers = request.headers
    except Exception:
        headers = None
    if headers is not None:
        user_id = str(headers.get(_FORWARDED_USER_ID_HEADER) or "").strip()
        email = str(headers.get(_FORWARDED_USER_EMAIL_HEADER) or "").strip()
    if not user_id and _SPAWN_OWNER_USER_ID:
        user_id = _SPAWN_OWNER_USER_ID
    return {"id": user_id, "email": email}


def _sanitize_project_id(project_id: str) -> str:
    normalized = str(project_id or "").strip()
    if not normalized or not re.fullmatch(r"[A-Za-z0-9._-]+", normalized):
        raise HTTPException(status_code=400, detail="Invalid project id")
    return normalized


def _iter_local_project_dirs() -> list[Path]:
    if SINGLE_PROJECT_DIR is not None:
        return [SINGLE_PROJECT_DIR]
    if not PROJECTS_ROOT.exists():
        return []
    return sorted(
        [path for path in PROJECTS_ROOT.iterdir() if path.is_dir() and path.name != "_template"],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )


def _default_project_dir() -> Path | None:
    if SINGLE_PROJECT_DIR is not None:
        return SINGLE_PROJECT_DIR
    if DEFAULT_PROJECT_ID:
        return PROJECTS_ROOT / _sanitize_project_id(DEFAULT_PROJECT_ID)
    local_projects = _iter_local_project_dirs()
    return local_projects[0] if local_projects else None


def _current_project_dir() -> Path:
    project_dir = _project_dir_var.get() or _default_project_dir()
    if project_dir is None:
        raise HTTPException(status_code=503, detail="No active project is available for this backend session")
    return project_dir.resolve()


def _current_project_id() -> str:
    return _current_project_dir().name


def _set_project_context(project_dir: Path) -> contextvars.Token[Path | None]:
    resolved = project_dir.resolve()
    # Team Console: mirror the project into the usage context so every
    # downstream LLM / Replicate call fired by this request rolls up to
    # the right project + team without the caller having to thread IDs
    # through the handler signatures. Best-effort: import is lazy and
    # any failure is swallowed (tracking is advisory). user_id falls
    # back to the sidecar's spawn owner env var — sidecars are
    # per-user in the Railway architecture, so this is accurate for
    # the overwhelming majority of calls.
    try:
        from usage_tracking import set_current_context
        set_current_context(
            project_id=resolved.name,
            user_id=_SPAWN_OWNER_USER_ID or None,
        )
    except Exception as _exc:
        LOGGER.debug("Usage context setup failed: %s", _exc, exc_info=True)
    return _project_dir_var.set(resolved)


class _ProjectDirProxy:
    def _path(self) -> Path:
        return _current_project_dir()

    def __fspath__(self) -> str:
        return os.fspath(self._path())

    def __str__(self) -> str:
        return str(self._path())

    def __repr__(self) -> str:
        return repr(self._path())

    def __truediv__(self, other: Any) -> Path:
        return self._path() / other

    def __rtruediv__(self, other: Any) -> Path:
        return Path(other) / self._path()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._path(), name)


PROJECT_DIR = _ProjectDirProxy()

REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")
XAI_API_KEY = os.getenv("XAI_API_KEY", "")
ENABLE_MANIFEST_QUEUE = os.getenv("SCREENWIRE_ENABLE_MANIFEST_QUEUE", "").strip().lower() in {"1", "true", "yes", "on"}
SCREENWIRE_EXECUTION_MODE = str(os.getenv("SCREENWIRE_EXECUTION_MODE") or "queue").strip().lower()
THUMBNAIL_CACHE_DIR = ".cache/thumbnails"
THUMBNAIL_SUPPORTED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
THUMBNAIL_FORMAT_MAP = {
    "webp": ("WEBP", ".webp"),
    "jpg": ("JPEG", ".jpg"),
    "jpeg": ("JPEG", ".jpg"),
    "png": ("PNG", ".png"),
}


def _parse_allowed_origins() -> list[str]:
    raw = str(os.getenv("SCREENWIRE_ALLOWED_ORIGINS") or "").strip()
    if raw:
        return [item.strip() for item in raw.split(",") if item.strip()]
    return [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]


ALLOWED_ORIGINS = _parse_allowed_origins()
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS


# Pillar 1.3 — shadow the bare `log_event` / `log_exception` imports so
# direct-call sites in this module (there are ~26 of them) automatically pick
# up correlation_id / service_origin / timestamp_utc without a mass migration.
# The `log()` / `log_exception_with_context()` helpers above keep their own
# injection because they build request_id/project_id first.
_raw_log_event = log_event
_raw_log_exception = log_exception


def _inject_trace_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Pillar 1.3 — stamp every structured event with the canonical trace
    bundle (correlation_id, service_origin, timestamp_utc) so pipeline_events
    rows are usable as index cards into Railway stdout. Caller-supplied
    values win — the middleware-bound correlation_id only fills gaps. When
    no request is bound (startup, background tasks), service_origin defaults
    to "web" since this module is only imported by the web gateway.
    """
    bundle = _trace_fields()
    for key, value in bundle.items():
        if fields.get(key) in (None, "") and value:
            fields[key] = value
    if not fields.get("service_origin"):
        fields["service_origin"] = "web"
    if not fields.get("timestamp_utc"):
        fields["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
    return fields


def log_event(logger, level, event, /, **fields):  # type: ignore[no-redef]
    _raw_log_event(logger, level, event, **_inject_trace_fields(dict(fields)))


def log_exception(logger, event, exc, /, *, level=logging.ERROR, **fields):  # type: ignore[no-redef]
    _raw_log_exception(logger, event, exc, level=level, **_inject_trace_fields(dict(fields)))


def log(module: str, message: str, **fields: Any) -> None:
    logger = logging.getLogger(module)
    request_id = fields.pop("request_id", None) or _request_id_var.get()
    project_id = fields.pop("project_id", None) or (_project_dir_var.get().name if _project_dir_var.get() else None)
    fields = _inject_trace_fields(fields)
    log_event(
        logger,
        logging.INFO,
        module,
        message=message,
        request_id=request_id,
        project_id=project_id,
        **fields,
    )


def log_exception_with_context(
    module: str,
    event: str,
    exc: BaseException,
    *,
    level: int = logging.ERROR,
    **fields: Any,
) -> None:
    logger = logging.getLogger(module)
    request_id = fields.pop("request_id", None) or _request_id_var.get()
    project_id = fields.pop("project_id", None) or (_project_dir_var.get().name if _project_dir_var.get() else None)
    fields = _inject_trace_fields(fields)
    log_exception(
        logger,
        event,
        exc,
        level=level,
        request_id=request_id,
        project_id=project_id,
        **fields,
    )


def _tail_text(value: str | bytes | None, *, max_lines: int = 40, max_chars: int = 4000) -> str:
    if value is None:
        return ""
    text = value.decode(errors="ignore") if isinstance(value, bytes) else str(value)
    text = text.strip()
    if not text:
        return ""
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[-max_lines:])
    if len(text) > max_chars:
        text = f"...<truncated {len(text) - max_chars} chars>\n{text[-max_chars:]}"
    return text


def _replicate_trace_fields(headers: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    payload = dict(fields)
    headers = headers or {}
    run_id = str(headers.get("X-ScreenWire-Run-Id") or "").strip()
    phase = str(headers.get("X-ScreenWire-Phase") or "").strip()
    frame_id = str(headers.get("X-ScreenWire-Frame-Id") or "").strip()
    asset_id = str(headers.get("X-ScreenWire-Asset-Id") or "").strip()
    if run_id:
        payload["run_id"] = run_id
    if phase:
        payload["phase"] = phase
    if frame_id:
        payload["frame_id"] = frame_id
    if asset_id:
        payload["asset_id"] = asset_id
    return payload


async def _ensure_project_dir_async(project_id: str) -> Path:
    normalized = _sanitize_project_id(project_id)
    if SINGLE_PROJECT_DIR is not None:
        if normalized != SINGLE_PROJECT_DIR.name:
            raise HTTPException(status_code=404, detail=f"Project '{normalized}' is not active in this backend session")
        return SINGLE_PROJECT_DIR

    project_dir = (PROJECTS_ROOT / normalized).resolve()
    if project_dir.exists():
        return project_dir

    persistence = get_supabase_persistence(http_client)
    if persistence is not None:
        row = await persistence.fetch_project(normalized)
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
            # download_storage_object on demand — that's already the
            # fallback inside graph/reference_collector.py and friends.
            hydrated = await persistence.hydrate_project_tree(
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
    match = re.match(r"^/api/projects/([^/]+)(?:/|$)", str(path or ""))
    return match.group(1) if match else None


def _queue_execution_enabled() -> bool:
    return SCREENWIRE_EXECUTION_MODE in {"queue", "worker", "supabase"} and get_supabase_persistence(http_client) is not None


def _service_build_revision() -> str:
    return (
        str(
            os.getenv("SCREENWIRE_BUILD_REVISION")
            or os.getenv("RAILWAY_GIT_COMMIT_SHA")
            or os.getenv("GIT_COMMIT_SHA")
            or os.getenv("SOURCE_COMMIT")
            or ""
        ).strip()[:12]
        or "dev"
    )


def _resolve_worker_origin() -> str:
    """Return the `worker_origin` tag stamped onto freshly-queued pipeline jobs.

    Why this exists: before the claim-RPC filter (migration
    20260429030000_claim_rpc_worker_origin_filter.sql), the shared Supabase
    `screenwire_pipeline_jobs` queue was drained by whichever worker polled
    first — so a Railway prod worker would happily claim a job queued from a
    local-dev laptop and then exit 1 silently because the project directory
    (`/home/ubuntu/.morpheuse-local-data/projects/...`) doesn't exist on
    Railway. The migration teaches the claim RPC to filter on
    `payload.worker_origin` so each worker only picks up jobs that target
    its own origin.

    Resolution order:
      1. `SCREENWIRE_WORKER_ORIGIN` — explicit override (mirrors the
         worker-side env var of the same name).
      2. `"local-dev"` if `SCREENWIRE_LOCAL_DEV` is truthy.
      3. `"deploy-hermetic-v2"` otherwise — matches the default used by
         `workers/supabase_pipeline_worker.py::WORKER_ORIGIN` so existing
         production rows are isolated from older retired workers.
    """
    explicit = str(os.getenv("SCREENWIRE_WORKER_ORIGIN") or "").strip()
    if explicit:
        return explicit
    if str(os.getenv("SCREENWIRE_LOCAL_DEV") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return "local-dev"
    return "deploy-hermetic-v2"


DEPLOY_WORKER_ORIGIN_ALIASES = {"deploy", "deploy-hermetic-v2"}
WORKER_HEALTH_TABLE = "worker_health_signals"


def _queue_job_worker_origin(job: dict[str, Any]) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    origin = str(payload.get("worker_origin") or payload.get("workerOrigin") or "").strip()
    # Untagged historical production rows predate the origin filter. Treat
    # them as the current deploy origin so stale running rows can be reclaimed
    # instead of blocking catch-up forever.
    return origin or "deploy-hermetic-v2"


def _queue_job_matches_current_worker_origin(job: dict[str, Any]) -> bool:
    current = _resolve_worker_origin()
    job_origin = _queue_job_worker_origin(job)
    if current in DEPLOY_WORKER_ORIGIN_ALIASES:
        return job_origin in DEPLOY_WORKER_ORIGIN_ALIASES
    return job_origin == current


def _positive_int_env(*names: str, default: int) -> int:
    for name in names:
        raw = str(os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError:
            continue
        if value > 0:
            return value
    return default


def _configured_worker_queue_capacity() -> int:
    return _positive_int_env(
        "SCREENWIRE_QUEUE_VISIBLE_WORKER_SLOTS",
        "SCREENWIRE_WORKER_MAX_CONCURRENT_JOBS",
        "MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS",
        default=4,
    )


async def _current_worker_queue_capacity(persistence: Any) -> int:
    """Return live queue capacity from worker heartbeats when available.

    The web process often does not share every worker-only Railway env var,
    so reading `worker_health_signals.concurrency_level` prevents the UI from
    assuming serial execution and calling a claimable job "waiting in queue".
    Falls back to env/default capacity when heartbeats are absent or stale.
    """
    configured = _configured_worker_queue_capacity()
    stale_seconds = _positive_int_env("SCREENWIRE_WORKER_HEALTH_STALE_SECONDS", default=90)
    threshold = (datetime.now(timezone.utc) - timedelta(seconds=stale_seconds)).isoformat()
    try:
        rows = await persistence.select_rows(
            WORKER_HEALTH_TABLE,
            columns="worker_name,concurrency_level,updated_at",
            filters={
                "service_name": "eq.worker",
                "updated_at": f"gte.{threshold}",
                "limit": "100",
            },
        )
    except Exception as exc:  # noqa: BLE001
        log_exception_with_context(
            "SupabasePersistence",
            "worker_capacity_lookup_failed",
            exc,
            level=logging.WARNING,
        )
        return configured
    capacity = 0
    for row in rows:
        try:
            capacity += max(1, int(row.get("concurrency_level") or 0))
        except (TypeError, ValueError):
            continue
    return capacity if capacity > 0 else configured


def _compute_queue_positions(
    running_rows: list[dict[str, Any]],
    queued_rows: list[dict[str, Any]],
    *,
    worker_capacity: int,
) -> dict[str, int]:
    """Compute visible queue positions with parallel worker slots.

    `0` means a worker slot is already available and the row is waiting only
    for the next claim poll. `1` means next after capacity frees. Older code
    added every running row ahead of every queued row, which was only correct
    for a serial worker.
    """
    running_count = len(running_rows)
    available_slots = max(int(worker_capacity or 1) - running_count, 0)
    queue_positions: dict[str, int] = {}
    for idx, queued_row in enumerate(queued_rows):
        row_id = str(queued_row.get("id") or "")
        if not row_id:
            continue
        queue_positions[row_id] = 0 if idx < available_slots else idx - available_slots + 1
    return queue_positions


def _parse_asset_event(path: Path) -> dict[str, Any] | None:
    try:
        rel_path = path.relative_to(PROJECT_DIR).as_posix()
    except ValueError:
        return None

    suffix = path.suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".mp4", ".mov", ".webm"}:
        return None

    url = _project_file_url(rel_path)
    if rel_path.startswith(f"{frame_composed_dir()}/"):
        frame_id = frame_id_from_frame_image_path(rel_path)
        return {"type": "frame_generated", "data": {"frameId": frame_id, "imageUrl": url}}
    if rel_path.startswith(f"{cast_composites_dir()}/"):
        entity_id = cast_id_from_composite_path(rel_path)
        return {"type": "entity_image_generated", "data": {"entityId": entity_id, "imageUrl": url}}
    if rel_path.startswith(f"{location_primary_dir()}/") or rel_path.startswith(f"{prop_generated_dir()}/"):
        return {"type": "entity_image_generated", "data": {"entityId": path.stem, "imageUrl": url}}
    if rel_path.startswith(f"{video_clips_dir()}/"):
        frame_id = frame_id_from_frame_video_path(rel_path)
        return {"type": "storyboard_generated", "data": {"frameId": frame_id, "imageUrl": url}}
    return None


def _record_project_asset_event(path: Path) -> None:
    global project_asset_revision, project_asset_event
    project_asset_revision += 1
    project_asset_event = _parse_asset_event(path)


def _notify_project_asset_event(path: Path) -> None:
    if server_loop is None:
        return
    try:
        server_loop.call_soon_threadsafe(_record_project_asset_event, path)
    except RuntimeError:
        return


# ---------------------------------------------------------------------------
# Module A: ManifestReconciler
# ---------------------------------------------------------------------------

class ManifestReconciler:
    """Single-writer pattern for project_manifest.json."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.manifest_path = project_dir / "project_manifest.json"
        self.queue_dir = project_dir / "dispatch" / "manifest_queue"
        self.dead_letters_dir = self.queue_dir / "dead_letters"
        self.queue: asyncio.Queue[dict] = asyncio.Queue()
        self.manifest: dict[str, Any] = {}
        self.observer: Optional[Observer] = None
        self._writer_task: Optional[asyncio.Task] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    # -- bootstrap ----------------------------------------------------------

    def load_manifest(self) -> None:
        if self.manifest_path.exists():
            self.manifest = json.loads(self.manifest_path.read_text())
            log("ManifestReconciler", f"Loaded manifest v{self.manifest.get('version', 0)}")
        else:
            self.manifest = {"version": 0, "frames": [], "cast": [], "locations": [], "props": [], "phases": {}}
            log("ManifestReconciler", "Initialized empty manifest")

    def start_watcher(self) -> None:
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        self.dead_letters_dir.mkdir(parents=True, exist_ok=True)

        handler = _ManifestQueueHandler(self)
        self.observer = Observer()
        self.observer.schedule(handler, str(self.queue_dir), recursive=False)
        self.observer.daemon = True
        self.observer.start()
        log("ManifestReconciler", f"Watching {self.queue_dir}")

    async def start_writer(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._writer_task = asyncio.create_task(self._writer_loop())

    async def stop(self) -> None:
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)
        if self._writer_task:
            self._writer_task.cancel()
            try:
                await self._writer_task
            except asyncio.CancelledError:
                pass

    # -- queue ingestion (called from watchdog thread) ----------------------

    def ingest_file(self, filepath: Path) -> None:
        if not filepath.suffix == ".json":
            return
        try:
            text = filepath.read_text()
            text = re.sub(r"^```\w*\n|\n```$", "", text.strip())
            data = json.loads(text)
        except (json.JSONDecodeError, Exception) as exc:
            dest = self.dead_letters_dir / filepath.name
            filepath.rename(dest)
            log("ManifestReconciler", f"Bad file → dead_letters: {filepath.name} ({exc})")
            return

        # Push into async queue from sync context (thread-safe)
        try:
            if self.loop is not None:
                self.loop.call_soon_threadsafe(self.queue.put_nowait, data)
            else:
                self.queue.put_nowait(data)
        except asyncio.QueueFull:
            log("ManifestReconciler", f"Queue full, dropping {filepath.name}")
        filepath.unlink(missing_ok=True)
        log("ManifestReconciler", f"Queued update from {filepath.name}")

    # -- writer loop --------------------------------------------------------

    async def _writer_loop(self) -> None:
        log("ManifestReconciler", "Writer loop started")
        while True:
            data = await self.queue.get()
            try:
                self._apply_updates(data)
                self.manifest["version"] = self.manifest.get("version", 0) + 1
                self._atomic_write()
                log("ManifestReconciler", f"Manifest updated to v{self.manifest['version']}")
            except Exception as exc:
                log("ManifestReconciler", f"Error applying update: {exc}")

    def _apply_updates(self, data: dict) -> None:
        for update in data.get("updates", []):
            target = update.get("target")
            set_dict = update.get("set", {})

            if target == "frame":
                self._merge_by_key("frames", "frameId", update.get("frameId"), set_dict)
            elif target == "cast":
                self._merge_by_key("cast", "castId", update.get("castId"), set_dict)
            elif target == "location":
                self._merge_by_key("locations", "locationId", update.get("locationId"), set_dict)
            elif target == "prop":
                self._merge_by_key("props", "propId", update.get("propId"), set_dict)
            elif target == "dialogue":
                self._update_dialogue(update.get("dialogueId"), set_dict)
            elif target == "phase":
                phases = self.manifest.setdefault("phases", {})
                phase_id = update.get("phaseId")
                phases.setdefault(phase_id, {}).update(set_dict)
            elif target == "project":
                self.manifest.update(set_dict)
            else:
                log("ManifestReconciler", f"Unknown target: {target}")

    def _merge_by_key(self, collection: str, key_field: str, key_value: str, set_dict: dict) -> None:
        items = self.manifest.setdefault(collection, [])
        for item in items:
            if item.get(key_field) == key_value:
                item.update(set_dict)
                return
        # Not found — create entry
        new_item = {key_field: key_value}
        new_item.update(set_dict)
        items.append(new_item)

    def _update_dialogue(self, dialogue_id: str, set_dict: dict) -> None:
        dialogue_path = self.project_dir / "dialogue.json"
        if dialogue_path.exists():
            dialogue_data = json.loads(dialogue_path.read_text())
        else:
            dialogue_data = {"dialogue": []}

        if isinstance(dialogue_data, dict):
            lines = dialogue_data.setdefault("dialogue", [])
        elif isinstance(dialogue_data, list):
            lines = dialogue_data
            dialogue_data = {"dialogue": lines}
        else:
            lines = []
            dialogue_data = {"dialogue": lines}

        for item in lines:
            if item.get("dialogueId") == dialogue_id:
                item.update(set_dict)
                break
        else:
            new_item = {"dialogueId": dialogue_id}
            new_item.update(set_dict)
            lines.append(new_item)

        tmp = dialogue_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dialogue_data, indent=2))
        os.replace(tmp, dialogue_path)

    def _atomic_write(self) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.manifest, indent=2))
        os.replace(tmp, self.manifest_path)


class _ManifestQueueHandler(FileSystemEventHandler):
    def __init__(self, reconciler: ManifestReconciler) -> None:
        self.reconciler = reconciler

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self.reconciler.ingest_file(Path(event.src_path))


# ---------------------------------------------------------------------------
# Module B: Sentinel (simplified MVP — logging only)
# ---------------------------------------------------------------------------

class Sentinel:
    """Watches key project directories and logs file creation events.
    Also auto-tags images in cast/location/prop directories with entity names.
    """

    WATCH_SUBDIRS = [video_clips_dir(), frame_composed_dir(), "audio/dialogue", "dispatch/flags"]
    # Directories where images get auto-tagged with entity names
    TAG_SUBDIRS = {
        cast_composites_dir(): "cast",
        location_primary_dir(): "location",
        prop_generated_dir(): "prop",
        "assets/active/mood": "mood",
    }

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.observer: Optional[Observer] = None

    def start(self) -> None:
        handler = _SentinelHandler()
        self.observer = Observer()
        for subdir in self.WATCH_SUBDIRS:
            watch_path = self.project_dir / subdir
            watch_path.mkdir(parents=True, exist_ok=True)
            self.observer.schedule(handler, str(watch_path), recursive=False)
            log("Sentinel", f"Watching {watch_path}")

        # Auto-tag watchers for image directories
        for subdir, entity_type in self.TAG_SUBDIRS.items():
            watch_path = self.project_dir / subdir
            watch_path.mkdir(parents=True, exist_ok=True)
            tag_handler = _ImageTagHandler(entity_type, self.project_dir)
            self.observer.schedule(tag_handler, str(watch_path), recursive=False)
            log("Sentinel", f"Auto-tag watching: {watch_path}")

        self.observer.daemon = True
        self.observer.start()

    def stop(self) -> None:
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)


class _SentinelHandler(FileSystemEventHandler):
    def _handle_path(self, path: Path) -> None:
        if path.suffix == ".tmp":
            return
        try:
            if path.stat().st_size == 0:
                return
        except OSError:
            return
        log("Sentinel", f"New file: {path}")
        _notify_project_asset_event(path)

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.src_path))

    def on_moved(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.dest_path))


class _ImageTagHandler(FileSystemEventHandler):
    """Auto-tags images with entity names when they appear in watched directories."""

    def __init__(self, entity_type: str, project_dir: Path) -> None:
        self.entity_type = entity_type
        self.project_dir = project_dir

    def _handle_path(self, path: Path) -> None:
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            return
        if path.suffix == ".tmp":
            return
        # Delay to ensure file is fully written
        import time
        time.sleep(0.5)
        try:
            if not path.exists() or path.stat().st_size == 0:
                return
        except OSError:
            return
        try:
            from image_tagger import resolve_label, tag_image
            label = resolve_label(path, self.entity_type, self.project_dir)
            tag_image(path, label, self.project_dir)
        except Exception as exc:
            log("ImageTagger", f"Failed to tag {path.name}: {exc}")
        _notify_project_asset_event(path)

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.src_path))

    def on_moved(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.dest_path))


# ---------------------------------------------------------------------------
# Module C: Agent Process Manager
# ---------------------------------------------------------------------------

class AgentProcessManager:
    """Spawn, message, and kill local Grok-backed agent subprocesses."""

    def __init__(self) -> None:
        self.registry: dict[str, asyncio.subprocess.Process] = {}

    async def spawn_agent(
        self,
        agent_id: str,
        system_prompt: str,
        cwd: str,
        model: str = DEFAULT_REASONING_MODEL,
    ) -> asyncio.subprocess.Process:
        env = dict(os.environ)
        existing_pythonpath = env.get("PYTHONPATH", "")
        repo_root = str(APP_DIR)
        env["PYTHONPATH"] = repo_root if not existing_pythonpath else f"{repo_root}{os.pathsep}{existing_pythonpath}"
        cmd = [
            sys.executable,
            "-m", "llm.agent_runner",
            "--system-prompt", system_prompt,
            "--dangerously-skip-permissions",
            "--output-format", "stream-json",
            "--model", model,
            "--task-hint", agent_id,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=env,
        )
        self.registry[agent_id] = proc
        log("AgentProcessManager", f"Spawned agent '{agent_id}' (pid={proc.pid})")
        return proc

    async def send_directive(self, agent_id: str, message: str) -> None:
        proc = self.registry.get(agent_id)
        if proc is None or proc.stdin is None:
            raise ValueError(f"Agent '{agent_id}' not found or stdin unavailable")
        proc.stdin.write(f"{message}\n".encode())
        await proc.stdin.drain()
        log("AgentProcessManager", f"Sent directive to '{agent_id}'")

    async def kill_agent(self, agent_id: str) -> None:
        proc = self.registry.pop(agent_id, None)
        if proc is None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        log("AgentProcessManager", f"Killed agent '{agent_id}'")

    async def kill_all(self) -> None:
        agent_ids = list(self.registry.keys())
        for agent_id in agent_ids:
            await self.kill_agent(agent_id)
        log("AgentProcessManager", "All agents killed")

    def get_status(self, agent_id: str) -> str:
        proc = self.registry.get(agent_id)
        if proc is None:
            return "dead"
        return "alive" if proc.returncode is None else "dead"


# ---------------------------------------------------------------------------
# Singletons
# ---------------------------------------------------------------------------

reconciler = ManifestReconciler(SINGLE_PROJECT_DIR) if SINGLE_PROJECT_DIR is not None else None
sentinel = Sentinel(SINGLE_PROJECT_DIR) if SINGLE_PROJECT_DIR is not None else None
agent_mgr = AgentProcessManager()
http_client: httpx.AsyncClient | None = None  # initialized in lifespan
ui_pipeline_jobs: dict[str, dict[str, Any]] = {}
_scheduled_job_sync_tasks: set[asyncio.Task[Any]] = set()
_video_preflight_repair_tasks: set[asyncio.Task[Any]] = set()
_queue_prelaunch_tasks: set[asyncio.Task[Any]] = set()
_catchup_last_run: dict[str, tuple[float, str]] = {}
_video_preflight_repair_cooldown: dict[str, float] = {}
server_loop: asyncio.AbstractEventLoop | None = None
project_asset_revision = 0
project_asset_event: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Retry predicate — only retry on 429 / 500 / 503
# ---------------------------------------------------------------------------

def _retryable_status(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 503)
    return False


_gateway_retry = retry(
    retry=retry_if_exception(_retryable_status),
    wait=wait_exponential(min=2, max=30),
    stop=stop_after_attempt(3),
    reraise=True,
)


# ---------------------------------------------------------------------------
# Layer 1: Programmatic Gateway — Request / Response Models
# ---------------------------------------------------------------------------

class GenerateImageRequest(BaseModel):
    prompt: str
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    cast_id: Optional[str] = None       # handler: identifies cast member for output naming
    media_style: Optional[str] = None   # handler: triggers live-action upscale when set
    run_id: Optional[str] = None
    phase: str = ""


class EditImageRequest(BaseModel):
    """Edit an existing image via nano-banana model chain (nano-banana-2 → pro → base).

    The source image is uploaded as the primary image_input, and the prompt
    describes the desired edit/transformation.
    """
    input_path: str  # source image to edit
    prompt: str      # edit instruction
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    image_search: bool = False  # Google Image Search grounding for visual context
    google_search: bool = False  # Google Web Search grounding for real-time info
    run_id: Optional[str] = None
    phase: str = ""


class FreshGenerationRequest(BaseModel):
    """Generate a new image via nano-banana model chain with optional reference images.

    Optionally accepts reference_images (local paths or URLs) for style/subject
    guidance without requiring a source image to edit.
    """
    prompt: str
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    image_search: bool = False  # Google Image Search grounding for visual context
    google_search: bool = False  # Google Web Search grounding for real-time info
    run_id: Optional[str] = None
    phase: str = ""


class XAIImageRequest(BaseModel):
    """Generate/edit a still image through xAI's native image API."""

    prompt: str
    size: str = "auto"
    output_path: str
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    resolution: str = "1k"
    model: Optional[str] = None
    frame_id: Optional[str] = ""
    asset_id: Optional[str] = ""
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False
    rescue_reason: str = ""


class GenerateVideoRequest(BaseModel):
    prompt: str
    image_path: Optional[str] = None
    reference_images: list[str] = Field(default_factory=list)
    prompt_sheet_video_text: str = ""
    duration: float = 5
    resolution: str = "720p"
    output_path: str
    extra_params: dict[str, Any] = Field(default_factory=dict)
    frame_id: Optional[str] = None       # handler: identifies frame for output naming
    dialogue_text: Optional[str] = None  # handler: prefixed before prompt for lip-sync
    run_id: Optional[str] = None
    phase: str = ""


class ExtendVideoRequest(BaseModel):
    prompt: str = ""
    video_path: str
    duration: float = 5
    output_path: str
    extra_params: dict[str, Any] = Field(default_factory=dict)
    run_id: Optional[str] = None
    phase: str = ""


class UploadToReplicateRequest(BaseModel):
    file_path: str


class SpawnAgentRequest(BaseModel):
    agent_id: str
    system_prompt: str
    cwd: str
    model: str = DEFAULT_REASONING_MODEL


class SendDirectiveRequest(BaseModel):
    agent_id: str
    message: str


class KillAgentRequest(BaseModel):
    agent_id: str


class UIChatMessageRequest(BaseModel):
    content: str
    mode: str = "suggest"
    focusTarget: Optional[dict[str, Any]] = None
    focusTargets: list[dict[str, Any]] = Field(default_factory=list)
    conversationId: Optional[str] = None


class UIFocusRequest(BaseModel):
    focus: Optional[dict[str, Any]] = None


class UIConversationCreateRequest(BaseModel):
    title: Optional[str] = None


class UIConversationRenameRequest(BaseModel):
    title: str


class UIApprovalRequest(BaseModel):
    gate: str


class UIChangeRequest(BaseModel):
    gate: str
    feedback: str


class UIGraphNodePatchRequest(BaseModel):
    updates: dict[str, Any] = Field(default_factory=dict)


class UIEntityCreateRequest(BaseModel):
    type: str
    name: str
    description: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class UIEntityUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class UIContextIdeaRequest(BaseModel):
    sourceText: str = ""


class TimelineFrameUpdateRequest(BaseModel):
    duration: Optional[float] = None
    prompt: Optional[str] = None
    dialogueId: Optional[str] = None
    trimStart: Optional[float] = None
    trimEnd: Optional[float] = None


class TimelineExpandRequest(BaseModel):
    direction: str = "after"


class TimelineDialogueUpdateRequest(BaseModel):
    text: Optional[str] = None
    character: Optional[str] = None
    startFrame: Optional[int] = None
    endFrame: Optional[int] = None
    duration: Optional[float] = None


class TimelineFrameEditRequest(BaseModel):
    prompt: str


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    global http_client, server_loop
    http_client = httpx.AsyncClient(timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=15.0))
    server_loop = asyncio.get_running_loop()
    persistence = get_supabase_persistence(http_client)
    # Forward every WARNING+ log_event from handlers/base, web gateway,
    # server.py, and the pipeline into screenwire_pipeline_events so the
    # UI's Recent Failures panel and SQL queries see them all.
    try:
        from supabase_persistence import install_pipeline_event_sink

        install_pipeline_event_sink()
    except Exception:  # pragma: no cover - defensive, should never block boot
        pass

    # Team Console usage tracker: drains usage_jobs + token_usage writes
    # on this event loop so /internal/generate-* endpoints and downstream
    # xAI / Replicate calls can fire cost rows without blocking.
    try:
        from usage_tracking import install_usage_tracker

        install_usage_tracker()
    except Exception:  # pragma: no cover - tracking is advisory
        pass

    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    log(
        "Engine",
        "ScreenWire AI engine starting",
        hosted_mode=HOSTED_MODE,
        projects_root=str(PROJECTS_ROOT),
        single_project_dir=str(SINGLE_PROJECT_DIR) if SINGLE_PROJECT_DIR is not None else None,
        execution_mode=SCREENWIRE_EXECUTION_MODE,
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
                # Pull before push. In hosted per-user mode, the worker
                # writes authoritative graph updates to Supabase during
                # Phase N runs while this sidecar holds a potentially-
                # stale copy on disk. `ensure_project(include_graph_snapshot=True)`
                # would otherwise upload our stale local copy and clobber
                # the worker's fresh one — surfacing as composed frames
                # disappearing from the UI right after a sidecar restart.
                if prefer_remote_graph_source():
                    sync_graph_snapshot_to_local(bootstrap_dir, force=True)
                await persistence.ensure_project(bootstrap_dir, include_graph_snapshot=True)
                log("Engine", "Supabase persistence bootstrap succeeded", project_id=bootstrap_dir.name)
            else:
                log("Engine", "Supabase persistence enabled without a bootstrap project")
        except Exception as exc:
            logging.getLogger("Engine").exception("Supabase persistence bootstrap failed", extra={"event": "supabase_bootstrap_failed"})

    log("Engine", "ScreenWire AI engine started")

    yield

    # Shutdown
    if ENABLE_MANIFEST_QUEUE and reconciler is not None:
        await reconciler.stop()
    if sentinel is not None:
        sentinel.stop()
    await agent_mgr.kill_all()
    for task_set in (_video_preflight_repair_tasks, _queue_prelaunch_tasks, _scheduled_job_sync_tasks):
        pending = [task for task in task_set if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        task_set.clear()

    if persistence is not None:
        await persistence.aclose()
    await http_client.aclose()
    server_loop = None
    log("Engine", "Engine shut down cleanly")


app = FastAPI(title="ScreenWire AI Engine", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _record_ui_route_audit(project_dir: Path | None, project_id: str | None, event: dict[str, Any]) -> None:
    if project_dir is None or not project_id:
        return
    try:
        append_ui_event(project_dir, event)
        write_ui_phase_report(project_id, project_dir)
    except Exception:
        logging.getLogger("HTTP").warning(
            "Failed to persist UI route audit",
            extra={
                "event": "ui_route_audit_failed",
                "project_id": project_id,
                "fields": {"path": event.get("path"), "method": event.get("method")},
            },
            exc_info=True,
        )


@app.middleware("http")
async def ui_route_audit_middleware(request: Request, call_next):
    path = request.url.path
    is_ui_route = path.startswith("/api/projects/")
    started = datetime.now(timezone.utc)
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request_token = _request_id_var.set(request_id)
    # Pillar 1.3 — bind a cross-service correlation_id on every inbound
    # request. Honour an upstream x-correlation-id header (set by the web
    # gateway when it proxies a request that originated elsewhere) so a
    # single ID threads from browser -> gateway -> sidecar -> worker. If no
    # header is present we generate a fresh UUID4. The same ID lands in
    # pipeline_events JSONB details and in the [cid=...] prefix on every
    # stdout line, making `grep <id> <railway_log>` a one-step operator drill.
    inbound_cid = (
        request.headers.get("x-correlation-id")
        or request.headers.get("x-screenwire-correlation-id")
        or request_id
    )
    correlation_tokens = bind_correlation_id(inbound_cid, "web")
    # Bind the authenticated user identity for the lifetime of this
    # request so background jobs spawned via asyncio.create_task (notably
    # _sync_job_state_to_supabase) can stamp owner attribution onto
    # screenwire_pipeline_jobs writes. Without this, every queue-write
    # path that fires from a request handler (phase spawn, cancel, retry,
    # progress sync) lands rows with owner_user_id=null, breaking RLS,
    # multi-tenant scoping, and per-user worker routing.
    user_token = _request_user_var.set(current_request_user(request))
    project_token: contextvars.Token[Path | None] | None = None
    project_id = _extract_project_id_from_path(path)
    project_dir: Path | None = None

    try:
        if project_id is not None:
            project_dir = await _ensure_project_dir_async(project_id)
            project_token = _set_project_context(project_dir)
        elif path.startswith("/api/project/"):
            project_dir = await _ensure_default_project_dir_async()
            project_token = _set_project_context(project_dir)
    except Exception:
        _request_user_var.reset(user_token)
        reset_correlation_id(correlation_tokens)
        _request_id_var.reset(request_token)
        raise

    try:
        log(
            "HTTP",
            "Handling request",
            request_id=request_id,
            method=request.method,
            path=path,
            query=str(request.url.query or ""),
            project_id=project_id or (project_dir.name if project_dir is not None else None),
        )
        response = await call_next(request)
    except Exception as exc:
        if is_ui_route:
            duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
            _record_ui_route_audit(
                project_dir,
                project_id or (project_dir.name if project_dir is not None else None),
                {
                    "projectId": project_id or (project_dir.name if project_dir is not None else None),
                    "method": request.method,
                    "path": path,
                    "gate": classify_ui_gate(path),
                    "statusCode": 500,
                    "ok": False,
                    "durationMs": round(duration_ms, 2),
                    "error": str(exc),
                },
            )
        logging.getLogger("HTTP").exception(
            "Request failed",
            extra={
                "event": "http_request_failed",
                "request_id": request_id,
                "project_id": project_id or (project_dir.name if project_dir is not None else None),
                "fields": {
                    "method": request.method,
                    "path": path,
                },
            },
        )
        if project_token is not None:
            _project_dir_var.reset(project_token)
        _request_user_var.reset(user_token)
        reset_correlation_id(correlation_tokens)
        _request_id_var.reset(request_token)
        raise

    if is_ui_route:
        duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        _record_ui_route_audit(
            project_dir,
            project_id or (project_dir.name if project_dir is not None else None),
            {
                "projectId": project_id or (project_dir.name if project_dir is not None else None),
                "method": request.method,
                "path": path,
                "gate": classify_ui_gate(path),
                "statusCode": response.status_code,
                "ok": response.status_code < 400,
                "durationMs": round(duration_ms, 2),
            },
        )

    duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
    response.headers["x-request-id"] = request_id
    # Pillar 1.3 — echo the correlation_id so downstream callers (browser,
    # curl, gateway) can stash it alongside the request and supply it again
    # on retries to keep the trace chain intact.
    response.headers["x-correlation-id"] = current_correlation_id()
    log(
        "HTTP",
        "Completed request",
        request_id=request_id,
        method=request.method,
        path=path,
        status_code=response.status_code,
        duration_ms=round(duration_ms, 2),
        project_id=project_id or (project_dir.name if project_dir is not None else None),
    )
    if project_token is not None:
        _project_dir_var.reset(project_token)
    _request_user_var.reset(user_token)
    reset_correlation_id(correlation_tokens)
    _request_id_var.reset(request_token)

    return response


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
    p = Path(output_path)
    if not p.is_absolute():
        p = PROJECT_DIR / p
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


_IMAGE_SIZE_ASPECT_MAP = {
    "landscape_16_9": "16:9",
    "landscape_4_3": "4:3",
    "landscape_3_2": "3:2",
    "portrait_9_16": "9:16",
    "portrait_3_4": "3:4",
    "portrait_2_3": "2:3",
    "square": "1:1",
    "square_hd": "1:1",
}


def _project_aspect_ratio(project_dir: Path | None = None) -> str:
    base = project_dir or PROJECT_DIR
    for name in ("onboarding_config.json", "project_manifest.json"):
        path = base / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        project = data.get("project") if isinstance(data, dict) and isinstance(data.get("project"), dict) else {}
        for value in (
            data.get("aspectRatio") if isinstance(data, dict) else None,
            data.get("aspect_ratio") if isinstance(data, dict) else None,
            project.get("aspectRatio"),
            project.get("aspect_ratio"),
        ):
            ar = str(value or "").strip()
            if ar in {"16:9", "9:16", "4:3", "3:2", "1:1"}:
                return ar
    return ""


def _infer_xai_image_aspect_ratio(
    output: Path,
    *,
    size: str = "auto",
    frame_id: str = "",
    asset_id: str = "",
) -> str:
    """Choose the closest xAI aspect ratio for the item being rescued."""
    requested = str(size or "").strip().lower()
    if requested in _IMAGE_SIZE_ASPECT_MAP:
        return _IMAGE_SIZE_ASPECT_MAP[requested]
    if ":" in requested and requested != "auto":
        return requested

    descriptor: tuple[str, str] | None = None
    try:
        descriptor = entity_descriptor_from_relative_path(output.relative_to(PROJECT_DIR))
    except ValueError:
        descriptor = entity_descriptor_from_relative_path(output)

    asset_kind = str((descriptor or ("", ""))[0])
    entity_id = str((descriptor or ("", ""))[1])
    target_id = (asset_id or frame_id or entity_id).strip().lower()
    project_ar = _project_aspect_ratio(PROJECT_DIR)

    if asset_kind == "cast_asset" or target_id.startswith("cast_"):
        return "9:16"
    if asset_kind == "frame_image" or target_id.startswith("f_"):
        return "16:9"
    if asset_kind in {"location_asset", "prop_asset"} or target_id.startswith(("loc_", "prop_")):
        return project_ar or "16:9"
    if "storyboard" in str(output).replace("\\", "/").lower() or target_id.startswith(("storyboard", "grid_")):
        return "1:1"
    return project_ar or "16:9"


def _publish_handler_output(
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> Path:
    """Publish a handler-owned output path to the caller-requested path.

    Canonical handlers write to paths derived from `media_paths.py`. Internal
    CLI tools can still request an explicit output path; keeping the relocation
    in one helper makes that compatibility bridge visible and auditable.
    """
    if generated_path is None:
        raise HTTPException(
            status_code=502,
            detail={
                "error": f"{handler} succeeded without an output path",
                "asset_id": asset_id,
                "failure_type": "HANDLER_CONTRACT_ERROR",
            },
        )
    generated = Path(generated_path)
    if generated.resolve() != requested_output.resolve():
        requested_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(generated), str(requested_output))
    return requested_output


LOCKED_ENTITY_IMAGE_STATUSES = {"user_uploaded", "agent_locked"}


def _entity_type_for_asset_kind(asset_kind: str) -> str:
    if asset_kind == "location_asset":
        return "location"
    if asset_kind == "prop_asset":
        return "prop"
    return "cast"


def _entity_reference_status(project_dir: Path, entity_type: str, entity_id: str) -> tuple[str, str]:
    try:
        from graph.store import GraphStore

        graph = GraphStore(project_dir).load()
    except Exception:
        return "", ""

    if entity_type == "cast":
        node = graph.cast.get(entity_id)
        return (
            str(getattr(node, "composite_status", "") or "").strip().lower(),
            str(getattr(node, "composite_path", "") or "").strip(),
        )
    if entity_type == "location":
        node = graph.locations.get(entity_id)
        return (
            str(getattr(node, "image_status", "") or "").strip().lower(),
            str(getattr(node, "primary_image_path", "") or "").strip(),
        )
    node = graph.props.get(entity_id)
    return (
        str(getattr(node, "image_status", "") or "").strip().lower(),
        str(getattr(node, "image_path", "") or "").strip(),
    )


def _entity_reference_is_locked(project_dir: Path, entity_type: str, entity_id: str, output: Path) -> bool:
    status, rel_path = _entity_reference_status(project_dir, entity_type, entity_id)
    if status not in LOCKED_ENTITY_IMAGE_STATUSES:
        return False
    try:
        requested_rel = output.relative_to(project_dir).as_posix()
    except ValueError:
        requested_rel = output.as_posix()
    return not rel_path or rel_path == requested_rel


def _temp_handler_output_dir(project_dir: Path, category: str, entity_id: str) -> Path:
    root = project_dir / ".tmp" / "handler_outputs"
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{category}_{entity_id}_", dir=str(root)))


def _publish_batch_handler_output(
    entry: dict[str, Any],
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> bool:
    """Publish one batch item without letting a bad item abort the batch."""
    try:
        _publish_handler_output(generated_path, requested_output, handler=handler, asset_id=asset_id)
        return True
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        entry["success"] = False
        entry["error"] = detail.get("error") or f"{handler} output publish failed"
        entry["error_detail"] = detail
        return False
    except Exception as exc:
        entry["success"] = False
        entry["error"] = f"{handler} output publish failed"
        entry["error_detail"] = {
            "error": str(exc),
            "asset_id": asset_id,
            "failure_type": "OUTPUT_PUBLISH_ERROR",
        }
        return False


def _batch_response(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    succeeded = sum(1 for entry in results if entry.get("success") is True)
    return {
        "results": results,
        "total": total,
        "succeeded": succeeded,
        "failed": total - succeeded,
    }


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
        project["status"] = _pipeline_status_for_phase(target_phase)
        project["progress"] = max(
            int(project.get("progress") or 0),
            int(active_worker.get("progress") or 0),
        )
        snapshot["project"] = project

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
        except Exception:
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

    return {
        "title": project_name,
        "logline": first_line or f"{project_name} concept",
        "synopsis": source_summary,
        "tone": tone,
        "genre": genre_text,
        "sourceText": source_summary,
        "sourceDocuments": _build_source_documents(project_dir),
    }


async def _workspace_snapshot_async(project_id: str) -> dict[str, Any]:
    # Pull the latest coordination files from Supabase Storage before
    # computing the snapshot so the WS loop + every workspace GET see
    # the worker's most recent manifest / graph writes. Per-project TTL
    # makes this safe to call on the 1 s / 5 s WS cadence — see
    # _refresh_project_scaffold docstring for the rationale.
    await _refresh_project_scaffold(project_id)
    workers = await _project_workers_payload_async(project_id)
    return _workspace_snapshot(project_id, workers=workers)


def _chat_history_path() -> Path:
    """Legacy single-conversation history path. Kept only for migration."""
    path = PROJECT_DIR / "logs" / "ui_chat_history.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# Multi-conversation storage. The agent-chat surface used to keep one
# flat list per project (logs/ui_chat_history.json). Operators reported
# losing context when leaving and returning, plus no way to fork a new
# topic without nuking the old. New layout:
#
#   logs/morpheus_conversations/
#     index.json                  # [{id, title, created_at, updated_at,
#                                 #   message_count, preview}, ...]
#     <conversation_id>.json      # the per-conversation message list
#
# On first read after the migration ships, the legacy single-history
# file is folded into one conversation labeled "Initial conversation"
# so no message is lost.
def _conversations_dir() -> Path:
    path = PROJECT_DIR / "logs" / "morpheus_conversations"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _conversations_index_path() -> Path:
    return _conversations_dir() / "index.json"


def _conversation_path(conversation_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", conversation_id or "")
    if not safe:
        raise ValueError(f"invalid conversation_id: {conversation_id!r}")
    return _conversations_dir() / f"{safe}.json"


def _new_conversation_id() -> str:
    return f"conv_{int(datetime.now(timezone.utc).timestamp() * 1000)}"


def _load_conversations_index() -> list[dict[str, Any]]:
    data = load_json(_conversations_index_path(), [])
    return data if isinstance(data, list) else []


def _save_conversations_index(index: list[dict[str, Any]]) -> None:
    path = _conversations_index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")


def _load_conversation_history(conversation_id: str) -> list[dict[str, Any]]:
    data = load_json(_conversation_path(conversation_id), [])
    return data if isinstance(data, list) else []


def _save_conversation_history(conversation_id: str, history: list[dict[str, Any]]) -> None:
    path = _conversation_path(conversation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    # Sync to Supabase Storage so the conversation survives sidecar
    # restarts and is queryable from any pod (including the team
    # console + audit tooling). Best-effort: if persistence isn't
    # configured or upload fails, the local write still landed and
    # the next chat read from this sidecar serves correctly.
    try:
        rel = path.relative_to(PROJECT_DIR).as_posix()
        # Fire-and-forget — pre-existing pattern in /api/projects/{id}/concept
        # for other text-document syncs. The sync coroutine guards
        # internally against a missing persistence layer.
        asyncio.create_task(_sync_project_asset_if_needed(PROJECT_DIR, rel))
    except Exception as exc:
        logging.getLogger("ChatPersistence").debug(
            "conversation_sync_dispatch_failed: %s", exc,
        )


def _conversation_preview(history: list[dict[str, Any]]) -> str:
    for message in history:
        if message.get("role") == "user":
            content = str(message.get("content") or "").strip()
            if content:
                return content[:120]
    return ""


def _touch_conversation_in_index(
    conversation_id: str,
    *,
    title: str | None = None,
    preview: str | None = None,
    message_count: int | None = None,
) -> dict[str, Any]:
    index = _load_conversations_index()
    now = datetime.now(timezone.utc).isoformat()
    for entry in index:
        if entry.get("id") == conversation_id:
            entry["updated_at"] = now
            if title is not None:
                entry["title"] = title
            if preview is not None:
                entry["preview"] = preview
            if message_count is not None:
                entry["message_count"] = int(message_count)
            _save_conversations_index(index)
            return entry
    # Not in index → seed a new entry.
    entry = {
        "id": conversation_id,
        "title": title or "New conversation",
        "created_at": now,
        "updated_at": now,
        "message_count": int(message_count or 0),
        "preview": preview or "",
    }
    index.append(entry)
    _save_conversations_index(index)
    return entry


def _ensure_default_conversation() -> str:
    """Return the id of an existing conversation, creating/migrating one if none.

    Two seed paths:
      1. Legacy ui_chat_history.json present, no conversations folder yet
         → migrate that flat history into a single "Initial conversation".
      2. Nothing present → create an empty "New conversation" so the UI
         always has a current conversation to write into.
    """
    index = _load_conversations_index()
    if index:
        # Sort by updated_at descending so the most-recent is the default.
        index_sorted = sorted(
            index,
            key=lambda entry: entry.get("updated_at") or "",
            reverse=True,
        )
        return str(index_sorted[0].get("id"))

    legacy_path = _chat_history_path()
    legacy_history: list[dict[str, Any]] = []
    if legacy_path.exists():
        legacy_data = load_json(legacy_path, [])
        if isinstance(legacy_data, list) and legacy_data:
            legacy_history = legacy_data

    conversation_id = _new_conversation_id()
    if legacy_history:
        _save_conversation_history(conversation_id, legacy_history)
        _touch_conversation_in_index(
            conversation_id,
            title="Initial conversation",
            preview=_conversation_preview(legacy_history),
            message_count=len(legacy_history),
        )
    else:
        _save_conversation_history(conversation_id, [])
        _touch_conversation_in_index(
            conversation_id,
            title="New conversation",
            preview="",
            message_count=0,
        )
    return conversation_id


def _resolve_conversation_id(conversation_id: str | None) -> str:
    """Map an optional caller-provided conversation_id to a real one.

    A null id seeds the default (which may be the legacy migration). An
    id that doesn't exist on disk also falls back to the default — this
    keeps the UI from getting stuck on a stale id from localStorage.
    """
    if conversation_id:
        try:
            if _conversation_path(conversation_id).exists():
                return conversation_id
        except ValueError:
            pass
    return _ensure_default_conversation()


def _load_chat_history(conversation_id: str | None = None) -> list[dict[str, Any]]:
    """Return the message list for the given (or default) conversation."""
    conv_id = _resolve_conversation_id(conversation_id)
    return _load_conversation_history(conv_id)


def _save_chat_history(history: list[dict[str, Any]], conversation_id: str | None = None) -> None:
    conv_id = _resolve_conversation_id(conversation_id)
    _save_conversation_history(conv_id, history)
    _touch_conversation_in_index(
        conv_id,
        preview=_conversation_preview(history),
        message_count=len(history),
    )


def _chat_focus_path() -> Path:
    path = PROJECT_DIR / "logs" / "ui_chat_focus.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _save_chat_focus(focus: dict[str, Any] | None) -> None:
    target = _chat_focus_path()
    # Atomic write: temp file + os.replace, mirroring `graph/store.py::save`
    # and `workspace_api.save_workspace_state`. A crash mid-write would leave
    # an empty / partially-written ui_chat_focus.json — and the loader treats
    # that as "no focus", silently losing the user's selection on next read.
    fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp", prefix=f"{target.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"focus": focus}, indent=2) + "\n")
        os.replace(tmp_path, str(target))
    except Exception:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _workspace_state() -> dict[str, Any]:
    return load_workspace_state(PROJECT_DIR)


def _save_workspace_state_file(state: dict[str, Any]) -> None:
    save_workspace_state(PROJECT_DIR, state)


_CHAT_COORDINATION_FILES = (
    "graph/narrative_graph.json",
    "project_manifest.json",
    "logs/ui_workspace_state.json",
)


def _coordination_file_signature(project_dir: Path) -> dict[str, tuple[int, int] | None]:
    signature: dict[str, tuple[int, int] | None] = {}
    for rel_path in _CHAT_COORDINATION_FILES:
        target = project_dir / rel_path
        try:
            stat = target.stat()
        except OSError:
            signature[rel_path] = None
            continue
        signature[rel_path] = (int(stat.st_mtime_ns), int(stat.st_size))
    return signature


async def _sync_changed_chat_coordination_files(
    project_dir: Path,
    before_signature: dict[str, tuple[int, int] | None],
) -> None:
    """Flush graph/manifest edits before the client rehydrates workspace."""
    after_signature = _coordination_file_signature(project_dir)
    changed = [
        rel_path
        for rel_path, signature in after_signature.items()
        if signature is not None and signature != before_signature.get(rel_path)
    ]
    if not changed:
        return

    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return

    if "graph/narrative_graph.json" in changed:
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason="morpheus_chat_edit")
        except Exception as exc:
            log_exception_with_context(
                "SupabasePersistence",
                "chat_graph_snapshot_sync_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
            )

    for rel_path in changed:
        await _sync_project_asset_if_needed(project_dir, rel_path)


def _timeline_overrides() -> dict[str, Any]:
    return load_timeline_overrides(PROJECT_DIR)


def _save_timeline_overrides(overrides: dict[str, Any]) -> None:
    save_timeline_overrides(PROJECT_DIR, overrides)


def _timeline_prompt_path(frame_id: str, kind: str) -> Path:
    root = PROJECT_DIR / ("video" if kind == "video" else "frames") / "prompts"
    return root / f"{frame_id}_{kind}.json"


def _normalize_timeline_duration(value: float | int | None) -> float:
    try:
        numeric = float(value if value is not None else 5)
    except Exception:
        numeric = 5.0
    return round(max(2.0, min(10.0, numeric)), 1)


def _normalize_video_request_duration(value: float | int | None) -> int:
    try:
        numeric = float(value if value is not None else 5)
    except Exception:
        numeric = 5.0
    return max(2, min(10, math.ceil(numeric)))


def _normalize_timeline_trim(value: float | int | None) -> float:
    try:
        numeric = float(value if value is not None else 0)
    except Exception:
        numeric = 0.0
    return round(max(0.0, min(10.0, numeric)), 1)


def _timeline_image_rel_from_url(image_url: str | None) -> str | None:
    if not image_url:
        return None
    image_url = str(image_url).split("?", 1)[0]
    project_prefix = "/api/projects/"
    legacy_prefix = "/api/project/file/"
    if str(image_url).startswith(project_prefix):
        parts = str(image_url).split("/", 5)
        if len(parts) >= 6 and parts[4] == "file":
            return parts[5]
    return image_url[len(legacy_prefix):] if str(image_url).startswith(legacy_prefix) else str(image_url)


_VERSIONED_ASSET_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".svg",
    ".mp4",
    ".mov",
    ".webm",
}


def _project_file_url(rel_path: str | Path | None) -> str | None:
    if not rel_path:
        return None
    rel = Path(rel_path).as_posix().lstrip("./")
    if not rel:
        return None
    project_id = PROJECT_DIR.name
    url = f"/api/projects/{project_id}/file/{rel}"
    target = (PROJECT_DIR / rel).resolve()
    if target.exists() and target.is_file() and target.suffix.lower() in _VERSIONED_ASSET_SUFFIXES:
        stat = target.stat()
        return f"{url}?v={stat.st_mtime_ns}"
    return url


_ENTITY_UPLOAD_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def _entity_image_candidate_rels(entity_type: str, entity_id: str) -> list[str]:
    rels: list[str] = []
    seen: set[str] = set()
    for candidate in entity_image_candidates(entity_type, entity_id):
        normalized = Path(candidate).as_posix().lstrip("./")
        if not normalized:
            continue
        if any(token in normalized for token in ("*", "?", "[")):
            if normalized.endswith(".*"):
                expanded = [
                    f"{normalized[:-2]}{suffix}"
                    for suffix in _ENTITY_UPLOAD_IMAGE_SUFFIXES
                ]
            else:
                expanded = []
        else:
            expanded = [normalized]
        for rel in expanded:
            if rel and rel not in seen:
                rels.append(rel)
                seen.add(rel)
    return rels


def _remove_stale_entity_image_files(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    *,
    keep: Path,
) -> list[str]:
    keep_resolved = keep.resolve()
    removed: list[str] = []
    for rel in _entity_image_candidate_rels(entity_type, entity_id):
        candidate = project_dir / rel
        if candidate.suffix.lower() not in _ENTITY_UPLOAD_IMAGE_SUFFIXES:
            continue
        try:
            if candidate.resolve() == keep_resolved:
                continue
            if not candidate.exists() or not candidate.is_file():
                continue
            candidate.unlink()
            removed.append(rel)
        except OSError as exc:
            log_exception_with_context(
                "EntityUpload",
                "stale_entity_image_unlink_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                entity_id=entity_id,
                rel_path=rel,
            )
    return removed


def _save_entity_upload_as_png(
    project_dir: Path,
    entity_id: str,
    entity_type: str,
    raw_bytes: bytes,
) -> tuple[Path, list[str]]:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty")

    target = entity_upload_path(project_dir, entity_id, entity_type, ".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    stale_rel_paths = [
        rel
        for rel in _entity_image_candidate_rels(entity_type, entity_id)
        if rel != target.relative_to(project_dir).as_posix()
    ]

    try:
        with Image.open(BytesIO(raw_bytes)) as source:
            if getattr(source, "is_animated", False):
                source.seek(0)
            image = ImageOps.exif_transpose(source)
            has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in image.info
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGBA" if has_alpha else "RGB")
            image.save(target, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=415, detail=f"Unable to decode uploaded image: {exc}") from exc

    _remove_stale_entity_image_files(
        project_dir,
        entity_type,
        entity_id,
        keep=target,
    )
    return target, stale_rel_paths


def _save_cover_upload_as_png(project_dir: Path, raw_bytes: bytes) -> Path:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty upload")
    target = project_dir / "reports" / "project_cover.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(BytesIO(raw_bytes)) as source:
            if getattr(source, "is_animated", False):
                source.seek(0)
            image = ImageOps.exif_transpose(source)
            has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in image.info
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGBA" if has_alpha else "RGB")
            image.save(target, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=415, detail=f"Unable to decode uploaded cover: {exc}") from exc
    return target


def _record_cover_upload_meta(project_dir: Path) -> None:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"
    summary = "User uploaded project cover."
    summary_path.write_text(
        "\n".join(
            [
                "# Project Cover Summary",
                "",
                f"- Project: `{project_dir.name}`",
                "",
                summary,
                "",
            ]
        ),
        encoding="utf-8",
    )
    meta_path.write_text(
        json.dumps(
            {
                "projectName": project_dir.name,
                "summary": summary,
                "imagePath": "reports/project_cover.png",
                "summaryPath": "reports/project_cover_summary.md",
                "model": "user-upload",
                "generationStatus": "uploaded",
                "generatedAt": now,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(manifest, dict):
        return
    project = manifest.setdefault("project", {})
    if not isinstance(project, dict):
        project = {}
        manifest["project"] = project
    cover = {
        "imagePath": "reports/project_cover.png",
        "summaryPath": "reports/project_cover_summary.md",
        "metaPath": "reports/project_cover_meta.json",
        "summary": summary,
        "generationStatus": "uploaded",
        "generatedAt": now,
    }
    project["cover"] = cover
    project["coverImagePath"] = cover["imagePath"]
    project["coverSummaryPath"] = cover["summaryPath"]
    project["coverMetaPath"] = cover["metaPath"]
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)


async def _delete_stale_project_assets_if_needed(project_dir: Path, rel_paths: list[str]) -> None:
    if not rel_paths:
        return
    persistence = get_supabase_persistence(http_client)
    delete_asset = getattr(persistence, "delete_asset_by_rel_path", None) if persistence is not None else None
    if delete_asset is None:
        return
    for rel in rel_paths:
        if not should_persist_rel_path(rel):
            continue
        try:
            await delete_asset(project_dir.name, rel)
        except Exception as exc:
            log_exception_with_context(
                "SupabasePersistence",
                "stale_entity_asset_row_delete_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                asset_path=rel,
            )


async def _sync_project_asset_if_needed(project_dir: Path, rel_path: str | Path) -> dict[str, Any] | None:
    normalized = Path(rel_path).as_posix().lstrip("./")
    if not normalized or not should_persist_rel_path(normalized):
        return None
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return None
    target = (project_dir / normalized).resolve()
    if not target.exists() or not target.is_file():
        return None
    try:
        return await persistence.ensure_asset_synced(project_dir, normalized, local_path=target)
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "asset_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_dir.name,
            asset_path=normalized,
        )
    return None


_MEDIA_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}


async def _project_file_response(project_dir: Path, requested_path: str):
    normalized = Path(requested_path).as_posix().lstrip("./")
    target = (project_dir / normalized).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        raise HTTPException(status_code=403, detail="Requested path escapes project root")

    persistence = get_supabase_persistence(http_client)
    is_media = Path(normalized).suffix.lower() in _MEDIA_SUFFIXES
    if persistence is not None and should_persist_rel_path(normalized):
        try:
            signed_url = await persistence.get_signed_url_for_rel_path(project_dir, normalized)
            return RedirectResponse(
                signed_url,
                status_code=307,
                headers={
                    "Cache-Control": "no-store, no-cache, max-age=0, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0",
                },
            )
        except FileNotFoundError:
            # Asset not in Supabase yet. If the local file exists, sync it
            # to Supabase first so subsequent requests hit the cloud path.
            if is_media and target.exists() and target.is_file():
                try:
                    await persistence.ensure_asset_synced(project_dir, normalized, local_path=target)
                    signed_url = await persistence.get_signed_url_for_rel_path(project_dir, normalized)
                    return RedirectResponse(signed_url, status_code=307)
                except Exception as sync_exc:
                    log_exception_with_context(
                        "SupabasePersistence",
                        "project_file_sync_then_sign_failed",
                        sync_exc,
                        level=logging.WARNING,
                        project_id=project_dir.name,
                        asset_path=normalized,
                    )
                    raise HTTPException(status_code=502, detail="Storage sync failed for media asset")
            if is_media:
                raise HTTPException(status_code=404, detail="Media asset not found in storage")
        except Exception as exc:
            log_exception_with_context(
                "SupabasePersistence",
                "signed_url_resolution_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                asset_path=normalized,
            )
            if is_media:
                raise HTTPException(status_code=502, detail="Storage sign failed for media asset")

    if not target.exists() or not target.is_file():
        logging.getLogger(__name__).warning(
            "project_file_404 project_id=%s rel_path=%s",
            project_dir.name,
            normalized,
        )
        raise HTTPException(status_code=404, detail="Project file not found")

    # Reject 0-byte media files — they are corrupted/incomplete downloads
    # and will trigger "no video with supported format" browser errors.
    if is_media and target.stat().st_size == 0:
        logging.getLogger(__name__).warning(
            "project_file_empty project_id=%s rel_path=%s",
            project_dir.name,
            normalized,
        )
        raise HTTPException(status_code=404, detail="Media asset is empty")

    if persistence is not None and is_media:
        # Media file exists on disk but Supabase path was not attempted
        # (should_persist_rel_path returned False). Block local serving so
        # local dev never silently bypasses cloud storage for media.
        logging.getLogger(__name__).warning(
            "project_file_local_fallback_blocked project_id=%s rel_path=%s",
            project_dir.name,
            normalized,
        )
        raise HTTPException(
            status_code=404,
            detail="Media asset must be served from cloud storage",
        )

    # Defensive: hardcode video/mp4 for .mp4 so browsers always get the
    # correct Content-Type even when the container's /etc/mime.types is
    # incomplete (prevents "no video with supported format found" errors).
    suffix = Path(target).suffix.lower()
    if suffix == ".mp4":
        media_type = "video/mp4"
    else:
        media_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    return FileResponse(
        target,
        media_type=media_type,
        headers={
            "Cache-Control": "no-store, no-cache, max-age=0, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


def _sanitize_thumbnail_dimension(value: int | None, fallback: int) -> int:
    if value is None:
        return fallback
    return max(64, min(2048, int(value)))


def _thumbnail_media_type(fmt: str) -> str:
    if fmt == "png":
        return "image/png"
    if fmt in {"jpg", "jpeg"}:
        return "image/jpeg"
    return "image/webp"


def _thumbnail_cache_path(
    project_dir: Path,
    target: Path,
    width: int,
    height: int,
    fit: str,
    fmt: str,
    quality: int,
) -> Path:
    rel = target.relative_to(project_dir).as_posix()
    # Quality is part of the cache key so q=70 and q=84 variants of the same
    # source cache separately instead of returning whichever got rendered
    # first. Cheap to include — sha1 digest size doesn't change.
    signature = f"{rel}|{target.stat().st_mtime_ns}|{width}|{height}|{fit}|{fmt}|{quality}"
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()
    _, suffix = THUMBNAIL_FORMAT_MAP[fmt]
    return project_dir / THUMBNAIL_CACHE_DIR / digest[:2] / f"{digest}{suffix}"


def _render_thumbnail(
    project_dir: Path,
    target: Path,
    width: int,
    height: int,
    fit: str,
    fmt: str,
    quality: int = 84,
) -> Path:
    target_suffix = target.suffix.lower()
    if target_suffix not in THUMBNAIL_SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=415, detail="Thumbnail proxy only supports image assets")

    cache_path = _thumbnail_cache_path(project_dir, target, width, height, fit, fmt, quality)
    if cache_path.exists() and cache_path.stat().st_size > 0:
        return cache_path

    try:
        source_image = Image.open(target)
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=415, detail=f"Unable to decode image asset: {exc}") from exc

    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
    image = ImageOps.exif_transpose(source_image)
    if fit == "contain":
        thumb = ImageOps.contain(image, (width, height), method=resampling)
    elif fit == "inside":
        thumb = image.copy()
        thumb.thumbnail((width, height), resampling)
    else:
        thumb = ImageOps.fit(image, (width, height), method=resampling)

    pil_format, _ = THUMBNAIL_FORMAT_MAP[fmt]
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    save_kwargs: dict[str, Any] = {"optimize": True}
    if pil_format == "WEBP":
        save_kwargs.update({"quality": quality, "method": 6})
    elif pil_format == "JPEG":
        thumb = thumb.convert("RGB")
        save_kwargs.update({"quality": 86, "progressive": True})
    elif thumb.mode not in {"RGB", "RGBA"}:
        thumb = thumb.convert("RGBA")

    thumb.save(cache_path, pil_format, **save_kwargs)
    return cache_path


def _thumbnail_response(
    project_dir: Path,
    requested_path: str,
    *,
    width: int | None,
    height: int | None,
    fit: str,
    fmt: str,
    quality: int | None = None,
) -> FileResponse:
    target = (project_dir / requested_path).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        raise HTTPException(status_code=403, detail="Requested path escapes project root")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Project file not found")

    normalized_fit = str(fit or "cover").strip().lower()
    if normalized_fit not in {"cover", "contain", "inside"}:
        raise HTTPException(status_code=400, detail="Unsupported thumbnail fit mode")

    normalized_fmt = str(fmt or "webp").strip().lower()
    if normalized_fmt not in THUMBNAIL_FORMAT_MAP:
        raise HTTPException(status_code=400, detail="Unsupported thumbnail format")

    # Clamp quality to [50, 95]. 70 is the default for entity/timeline thumbs
    # (set by the client; see apps/morpheus-studio/src/services/api.ts).
    # 84 remains the default when the caller omits the param, matching the
    # previous server behaviour.
    clamped_quality = 84 if quality is None else max(50, min(95, int(quality)))

    thumb_width = _sanitize_thumbnail_dimension(width, 640)
    thumb_height = _sanitize_thumbnail_dimension(height, 360)
    thumb_path = _render_thumbnail(
        project_dir,
        target,
        thumb_width,
        thumb_height,
        normalized_fit,
        normalized_fmt,
        quality=clamped_quality,
    )
    return FileResponse(
        thumb_path,
        media_type=_thumbnail_media_type(normalized_fmt),
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )


def _set_timeline_frame_duration(frame_id: str, duration: float, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["duration"] = _normalize_timeline_duration(duration)
        overrides["expandedFrames"] = expanded_frames
        return

    video_prompt_path = _timeline_prompt_path(frame_id, "video")
    video_prompt = load_json(video_prompt_path, {})
    video_prompt["duration"] = _normalize_timeline_duration(duration)
    video_prompt_path.parent.mkdir(parents=True, exist_ok=True)
    video_prompt_path.write_text(json.dumps(video_prompt, indent=2) + "\n", encoding="utf-8")


def _set_timeline_frame_dialogue(frame_id: str, dialogue_id: str | None, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["dialogueId"] = dialogue_id
        overrides["expandedFrames"] = expanded_frames
        return

    frame_overrides = overrides.get("frameOverrides") or {}
    current = dict(frame_overrides.get(frame_id) or {})
    current["dialogueId"] = dialogue_id
    frame_overrides[frame_id] = current
    overrides["frameOverrides"] = frame_overrides


def _set_timeline_frame_trim(
    frame_id: str,
    overrides: dict[str, Any],
    *,
    trim_start: float | None = None,
    trim_end: float | None = None,
) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        if trim_start is not None:
            expanded["trimStart"] = _normalize_timeline_trim(trim_start)
        if trim_end is not None:
            expanded["trimEnd"] = _normalize_timeline_trim(trim_end)
        overrides["expandedFrames"] = expanded_frames
        return

    frame_overrides = overrides.get("frameOverrides") or {}
    current = dict(frame_overrides.get(frame_id) or {})
    if trim_start is not None:
        current["trimStart"] = _normalize_timeline_trim(trim_start)
    if trim_end is not None:
        current["trimEnd"] = _normalize_timeline_trim(trim_end)
    frame_overrides[frame_id] = current
    overrides["frameOverrides"] = frame_overrides


def _set_timeline_frame_image(frame_id: str, image_rel: str, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["imageRel"] = image_rel
        overrides["expandedFrames"] = expanded_frames


def _set_timeline_frame_prompt(frame_id: str, prompt: str, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["prompt"] = prompt
        overrides["expandedFrames"] = expanded_frames
        return

    image_prompt_path = _timeline_prompt_path(frame_id, "image")
    image_prompt = load_json(image_prompt_path, {})
    image_prompt["prompt"] = prompt
    image_prompt_path.parent.mkdir(parents=True, exist_ok=True)
    image_prompt_path.write_text(json.dumps(image_prompt, indent=2) + "\n", encoding="utf-8")


def _set_timeline_dialogue_override(dialogue_id: str, field: str, value: Any, overrides: dict[str, Any]) -> None:
    dialogue_overrides = overrides.get("dialogueOverrides") or {}
    current = dict(dialogue_overrides.get(dialogue_id) or {})
    current[field] = value
    dialogue_overrides[dialogue_id] = current
    overrides["dialogueOverrides"] = dialogue_overrides


def _redistribute_dialogue_frames(
    project_id: str,
    dialogue_id: str,
    overrides: dict[str, Any],
    *,
    pinned_frame_id: str | None = None,
    pinned_duration: float | None = None,
) -> None:
    snapshot = _workspace_snapshot(project_id)
    dialogue = next((item for item in snapshot["dialogueBlocks"] if item["id"] == dialogue_id), None)
    if not dialogue:
        return

    linked_frame_ids = list(dialogue.get("linkedFrameIds") or [])
    if not linked_frame_ids:
        return

    effective_total = max(float(dialogue.get("duration") or 0), float(len(linked_frame_ids) * 2))
    effective_total = round(effective_total, 1)
    if effective_total != float(dialogue.get("duration") or 0):
        _set_timeline_dialogue_override(dialogue_id, "duration", effective_total, overrides)

    if len(linked_frame_ids) == 1:
        only_frame = linked_frame_ids[0]
        duration = _normalize_timeline_duration(pinned_duration if pinned_frame_id == only_frame else effective_total)
        _set_timeline_frame_duration(only_frame, duration, overrides)
        _set_timeline_dialogue_override(dialogue_id, "duration", duration, overrides)
        return

    assignments: dict[str, float] = {}
    if pinned_frame_id and pinned_frame_id in linked_frame_ids and pinned_duration is not None:
        max_pinned = max(2.0, effective_total - float((len(linked_frame_ids) - 1) * 2))
        assignments[pinned_frame_id] = min(_normalize_timeline_duration(pinned_duration), round(max_pinned, 1))

    remaining_ids = [frame_id for frame_id in linked_frame_ids if frame_id not in assignments]
    remaining_total = effective_total - sum(assignments.values())
    if remaining_ids:
        min_required = float(len(remaining_ids) * 2)
        if remaining_total < min_required:
            remaining_total = min_required
            effective_total = round(sum(assignments.values()) + remaining_total, 1)
            _set_timeline_dialogue_override(dialogue_id, "duration", effective_total, overrides)
        base_value = round(remaining_total / len(remaining_ids), 1)
        running_total = sum(assignments.values())
        for index, frame_id in enumerate(remaining_ids):
            if index == len(remaining_ids) - 1:
                duration = round(effective_total - running_total, 1)
            else:
                duration = base_value
                running_total += duration
            assignments[frame_id] = _normalize_timeline_duration(duration)

    for frame_id, duration in assignments.items():
        _set_timeline_frame_duration(frame_id, duration, overrides)


def _local_project_workers_payload() -> list[dict[str, Any]]:
    workers: list[dict[str, Any]] = []
    current_project_id = _current_project_id()
    for job in ui_pipeline_jobs.values():
        if str(job.get("projectId") or current_project_id) != current_project_id:
            continue
        workers.append(
            {
                "id": job["id"],
                "name": job["name"],
                "status": job["status"],
                "progress": job["progress"],
                "message": job["message"],
                "targetPhase": int(job.get("targetPhase") or 0),
                "activePhase": int(job.get("activePhase") or 0) or None,
                "cancellable": bool(
                    int(job.get("targetPhase") or 0) >= 4 and job.get("status") == "running"
                ),
                # Local UI mode never accumulates rich progress (no subprocess
                # markers to scrape), so leave these null. The frontend treats
                # null as "no detail available" and falls back to message.
                "subStage": None,
                "currentActivity": None,
                "lastCompleted": None,
                "completedCount": 0,
                "failedCount": 0,
                "phaseStartedAt": None,
            }
        )
    return workers


def _supabase_job_to_worker_payload(
    row: dict[str, Any],
    *,
    queue_position: int | None = None,
) -> dict[str, Any]:
    """Map a screenwire_pipeline_jobs row onto the WorkerStatus shape the
    UI consumes. For queued rows, `queue_position=0` means an empty worker
    slot is available and the row is waiting only for the next claim poll;
    `queue_position=1` means next after capacity frees. Pass None for
    non-queued jobs.
    """
    status = str(row.get("status") or "queued").strip().lower()

    # `queued` is a distinct frontend state from `idle` / `running`. The UI
    # shows a pulsing placeholder bar + "Waiting in queue" copy instead of
    # the green/amber running-progress bar. Previously `queued` was
    # reported as `idle` which left the progress bar filled with a stale
    # percentage from a prior attempt — misleading because it looked like
    # active work.
    if status == "running":
        worker_status = "running"
    elif status == "complete":
        worker_status = "complete"
    elif status == "cancel_requested":
        # Mid-flight cancel — worker is winding down but hasn't finalized
        # yet. Treat as paused (yellow) rather than error (red).
        worker_status = "paused"
    elif status == "error" and bool(row.get("cancel_requested")):
        # Finalized user cancel: worker writes status=error +
        # cancel_requested=True. Distinct from a real failure.
        worker_status = "paused"
    elif status == "error":
        worker_status = "error"
    elif status == "queued":
        worker_status = "queued"
    else:
        worker_status = "idle"

    target_phase = int(row.get("target_phase") or 0)
    original_message = str(row.get("message") or "").strip()
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    worker_name = str(row.get("worker_name") or payload.get("workerName") or "").strip() or None
    worker_origin = str(payload.get("workerOrigin") or payload.get("worker_origin") or "").strip() or None
    sub_stage = payload.get("subStage") if isinstance(payload, dict) else None
    current_activity = payload.get("currentActivity") if isinstance(payload, dict) else None
    last_completed = payload.get("lastCompleted") if isinstance(payload, dict) else None

    # For queued rows, scrub stale in-progress detail from prior runs so
    # the UI can't render a phase substage + percentage from when this
    # job was previously running. Progress resets to 0 until a worker
    # claims it and starts emitting real markers.
    if worker_status == "queued":
        progress_value = 0
        sub_stage = None
        current_activity = None
        last_completed = None
        if queue_position is not None and queue_position <= 0:
            message = "Starting shortly — a worker slot is available"
        elif queue_position is None or queue_position == 1:
            message = "Waiting in queue — next up when a worker slot frees up"
        else:
            ahead = queue_position - 1
            message = (
                f"Waiting in queue — {ahead} job"
                f"{'s' if ahead != 1 else ''} ahead"
            )
    elif status == "cancel_requested":
        progress_value = int(row.get("progress") or 0)
        message = original_message or "Stopping background execution..."
    else:
        progress_value = int(row.get("progress") or 0)
        message = original_message

    # CONCURRENCY_ROADMAP F3 — structured sub-progress alongside the
    # opaque message. Pulled from the canonical pipeline_runtime_progress
    # computation so the number matches what the workspace snapshot
    # reports for the same project. Non-enumerable active phases
    # (phase 0 verify, phase 6 export mid-run) leave this as None.
    #
    # graph_state_persistence 2026-04-23 Fix 1 — pass the cached row
    # through so `pipeline_runtime_progress` can emit `kind="failure"`
    # when `status="error"` and `kind="stalled"` when the row is still
    # `running` but hasn't been updated in >60 s. The row is already
    # in-hand from `_project_workers_payload_async`'s single
    # `list_pipeline_jobs` call, so this threads through at zero new
    # Supabase cost.
    pipeline_job_status = _pipeline_job_status_from_row(row)
    try:
        if status in {"running", "idle"}:
            sub_progress = _job_sub_progress(
                target_phase,
                pipeline_job_status=pipeline_job_status,
            )
        elif status == "error":
            # Reuse the same path so the failure sentinel lands on the
            # worker payload even after the worker has moved the row
            # out of the running/idle set.
            sub_progress = _job_sub_progress(
                target_phase,
                pipeline_job_status=pipeline_job_status,
            )
        else:
            sub_progress = None
    except Exception:
        sub_progress = None

    # CONCURRENCY_ROADMAP F6 — ETA via simple linear projection.
    # `phase_started_at` + `subProgress(done, expected)` are enough to
    # compute "how many items/sec have we sustained since the phase
    # started, and how many remain?". This is a first-pass ETA — good
    # enough for enumerable phases (frame gen, clip render) where rate
    # is roughly steady. For phases without a sub-counter we leave ETA
    # null. Future work (F5 follow-up): swap the linear rate for a
    # tqdm-style EMA + blend with historical p50 when the rate is
    # still noisy.
    phase_started_at_raw = payload.get("phaseStartedAt") if isinstance(payload, dict) else None
    eta_seconds: int | None = None
    if (
        sub_progress
        and isinstance(phase_started_at_raw, str)
        and status == "running"
        and int(sub_progress.get("done") or 0) > 0
        and int(sub_progress.get("expected") or 0) > int(sub_progress.get("done") or 0)
    ):
        try:
            started = datetime.fromisoformat(phase_started_at_raw.replace("Z", "+00:00"))
            elapsed_s = (datetime.now(timezone.utc) - started).total_seconds()
            if elapsed_s >= 1.0:
                done = int(sub_progress["done"])
                expected = int(sub_progress["expected"])
                rate_per_s = done / elapsed_s
                if rate_per_s > 0:
                    remaining = expected - done
                    eta_seconds = int(round(remaining / rate_per_s))
                    # Guard against absurd projections from very early
                    # samples (1 item in 0.5s -> 2 items/s extrapolated
                    # across a 10-min phase produces junk). Cap at 3
                    # hours so the UI doesn't surface "8 hours" ETAs.
                    if eta_seconds > 3 * 3600:
                        eta_seconds = None
        except Exception:
            eta_seconds = None

    return {
        "id": str(row.get("job_key") or row.get("id") or ""),
        "name": _default_job_name(str(row.get("job_key") or "job"), target_phase),
        "status": worker_status,
        "progress": progress_value,
        "message": message,
        "targetPhase": target_phase,
        "activePhase": int(row.get("active_phase") or 0) or None,
        "cancellable": bool(status == "running" and target_phase >= 4 and not bool(row.get("cancel_requested"))),
        # Rich progress fields parsed from the pipeline's [SUBSTAGE]/[ACTIVITY]/
        # [CHECKPOINT] markers by the worker. The UI reads these directly to
        # render "Phase 4 \u2192 Cast composites" + "Currently calling Replicate
        # for cast_lyron" + "Last completed cast_morgan (4.2s)".
        "subStage": sub_stage if isinstance(sub_stage, dict) else None,
        "currentActivity": current_activity if isinstance(current_activity, dict) else None,
        "lastCompleted": last_completed if isinstance(last_completed, dict) else None,
        "completedCount": int(payload.get("completedCount") or 0) if isinstance(payload, dict) else 0,
        "failedCount": int(payload.get("failedCount") or 0) if isinstance(payload, dict) else 0,
        "phaseStartedAt": phase_started_at_raw,
        # F3: {"kind": "frames_composed", "done": 17, "expected": 26}
        # for enumerable phases; None otherwise. Frontend renders this
        # as "17/26 frames" instead of string-parsing the message.
        "subProgress": sub_progress,
        # F6: approximate seconds remaining, linear projection from
        # phase_started_at + done/expected. Null when the phase isn't
        # enumerable or when the job hasn't run long enough to trust
        # the rate (< 1s elapsed, or 0 items done).
        "etaSeconds": eta_seconds,
        # F8: ISO-8601 timestamp of when this row was computed. Lets
        # the UI render a "last updated Xm ago" banner when polling
        # stalls out — distinguishes "0% because nothing's running"
        # from "0% because the feed is stale".
        "statusAsOf": str(
            row.get("updated_at")
            or row.get("updatedAt")
            or row.get("created_at")
            or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ),
        # Position in the global queue. 0 = a worker slot is already
        # available; 1 = next after capacity frees. None if the job isn't
        # queued.
        "queuePosition": queue_position,
        "workerName": worker_name,
        "workerOrigin": worker_origin,
    }


async def _project_workers_payload_async(project_id: str) -> list[dict[str, Any]]:
    local_workers = _local_project_workers_payload()
    if not _queue_execution_enabled():
        return local_workers

    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        raise HTTPException(
            status_code=503,
            detail="Pipeline queue is not configured; worker status is unavailable.",
        )

    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=True)
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "worker_list_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        raise HTTPException(
            status_code=503,
            detail="Pipeline queue status is temporarily unavailable.",
        ) from exc
    rows = [row for row in rows if _queue_job_matches_current_worker_origin(row)]

    # Queue-position lookup. The claim RPC orders queued rows by created_at
    # ASC, but the worker can claim several jobs in parallel. Use fresh
    # worker heartbeat capacity so rows inside currently-free slots render
    # as "starting shortly" instead of "waiting behind N running jobs."
    queue_positions: dict[str, int] = {}
    try:
        running_rows = await persistence.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "status": "eq.running",
                "select": "id,created_at,payload",
                "order": "created_at.asc",
                "limit": "200",
            },
        )
        queued_rows = await persistence.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "status": "eq.queued",
                "select": "id,created_at,payload",
                "order": "created_at.asc",
                "limit": "500",
            },
        )
    except Exception as exc:  # noqa: BLE001
        log_exception_with_context(
            "SupabasePersistence",
            "queue_position_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        running_rows = []
        queued_rows = []

    running_rows = [row for row in running_rows if _queue_job_matches_current_worker_origin(row)]
    queued_rows = [row for row in queued_rows if _queue_job_matches_current_worker_origin(row)]
    worker_capacity = await _current_worker_queue_capacity(persistence)
    queue_positions = _compute_queue_positions(
        running_rows,
        queued_rows,
        worker_capacity=worker_capacity,
    )

    workers = [
        _supabase_job_to_worker_payload(
            row,
            queue_position=queue_positions.get(str(row.get("id") or "")),
        )
        for row in rows
    ]
    if not local_workers:
        return workers

    seen_ids = {str(worker.get("id") or "") for worker in workers}
    for worker in local_workers:
        worker_id = str(worker.get("id") or "")
        if worker_id and worker_id not in seen_ids:
            workers.append(worker)
    return workers


async def _sync_job_state_to_supabase(job: dict[str, Any]) -> None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return
    try:
        project_id = str(job.get("projectId") or _current_project_id())
        project_dir = _assert_project(project_id)
        await persistence.ensure_project(project_dir)
        # Owner attribution: prefer fields stamped onto the job dict at
        # construction time (when the request handler had a Request in
        # scope), fall back to the request-user contextvar bound by
        # ui_route_audit_middleware. Background sync calls fired from
        # asyncio tasks inherit that contextvar automatically. Without
        # this, screenwire_pipeline_jobs rows landed with owner_*=null,
        # which broke RLS, multi-tenant isolation, and any per-user
        # worker routing the claim RPC needed.
        ctx_user = current_request_user_ctx()
        owner_user_id = (
            str(job.get("ownerUserId") or "").strip()
            or ctx_user.get("id")
            or ""
        ) or None
        owner_email = (
            str(job.get("ownerEmail") or "").strip()
            or ctx_user.get("email")
            or ""
        ) or None
        await persistence.update_pipeline_job(
            project_id=project_id,
            job_key=str(job.get("id") or ""),
            status=str(job.get("status") or "queued"),
            progress=int(job.get("progress") or 0),
            message=str(job.get("message") or ""),
            active_phase=int(job.get("activePhase") or 0) or None,
            target_phase=int(job.get("targetPhase") or 0) or None,
            cancel_requested=bool(job.get("cancelRequested")),
            # Pillar 1.3 — thread the web-side correlation_id into the job
            # payload so the worker can adopt the same trace ID on claim.
            # If the job dict already carries one (it will once the local
            # UI state is the source of truth) we preserve it.
            payload={
                "phaseNumbers": list(job.get("phaseNumbers") or []),
                "cancelRequested": bool(job.get("cancelRequested")),
                "correlation_id": str(job.get("correlationId") or current_correlation_id()),
                "worker_origin": _resolve_worker_origin(),
                "dispatch_revision": _service_build_revision(),
            },
            worker_name=str(job.get("workerName") or ""),
            owner_user_id=owner_user_id,
            owner_email=owner_email,
        )
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "job_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=str(job.get("projectId") or _current_project_id()),
            job_key=str(job.get("id") or ""),
            job_status=str(job.get("status") or ""),
            target_phase=int(job.get("targetPhase") or 0) or None,
        )


def _schedule_job_sync(job: dict[str, Any]) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(_sync_job_state_to_supabase(job))
    _scheduled_job_sync_tasks.add(task)
    task.add_done_callback(_scheduled_job_sync_tasks.discard)


def _pipeline_status_for_phase(phase_number: int) -> str:
    if phase_number <= 3:
        return "generating_assets"
    if phase_number == 4:
        return "generating_references"
    if phase_number == 5:
        return "generating_frames"
    return "generating_video"


def _default_job_name(job_name: str, target_phase: int) -> str:
    if job_name == "skeleton_generation":
        return "Creative Outline"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Script Build"
    if job_name == "reference_build" or target_phase == 4:
        return "Reference Image Populate"
    if job_name == "frame_generation" or target_phase == 5:
        return "Frame Generation"
    if job_name == "video_generation" or target_phase == 6:
        return "Video Generation"
    return job_name.replace("_", " ").title()


def _default_job_running_message(job_name: str, target_phase: int, active_phase: int) -> str:
    if job_name == "skeleton_generation":
        return "Building creative outline..."
    if job_name == "preproduction_build" or target_phase == 3:
        if active_phase <= 0:
            return "Initializing creative build..."
        if active_phase == 1:
            return "Building creative outline..."
        if active_phase == 2:
            return "Validating manifest checkpoint..."
        return "Preparing writer-authored frame contracts..."
    if job_name == "reference_build" or target_phase == 4:
        return "Populating reference images..."
    if job_name == "frame_generation" or target_phase == 5:
        return "Generating approved frames..."
    if job_name == "video_generation" or target_phase == 6:
        return "Generating approved video clips..."
    return f"Running pipeline phase {active_phase}"


def _default_job_complete_message(job_name: str, target_phase: int) -> str:
    if job_name == "skeleton_generation":
        return "Creative outline completed"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Script build completed"
    if job_name == "reference_build" or target_phase == 4:
        return "Reference image populate completed"
    if job_name == "frame_generation" or target_phase == 5:
        return "Frame generation completed"
    if job_name == "video_generation" or target_phase == 6:
        return "Video generation completed"
    if target_phase >= 0:
        return f"Phase {target_phase} completed"
    return "Pipeline phases completed"


def _pipeline_spawn_kwargs(job_name: str, target_phase: int) -> dict[str, Any]:
    if job_name == "skeleton_generation":
        return {"skeleton_only": True}
    if job_name == "frame_generation" or target_phase == 5:
        return {
            "prelaunch": _finalize_review_and_resume_phase4,
            "prelaunch_message": "Applying review updates before frame generation...",
        }
    if job_name == "video_generation" or target_phase == 6:
        return {
            "prelaunch": _finalize_entity_edits_before_phase5,
            "prelaunch_message": "Refreshing video direction before clip generation...",
        }
    return {}


def _phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    return is_phase_artifact_complete(PROJECT_DIR, manifest, phase_number)


def _manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    phase = phases.get(f"phase_{phase_number}") if isinstance(phases, dict) else {}
    return str((phase or {}).get("status") or "").strip().lower() == "complete"


def _heal_manifest_phase_complete_from_artifacts(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    phase_number: int,
    next_phase_number: int,
    *,
    reason: str,
) -> dict[str, Any]:
    """Promote a stale manifest phase when artifact evidence is complete.

    Hosted web and worker pods do not share a filesystem. A worker can finish
    Phase 4, upload every reference asset, and still leave the web pod reading
    an older ``project_manifest.json`` for a short window. If the user approves
    references during that window, routing back through Phase 4 restarts work
    that already finished. Artifact completion is already accepted by
    ``phase_completion_state`` as a source of truth, so mirror that proof into
    the manifest before making gate decisions.
    """
    if not isinstance(manifest, dict):
        return {}
    if _manifest_phase_complete(manifest, phase_number):
        return manifest
    try:
        artifacts_complete = is_phase_artifact_complete(project_dir, manifest, phase_number)
    except Exception as exc:
        log_exception_with_context(
            "PipelineGate",
            "artifact_complete_manifest_heal_check_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            phase_number=phase_number,
        )
        return manifest
    if not artifacts_complete:
        return manifest

    healed = dict(manifest)
    phases = healed.get("phases")
    if not isinstance(phases, dict):
        phases = {}
    else:
        phases = dict(phases)

    timestamp = datetime.now(timezone.utc).isoformat()
    phase_key = f"phase_{int(phase_number)}"
    phase_payload = phases.get(phase_key)
    phase_payload = dict(phase_payload) if isinstance(phase_payload, dict) else {}
    phase_payload["status"] = "complete"
    phase_payload.setdefault("completedAt", timestamp)
    for stale_key in ("blockedReason", "blockedAt", "blockedDetails", "invalidatedAt", "invalidationReason", "invalidationSource"):
        phase_payload.pop(stale_key, None)
    phases[phase_key] = phase_payload

    next_key = f"phase_{int(next_phase_number)}"
    next_payload = phases.get(next_key)
    next_payload = dict(next_payload) if isinstance(next_payload, dict) else {}
    if str(next_payload.get("status") or "").strip().lower() not in {"complete", "blocked"}:
        next_payload["status"] = "ready"
    phases[next_key] = next_payload

    healed["phases"] = phases
    healed["status"] = f"phase_{int(phase_number)}_complete"
    healed["version"] = int(healed.get("version") or 0) + 1
    healed["updatedAt"] = timestamp
    _atomic_write_manifest(project_dir, healed)

    try:
        from supabase_persistence import schedule_manifest_sync

        schedule_manifest_sync(project_dir, reason=reason)
    except Exception as exc:  # pragma: no cover - observability only
        log_exception_with_context(
            "PipelineGate",
            "artifact_complete_manifest_heal_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            phase_number=phase_number,
        )

    log_event(
        logging.getLogger("PipelineGate"),
        logging.INFO,
        "artifact_complete_manifest_healed",
        project_id=project_id,
        phase_number=phase_number,
        next_phase_number=next_phase_number,
        reason=reason,
    )
    return healed


def _phase_ready_for_downstream(manifest: dict[str, Any], phase_number: int) -> bool:
    return _manifest_phase_complete(manifest, phase_number) and _phase_complete(manifest, phase_number)


def _phases_complete_through(manifest: dict[str, Any], target_phase: int) -> bool:
    return all(_phase_complete(manifest, phase_number) for phase_number in range(target_phase + 1))


def _phase_blocked(manifest: dict[str, Any], phase_number: int) -> bool:
    """Return True when the manifest has an explicit `status='blocked'`
    marker for the given phase (written by run_pipeline.block_phase).

    Phase-3 partial checkpoint (2026-04-24). The web-side catch-up must
    treat a blocked phase as terminal-but-not-advanceable so it doesn't
    re-queue the same preproduction_build job every request. The operator
    unblocks via /clear-failure + /retry once the underlying condition
    (e.g. incomplete references) has been healed.
    """
    phases = (manifest or {}).get("phases") or {}
    phase = phases.get(f"phase_{phase_number}") or {}
    return str(phase.get("status") or "").strip().lower() == "blocked"


def _next_pipeline_target(
    manifest: dict[str, Any],
    approvals: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
    invalidations: dict[str, Any] | None = None,
) -> tuple[str, int] | None:
    # Phase-3 partial checkpoint (2026-04-24): a blocked phase is terminal
    # without being complete. Returning None here stops PipelineCatchup
    # from re-queueing preproduction_build every request, which was the
    # outer-loop symptom on `interknotted_*` / `e2e_test_*`. The operator
    # path back to runnable is: heal references → /clear-failure → /retry.
    for _blocked_phase in range(8):
        if _phase_blocked(manifest, _blocked_phase):
            return None

    dirty_phases = {
        int(str(key).split("_", 1)[1])
        for key in (invalidations or {})
        if re.fullmatch(r"phase_\d+", str(key))
    }
    skeleton_path = PROJECT_DIR / "creative_output" / "outline_skeleton.md"
    manifest_doc_path = PROJECT_DIR / "creative_output" / "manifest.md"
    has_skeleton = skeleton_path.exists() or manifest_doc_path.exists()

    skeleton_gate_approved = (
        approvals.get("skeletonApprovedAt")
        or approvals.get("preAssetsApprovedAt")
        or approvals.get("referencesApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    pre_assets_gate_approved = (
        approvals.get("preAssetsApprovedAt")
        or approvals.get("referencesApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    references_gate_approved = (
        approvals.get("referencesApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    timeline_gate_approved = approvals.get("timelineApprovedAt") or approvals.get("videoApprovedAt")

    if not _phase_complete(manifest, 1) or 1 in dirty_phases:
        if has_skeleton and not skeleton_gate_approved:
            return None
        if not has_skeleton:
            return ("skeleton_generation", 1)
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not _phase_complete(manifest, 2) or 2 in dirty_phases:
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not _phase_complete(manifest, 3) or 3 in dirty_phases:
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not _phase_ready_for_downstream(manifest, 4) or 4 in dirty_phases:
        if pre_assets_gate_approved or references_gate_approved:
            return ("reference_build", 4)
        return None

    # artifact_progress is the disk/storage-derived count of composed
    # frames / clips. We still do NOT let raw counts rewind the pipeline
    # before approval gates, but once references/timeline have been
    # approved they are the only authoritative signal that a terminal
    # artifact set is partial and needs a direct phase-4 / phase-5 heal.
    #
    # This keeps "approved but missing frames/clips" catch-up working
    # again without reviving the old pre-approval rewind loop.
    expected_frames = int((artifact_progress or {}).get("expectedFrameCount") or 0)
    composed_frames = int((artifact_progress or {}).get("composedFrameCount") or 0)
    clip_count = int((artifact_progress or {}).get("clipCount") or 0)
    frames_incomplete = expected_frames > 0 and composed_frames < expected_frames
    clips_incomplete = expected_frames > 0 and clip_count < expected_frames

    if references_gate_approved and (
        5 in dirty_phases or not _phases_complete_through(manifest, 5) or frames_incomplete
    ):
        return ("frame_generation", 5)
    if timeline_gate_approved and (
        6 in dirty_phases or not _phases_complete_through(manifest, 6) or clips_incomplete
    ):
        return ("video_generation", 6)
    return None


def _build_pipeline_job_command(target_phase: int, *, skeleton_only: bool = False) -> list[str]:
    cmd = [
        sys.executable,
        str(APP_DIR / "run_pipeline.py"),
        "--project",
        _current_project_id(),
    ]
    # Post-approval catch-up should resume from the approved gate itself rather
    # than rewinding earlier "complete" phases based on reuse warnings.
    if skeleton_only:
        cmd.extend(["--phase", "1", "--skeleton-only"])
    elif target_phase == 6:
        # Phase 6 (video clip generation) is the natural pair with Phase 7
        # (ffmpeg stitch → video/export/<slug>_final.mp4). The Export Wizard
        # has nothing to render until Phase 7 produces that file. Live audit
        # caught a complete Phase 6 with empty video/export/ — operators
        # had clips but no downloadable program. Run both phases under
        # the same job_key so the user sees "Video Generation" complete
        # only when the final mp4 lands.
        cmd.extend(["--phase", "6"])
        # Then add Phase 7 via --through-phase: with --phase set, the
        # runner walks from the chosen phase forward, so we use --resume
        # --through-phase 7 instead.
        cmd = cmd[:-2]  # drop --phase 6
        cmd.extend(["--resume", "--through-phase", "7"])
    elif target_phase == 3:
        cmd.extend(["--phase", "3"])
    elif target_phase == 4:
        cmd.extend(["--phase", "4"])
    elif target_phase >= 5:
        cmd.extend(["--phase", str(target_phase)])
    else:
        cmd.extend(["--resume", "--through-phase", str(target_phase)])
    cmd.append("--live")
    return cmd


def _dirty_preproduction_start_phase(target_phase: int) -> int | None:
    if target_phase > 4:
        return None
    dirty = [phase for phase in dirty_pipeline_phases(PROJECT_DIR) if 1 <= phase <= target_phase]
    return min(dirty) if dirty else None


def _job_checkpoint_progress(target_phase: int) -> tuple[int, int]:
    active_phase, progress, _ = _job_progress_details(target_phase)
    return active_phase, progress


def _pipeline_job_status_from_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Project a cached `screenwire_pipeline_jobs` row onto the shape
    expected by `workspace_api._active_phase_detail` /
    `pipeline_runtime_progress` for Pillar 2.4B (graph_state_persistence
    2026-04-23 Fix 1).

    The row is the one we already fetched in
    `_project_workers_payload_async` (a single `list_pipeline_jobs` call
    per workspace snapshot) or in `_schedule_pipeline_job` — NOT a
    fresh Supabase lookup. Returning `None` for a missing / malformed
    row keeps the legacy pre-Fix-1 progress behaviour.
    """
    if not isinstance(row, dict):
        return None
    status = str(row.get("status") or "").strip().lower()
    if not status:
        return None
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return {
        "status": status,
        "updated_at": str(row.get("updated_at") or ""),
        "message": str(row.get("message") or ""),
        "payload": payload,
        # Pause-vs-fail split: the worker sets status="error" when a
        # user-initiated cancel finalizes (see workers/supabase_pipeline_worker.py
        # ~L2007) AND keeps cancel_requested=True on the row. The UI was
        # painting both as red "Failed" — misleading because the user did
        # this on purpose. Surface the flag so workspace_api can emit
        # subProgress.kind="paused" and the studio can swap in a yellow
        # "Paused" pill + Resume CTA.
        "cancel_requested": bool(row.get("cancel_requested")),
    }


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
    graph_state_persistence 2026-04-23 Fix 1, so the UI can render a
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
        return sub
    return None


def _video_generation_preflight_error() -> str | None:
    try:
        from graph.api import build_shot_packet
        from graph.store import GraphStore

        graph = GraphStore(PROJECT_DIR).load()
    except Exception as exc:
        return f"Video generation preflight failed while loading graph state: {exc}"

    frame_ids = list(getattr(graph, "frame_order", None) or list(getattr(graph, "frames", {}).keys()))
    for frame_id in frame_ids:
        try:
            packet = build_shot_packet(graph, frame_id)
        except Exception as exc:
            return f"Video generation preflight failed for {frame_id}: {exc}"

        shot_intent = getattr(packet, "shot_intent", None)
        missing: list[str] = []
        if not str(getattr(shot_intent, "shot", "") or "").strip():
            missing.append("shot")
        if not str(getattr(shot_intent, "angle", "") or "").strip():
            missing.append("angle")
        if not str(getattr(shot_intent, "movement", "") or "").strip():
            missing.append("movement")
        if missing:
            return f"{frame_id}: incomplete shot packet for video prompt assembly; missing {', '.join(missing)}"
    return None


async def _clear_invalid_video_generation_state(
    reason: str,
    *,
    source: str,
    preserve_approval: bool = False,
) -> None:
    message = str(reason or "").strip() or "Video generation is blocked by invalid timeline data."
    if preserve_approval:
        mark_pipeline_invalidation(
            PROJECT_DIR,
            6,
            "video_generation_preflight_failed",
            source=source,
            subject_type="timeline",
            subject_id="",
            clear_approvals=(),
        )
    else:
        await _mark_timeline_video_dirty("video_generation_preflight_failed", source=source)

    job = ui_pipeline_jobs.get("video_generation")
    if job is not None:
        proc = job.get("process")
        if proc is not None and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        job["process"] = None
        job["status"] = "error"
        job["progress"] = 100
        job["message"] = f"Video Generation blocked: {message}"
    log("UIJob", f"Cleared invalid video generation approval: {message}")


def _job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    target_phase = int(job.get("targetPhase") or 0)
    if target_phase >= 6:
        return 6, ("timelineApprovedAt", "videoApprovedAt")
    if target_phase == 5:
        return 5, ("referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt")
    return None


async def _terminate_job_process(job: dict[str, Any]) -> None:
    proc = job.get("process")
    if proc is None or proc.returncode is not None:
        return
    proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
    finally:
        job["process"] = None


async def _cancel_ui_pipeline_job(
    job: dict[str, Any],
    *,
    reason: str = "Stopped by user",
    invalidate: bool = True,
) -> None:
    job["cancelRequested"] = True
    await _terminate_job_process(job)

    task = job.get("task")
    if task is not None and task is not asyncio.current_task() and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log("UIJob", f"Cancellation cleanup for {job.get('id')} raised {type(exc).__name__}: {exc}")

    stop_state = _job_stop_phase_and_approvals(job) if invalidate else None
    if stop_state is not None:
        start_phase, clear_approvals = stop_state
        mark_pipeline_invalidation(
            PROJECT_DIR,
            start_phase,
            "stopped_by_user",
            source=str(job.get("id") or "ui_stop"),
            subject_type="workflow",
            subject_id=str(job.get("id") or ""),
            clear_approvals=clear_approvals,
        )

    job["status"] = "error"
    job["message"] = reason
    _schedule_job_sync(job)
    ui_pipeline_jobs.pop(str(job.get("id") or ""), None)


def _running_cancellable_jobs() -> list[dict[str, Any]]:
    return [
        job
        for job in ui_pipeline_jobs.values()
        if job.get("status") == "running" and _job_stop_phase_and_approvals(job) is not None
    ]


async def _active_queue_jobs(project_id: str) -> list[dict[str, Any]] | None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return None
    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=False)
        return [row for row in rows if _queue_job_matches_current_worker_origin(row)]
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "active_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        return None


async def _failed_queue_job(project_id: str, job_key: str) -> dict[str, Any] | None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return None
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return None
    try:
        row = await get_pipeline_job(project_id, job_key)
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "failed_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return None
    if str((row or {}).get("status") or "").strip().lower() != "error":
        return None
    return row


_REP_HEAL_AUTO_RESOLVED_KIND = "rep_round_cap_bumped"


def _atomic_write_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    """Mirror of run_pipeline.write_manifest for server-side edits.

    Used by the catch-up self-heal to clear stale Phase-2 blocks. Same
    tempfile + os.replace pattern so a partial write can never leave the
    on-disk manifest in a torn state.
    """
    target = project_dir / "project_manifest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2))
    os.replace(tmp, target)


def _has_rep_heal_marker(manifest: dict[str, Any], to_version: int) -> bool:
    """True if the manifest already records an auto-heal at the given cap version."""
    entries = manifest.get("autoResolved")
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("kind") or "") != _REP_HEAL_AUTO_RESOLVED_KIND:
            continue
        try:
            if int(entry.get("to_version") or 0) >= to_version:
                return True
        except (TypeError, ValueError):
            continue
    return False


async def _maybe_heal_stale_rep_converge_block(
    project_id: str,
    manifest: dict[str, Any],
    persistence: Any,
    *,
    force: bool = False,
) -> dict[str, Any] | None:
    """Auto-clear a Phase-2 ``rep_did_not_converge`` block produced under
    an older REP round cap so catch-up can re-enqueue Phase 2 under the
    current cap.

    Idempotent: stamps ``manifest.autoResolved`` with a
    ``rep_round_cap_bumped`` entry tagged with the current cap version.
    A second pass through catch-up at the same cap version is a no-op.

    `force=True` bypasses both the version-stale check and the
    idempotency tag, for the operator-driven `/heal-rep-converge`
    endpoint.

    Returns a summary dict on heal, ``None`` when nothing was healed.
    """
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, dict):
        return None
    phase_2 = phases.get("phase_2") if isinstance(phases.get("phase_2"), dict) else None
    if not isinstance(phase_2, dict):
        return None
    status = str(phase_2.get("status") or "").strip().lower()
    reason = str(phase_2.get("blockedReason") or "").strip().lower()
    if status != "blocked" or reason != "rep_did_not_converge":
        return None

    details = phase_2.get("blockedDetails") if isinstance(phase_2.get("blockedDetails"), dict) else {}
    # Pre-instrumentation blocks have no version stamp — treat as v1.
    prior_version_raw = details.get("rep_round_cap_version") if isinstance(details, dict) else None
    try:
        prior_version = int(prior_version_raw) if prior_version_raw is not None else 1
    except (TypeError, ValueError):
        prior_version = 1
    prior_cap = details.get("rep_max_rounds") if isinstance(details, dict) else None

    if not force:
        if prior_version >= CURRENT_REP_ROUND_CAP_VERSION:
            return None
        if _has_rep_heal_marker(manifest, CURRENT_REP_ROUND_CAP_VERSION):
            return None

    healed_at = datetime.now(timezone.utc).isoformat()

    # 1. Clear blocked markers from phase_2 + reset overall manifest status.
    phase_2.pop("blockedReason", None)
    phase_2.pop("blockedAt", None)
    phase_2.pop("blockedDetails", None)
    phase_2["status"] = "ready"
    phases["phase_2"] = phase_2
    if str(manifest.get("status") or "").strip().lower() == "phase_2_blocked":
        manifest["status"] = "phase_1_complete"

    # 2. Append the autoResolved entry — forensic + idempotency guard.
    auto_log = manifest.setdefault("autoResolved", [])
    if not isinstance(auto_log, list):
        auto_log = []
        manifest["autoResolved"] = auto_log
    auto_log.append({
        "phase": 2,
        "at": healed_at,
        "kind": _REP_HEAL_AUTO_RESOLVED_KIND,
        "from_version": prior_version,
        "to_version": CURRENT_REP_ROUND_CAP_VERSION,
        "prior_cap": prior_cap,
        "force": bool(force),
    })

    manifest["version"] = int(manifest.get("version") or 0) + 1
    _atomic_write_manifest(PROJECT_DIR, manifest)

    try:
        from supabase_persistence import schedule_manifest_sync
        schedule_manifest_sync(PROJECT_DIR, reason="rep_round_cap_heal")
    except Exception as exc:  # pragma: no cover - observability only
        log_event(
            logging.getLogger("PipelineCatchup"),
            logging.WARNING,
            "rep_converge_heal_manifest_sync_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )

    # 3. Wipe the failed Phase-2 queue row so the catch-up bail-out branch
    # ("latest queue job failed and requires an explicit retry") does not
    # block the re-enqueue. Phase 2 catch-up runs through the
    # `preproduction_build` job (see _next_pipeline_target).
    cleared_job_keys: list[str] = []
    if persistence is not None and _queue_execution_enabled():
        for job_key in ("preproduction_build",):
            try:
                row = await persistence.get_pipeline_job(project_id, job_key)
            except Exception as exc:
                log_exception_with_context(
                    "PipelineCatchup",
                    "rep_converge_heal_job_lookup_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )
                continue
            if not row:
                continue
            row_status = str(row.get("status") or "").strip().lower()
            payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
            is_dead_lettered = bool(payload.get("dead_lettered"))
            if row_status != "error" and not is_dead_lettered:
                continue

            prior_failure_cause = str(payload.get("failure_cause") or "").strip() or None
            prior_attempt_count = int(payload.get("attempt_count") or row.get("attempt_count") or 0)
            cleared_payload = {
                key: value
                for key, value in payload.items()
                if key not in {
                    "dead_lettered",
                    "dead_lettered_at",
                    "dead_lettered_by",
                    "failure_cause",
                    "attempt_count",
                    "last_claim_at",
                }
            }
            if prior_failure_cause:
                cleared_payload["prior_failure_cause"] = prior_failure_cause
            cleared_payload["failure_cleared_at"] = healed_at
            cleared_payload["failure_cleared_prior_attempts"] = prior_attempt_count
            cleared_payload["rep_round_cap_heal"] = {
                "from_version": prior_version,
                "to_version": CURRENT_REP_ROUND_CAP_VERSION,
                "prior_cap": prior_cap,
            }
            if not cleared_payload.get("worker_origin"):
                cleared_payload["worker_origin"] = _resolve_worker_origin()

            try:
                await persistence.update_pipeline_job(
                    project_id=project_id,
                    job_key=job_key,
                    status="error",
                    progress=int(row.get("progress") or 0),
                    message=(
                        f"Failure auto-cleared by REP round-cap heal "
                        f"(v{prior_version} → v{CURRENT_REP_ROUND_CAP_VERSION}). "
                        "Catch-up will re-queue."
                    ),
                    active_phase=int(row.get("active_phase") or 0) or None,
                    target_phase=int(row.get("target_phase") or 0) or None,
                    cancel_requested=False,
                    payload=cleared_payload,
                    result=dict(row.get("result") or {}) if isinstance(row.get("result"), dict) else {},
                    worker_name=str(row.get("worker_name") or ""),
                    attempt_count=0,
                    next_eligible_at=None,
                )
                cleared_job_keys.append(job_key)
            except Exception as exc:
                log_exception_with_context(
                    "PipelineCatchup",
                    "rep_converge_heal_job_clear_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )

    # 4. Pipeline event so the studio timeline narrates the heal.
    if persistence is not None:
        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="auto_healed_rep_converge_block",
                level="info",
                job_key="preproduction_build",
                message=(
                    f"Phase 2 unblocked: prior REP cap v{prior_version} → "
                    f"v{CURRENT_REP_ROUND_CAP_VERSION}. Re-running under new ceiling."
                ),
                details={
                    "from_version": prior_version,
                    "to_version": CURRENT_REP_ROUND_CAP_VERSION,
                    "prior_cap": prior_cap,
                    "cleared_job_keys": cleared_job_keys,
                    "force": bool(force),
                },
            )
        except Exception as exc:  # pragma: no cover - observability only
            log_exception_with_context(
                "PipelineCatchup",
                "rep_converge_heal_event_emit_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )

    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.WARNING,
        "auto_healed_rep_converge_block",
        project_id=project_id,
        from_version=prior_version,
        to_version=CURRENT_REP_ROUND_CAP_VERSION,
        prior_cap=prior_cap,
        cleared_job_keys=cleared_job_keys,
        force=bool(force),
    )

    return {
        "healed": True,
        "from_version": prior_version,
        "to_version": CURRENT_REP_ROUND_CAP_VERSION,
        "prior_cap": prior_cap,
        "cleared_job_keys": cleared_job_keys,
        "healed_at": healed_at,
    }


def _parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _queue_completion_covers_dirty_state(
    row: dict[str, Any] | None,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
) -> bool:
    if str((row or {}).get("status") or "").strip().lower() != "complete":
        return False
    try:
        completed_target = int((row or {}).get("target_phase") or 0)
    except (TypeError, ValueError):
        completed_target = 0
    if completed_target < target_phase:
        return False

    completed_at = _parse_utc_datetime(
        (row or {}).get("updated_at")
        or (row or {}).get("completed_at")
        or (row or {}).get("created_at")
    )
    if completed_at is None:
        return False

    for key, payload in (invalidations or {}).items():
        if not re.fullmatch(r"phase_\d+", str(key)):
            continue
        phase_number = int(str(key).split("_", 1)[1])
        if phase_number > target_phase:
            continue
        dirty_at = _parse_utc_datetime((payload or {}).get("dirtyAt"))
        if dirty_at is None or dirty_at > completed_at:
            return False
    return True


async def _completed_queue_job_covers_dirty_state(
    project_id: str,
    job_key: str,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
) -> dict[str, Any] | None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return None
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return None
    try:
        row = await get_pipeline_job(project_id, job_key)
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "completed_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return None
    if not _queue_completion_covers_dirty_state(row, target_phase=target_phase, invalidations=invalidations):
        return None
    return row


async def _clear_queue_invalidations_covered_by_completion(
    project_id: str,
    row: dict[str, Any],
    *,
    target_phase: int,
) -> None:
    completed_at = _parse_utc_datetime(
        row.get("updated_at")
        or row.get("completed_at")
        or row.get("created_at")
    )
    if completed_at is None:
        return

    clear_pipeline_invalidations(
        PROJECT_DIR,
        *range(1, int(target_phase) + 1),
        not_after=completed_at,
    )
    persistence = get_supabase_persistence(http_client)
    ensure_asset_synced = getattr(persistence, "ensure_asset_synced", None) if persistence is not None else None
    if ensure_asset_synced is None:
        return
    try:
        await ensure_asset_synced(PROJECT_DIR, "logs/ui_workspace_state.json")
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "workspace_state_sync_after_invalidation_clear_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )


def _queue_job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    target_phase = int(job.get("target_phase") or 0)
    if target_phase >= 6:
        return 6, ("timelineApprovedAt", "videoApprovedAt")
    if target_phase == 5:
        return 5, ("referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt")
    return None


async def _cancel_queue_job(
    job: dict[str, Any],
    *,
    reason: str = "Stopped by user",
    request: Request | WebSocket | None = None,
    invalidate: bool = True,
) -> None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        raise RuntimeError("Supabase persistence is required to cancel queued jobs.")
    project_id = str(job.get("project_id") or job.get("projectId") or _current_project_id())
    project_dir = _assert_project(project_id)
    requester = current_request_user(request) if request is not None else {"id": "", "email": ""}

    stop_state = _queue_job_stop_phase_and_approvals(job) if invalidate else None
    if stop_state is not None:
        start_phase, clear_approvals = stop_state
        mark_pipeline_invalidation(
            project_dir,
            start_phase,
            "stopped_by_user",
            source=str(job.get("job_key") or "ui_stop"),
            subject_type="workflow",
            subject_id=str(job.get("job_key") or ""),
            clear_approvals=clear_approvals,
        )

    await persistence.update_pipeline_job(
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        status="cancel_requested",
        progress=int(job.get("progress") or 0),
        message=reason,
        active_phase=int(job.get("active_phase") or 0) or None,
        target_phase=int(job.get("target_phase") or 0) or None,
        cancel_requested=True,
        payload=dict(job.get("payload") or {}),
        result=dict(job.get("result") or {}),
        worker_name=str(job.get("worker_name") or job.get("claimed_by") or ""),
        owner_user_id=requester.get("id") or None,
        owner_email=requester.get("email") or None,
    )
    log(
        "Queue",
        "Cancellation requested for pipeline job",
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        reason=reason,
        cancelled_by_email=requester.get("email") or None,
    )


async def _repair_video_preflight_blockers(job: dict[str, Any] | None = None) -> None:
    from graph.store import GraphStore

    store = GraphStore(PROJECT_DIR)
    if not store.exists():
        raise RuntimeError("Video generation preflight repair failed: graph is missing.")

    graph = store.load()
    frame_ids = list(getattr(graph, "frame_order", []) or list(getattr(graph, "frames", {}).keys()))
    missing_direction = [
        frame_id
        for frame_id in frame_ids
        if (
            (frame := graph.frames.get(frame_id)) is not None
            and (
                getattr(frame, "composition", None) is None
                or not str(getattr(frame.composition, "shot", "") or "").strip()
                or not str(getattr(frame.composition, "angle", "") or "").strip()
                or not str(getattr(frame.composition, "movement", "") or "").strip()
            )
        )
    ]
    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 12)
        job["message"] = (
            f"Repairing video direction on {len(missing_direction) or len(frame_ids)} frame(s)..."
        )

    if missing_direction:
        await _run_project_script(
            "-m",
            "graph.frame_enricher",
            "--project-dir",
            str(PROJECT_DIR),
            label="video_preflight_frame_enricher",
            job=job,
        )

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 42)
        job["message"] = "Refreshing cinematic tags and motion guidance..."

    graph = store.load()
    from graph.frame_enricher import assign_deterministic_cinematic_tags

    assigned_tags = assign_deterministic_cinematic_tags(graph)
    if assigned_tags:
        store.save(graph)

    await _run_project_script(
        str(APP_DIR / "skills" / "graph_validate_video_direction"),
        "--project-dir",
        str(PROJECT_DIR),
        "--fix",
        label="video_preflight_graph_validate_video_direction",
        job=job,
    )

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 68)
        job["message"] = "Rebuilding prompts and materialized timeline output..."

    await _run_project_script(
        str(APP_DIR / "skills" / "graph_assemble_prompts"),
        "--project-dir",
        str(PROJECT_DIR),
        label="video_preflight_graph_assemble_prompts",
        job=job,
    )
    await _run_project_script(
        str(APP_DIR / "skills" / "graph_validate_dialogue"),
        "--project-dir",
        str(PROJECT_DIR),
        label="video_preflight_graph_validate_dialogue",
        job=job,
    )
    await _run_project_script(
        str(APP_DIR / "graph" / "prompt_pair_validator.py"),
        "--project-dir",
        str(PROJECT_DIR),
        label="video_preflight_prompt_pair_validator",
        job=job,
    )
    await _run_project_script(
        str(APP_DIR / "skills" / "graph_materialize"),
        "--project-dir",
        str(PROJECT_DIR),
        label="video_preflight_graph_materialize",
        job=job,
    )

    final_error = _video_generation_preflight_error()
    if final_error:
        raise RuntimeError(final_error)


async def _spawn_video_preflight_repair_job() -> dict[str, Any]:
    job_name = "video_preflight_repair"
    existing = ui_pipeline_jobs.get(job_name)
    if existing and existing.get("status") == "running":
        return existing

    project_id = _current_project_id()
    job = {
        "id": job_name,
        "projectId": project_id,
        "name": "Video Prep Repair",
        "status": "running",
        "progress": 8,
        "message": "Repairing timeline direction before video generation...",
        "process": None,
        "task": None,
        "cancelRequested": False,
        "phaseNumbers": [6],
        "activePhase": 6,
        "targetPhase": 6,
        "startedAt": datetime.now(timezone.utc).isoformat(),
    }
    ui_pipeline_jobs[job_name] = job
    _schedule_job_sync(job)

    async def _watch() -> None:
        try:
            await _repair_video_preflight_blockers(job)
            if job.get("cancelRequested"):
                return
            _video_preflight_repair_cooldown.pop(project_id, None)
            job["status"] = "complete"
            job["progress"] = 100
            job["activePhase"] = 6
            job["message"] = "Video prep repaired. Resuming clip generation..."
            _schedule_job_sync(job)
            await _ensure_pipeline_catchup(project_id)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            _video_preflight_repair_cooldown[project_id] = time.monotonic()
            await _clear_invalid_video_generation_state(
                str(exc),
                source="video_preflight_repair",
                preserve_approval=True,
            )
            job["status"] = "error"
            job["progress"] = 100
            job["message"] = f"Video Prep Repair failed: {exc}"
            _schedule_job_sync(job)

    task = asyncio.create_task(_watch())
    _video_preflight_repair_tasks.add(task)
    task.add_done_callback(_video_preflight_repair_tasks.discard)
    job["task"] = task
    return job


_SCAFFOLD_REFRESH_TTL_SECONDS = max(
    0.5,
    float(os.environ.get("SCREENWIRE_SCAFFOLD_REFRESH_TTL_SECONDS", "3") or 3),
)
_scaffold_refresh_state: dict[str, float] = {}
_scaffold_refresh_locks: dict[str, asyncio.Lock] = {}
_scaffold_refresh_locks_guard = asyncio.Lock()


async def _refresh_project_scaffold(project_id: str, *, force: bool = False) -> None:
    """Re-sync small coordination files from Supabase Storage so the
    workspace snapshot reflects the worker's most recent manifest /
    graph writes.

    The web and worker services on Railway have no shared filesystem.
    Without this refresh, `_ensure_project_dir_async` populates the web
    pod's `project_dir` once at project-open via scaffold-only hydrate
    and never re-syncs. Every `/api/projects/{id}/workspace` call then
    returns the frozen snapshot, so frames the worker writes to
    Supabase Storage never appear in the UI until the pod restarts.

    Per-project 3 s TTL (tunable via SCREENWIRE_SCAFFOLD_REFRESH_TTL_SECONDS)
    so a browser polling the workspace endpoint at 2 Hz does not slam
    Supabase. Only scaffold-kind assets (project_manifest.json,
    onboarding_config.json, graph_artifact, log_artifact, project_file)
    are re-downloaded — bulk media stays on the CDN and is served via
    signed URLs direct to the browser.

    After the scaffold hydrate, we also overlay the bulk-media asset
    index from `screenwire_project_assets` onto the local graph so any
    frame/entity whose graph write raced with the Storage upload still
    surfaces a signable URL (audit finding B3).

    Failures are logged but swallowed: a stale snapshot is a better
    fallback than a 500 on the workspace read.
    """
    # Legacy single-project local dev (PROJECT_DIR set, no owner_user
    # id) has no worker pushing snapshots via Supabase — the local
    # filesystem IS the authoritative graph, so re-hydrating from
    # Supabase would wipe unflushed edits. Skip in that mode.
    #
    # Hosted per-user sidecar (PROJECT_DIR set AND SCREENWIRE_OWNER_USER_ID
    # set by gateway on spawn) DOES need this refresh: the worker writes
    # updated graph snapshots to Supabase for Phase N output but lives
    # on a separate filesystem (or flat layout on the same VM in local
    # dev). Without the refresh, frames compose in Supabase but stay
    # "Click to upload" in the studio timeline UI forever.
    if SINGLE_PROJECT_DIR is not None and not _SPAWN_OWNER_USER_ID:
        return
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return
    # When a per-project sidecar is spawned with PROJECT_DIR pointing
    # at the per-user subtree (PROJECTS_ROOT/{owner_user_id}/{project_id}/),
    # the effective projects_root for hydrate/overlay is the parent of
    # PROJECT_DIR — not the flat PROJECTS_ROOT constant. Hydrating into
    # the flat path writes to a directory the sidecar never reads.
    if SINGLE_PROJECT_DIR is not None:
        effective_projects_root = SINGLE_PROJECT_DIR.parent
    else:
        effective_projects_root = PROJECTS_ROOT
    now = time.monotonic()
    async with _scaffold_refresh_locks_guard:
        lock = _scaffold_refresh_locks.get(project_id)
        if lock is None:
            lock = asyncio.Lock()
            _scaffold_refresh_locks[project_id] = lock
        stale_cutoff = now - 60.0
        for stale_project_id, last_seen in list(_scaffold_refresh_state.items()):
            if stale_project_id != project_id and last_seen < stale_cutoff:
                _scaffold_refresh_locks.pop(stale_project_id, None)
                _scaffold_refresh_state.pop(stale_project_id, None)

    async with lock:
        last = _scaffold_refresh_state.get(project_id, 0.0)
        if not force and now - last < _SCAFFOLD_REFRESH_TTL_SECONDS:
            return
        _scaffold_refresh_state[project_id] = time.monotonic()
    try:
        await persistence.hydrate_project_tree(
            project_id,
            effective_projects_root,
            scaffold_only=True,
            force_refresh=True,
        )
    except Exception as exc:
        logging.getLogger("ScaffoldRefresh").warning(
            "Scaffold refresh failed for %s: %s",
            project_id,
            exc,
            extra={"event": "scaffold_refresh_failed", "project_id": project_id},
        )
        # Fall through: even if the scaffold hydrate failed we can still
        # try to patch the on-disk graph with whatever asset rows the DB
        # has. Worst case that's a no-op.
    try:
        await _overlay_asset_index_onto_local_graph(
            project_id,
            persistence,
            effective_projects_root,
        )
    except Exception as exc:
        logging.getLogger("ScaffoldRefresh").warning(
            "Asset-index overlay failed for %s: %s",
            project_id,
            exc,
            extra={"event": "asset_index_overlay_failed", "project_id": project_id},
        )


# Asset kinds whose storage pointers should be overlaid onto the local
# narrative graph so the snapshot builder can hand out signed URLs even
# when the worker's graph PATCH raced with the Storage upload.
_ASSET_KINDS_FOR_GRAPH_OVERLAY: tuple[str, ...] = (
    "frame_image",
    "video_clip",
    "cast_asset",
    "location_asset",
    "prop_asset",
)


def _parse_logical_path_for_overlay(logical_path: str) -> tuple[str, str] | None:
    """Parse a logical_path into (collection_name, node_id) for graph overlay.

    Returns a pseudo-collection `frames_video` for clip rows so the caller
    can patch `video_storage_*` instead of the image storage fields. The
    actual path parsing lives in `media_paths.entity_descriptor_from_relative_path`
    so that the overlay layer and the worker's `sync_project_tree` patcher
    cannot drift apart on subdirectory or suffix conventions.
    """
    descriptor = entity_descriptor_from_relative_path(logical_path)
    if descriptor is None:
        return None
    asset_kind, entity_id = descriptor
    if asset_kind == "frame_image":
        return ("frames", entity_id)
    if asset_kind == "video_clip":
        return ("frames_video", entity_id)
    if asset_kind == "cast_asset":
        return ("cast", entity_id)
    if asset_kind == "location_asset":
        return ("locations", entity_id)
    if asset_kind == "prop_asset":
        return ("props", entity_id)
    return None


async def _overlay_asset_index_onto_local_graph(
    project_id: str,
    persistence: Any,
    projects_root: Path,
) -> None:
    """Fill in `storage_object_path` / `storage_bucket` on graph frames and
    entities from the `screenwire_project_assets` table.

    Closes the window where the worker uploads a frame image / video clip /
    entity asset to Supabase Storage but fails to PATCH the pointer back
    into `narrative_graph.json` (transient Supabase 5xx, worker crash
    between the two ops, etc.). Without this overlay the asset is physically
    stored and served by the CDN but invisible to the UI.

    Scope:
    - Only patches fields that are currently missing/empty. Never
      overwrites an existing graph pointer, so if the worker did write
      the graph successfully its values win.
    - Only touches bulk-media kinds. Scaffold coordination files already
      hydrate to disk directly via `hydrate_project_tree`.
    - Bumps the mtime on the graph file when anything changes, which
      invalidates the workspace snapshot cache automatically via the
      existing signature mechanism.
    """
    rows = await persistence.list_project_assets(
        project_id,
        asset_kinds=list(_ASSET_KINDS_FOR_GRAPH_OVERLAY),
    )
    if not rows:
        # Empty asset_index is the normal state for pre-Phase-4 projects
        # (skeleton complete, scenes/frames not yet enriched). The overlay
        # is polled every few seconds, so a WARNING here floods the
        # Errors UI and pipeline_events table with non-actionable noise.
        # Drop to DEBUG; operators who actually need this can grep stdout.
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.DEBUG,
            "asset_index_overlay_no_rows",
            project_id=project_id,
        )
        return
    project_dir = projects_root / project_id
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        # Self-hydrate the graph from `screenwire_project_graph_snapshots`
        # before bailing. Catchup runs BEFORE scaffold-refresh hydrates
        # files, so on a cold web pod (or any request that hits a freshly-
        # spun replica) the graph file isn't on disk yet — bailing here
        # meant the overlay never patched anything for the lifetime of
        # that replica. Fetching the snapshot row directly bypasses the
        # scaffold-refresh ordering issue.
        try:
            snapshot = await persistence.fetch_graph_snapshot(project_id)
        except Exception as exc:
            log_event(
                logging.getLogger("AssetIndexOverlay"),
                logging.WARNING,
                "asset_index_overlay_graph_fetch_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
            )
            return
        snapshot_graph = (snapshot or {}).get("graph") if isinstance(snapshot, dict) else None
        if not isinstance(snapshot_graph, dict):
            log_event(
                logging.getLogger("AssetIndexOverlay"),
                logging.WARNING,
                "asset_index_overlay_graph_missing",
                project_id=project_id,
                graph_path=str(graph_path),
                snapshot_returned=bool(snapshot),
            )
            return
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        graph_path.write_text(
            json.dumps(snapshot_graph, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.WARNING,
            "asset_index_overlay_graph_hydrated_from_snapshot",
            project_id=project_id,
        )
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except Exception as exc:
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.WARNING,
            "asset_index_overlay_graph_parse_failed",
            project_id=project_id,
            error_type=type(exc).__name__,
        )
        return
    if not isinstance(graph, dict):
        return

    collections = {
        "frames": graph.get("frames") if isinstance(graph.get("frames"), dict) else None,
        "cast": graph.get("cast") if isinstance(graph.get("cast"), dict) else None,
        "locations": graph.get("locations") if isinstance(graph.get("locations"), dict) else None,
        "props": graph.get("props") if isinstance(graph.get("props"), dict) else None,
    }

    changed = False
    decisions: list[str] = []
    for row in rows:
        logical = str(row.get("logical_path") or "")
        logical_norm = Path(logical).as_posix().lstrip("./")
        parsed = _parse_logical_path_for_overlay(logical_norm)
        if parsed is None:
            decisions.append(f"skip_unparsed:{logical}")
            continue
        collection_name, node_id = parsed
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            decisions.append(f"skip_no_bucket_or_path:{logical}")
            continue
        if collection_name == "frames_video":
            frames = collections.get("frames")
            if not isinstance(frames, dict):
                decisions.append(f"skip_no_frames_coll:{logical}")
                continue
            node = frames.get(node_id)
            if not isinstance(node, dict):
                decisions.append(f"skip_frame_node_missing:{node_id}")
                continue
            if not node.get("video_storage_object_path"):
                node["video_storage_object_path"] = object_path
                changed = True
                decisions.append(f"patched_vsop:{node_id}")
            if not node.get("video_storage_bucket"):
                node["video_storage_bucket"] = bucket
                changed = True
            continue
        coll = collections.get(collection_name)
        if not isinstance(coll, dict):
            decisions.append(f"skip_no_coll:{collection_name}/{node_id}")
            continue
        node = coll.get(node_id)
        if not isinstance(node, dict):
            decisions.append(f"skip_node_missing:{collection_name}/{node_id}")
            continue
        entity_path_field = {
            "cast": "composite_path",
            "locations": "primary_image_path",
            "props": "image_path",
        }.get(collection_name)
        if entity_path_field:
            canonical_rel = Path(str(node.get(entity_path_field) or "").strip()).as_posix().lstrip("./")
            if canonical_rel and canonical_rel != logical_norm:
                decisions.append(f"skip_noncanonical_entity_asset:{collection_name}/{node_id}:{logical_norm}")
                continue
        existing_sop = node.get("storage_object_path")
        if not existing_sop or (entity_path_field and existing_sop != object_path):
            node["storage_object_path"] = object_path
            changed = True
            decisions.append(f"patched_sop:{collection_name}/{node_id}")
        else:
            decisions.append(f"already_set:{collection_name}/{node_id}")
        if not node.get("storage_bucket"):
            node["storage_bucket"] = bucket
            changed = True
    # Iteration summary is emitted at WARNING only when something
    # actually changed (or row_count is suspiciously zero) — otherwise
    # at INFO so we don't flood `screenwire_pipeline_events` with
    # idempotent no-op runs (which is the steady-state on a healthy
    # project: catchup fires on every workspace GET, but the overlay
    # is a no-op once pointers are populated).
    summary_level = logging.WARNING if changed or len(rows) == 0 else logging.INFO
    log_event(
        logging.getLogger("AssetIndexOverlay"),
        summary_level,
        "asset_index_overlay_iteration_summary",
        project_id=project_id,
        row_count=len(rows),
        changed=changed,
        decisions=decisions[:30],  # cap to keep payload small
    )

    if changed:
        graph_path.write_text(
            json.dumps(graph, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason="asset_index_overlay")
        except Exception as exc:
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph snapshot sync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_snapshot_sync_failed", "project_id": project_id},
            )
        # Also re-upload the raw `narrative_graph.json` storage object so
        # `screenwire_project_assets` matches the snapshot table we just
        # pushed. Workers hydrate from the storage object, not the
        # snapshot table; without this resync the next worker reads a
        # pre-patch graph and (on its next ensure_project) clobbers the
        # snapshot back to the stale state we just self-healed.
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                "graph/narrative_graph.json",
                local_path=graph_path,
            )
        except Exception as exc:
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph object resync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_object_resync_failed", "project_id": project_id},
            )


async def _ensure_pipeline_catchup(project_id: str) -> None:
    _assert_project(project_id)
    # Hydrate gate approvals from the durable user_projects DB row before
    # any local-file derivation runs. The local ui_workspace_state.json
    # can lag the DB after a fresh hydrate-from-Storage (scaffold-only A4)
    # because the snapshot doesn't include the most recent checkpoint
    # writes. Without this overlay, _status_from_phase_files returns a
    # status one or two phases behind what the gateway derives from the
    # same project_id, surfacing as a HomeScreen card → ProjectWorkspace
    # status disagreement (e.g. "Video Generation" vs "Reference Image Populate"
    # observed live on `frame_budget_test_1777170848233`, 2026-04-28).
    # Append-only: only fills in keys missing locally — never overwrites a
    # local approval the sidecar may have written but not yet flushed.
    # Load invalidations early so hydration can avoid restoring approvals
    # whose downstream phases are already marked dirty (the local state
    # intentionally cleared them, likely via mark_pipeline_invalidation).
    invalidations = load_pipeline_invalidations(PROJECT_DIR)
    persistence = get_supabase_persistence(http_client)
    if persistence is not None:
        try:
            db_approvals = await persistence.fetch_user_project_approvals(project_id)
        except Exception as exc:
            log_event(
                logging.getLogger("PipelineCatchup"),
                logging.WARNING,
                "fetch_user_project_approvals_failed",
                project_id=project_id,
                error=str(exc)[:300],
            )
            db_approvals = None
        if db_approvals:
            local_state = load_workspace_state(PROJECT_DIR)
            local_approvals = dict(local_state.get("approvals") or {})
            invalidated_phases = {
                int(str(k).split("_", 1)[1])
                for k in invalidations
                if re.fullmatch(r"phase_\d+", str(k))
            }
            gate_to_min_phase = {
                "skeletonApprovedAt": 1,
                "preAssetsApprovedAt": 3,
                "referencesApprovedAt": 4,
                "timelineApprovedAt": 5,
                "videoApprovedAt": 6,
            }
            # Only hydrate keys that are missing locally AND whose
            # downstream phases are not invalidated. This prevents the
            # append-only hydration from zombie-restoring an approval
            # that was intentionally cleared by invalidation.
            missing = {
                k: v for k, v in db_approvals.items()
                if not local_approvals.get(k)
                and not any(gate_to_min_phase.get(k, 99) <= p for p in invalidated_phases)
            }
            if missing:
                local_approvals.update(missing)
                local_state["approvals"] = local_approvals
                save_workspace_state(PROJECT_DIR, local_state)
                log_event(
                    logging.getLogger("PipelineCatchup"),
                    logging.INFO,
                    "approvals_hydrated_from_db",
                    project_id=project_id,
                    keys_added=sorted(missing.keys()),
                )
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})

    # Phase-2 REP self-heal. If the manifest carries a stale
    # `rep_did_not_converge` block produced under an older REP round
    # cap, clear it so the rest of catch-up can re-enqueue Phase 2
    # under the current ceiling. Idempotent — `manifest.autoResolved`
    # tagging keeps a second tick from re-firing the heal at the same
    # cap version.
    try:
        heal_result = await _maybe_heal_stale_rep_converge_block(
            project_id, manifest, persistence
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
    # `invalidations` was loaded before DB hydration so the hydration
    # logic could gate zombie-restoration. Re-use it here.
    catchup_signature = json.dumps(
        {
            "approvals": approvals,
            "invalidations": invalidations,
        },
        sort_keys=True,
        default=str,
    )
    now = time.monotonic()
    last_catchup = _catchup_last_run.get(project_id)
    if last_catchup is not None:
        last_at, last_signature = last_catchup
        if now - last_at < 5.0 and last_signature == catchup_signature:
            log_event(
                logging.getLogger("PipelineCatchup"),
                logging.INFO,
                "catchup_debounced",
                project_id=project_id,
                seconds_since_last=round(now - last_at, 2),
            )
            return
    _catchup_last_run[project_id] = (now, catchup_signature)
    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.INFO,
        "catchup_entered",
        project_id=project_id,
    )

    artifact_progress = pipeline_artifact_progress(PROJECT_DIR, manifest)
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
            now_mono = time.monotonic()
            last_fail = _video_preflight_repair_cooldown.get(project_id)
            if last_fail and (now_mono - last_fail) < 300:
                log(
                    "PipelineCatchup",
                    "Skipped video preflight repair — still within cooldown after last failure",
                    project_id=project_id,
                    cooldown_seconds=round(300 - (now_mono - last_fail), 1),
                )
                return
            await _spawn_video_preflight_repair_job()
            return

    # Storage-pointer self-heal. The most common cause of "manifest says
    # phase N is complete but `_phase_complete(N)` disagrees" is the graph
    # missing `storage_object_path` on entity / frame / clip nodes — which
    # was the root cause of the references-gate loop. Phase A (worker side)
    # patches storage pointers on every fresh sync, but existing live
    # projects whose worker ran before that fix shipped still need a
    # back-fill pass. The asset-index overlay reconciles the on-disk graph
    # from `screenwire_project_assets`; running it here means a stale web
    # pod no longer needs a phase rerun or scaffold-refresh hit to recover.
    # Cheap when the graph is fresh (overlay only patches missing fields).
    phase_status_map = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    completion_state = phase_completion_state(PROJECT_DIR, manifest)
    # Skip phases that are terminally stuck — manifest says complete but the
    # missing artifacts will never materialize via overlay (e.g. Phase-5 with
    # 0 composed frames or Phase-6 with 0 clips). The UI already surfaces
    # this via `WorkspaceSnapshot.pipelineBlocked`, so re-running the
    # asset-index overlay every poll just wastes a Supabase round-trip and
    # fires a WARNING into `screenwire_pipeline_events` once per minute for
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
    # `screenwire_pipeline_events` (`runtime_logging.log_event` only writes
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
        persistence = get_supabase_persistence(http_client)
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
                artifact_progress = pipeline_artifact_progress(PROJECT_DIR, manifest)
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

    manifest = _heal_manifest_phase_complete_from_artifacts(
        project_id,
        PROJECT_DIR,
        manifest,
        4,
        5,
        reason="phase_4_artifact_complete_catchup",
    )
    artifact_progress = pipeline_artifact_progress(PROJECT_DIR, manifest)

    next_target = _next_pipeline_target(manifest, approvals, artifact_progress, invalidations)
    if next_target is None:
        log("PipelineCatchup", "No pipeline catch-up needed", project_id=project_id)
        return

    job_name, target_phase = next_target
    if _queue_execution_enabled():
        failed_job = await _failed_queue_job(project_id, job_name)
        if failed_job is not None:
            log(
                "PipelineCatchup",
                "Skipped automatic catch-up because the latest queue job failed and requires an explicit retry",
                project_id=project_id,
                job_name=job_name,
                target_phase=target_phase,
                failure_message=str(failed_job.get("message") or ""),
            )
            return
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
            return
    log("PipelineCatchup", "Scheduling pipeline catch-up", project_id=project_id, job_name=job_name, target_phase=target_phase)
    await _spawn_pipeline_phase_job(job_name, target_phase, **_pipeline_spawn_kwargs(job_name, target_phase))


async def _mark_timeline_video_dirty(reason: str, *, source: str, subject_id: str | None = None) -> None:
    mark_pipeline_invalidation(
        PROJECT_DIR,
        6,
        reason,
        source=source,
        subject_type="timeline",
        subject_id=subject_id,
        clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
    )
    # Sync the cleared approvals to DB so catchup hydration doesn't
    # zombie-restore them from stale DB state.
    state = _workspace_state()
    approvals = dict(state.get("approvals") or {})
    await _sync_checkpoint_state_to_supabase(_current_project_id(), approvals, current_gate=None)


async def _mark_frame_regeneration_dirty(reason: str, *, source: str, subject_id: str | None = None) -> None:
    mark_pipeline_invalidation(
        PROJECT_DIR,
        5,
        reason,
        source=source,
        subject_type="frame",
        subject_id=subject_id,
        clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
    )
    state = _workspace_state()
    approvals = dict(state.get("approvals") or {})
    await _sync_checkpoint_state_to_supabase(_current_project_id(), approvals, current_gate=None)


def _project_entity_by_id(project_id: str, entity_id: str) -> dict[str, Any]:
    entity = next(
        (item for item in _workspace_snapshot(project_id)["entities"] if item["id"] == entity_id),
        None,
    )
    if entity is None:
        raise HTTPException(status_code=404, detail=f"Entity '{entity_id}' not found")
    return entity


async def _run_project_script(*args: str, label: str, job: dict[str, Any] | None = None) -> None:
    cmd = [sys.executable, *args]
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH", "")
    repo_root = str(APP_DIR)
    env["PYTHONPATH"] = repo_root if not existing_pythonpath else f"{repo_root}{os.pathsep}{existing_pythonpath}"
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(APP_DIR),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    log("ProjectScript", "Running project script", label=label, command=cmd, project_id=_current_project_id())
    if job is not None:
        job["process"] = proc
    stdout_data, stderr_data = await proc.communicate()
    if job is not None and job.get("process") is proc:
        job["process"] = None
    if stdout_data:
        log(label, stdout_data.decode(errors="ignore"), project_id=_current_project_id())
    if stderr_data:
        logging.getLogger(label).warning(
            stderr_data.decode(errors="ignore"),
            extra={"event": label, "project_id": _current_project_id(), "request_id": _request_id_var.get()},
        )
    if proc.returncode != 0:
        log_event(
            logging.getLogger(label),
            logging.ERROR,
            "project_script_failed",
            project_id=_current_project_id(),
            request_id=_request_id_var.get(),
            label=label,
            command=cmd,
            return_code=proc.returncode,
            stdout_tail=_tail_text(stdout_data),
            stderr_tail=_tail_text(stderr_data),
        )
        raise RuntimeError(f"{label} failed with exit {proc.returncode}")


def _review_alignment_schema(node_type: str) -> dict[str, Any]:
    if node_type == "cast":
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "head": {"type": "string"},
                "eyes": {"type": "string"},
                "hair": {"type": "string"},
                "face": {"type": "string"},
                "build": {"type": "string"},
                "stature": {"type": "string"},
                "upperbody": {"type": "string"},
                "lowerbody": {"type": "string"},
                "personality": {"type": "string"},
            },
            "required": ["head", "eyes", "hair", "face", "build", "stature", "upperbody", "lowerbody", "personality"],
        }
    if node_type == "location":
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "description": {"type": "string"},
                "size": {"type": "string"},
                "structures": {"type": "string"},
                "appearance": {"type": "string"},
                "views": {"type": "string"},
            },
            "required": ["description", "size", "structures", "appearance", "views"],
        }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "description": {"type": "string"},
            "appearance": {"type": "string"},
            "use": {"type": "string"},
        },
        "required": ["description", "appearance", "use"],
    }


def _review_alignment_instruction(node_type: str, node: Any) -> str:
    base_summary = json.dumps(node.model_dump(mode="json"), indent=2, ensure_ascii=False)
    if node_type == "cast":
        return (
            "Review this cast node against the uploaded reference image. Return concise corrections "
            "that make the canonical identity fields match the reference image while preserving the story role. "
            "Clothing belongs in cast state variants, not cast identity. Do not invent weapons, locations, or scene actions.\n\n"
            f"Current node:\n{base_summary}"
        )
    if node_type == "location":
        return (
            "Review this location node against the uploaded reference image. Return concise corrections "
            "to description, size, structures, appearance, and views so downstream prompts match the actual place.\n\n"
            f"Current node:\n{base_summary}"
        )
    return (
        "Review this prop node against the uploaded reference image. Return concise corrections "
        "to prop description, appearance, and use so downstream prompts match the actual object.\n\n"
        f"Current node:\n{base_summary}"
    )


def _apply_review_alignment_patch(node_type: str, node: Any, patch: dict[str, Any]) -> None:
    if node_type == "cast":
        for field in ("head", "eyes", "hair", "face", "build", "stature", "upperbody", "lowerbody"):
            value = str(patch.get(field) or "").strip()
            if value:
                setattr(node.identity, field, value)
        node.personality = str(patch.get("personality") or node.personality or "")
        return
    if node_type == "location":
        node.description = str(patch.get("description") or node.description or "")
        for field in ("size", "structures", "appearance", "views"):
            value = str(patch.get(field) or "").strip()
            if value:
                setattr(node, field, value)
        return
    node.description = str(patch.get("description") or node.description or "")
    node.appearance = str(patch.get("appearance") or node.appearance or "")
    node.use = str(patch.get("use") or node.use or "")


def _review_change_impacted_frames(graph: Any, changes: list[dict[str, Any]]) -> list[str]:
    frame_ids: set[str] = set()
    for change in changes:
        node_type = str(change.get("nodeType") or "").strip().lower()
        node_id = str(change.get("nodeId") or "").strip()
        if not node_type or not node_id:
            continue
        if node_type == "cast":
            for state in graph.cast_frame_states.values():
                if state.cast_id == node_id:
                    frame_ids.add(state.frame_id)
        elif node_type == "location":
            for frame in graph.frames.values():
                if frame.location_id == node_id:
                    frame_ids.add(frame.frame_id)
        elif node_type == "prop":
            for state in graph.prop_frame_states.values():
                if state.prop_id == node_id:
                    frame_ids.add(state.frame_id)
    return sorted(frame_ids)


async def _finalize_review_and_resume_phase4(job: dict[str, Any] | None = None) -> None:
    changes = load_review_entity_changes(PROJECT_DIR)
    invalidations = load_pipeline_invalidations(PROJECT_DIR)
    phase4_reason = str((invalidations.get("phase_4") or {}).get("reason") or "").strip()
    needs_prompt_refresh = phase4_reason in {
        "entity_graph_updated",
        "graph_downstream_updated",
        "entity_created",
        "entity_deleted",
        "entity_image_attached",
        "reference_asset_updated",
        "graph_artifact_updated",
    }
    if not changes and not needs_prompt_refresh:
        return

    from graph.frame_enricher import apply_frame_enrichment, re_enrich_frames
    from graph.reference_collector import ReferenceImageCollector
    from graph.runtime_state import save_graph_projection
    from graph.store import GraphStore

    store = GraphStore(PROJECT_DIR)
    graph = store.load()
    xai_key = os.getenv("XAI_API_KEY", "")

    if job is not None and changes:
        job["progress"] = max(int(job.get("progress") or 0), 12)
        job["message"] = "Applying reviewed entity updates..."

    if changes and xai_key:
        client = XAIClient(api_key=xai_key)
        for change in changes:
            image_rel = str(change.get("imagePath") or "").strip()
            node_type = str(change.get("nodeType") or "").strip().lower()
            node_id = str(change.get("nodeId") or "").strip()
            if not image_rel or not node_type or not node_id:
                continue
            registry_name = graph_collection_name(node_type)
            registry = getattr(graph, registry_name, None)
            node = registry.get(node_id) if registry is not None else None
            image_path = PROJECT_DIR / image_rel
            if node is None or not image_path.exists():
                continue
            patch = await client.generate_json_with_image(
                image_path=image_path,
                prompt=_review_alignment_instruction(node_type, node),
                schema=_review_alignment_schema(node_type),
                system_prompt="You align ScreenWire graph entity descriptions to uploaded reference images. Return only compact factual corrections.",
                model="grok-4-1-fast-reasoning",
                task_hint="entity_review_alignment",
                temperature=0.0,
                max_tokens=1200,
            )
            _apply_review_alignment_patch(node_type, node, patch)

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 20)
        job["message"] = "Refreshing cast bible and prompt context..."

    ReferenceImageCollector(graph, PROJECT_DIR).sync_cast_bible(
        store=store,
        run_id=current_run_id(),
        sequence_id=getattr(graph.project, "project_id", "") or PROJECT_DIR.name,
    )

    impacted_frames = _review_change_impacted_frames(graph, changes)
    if impacted_frames and xai_key:
        if job is not None:
            job["progress"] = max(int(job.get("progress") or 0), 28)
            job["message"] = "Re-enriching affected timeline nodes..."
        correction_issues = [
            {
                "frame_id": frame_id,
                "what": (
                    "User review updated entity details or uploaded new reference images. "
                    "Refresh this frame so blocking, appearance, props, and environment match "
                    "the latest approved graph state."
                ),
            }
            for frame_id in impacted_frames
        ]
        for result in await re_enrich_frames(graph, correction_issues, api_key=xai_key, max_concurrent=10):
            if "error" in result:
                log("ReviewFinalize", f"Re-enrichment warning for {result.get('frame_id')}: {result['error']}")
                continue
            apply_frame_enrichment(graph, result)

    save_graph_projection(graph, PROJECT_DIR, store=store)

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 36)
        job["message"] = "Rebuilding prompts and materialized review data..."

    await _run_project_script(str(APP_DIR / "skills" / "graph_assemble_prompts"), "--project-dir", str(PROJECT_DIR), label="review_graph_assemble_prompts", job=job)
    await _run_project_script(str(APP_DIR / "skills" / "graph_validate_dialogue"), "--project-dir", str(PROJECT_DIR), label="review_graph_validate_dialogue", job=job)
    await _run_project_script(str(APP_DIR / "graph" / "prompt_pair_validator.py"), "--project-dir", str(PROJECT_DIR), label="review_prompt_pair_validator", job=job)
    await _run_project_script(str(APP_DIR / "skills" / "graph_materialize"), "--project-dir", str(PROJECT_DIR), label="review_graph_materialize", job=job)
    await _run_project_script(str(APP_DIR / "skills" / "graph_validate_video_direction"), "--project-dir", str(PROJECT_DIR), "--fix", label="review_graph_validate_video_direction", job=job)
    if changes:
        clear_review_entity_changes(PROJECT_DIR)


async def _finalize_entity_edits_before_phase5(job: dict[str, Any] | None = None) -> None:
    changes = load_review_entity_changes(PROJECT_DIR)
    if not changes:
        return

    from graph.frame_enricher import apply_frame_enrichment, re_enrich_frames
    from graph.runtime_state import save_graph_projection
    from graph.store import GraphStore

    store = GraphStore(PROJECT_DIR)
    graph = store.load()
    impacted_frames = _review_change_impacted_frames(graph, changes)
    if not impacted_frames:
        return

    xai_key = os.getenv("XAI_API_KEY", "")
    if xai_key:
        if job is not None:
            job["progress"] = max(int(job.get("progress") or 0), 12)
            job["message"] = "Refreshing video direction for reviewed entities..."
        correction_issues = [
            {
                "frame_id": frame_id,
                "what": (
                    "Entity review changes landed after frame composition. "
                    "Refresh video-facing shot, motion, and blocking guidance so clips match "
                    "the latest approved entity state."
                ),
            }
            for frame_id in impacted_frames
        ]
        for result in await re_enrich_frames(graph, correction_issues, api_key=xai_key, max_concurrent=8):
            if "error" in result:
                log("ReviewFinalize", f"Phase-5 re-enrichment warning for {result.get('frame_id')}: {result['error']}")
                continue
            apply_frame_enrichment(graph, result)
        save_graph_projection(graph, PROJECT_DIR, store=store)

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 20)
        job["message"] = "Rebuilding video prompts after reviewed entity edits..."

    await _run_project_script(str(APP_DIR / "skills" / "graph_assemble_prompts"), "--project-dir", str(PROJECT_DIR), label="phase5_review_graph_assemble_prompts", job=job)
    await _run_project_script(str(APP_DIR / "skills" / "graph_validate_video_direction"), "--project-dir", str(PROJECT_DIR), "--fix", label="phase5_review_graph_validate_video_direction", job=job)
    await _run_project_script(str(APP_DIR / "skills" / "graph_materialize"), "--project-dir", str(PROJECT_DIR), label="phase5_review_graph_materialize", job=job)
    clear_review_entity_changes(PROJECT_DIR)


def _focus_target_context_summary(target: dict[str, Any]) -> str:
    target_type = str(target.get("type") or "").strip().lower()
    target_id = str(target.get("id") or "").strip()
    outline_context = str(target.get("context") or target.get("focusContext") or "").strip()
    edit_section_type = str(target.get("editSectionType") or target.get("edit_section_type") or "").strip()
    edit_entity_id = str(target.get("editEntityId") or target.get("edit_entity_id") or "").strip()
    if outline_context or edit_section_type or edit_entity_id:
        edit_hint = ""
        if edit_section_type and edit_entity_id:
            edit_hint = (
                f" For execute-mode outline edits, prefer edit_skeleton_section("
                f"section_type={edit_section_type!r}, entity_id={edit_entity_id!r}, new_content=...)."
            )
        return f" Outline focus context: {outline_context or target_id}.{edit_hint}"
    if target_type not in {"frame", "storyboard"} or not target_id:
        return ""
    try:
        context = build_frame_context(PROJECT_DIR, target_id)
    except Exception:
        context = None
    if not context:
        return ""

    frame = context.get("frame") or {}
    image_path = str(frame.get("composed_image_path") or frame_image_path(target_id))
    video_path = str(frame.get("video_path") or frame_video_path(target_id))
    scene_id = str(frame.get("scene_id") or "")
    dialogue_ids = ", ".join(str(item) for item in frame.get("dialogue_ids") or [] if str(item).strip()) or "none"
    action_summary = str(frame.get("action_summary") or frame.get("narrative_beat") or frame.get("source_text") or "").strip()
    if len(action_summary) > 220:
        action_summary = action_summary[:220].rstrip() + "..."
    return (
        f" Focused frame asset context for {target_id}: "
        f"image_path={image_path}; video_path={video_path}; "
        f"image_prompt=frames/prompts/{target_id}_image.json; "
        f"video_prompt=video/prompts/{target_id}_video.json; "
        f"scene_id={scene_id or 'unknown'}; dialogue_ids={dialogue_ids}; "
        f"action_summary={action_summary or 'n/a'}."
    )


def _focus_summary(focus_target: dict[str, Any] | None, focus_targets: list[dict[str, Any]] | None = None) -> str:
    focus_targets = [item for item in (focus_targets or []) if isinstance(item, dict) and item.get("id")]
    if focus_targets:
        ordered = [f"{item.get('type')}::{item.get('id')} ({item.get('name')})" for item in focus_targets]
        frame_context = ""
        for item in focus_targets:
            context_summary = _focus_target_context_summary(item)
            if context_summary:
                frame_context = context_summary
                break
        return " Current focus selection: " + "; ".join(ordered) + ". Prioritize these items together." + frame_context
    if focus_target:
        return (
            f" Current focus target: {focus_target.get('type')}::{focus_target.get('id')} "
            f"({focus_target.get('name')}). Prioritize that context."
            f"{_focus_target_context_summary(focus_target)}"
        )
    return ""


def _approval_key(gate: str) -> str:
    normalized = str(gate or "").strip().lower()
    mapping = {
        "skeleton": "skeletonApprovedAt",
        "entity": "preAssetsApprovedAt",
        "entity_review": "preAssetsApprovedAt",
        "pre_asset": "preAssetsApprovedAt",
        "pre_assets": "preAssetsApprovedAt",
        "references": "referencesApprovedAt",
        "reference": "referencesApprovedAt",
        "timeline": "timelineApprovedAt",
        "video": "videoApprovedAt",
    }
    if normalized not in mapping:
        raise HTTPException(status_code=400, detail=f"Unknown approval gate: {gate}")
    return mapping[normalized]


def _current_gate_for_approval_gate(gate: str) -> str | None:
    normalized = str(gate or "").strip().lower()
    mapping = {
        "skeleton": "skeleton",
        "entity": "pre_assets",
        "entity_review": "pre_assets",
        "pre_asset": "pre_assets",
        "pre_assets": "pre_assets",
        "reference": "references",
        "references": "references",
        "timeline": "timeline",
        "video": "video",
    }
    return mapping.get(normalized)


def _target_phase_threshold_for_gate_revoke(gate: str) -> int | None:
    """Lowest ``target_phase`` whose work is invalidated when ``gate``'s
    approval is revoked via ``/request-changes``. In-flight queue jobs at
    or above the threshold should be cancelled so the worker stops
    burning compute (and Replicate spend) on a phase whose authorising
    approval no longer exists.

    Approval → spawned phase → invalidation threshold:

      ============  ==========================  ==============
      Gate          ``_continue_workflow_gate``  Cancel target_phase >=
      ============  ==========================  ==============
      skeleton      preproduction_build / 3     2
      entity (pre)  reference_build / 4         4
      references    frame_generation / 5        5
      timeline      video_generation / 6        6
      ============  ==========================  ==============

    Returns ``None`` for unknown gates so the caller can no-op rather
    than 400.
    """
    normalized = str(gate or "").strip().lower()
    mapping = {
        "skeleton": 2,
        "entity": 4,
        "entity_review": 4,
        "pre_asset": 4,
        "pre_assets": 4,
        "reference": 5,
        "references": 5,
        "timeline": 6,
    }
    return mapping.get(normalized)


def _apply_gate_approval(state: dict[str, Any], gate: str) -> dict[str, Any]:
    approvals = dict(state.get("approvals") or {})
    approvals[_approval_key(gate)] = datetime.now(timezone.utc).isoformat()
    state["approvals"] = approvals
    _save_workspace_state_file(state)
    return approvals


async def _sync_checkpoint_state_to_supabase(
    project_id: str,
    approvals: dict[str, Any] | None,
    *,
    current_gate: str | None,
) -> None:
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return
    try:
        await persistence.update_user_project_checkpoint_state(
            project_id,
            approvals or {},
            current_gate=current_gate,
        )
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "checkpoint_state_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            current_gate=current_gate,
        )


async def _continue_workflow_gate(project_id: str, gate: str) -> dict[str, Any]:
    _assert_project(project_id)
    state = _workspace_state()

    normalized_gate = str(gate or "").strip().lower()
    if normalized_gate == "timeline":
        # Validate gate name explicitly (raises HTTPException on unknown gates).
        _approval_key(gate)
        approvals = _apply_gate_approval(state, gate)
        await _sync_checkpoint_state_to_supabase(project_id, approvals, current_gate=None)
        preflight_error = _video_generation_preflight_error()
        if preflight_error:
            await _spawn_video_preflight_repair_job()
            return await _workspace_snapshot_async(project_id)
        await _spawn_pipeline_phase_job(
            "video_generation",
            6,
            display_name="Video Generation",
            **_pipeline_spawn_kwargs("video_generation", 6),
        )
        return await _workspace_snapshot_async(project_id)

    if normalized_gate == "skeleton":
        approvals = _apply_gate_approval(state, gate)
        await _sync_checkpoint_state_to_supabase(project_id, approvals, current_gate=None)
        await _spawn_pipeline_phase_job(
            "preproduction_build",
            3,
            display_name="Script Build",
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
            manifest = _heal_manifest_phase_complete_from_artifacts(
                project_id,
                PROJECT_DIR,
                manifest,
                4,
                5,
                reason="phase_4_artifact_complete_reference_gate",
            )
        existing_approvals = state.get("approvals") or {}
        phase4_ready_for_frames = _phase_ready_for_downstream(manifest, 4)
        # References gate (post-Phase-4 review): the user has reviewed the
        # generated cast/locations/props and is approving them. Only move to
        # Phase 5 when Phase 4 is complete in both the manifest and artifact
        # evidence; run_pipeline.py --phase 5 enforces the manifest prerequisite.
        #
        # The graph desync that originally motivated this branch (Phase 4
        # worker writing `storage_object_path` for cast composites but not
        # for location/prop primary images) is fixed at two layers now:
        #   - sync_project_tree always patches every entity's storage
        #     pointer post-upload (supabase_persistence Phase A).
        #   - _ensure_pipeline_catchup runs the asset-index overlay as a
        #     self-heal whenever phase_4 manifest-complete diverges from
        #     phase_completion_state(4) (catchup Phase C1).
        # This branch is retained as belt-and-suspenders for the residual
        # race where the user POSTs the references gate inside the catchup
        # debounce window before the self-heal lands, AND for any future
        # desync class we haven't anticipated. Pre-asset gate keeps the legacy
        # spawn behavior because that gate signals the *start* of asset gen, not
        # its completion.
        if references_gate and existing_approvals.get("preAssetsApprovedAt") and phase4_ready_for_frames:
            approvals = _apply_gate_approval(state, gate)
            await _sync_checkpoint_state_to_supabase(project_id, approvals, current_gate=None)
            await _spawn_pipeline_phase_job(
                "frame_generation",
                5,
                display_name="Frame Generation",
                **_pipeline_spawn_kwargs("frame_generation", 5),
            )
        elif pre_asset_gate or not phase4_ready_for_frames:
            approvals = dict(existing_approvals)
            approvals["preAssetsApprovedAt"] = datetime.now(timezone.utc).isoformat()
            if references_gate:
                approvals.pop("referencesApprovedAt", None)
            state["approvals"] = approvals
            _save_workspace_state_file(state)
            await _sync_checkpoint_state_to_supabase(project_id, approvals, current_gate=None)
            await _spawn_pipeline_phase_job(
                "reference_build",
                4,
                display_name="Reference Image Populate",
            )
        else:
            approvals = _apply_gate_approval(state, gate)
            await _sync_checkpoint_state_to_supabase(project_id, approvals, current_gate=None)
            await _spawn_pipeline_phase_job(
                "frame_generation",
                5,
                display_name="Frame Generation",
                **_pipeline_spawn_kwargs("frame_generation", 5),
            )
    else:
        _approval_key(gate)

    return await _workspace_snapshot_async(project_id)


_PHASE_NAMES = {
    0: "Onboard",
    1: "Creative Outline",
    2: "Creative Writer Parallel (REP)",
    3: "Story Assembly",
    4: "Reference Image Populate",
    5: "Frame Generation",
    6: "Video Generation",
    7: "Video Export",
}
_USER_FACING_PROJECT_STATUSES = {
    "draft",
    "onboarding",
    "skeleton_review",
    "generating_assets",
    "entity_review",
    "generating_references",
    "reference_review",
    "generating_frames",
    "timeline_review",
    "generating_video",
    "complete",
}


def _stage_context_summary() -> str:
    """Return current pipeline state for the Morpheus chat system prompt."""
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
    state = _workspace_state()
    manifest_status = str(manifest.get("status") or "").strip()
    try:
        derived_status, derived_progress = _status_from_phase_files(PROJECT_DIR, manifest)
    except Exception:
        derived_status = manifest_status or "unknown"
        derived_progress = None
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}

    if manifest_status in _USER_FACING_PROJECT_STATUSES:
        status_line = f"Current project pipeline status: {manifest_status}."
        if derived_status != manifest_status and derived_progress is not None:
            status_line += f" Derived workflow status: {derived_status} ({derived_progress}% complete)."
    else:
        status_line = f"Current project pipeline status: {derived_status}."
        if derived_progress is not None:
            status_line = f"Current project pipeline status: {derived_status} ({derived_progress}% complete)."
    lines = ["", "", status_line]
    for phase_num in range(8):
        phase = phases.get(f"phase_{phase_num}") if isinstance(phases, dict) else None
        if not isinstance(phase, dict):
            continue
        phase_status = str(phase.get("status") or "pending")
        if phase_status == "pending":
            continue
        lines.append(f"Phase {phase_num} ({_PHASE_NAMES.get(phase_num, 'Unknown')}): {phase_status}.")

    approvals = state.get("approvals") if isinstance(state.get("approvals"), dict) else {}
    approval_labels = {
        "skeletonApprovedAt": "Creative outline",
        "preAssetsApprovedAt": "Script review",
        "referencesApprovedAt": "Reference images",
        "timelineApprovedAt": "Frames",
        "videoApprovedAt": "Video",
    }
    for key, label in approval_labels.items():
        value = approvals.get(key) if isinstance(approvals, dict) else None
        if value:
            lines.append(f"{label} approved at {value}.")

    change_requests = state.get("changeRequests")
    if isinstance(change_requests, list) and change_requests:
        latest = change_requests[-1]
        if isinstance(latest, dict):
            lines.append(
                "Latest review change request: "
                f"{latest.get('gate') or 'unknown gate'} at {latest.get('timestamp') or 'unknown time'}."
            )

    lines.append(
        "Use this stage context when answering operational questions. "
        "Do not announce it proactively unless the user asks."
    )
    return "\n".join(lines)


def _run_morpheus_chat(
    content: str,
    focus_target: dict[str, Any] | None = None,
    focus_targets: list[dict[str, Any]] | None = None,
    mode: str = "suggest",
    conversation_history: list[dict[str, Any]] | None = None,
) -> "MorpheusResult":
    from llm.morpheus_agent import MorpheusResult
    if not XAI_API_KEY:
        return MorpheusResult(
            text=(
                "Morpheus is not configured yet because XAI_API_KEY is missing on the runtime backend. "
                "The workspace is loaded, but chat reasoning is unavailable."
            ),
            intent="error",
            action="error",
        )

    mode_normalized = str(mode or "suggest").strip().lower()
    # The agent's scope rules + tool flow live in MorpheusAgent.PERSONALITY_PROMPT
    # (llm/morpheus_agent.py). Keep this per-request prefix tight: just the
    # mode hint + focus + stage context. Do NOT re-state scope rules here —
    # duplication invites contradictions when the charter evolves.
    mode_hint = (
        "Mode: single permission-gated Morpheus chat. Read and inspect freely. "
        "If the user asks for a project change, ask for confirmation before any manifest, graph, text, "
        "or media mutation. After confirmation, use creative_output/manifest.md as the canonical write "
        "contact point for frame changes and use image/video tools only to launch targeted media edits."
    )
    system_prompt = mode_hint
    system_prompt += _focus_summary(focus_target, focus_targets)
    system_prompt += _stage_context_summary()

    agent = MorpheusAgent(
        api_key=XAI_API_KEY,
        project_root=PROJECT_DIR,
        repo_root=APP_DIR,
        skills_dir=APP_DIR / "skills",
    )
    return agent.run(
        content,
        system_prompt=system_prompt,
        mode=mode_normalized,
        cache_key=f"{PROJECT_DIR.name}-ui-chat-{mode_normalized}",
        max_tool_turns=16,
        conversation_history=conversation_history or [],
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
) -> dict[str, Any]:
    phases = [int(phase_numbers)] if isinstance(phase_numbers, int) else [int(phase) for phase in phase_numbers]
    target_phase = max(phases)
    started_at = datetime.now(timezone.utc)
    project_id = _current_project_id()
    project_dir = _assert_project(project_id)
    if target_phase == 5:
        await _refresh_project_scaffold(project_id, force=True)
    manifest = load_json(project_dir / "project_manifest.json", {})
    if target_phase == 5:
        manifest = _heal_manifest_phase_complete_from_artifacts(
            project_id,
            project_dir,
            manifest,
            4,
            5,
            reason="phase_4_artifact_complete_frame_spawn",
        )
    if target_phase == 5 and not _phase_ready_for_downstream(manifest, 4):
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
        display_name = "Reference Image Populate"
        running_message = None
        completion_message = None
        prelaunch = None
        prelaunch_message = None
    prelaunch_completed = False
    # Owner attribution captured once at the top of the spawn so every
    # update_pipeline_job call below stamps the same identity. Reads
    # from the per-request contextvar bound by ui_route_audit_middleware
    # — which itself sources from the gateway's forwarded
    # X-Screenwire-User-Id/Email headers. Without this, every job lands
    # with owner_user_id=null, breaking RLS, multi-tenant isolation, and
    # any per-user worker routing.
    _owner_ctx = current_request_user_ctx()
    _owner_user_id = _owner_ctx.get("id") or None
    _owner_email = _owner_ctx.get("email") or None

    # Team Console quota gate: refuse to spawn a phase job if the owning
    # team is already over its monthly jobs / tokens / cost ceiling. The
    # guard returns allowed=True for un-teamed projects, disabled Supabase
    # environments, and enterprise (null-limit) tiers — so this is safe
    # to keep hot on every queue insert.
    try:
        from tier_guard import check_team_quota, resolve_team_id_for_project

        team_id = await resolve_team_id_for_project(project_id)
        decision = await check_team_quota(
            team_id,
            expected_additional_jobs=1,
        )
        if not decision.allowed:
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

    if _queue_execution_enabled():
        persistence = get_supabase_persistence(http_client)
        if persistence is None:
            raise RuntimeError("Supabase persistence is required for queue execution mode.")

        existing_rows = await _active_queue_jobs(project_id)
        existing = next(
            (row for row in existing_rows if str(row.get("job_key") or "") == job_name),
            None,
        )
        if existing is not None:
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
        if existing_persisted is not None:
            existing_payload = existing_persisted.get("payload") or {}
            if isinstance(existing_payload, dict) and existing_payload.get("dead_lettered"):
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
        }

        dispatch_correlation_id = current_correlation_id()
        if prelaunch is not None:
            job["progress"] = max(int(job.get("progress") or 0), 10)
            job["message"] = prelaunch_message or f"Preparing {job['name'].lower()}..."
            queue_message = str(job["message"])
            hold_until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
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
                    "cancelRequested": False,
                    "correlation_id": dispatch_correlation_id,
                    "skeletonOnly": bool(skeleton_only),
                    "prelaunchPending": True,
                    "prelaunch_pending": True,
                    # Claim-RPC filter (migration
                    # 20260429030000_claim_rpc_worker_origin_filter.sql):
                    # stamp origin so prod workers don't drain local-dev
                    # queue rows (and vice versa).
                    "worker_origin": _resolve_worker_origin(),
                    "dispatch_revision": _service_build_revision(),
                },
                worker_name="",
                owner_user_id=_owner_user_id,
                owner_email=_owner_email,
                attempt_count=0,
                next_eligible_at=hold_until,
            )
            job["correlationId"] = dispatch_correlation_id

            async def _run_queue_prelaunch() -> None:
                try:
                    await prelaunch(job)
                    sync_result = await persistence.sync_project_tree(project_dir)
                    log(
                        "Queue",
                        "Synced project tree after queued prelaunch",
                        project_id=project_id,
                        job_name=job_name,
                        target_phase=target_phase,
                        synced=sync_result.get("synced", 0),
                        skipped=sync_result.get("skipped", 0),
                    )
                    await persistence.update_pipeline_job(
                        project_id=project_id,
                        job_key=job_name,
                        status="queued",
                        progress=int(job.get("progress") or 0),
                        message=f"Queued: {running_message or progress_message}",
                        active_phase=int(job.get("activePhase") or active_phase),
                        target_phase=target_phase,
                        cancel_requested=False,
                        payload={
                            "phaseNumbers": phases,
                            "cancelRequested": False,
                            "correlation_id": dispatch_correlation_id,
                            "skeletonOnly": bool(skeleton_only),
                            "prelaunchPending": False,
                            "prelaunch_pending": False,
                            "worker_origin": _resolve_worker_origin(),
                            "dispatch_revision": _service_build_revision(),
                        },
                        worker_name="",
                        owner_user_id=_owner_user_id,
                        owner_email=_owner_email,
                        attempt_count=0,
                        next_eligible_at=None,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    await persistence.update_pipeline_job(
                        project_id=project_id,
                        job_key=job_name,
                        status="error",
                        progress=100,
                        message=f"Prelaunch failed for {job['name']}: {exc}",
                        active_phase=int(job.get("activePhase") or active_phase),
                        target_phase=target_phase,
                        cancel_requested=False,
                        payload={
                            "phaseNumbers": phases,
                            "cancelRequested": False,
                            "correlation_id": dispatch_correlation_id,
                            "skeletonOnly": bool(skeleton_only),
                            "prelaunchPending": False,
                            "prelaunch_pending": False,
                            "prelaunchError": str(exc),
                            "worker_origin": _resolve_worker_origin(),
                            "dispatch_revision": _service_build_revision(),
                        },
                        worker_name="",
                        owner_user_id=_owner_user_id,
                        owner_email=_owner_email,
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
                    "cancelRequested": False,
                    "correlation_id": dispatch_correlation_id,
                    "skeletonOnly": bool(skeleton_only),
                    "worker_origin": _resolve_worker_origin(),
                    "dispatch_revision": _service_build_revision(),
                },
                worker_name="",
                attempt_count=0,
                next_eligible_at=None,
            )
            # Track the correlation_id on the in-memory job row so subsequent
            # _sync_job_state_to_supabase writes keep the same trace ID.
            job["correlationId"] = dispatch_correlation_id
            log("Queue", "Queued pipeline job", project_id=project_id, job_name=job_name, target_phase=target_phase, phases=phases)
            job["message"] = queue_message
            return job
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

    # Explicit local execution mode only. Queue mode returns above or raises
    # on handoff failure; it must never fall through to this subprocess path.
    # Persistence is still used opportunistically so manual local runs can sync
    # artifacts, but production/parity runs should use queue mode instead.
    persistence = get_supabase_persistence(http_client)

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

            cmd = _build_pipeline_job_command(target_phase, skeleton_only=skeleton_only)
            child_env = dict(os.environ)
            current_port = str(os.environ.get("SW_PORT", "8000")).strip() or "8000"
            child_env["SCREENWIRE_SKIP_SERVER_BOOT"] = "1"
            child_env["SW_SERVER_URL"] = f"http://127.0.0.1:{current_port}"
            child_env["SCREENWIRE_PROJECTS_ROOT"] = str(PROJECT_DIR.parent)
            # Force UTF-8 stdout/stderr so the subprocess can print Unicode
            # glyphs (arrows, emojis, box-drawing chars used in banners) even
            # when the host console is cp1252 (Windows default). Without this
            # the pipeline crashes in run_pipeline.log_header on a Unicode
            # character the console codec can't encode.
            child_env.setdefault("PYTHONIOENCODING", "utf-8")
            child_env.setdefault("PYTHONUTF8", "1")
            log("UIJob", "Launching local pipeline job", project_id=project_id, job_name=job_name, target_phase=target_phase, command=cmd)
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(APP_DIR),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=child_env,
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
            if target_phase <= 3:
                clear_pipeline_invalidations(PROJECT_DIR, 1, 2, 3, not_after=started_at)
            elif target_phase == 4:
                clear_pipeline_invalidations(PROJECT_DIR, 1, 2, 3, 4, not_after=started_at)
            else:
                clear_pipeline_invalidations(PROJECT_DIR, target_phase, not_after=started_at)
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


# ---------------------------------------------------------------------------
# Public API Routes
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    """Deep readiness probe (Pillar 2.3A).

    Verifies the web process is alive AND that Supabase is reachable by
    issuing a lightweight SELECT-1-equivalent query through PostgREST.
    Returns 503 when the dependency check fails so orchestrators never see
    a green status while the database is unreachable. This handler MUST
    never raise — any failure is captured and reported as a degraded state.
    """
    persistence = get_supabase_persistence(http_client)
    supabase_configured = persistence is not None
    supabase_status: str = "ok"

    if persistence is None:
        supabase_status = "error: not_configured"
    else:
        try:
            # Readiness probe (not liveness): round-trip a minimal SELECT to
            # Supabase/PostgREST so a broken DB connection surfaces as 503
            # instead of a false-green liveness response. `select=id&limit=1`
            # is the cheapest real query we can issue against a known table.
            await asyncio.wait_for(
                persistence.select_rows(
                    SCREENWIRE_PIPELINE_JOBS_TABLE,
                    filters={"limit": "1"},
                    columns="id",
                ),
                timeout=2.0,
            )
        except asyncio.TimeoutError:
            supabase_status = "error: timeout"
        except Exception as exc:  # noqa: BLE001 — probe must never raise
            raw_reason = (str(exc).splitlines() or [""])[0].strip()
            reason = raw_reason[:120] if raw_reason else exc.__class__.__name__
            supabase_status = f"error: {reason}"

    overall_ok = supabase_status == "ok"
    body = {
        # Readiness contract (Pillar 2.3A)
        "status": "ok" if overall_ok else "degraded",
        "service": "web",
        "dependencies": {"supabase": supabase_status},
        # Legacy fields preserved for backward compatibility with existing callers.
        "mode": "hosted" if HOSTED_MODE else "single-project",
        "executionMode": SCREENWIRE_EXECUTION_MODE,
        "supabaseConfigured": supabase_configured,
        "replicateConfigured": bool(REPLICATE_API_TOKEN),
        "xaiConfigured": bool(XAI_API_KEY),
    }
    return JSONResponse(status_code=200 if overall_ok else 503, content=body)


@app.get("/api/project/current")
async def get_current_project():
    project_dir = await _ensure_default_project_dir_async()
    token = _set_project_context(project_dir)
    try:
        if reconciler is not None and reconciler.project_dir == project_dir and reconciler.manifest_path.exists():
            reconciler.manifest = json.loads(
                reconciler.manifest_path.read_text(encoding="utf-8")
            )
            return reconciler.manifest
        return load_json(project_dir / "project_manifest.json", {})
    finally:
        _project_dir_var.reset(token)


@app.get("/api/project/file/{requested_path:path}")
async def get_project_file(requested_path: str):
    project_dir = await _ensure_default_project_dir_async()
    token = _set_project_context(project_dir)
    try:
        return await _project_file_response(project_dir, requested_path)
    finally:
        _project_dir_var.reset(token)


@app.get("/api/project/thumbnail/{requested_path:path}")
async def get_project_thumbnail(
    requested_path: str,
    w: int | None = Query(default=None),
    h: int | None = Query(default=None),
    fit: str = Query(default="cover"),
    format: str = Query(default="webp"),
    q: int | None = Query(default=None),
):
    project_dir = await _ensure_default_project_dir_async()
    token = _set_project_context(project_dir)
    try:
        normalized = Path(requested_path).as_posix().lstrip("./")
        target = (project_dir / normalized).resolve()
        if (
            not target.exists()
            and get_supabase_persistence(http_client) is not None
            and should_persist_rel_path(normalized)
        ):
            try:
                target = await get_supabase_persistence(http_client).mirror_remote_asset_to_cache(project_dir, normalized)  # type: ignore[union-attr]
            except FileNotFoundError:
                pass
        return _thumbnail_response(
            project_dir if target == (project_dir / normalized).resolve() else project_dir / ".cache" / "supabase_mirror",
            normalized if target == (project_dir / normalized).resolve() else normalized,
            width=w,
            height=h,
            fit=fit,
            fmt=format,
            quality=q,
        )
    finally:
        _project_dir_var.reset(token)


@app.get("/api/projects/{project_id}/file/{requested_path:path}")
async def get_project_scoped_file(project_id: str, requested_path: str):
    project_dir = _assert_project(project_id)
    return await _project_file_response(project_dir, requested_path)


@app.get("/api/projects/{project_id}/thumbnail/{requested_path:path}")
async def get_project_scoped_thumbnail(
    project_id: str,
    requested_path: str,
    w: int | None = Query(default=None),
    h: int | None = Query(default=None),
    fit: str = Query(default="cover"),
    format: str = Query(default="webp"),
    q: int | None = Query(default=None),
):
    project_dir = _assert_project(project_id)
    normalized = Path(requested_path).as_posix().lstrip("./")
    target = (project_dir / normalized).resolve()
    if (
        not target.exists()
        and get_supabase_persistence(http_client) is not None
        and should_persist_rel_path(normalized)
    ):
        try:
            target = await get_supabase_persistence(http_client).mirror_remote_asset_to_cache(project_dir, normalized)  # type: ignore[union-attr]
        except FileNotFoundError:
            pass
    return _thumbnail_response(
        project_dir if target == (project_dir / normalized).resolve() else project_dir / ".cache" / "supabase_mirror",
        normalized if target == (project_dir / normalized).resolve() else normalized,
        width=w,
        height=h,
        fit=fit,
        fmt=format,
        quality=q,
    )


@app.get("/api/projects/{project_id}/workspace")
async def get_workspace(project_id: str):
    await _ensure_pipeline_catchup(project_id)
    return await _workspace_snapshot_async(project_id)


@app.get("/api/projects/{project_id}/schema/staleness")
async def get_schema_staleness(project_id: str):
    """Compatibility endpoint for older clients; simplified schema has no lift."""
    project_dir = _assert_project(project_id)
    return detect_schema_staleness(project_dir)


@app.post("/api/projects/{project_id}/schema/refresh")
async def post_schema_refresh(project_id: str):
    """Compatibility endpoint for older clients; simplified schema has no lift."""
    project_dir = _assert_project(project_id)
    result = refresh_schema(project_dir)
    if not result.get("applied"):
        return result

    # Push the patched graph + manifest to Supabase Storage. Failures
    # propagate so the studio sees an actual error instead of a silent
    # "applied=true" while storage still has the old bytes.
    persistence = get_supabase_persistence(http_client)
    if persistence is not None:
        for rel in ("graph/narrative_graph.json", "project_manifest.json"):
            target = (project_dir / rel).resolve()
            if not target.exists():
                continue
            try:
                await persistence.ensure_asset_synced(
                    project_dir, rel, local_path=target,
                )
            except Exception as exc:
                log_exception_with_context(
                    "SchemaRefresh",
                    "schema_refresh_persist_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_dir.name,
                    asset_path=rel,
                )
                # Fall through to direct upload below.
                result.setdefault("warnings", []).append(
                    f"persist_layer_failed:{rel}:{type(exc).__name__}"
                )

        # Also refresh `screenwire_project_graph_snapshots` so the next
        # `sync_graph_snapshot_to_local` pass on any other web pod /
        # worker doesn't silently overwrite our freshly-patched local
        # graph with a stale snapshot. Without this, the Update click
        # appears to work but is reverted within seconds the next time a
        # cold pod hydrates the graph from the snapshot table.
        try:
            await persistence.upsert_graph_snapshot(
                project_dir, reason="schema_refresh_lift",
            )
        except Exception as exc:
            log_exception_with_context(
                "SchemaRefresh",
                "schema_refresh_snapshot_upsert_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
            )
            result.setdefault("warnings", []).append(
                f"snapshot_upsert_failed:{type(exc).__name__}"
            )
    return result


@app.post("/api/projects/{project_id}/cover")
async def post_project_cover_upload(project_id: str, file: UploadFile = File(...)):
    """Upload (or replace) a project's cover image.

    Writes to `reports/project_cover.png` — the same path the pipeline
    uses for generated covers — so the existing /bridge/projects/{id}/cover
    GET endpoint serves the new file without any other plumbing changes.
    Operators can drop a custom cover from the projects-page manage menu
    or via drag-drop directly onto a card.
    """
    project_dir = _assert_project(project_id)
    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail=f"Cover must be an image, got {file.content_type}")
    data = await file.read()
    target = _save_cover_upload_as_png(project_dir, data)
    _record_cover_upload_meta(project_dir)
    asset_row = await _sync_project_asset_if_needed(project_dir, "reports/project_cover.png")
    await _sync_project_asset_if_needed(project_dir, "reports/project_cover_summary.md")
    await _sync_project_asset_if_needed(project_dir, "reports/project_cover_meta.json")
    await _sync_project_asset_if_needed(project_dir, "project_manifest.json")
    return {
        "applied": True,
        "path": "reports/project_cover.png",
        "imageUrl": _project_file_url(target.relative_to(PROJECT_DIR)),
        "storageObjectPath": (asset_row or {}).get("storage_object_path"),
        "bytes": target.stat().st_size,
    }


@app.post("/api/projects/{project_id}/r2v/downsample")
async def post_r2v_downsample(project_id: str):
    """Pre-downsample a project's composed frames + cast composites for r2v.

    Legacy projects (and any project where the model wrote frames at full
    resolution) push reference images that are too big for xai/grok-imagine-r2v,
    which surfaces as E9243 "unexpected error handling prediction" mid-run.
    The fresh-run path in handlers/video_clip.py already pre-downsizes — this
    endpoint applies the same logic retroactively to anything already on disk
    (and, if the asset is registered with Supabase, syncs the downsampled
    sibling so r2v gets a small URL on the next pull).

    Outputs land at:
      • frames/composed_video_input/<frame_id>.jpg  (1280×720 JPEG, no letterbox)
      • cast/composites_video_input/<cast_id>.jpg   (1280×720 letterboxed)

    Returns a count summary so the studio can render an "N frames prepped"
    toast.
    """
    project_dir = _assert_project(project_id)
    from media.downsample import downsample_many

    composed = project_dir / "frames" / "composed"
    cast_composites = project_dir / "cast" / "composites"

    composed_out = project_dir / "frames" / "composed_video_input"
    cast_out = project_dir / "cast" / "composites_video_input"

    composed_sources = sorted(composed.glob("*.png")) + sorted(composed.glob("*.jpg"))
    cast_sources = sorted(cast_composites.glob("*.png")) + sorted(cast_composites.glob("*.jpg"))

    # Composed frames: no letterbox (frame is already 16:9 from the renderer).
    composed_results = downsample_many(composed_sources, composed_out, letterbox=False)
    # Cast composites: source is 1:1 square — letterbox onto a 16:9 canvas so
    # r2v gets uniform reference dimensions matching the composed frame.
    cast_results = downsample_many(cast_sources, cast_out, letterbox=True)

    # Sync each newly-written downsample to Supabase so r2v can pull via URL.
    applied = 0
    for r in composed_results + cast_results:
        if r.applied:
            applied += 1
            try:
                await _sync_project_asset_if_needed(
                    project_dir,
                    r.dest.relative_to(project_dir).as_posix(),
                )
            except Exception as exc:
                logging.getLogger("R2VDownsample").warning(
                    "Sync failed for %s: %s", r.dest, exc,
                    extra={"event": "r2v_downsample_sync_failed", "project_id": project_id},
                )

    return {
        "applied": applied,
        "composed": [r.to_dict() for r in composed_results],
        "cast": [r.to_dict() for r in cast_results],
        "summary": (
            f"Downsampled {applied} asset"
            f"{'s' if applied != 1 else ''} for r2v video generation."
        ),
    }


@app.get("/api/projects/{project_id}/diagnostics")
async def get_workspace_diagnostics(project_id: str):
    _assert_project(project_id)
    path = write_ui_phase_report(project_id, PROJECT_DIR)
    return load_ui_phase_report(PROJECT_DIR) | {"path": _project_file_url(path.relative_to(PROJECT_DIR))}


@app.get("/api/projects/{project_id}/greenlight")
async def get_greenlight_report(project_id: str):
    _assert_project(project_id)
    path = write_ui_phase_report(project_id, PROJECT_DIR)
    return load_ui_phase_report(PROJECT_DIR) | {
        "path": _project_file_url(path.relative_to(PROJECT_DIR)),
        "agent": "greenlight",
    }


@app.get("/api/projects/{project_id}/concept")
async def get_project_concept(project_id: str):
    return _creative_concept_payload(project_id)


@app.post("/api/projects/{project_id}/concept")
async def set_project_concept(project_id: str, payload: dict[str, Any]):
    _assert_project(project_id)
    onboarding_path = PROJECT_DIR / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True, exist_ok=True)
    onboarding = load_json(onboarding_path, {})
    onboarding["extraDetails"] = payload.get("synopsis") or payload.get("sourceText") or onboarding.get("extraDetails", "")
    if payload.get("genre"):
        onboarding["genre"] = [item.strip() for item in str(payload["genre"]).split(",") if item.strip()]
    elif payload.get("genres"):
        genres = payload.get("genres") or []
        if isinstance(genres, str):
            onboarding["genre"] = [item.strip() for item in genres.split(",") if item.strip()]
        else:
            onboarding["genre"] = [str(item).strip() for item in genres if str(item).strip()]
    if payload.get("tone"):
        onboarding["mood"] = [item.strip() for item in str(payload["tone"]).split(",") if item.strip()]
    if payload.get("mediaStyle"):
        style_slug = str(payload["mediaStyle"]).strip()
        onboarding["mediaStyle"] = style_slug
        # Refresh mediaStylePrefix from the authoritative lookup whenever
        # mediaStyle changes. Previously this endpoint only updated the
        # slug, so the prefix written by create_project.py (based on the
        # payload.mediaStyle at that earlier time — often the default
        # "live_clear") would stay stale. Result: a project picking
        # "new_digital_anime" through the onboarding wizard still had a
        # live-action prefix glued onto every Replicate image prompt, and
        # every generated frame came out live-action regardless of the
        # user's style selection.
        from graph.prompt_assembler import MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE
        if style_slug in _STYLE_PREFIX_TABLE:
            onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE[style_slug]
        elif not onboarding.get("mediaStylePrefix"):
            # Fall back to live_clear only if there's no prefix at all —
            # don't overwrite an already-set prefix with the fallback.
            onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get("live_clear", "")
    if payload.get("frameCount") is not None:
        frame_count = payload.get("frameCount")
        onboarding["frameBudget"] = frame_count if frame_count not in ("", None) else onboarding.get("frameBudget", "auto")
    if payload.get("creativityLevel"):
        creativity = str(payload["creativityLevel"]).strip().lower()
        if creativity not in {"strict", "balanced", "creative", "unbounded"}:
            creativity = "balanced"
        from screenwire_contracts import creative_freedom_contract, default_dialogue_workflow

        freedom = creative_freedom_contract(creativity)
        onboarding["creativeFreedom"] = creativity
        onboarding["creativeFreedomPermission"] = freedom["permission"]
        onboarding["creativeFreedomFailureModes"] = freedom["failure_modes"]
        onboarding["dialoguePolicy"] = freedom["dialogue_policy"]
        onboarding["dialogueWorkflow"] = default_dialogue_workflow()
    # Safety net: any concept submission without BOTH fields set is a
    # bug trap — the pipeline's ProjectNode requires media_style_prefix
    # to inject the style into every Replicate prompt, and downstream
    # prompt assembly falls back to "live_clear" silently when it's
    # missing. Default to the last-resort pair if either is empty so
    # we never ship a manifest with mediaStyle=None / prefix="".
    from graph.prompt_assembler import MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE
    if not onboarding.get("mediaStyle"):
        onboarding["mediaStyle"] = "live_clear"
    if not onboarding.get("mediaStylePrefix"):
        style_slug = onboarding["mediaStyle"]
        onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get(
            style_slug, _STYLE_PREFIX_TABLE.get("live_clear", "")
        )

    # Stamp the submission marker derive_workflow_status looks for. Without
    # this the project would still report status="onboarding" after the user
    # finishes the wizard, and the frontend would re-open the wizard on
    # every reload until the CC subprocess produced outline_skeleton.md.
    if not onboarding.get("conceptSubmittedAt"):
        onboarding["conceptSubmittedAt"] = datetime.now(timezone.utc).isoformat()
    # The wizard's submission is the authoritative source of project intent;
    # drop the modal pre-fill hint so future reads don't keep mixing them.
    onboarding.pop("initialDescription", None)
    onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
    mark_project_file_change(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR), source="ui_concept_update")
    await _sync_project_asset_if_needed(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR))

    pitch_path = PROJECT_DIR / "source_files" / "pitch.md"
    pitch_path.parent.mkdir(parents=True, exist_ok=True)
    source_text = payload.get("sourceText") or payload.get("synopsis") or ""
    if source_text:
        pitch_path.write_text(str(source_text).strip() + "\n", encoding="utf-8")
        mark_project_file_change(PROJECT_DIR, pitch_path.relative_to(PROJECT_DIR), source="ui_concept_update")
        await _sync_project_asset_if_needed(PROJECT_DIR, pitch_path.relative_to(PROJECT_DIR))

    persistence = get_supabase_persistence(http_client)
    if persistence is not None:
        try:
            await persistence.ensure_project(PROJECT_DIR, include_graph_snapshot=True)
        except Exception as exc:
            log_exception_with_context(
                "SupabasePersistence",
                "concept_project_ensure_failed",
                exc,
                level=logging.WARNING,
                project_id=PROJECT_DIR.name,
            )

    try:
        await _ensure_pipeline_catchup(project_id)
    except Exception as exc:
        log_exception_with_context(
            "PipelineCatchup",
            "concept_update_catchup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
    return _creative_concept_payload(project_id)


@app.post("/api/projects/{project_id}/concept/upload")
async def upload_project_concept_file(project_id: str, file: UploadFile = File(...)):
    _assert_project(project_id)
    source_dir = PROJECT_DIR / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    target = source_dir / (file.filename or "upload.bin")
    content = await file.read()
    target.write_bytes(content)
    rel_path = target.relative_to(PROJECT_DIR)
    mark_project_file_change(PROJECT_DIR, rel_path, source="ui_concept_upload")
    await _sync_project_asset_if_needed(PROJECT_DIR, target.relative_to(PROJECT_DIR))

    onboarding_path = source_dir / "onboarding_config.json"
    onboarding = load_json(onboarding_path, {})
    if not isinstance(onboarding, dict):
        onboarding = {}
    source_files = [
        str(item)
        for item in (onboarding.get("sourceFiles") or [])
        if isinstance(item, str) and item.strip()
    ]
    rel_text = str(rel_path)
    if rel_text not in source_files:
        onboarding["sourceFiles"] = [*source_files, rel_text]
        onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
        mark_project_file_change(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR), source="ui_concept_upload")
        await _sync_project_asset_if_needed(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR))

    extracted_text = _read_source_document_text(target)

    return {"text": extracted_text, "path": rel_text}


@app.put("/api/projects/{project_id}/context-review/idea")
async def update_context_review_idea(project_id: str, req: UIContextIdeaRequest):
    _assert_project(project_id)
    source_text = str(req.sourceText or "").strip()

    onboarding_path = PROJECT_DIR / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True, exist_ok=True)
    onboarding = load_json(onboarding_path, {})
    if not isinstance(onboarding, dict):
        onboarding = {}
    onboarding["extraDetails"] = source_text
    onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
    mark_project_file_change(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR), source="ui_context_review")
    await _sync_project_asset_if_needed(PROJECT_DIR, onboarding_path.relative_to(PROJECT_DIR))

    pitch_path = PROJECT_DIR / "source_files" / "pitch.md"
    pitch_path.parent.mkdir(parents=True, exist_ok=True)
    if source_text:
        pitch_path.write_text(source_text + "\n", encoding="utf-8")
    elif pitch_path.exists():
        pitch_path.write_text("", encoding="utf-8")
    mark_project_file_change(PROJECT_DIR, pitch_path.relative_to(PROJECT_DIR), source="ui_context_review")
    await _sync_project_asset_if_needed(PROJECT_DIR, pitch_path.relative_to(PROJECT_DIR))

    await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return await _workspace_snapshot_async(project_id)


@app.get("/api/projects/{project_id}/skeleton")
async def get_project_skeleton(project_id: str):
    return _workspace_snapshot(project_id)["skeletonPlan"]


def _assert_skeleton_ready(project_dir: Path) -> None:
    """Reject skeleton runs when no source script can be resolved.

    Phase 0 (run_pipeline.py:3859) already does this check, but
    skeleton-only invocations skip Phase 0 entirely — so a project shell
    with no uploaded source burns ~2 min of agent runtime before the
    Phase 1 validator catches the missing outline. Surface the failure
    here so the UI gets an actionable 400 instead of a 2-min cloud
    spin and an opaque pipeline_fail.

    Resolution priority:
      1. onboarding_config.json:sourceFiles (explicit declaration)
      2. legacy story_seed.txt / pitch.md fallbacks
      3. ANY file in source_files/ other than onboarding_config.json

    The third path matters because the onboarding wizard's
    /api/projects/.../concept/upload writes whatever the user dropped
    into source_files/<filename>, but /api/projects/.../concept does
    NOT update onboarding_config.json:sourceFiles to include it. Without
    this fallback, a perfectly normal wizard run would 400 here even
    though the user uploaded a real script.
    """
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    declared = onboarding.get("sourceFiles") or []
    for rel in declared:
        if not isinstance(rel, str) or not rel:
            continue
        if (project_dir / rel).exists():
            return
    for legacy in ("source_files/story_seed.txt", "source_files/pitch.md"):
        legacy_path = project_dir / legacy
        if legacy_path.exists() and legacy_path.stat().st_size > 0:
            return
    source_dir = project_dir / "source_files"
    if source_dir.is_dir():
        for entry in source_dir.iterdir():
            if not entry.is_file():
                continue
            if entry.name in {"onboarding_config.json", "scene_map.json", "context_review.md"}:
                continue
            if entry.stat().st_size == 0:
                continue
            return  # any non-empty user upload satisfies the gate
    raise HTTPException(
        status_code=400,
        detail=(
            "No story source found. Upload a script, treatment, or seed "
            "file (or set onboarding_config.json:sourceFiles) before "
            "starting the creative outline."
        ),
    )


@app.post("/api/projects/{project_id}/skeleton/generate")
async def generate_project_skeleton(project_id: str):
    project_dir = _assert_project(project_id)
    _assert_skeleton_ready(project_dir)
    job = await _spawn_pipeline_phase_job(
        "skeleton_generation",
        1,
        display_name="Creative Outline",
        skeleton_only=True,
    )
    return {
        "jobId": job["id"],
        "status": job["status"],
        "message": job["message"],
    }


@app.post("/api/projects/{project_id}/skeleton/approve")
async def approve_project_skeleton(project_id: str):
    return await _continue_workflow_gate(project_id, "skeleton")


@app.post("/api/projects/{project_id}/approve")
async def approve_project_gate(project_id: str, req: UIApprovalRequest):
    gate = str(req.gate or "").strip().lower()
    return await _continue_workflow_gate(project_id, gate)


@app.post("/api/projects/{project_id}/request-changes")
async def request_project_changes(project_id: str, req: UIChangeRequest, request: Request):
    _assert_project(project_id)
    state = _workspace_state()
    requests = list(state.get("changeRequests") or [])
    requests.append(
        {
            "gate": str(req.gate).strip().lower(),
            "feedback": str(req.feedback).strip(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    state["changeRequests"] = requests
    approvals = dict(state.get("approvals") or {})
    approvals.pop(_approval_key(req.gate), None)
    state["approvals"] = approvals
    _save_workspace_state_file(state)
    await _sync_checkpoint_state_to_supabase(
        project_id,
        approvals,
        current_gate=_current_gate_for_approval_gate(req.gate),
    )
    # Cancel in-flight queue jobs whose target_phase is at or above the
    # one authorised by the now-revoked approval. Without this, a worker
    # that already claimed (or was about to claim) the job continues
    # composing frames / generating clips against a gate the user has
    # explicitly retracted — burning Replicate spend and writing to a
    # graph state that will be invalidated the moment the run finishes.
    # The worker honours `cancel_requested` mid-execution
    # (`workers/supabase_pipeline_worker.py::run_claimed_job`) and runs
    # a partial sync so anything finished before the cancel is preserved
    # in the dirty-state surfaced by `_status_from_phase_files` and the
    # subsequent re-approval flow. Best-effort: cancel failures degrade
    # to "approval revoked but work continues" rather than 5xx-ing the
    # whole request-changes flow.
    # The execution-mode gate (`_queue_execution_enabled`) is intentionally
    # NOT consulted here. In production both the gateway and per-project
    # sidecar boot with `SCREENWIRE_EXECUTION_MODE=queue`, but locally the
    # gateway spawns sidecars with `mode=local` so the per-project subprocess
    # runner can drive UI test runs without a worker pod. The queue table is
    # still populated by the worker (or by tests against the live Supabase),
    # and a queue job we just orphaned by revoking its authorising approval
    # needs to die regardless of which mode the sidecar happens to think it's
    # in. `_active_queue_jobs` returns `None` (treated as `[]` here) when
    # persistence is unavailable, so the lookup is a cheap no-op when there
    # is genuinely nothing in the queue.
    threshold = _target_phase_threshold_for_gate_revoke(req.gate)
    if threshold is not None:
        try:
            active_jobs = await _active_queue_jobs(project_id) or []
        except Exception as exc:
            log_exception_with_context(
                "Queue",
                "request_changes_active_jobs_lookup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                gate=str(req.gate),
            )
            active_jobs = []
        cancelled_keys: list[str] = []
        for job in active_jobs:
            target_phase = int(job.get("target_phase") or 0)
            if target_phase < threshold:
                continue
            try:
                await _cancel_queue_job(
                    job,
                    reason=f"Approval revoked: {str(req.gate).strip().lower()}",
                    request=request,
                )
                cancelled_keys.append(str(job.get("job_key") or ""))
            except Exception as exc:
                log_exception_with_context(
                    "Queue",
                    "request_changes_cancel_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    gate=str(req.gate),
                    job_key=str(job.get("job_key") or ""),
                    target_phase=target_phase,
                )
        if cancelled_keys:
            log_event(
                logging.getLogger("Queue"),
                logging.WARNING,
                "request_changes_jobs_cancelled",
                project_id=project_id,
                gate=str(req.gate).strip().lower(),
                threshold_target_phase=threshold,
                cancelled_job_keys=cancelled_keys,
            )
    # I2 fix: return the full workspace snapshot here (parity with
    # /approve). The previous `{ok, changeRequests}` payload forced the
    # frontend to make a follow-up GET /workspace to refresh approvals,
    # gate state, and any side effects of the just-cleared approval —
    # opening a brief window where the UI showed stale state and double-
    # billed the user for the round-trip. The snapshot already exposes
    # `workflow.changeRequests`, so call sites can read the same list
    # they used to read off the legacy shape, just one level deeper.
    return await _workspace_snapshot_async(project_id)


@app.post("/api/projects/{project_id}/skeleton/edit-request")
async def request_project_skeleton_edit(project_id: str, payload: dict[str, Any]):
    _assert_project(project_id)
    feedback = str(payload.get("feedback") or "").strip()
    requests_path = PROJECT_DIR / "logs" / "ui_skeleton_feedback.json"
    existing = load_json(requests_path, [])
    if not isinstance(existing, list):
        existing = []
    existing.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "feedback": feedback,
        }
    )
    requests_path.parent.mkdir(parents=True, exist_ok=True)
    requests_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    return _workspace_snapshot(project_id)["skeletonPlan"]


@app.get("/api/projects/{project_id}/entities")
async def get_project_entities(project_id: str):
    return _workspace_snapshot(project_id)["entities"]


@app.get("/api/projects/{project_id}/entities/{entity_id}")
async def get_project_entity(project_id: str, entity_id: str):
    _assert_project(project_id)
    return _project_entity_by_id(project_id, entity_id)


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


@app.post("/api/projects/{project_id}/entities")
async def create_project_entity(project_id: str, req: UIEntityCreateRequest):
    _assert_project(project_id)
    try:
        created = create_graph_node(
            PROJECT_DIR,
            req.type,
            {
                "name": req.name,
                "description": req.description,
                "metadata": req.metadata,
            },
            modified_by="ui_create",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    node_type = str(req.type or "").strip().lower().rstrip("s")
    entity_id = str(
        created.get("cast_id")
        or created.get("location_id")
        or created.get("prop_id")
        or ""
    )
    await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return _project_entity_by_id(project_id, entity_id)


@app.put("/api/projects/{project_id}/entities/{entity_id}")
async def update_project_entity(project_id: str, entity_id: str, req: UIEntityUpdateRequest):
    _assert_project(project_id)
    entity = _project_entity_by_id(project_id, entity_id)
    node_type = entity["type"]
    metadata = req.metadata if isinstance(req.metadata, dict) else {}
    updates: dict[str, Any] = {}
    if req.name is not None:
        if node_type == "cast":
            updates["name"] = req.name
            updates["display_name"] = req.name
            updates["source_name"] = req.name
        else:
            updates["name"] = req.name
    if req.description is not None:
        if node_type == "cast":
            updates["personality"] = req.description
        elif node_type == "location":
            updates["description"] = req.description
        else:
            updates["description"] = req.description

    if metadata:
        if node_type == "cast":
            identity_updates = {}
            raw_identity = metadata.get("identity") if isinstance(metadata.get("identity"), dict) else {}
            for field in (
                "age_descriptor",
                "gender",
                "ethnicity",
                "head",
                "eyes",
                "hair",
                "face",
                "skin",
                "build",
                "stature",
                "upperbody",
                "lowerbody",
            ):
                if field in raw_identity:
                    identity_updates[field] = raw_identity.get(field)
                elif field in metadata:
                    identity_updates[field] = metadata.get(field)
            if "appearance" in metadata and not any(
                field in identity_updates
                for field in ("head", "eyes", "hair", "face", "build", "stature", "upperbody", "lowerbody")
            ):
                identity_updates["head"] = metadata.get("appearance")
            if identity_updates:
                updates["identity"] = identity_updates
            if "story_summary" in metadata:
                updates["story_summary"] = metadata.get("story_summary")
        elif node_type == "location":
            for field in (
                "size",
                "structures",
                "appearance",
                "views",
                "northfacing",
                "southfacing",
                "eastfacing",
                "westfacing",
            ):
                if field in metadata:
                    updates[field] = metadata.get(field)
            if "story_summary" in metadata:
                updates["story_summary"] = metadata.get("story_summary")
        elif node_type == "prop":
            for field in ("appearance", "use"):
                if field in metadata:
                    updates[field] = metadata.get(field)
            if "story_summary" in metadata:
                updates["story_summary"] = metadata.get("story_summary")

    try:
        patch_graph_node(PROJECT_DIR, node_type, entity_id, updates, modified_by="ui_entity_update")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"{node_type}:{entity_id} not found") from exc
    await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return _project_entity_by_id(project_id, entity_id)


@app.delete("/api/projects/{project_id}/entities/{entity_id}")
async def delete_project_entity(project_id: str, entity_id: str):
    _assert_project(project_id)
    entity = _project_entity_by_id(project_id, entity_id)
    try:
        delete_graph_node(PROJECT_DIR, entity["type"], entity_id, modified_by="ui_delete")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"{entity['type']}:{entity_id} not found") from exc
    await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return {"ok": True}


@app.get("/api/projects/{project_id}/graph/{node_type}/{node_id}")
async def get_project_graph_node(project_id: str, node_type: str, node_id: str):
    _assert_project(project_id)
    try:
        graph_collection_name(node_type)
        node = get_graph_node(PROJECT_DIR, node_type, node_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if node is None:
        raise HTTPException(status_code=404, detail=f"{node_type}:{node_id} not found")
    return node


@app.get("/api/projects/{project_id}/graph/frame/{frame_id}/context")
async def get_project_frame_context(project_id: str, frame_id: str):
    _assert_project(project_id)
    context = build_frame_context(PROJECT_DIR, frame_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"frame:{frame_id} not found")
    return context


@app.patch("/api/projects/{project_id}/graph/{node_type}/{node_id}")
async def patch_project_graph_node(project_id: str, node_type: str, node_id: str, req: UIGraphNodePatchRequest):
    _assert_project(project_id)
    try:
        patch_graph_node(PROJECT_DIR, node_type, node_id, req.updates, modified_by="ui")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"{node_type}:{node_id} not found") from exc
    if str(node_type or "").strip().lower().rstrip("s") in {"cast", "location", "prop"}:
        await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return await _workspace_snapshot_async(project_id)


async def _cancel_downstream_jobs_for_reference_upload(project_id: str, request: Request) -> list[str]:
    """Stop frame/video jobs so late user references can drive the next run."""
    reason = "Reference image uploaded; downstream generation will restart with the latest source."
    cancelled: list[str] = []
    if _queue_execution_enabled():
        try:
            active_jobs = await _active_queue_jobs(project_id) or []
        except Exception as exc:
            log_exception_with_context(
                "Queue",
                "reference_upload_active_jobs_lookup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
            return cancelled
        for job in active_jobs:
            target_phase = int(job.get("target_phase") or 0)
            status = str(job.get("status") or "").strip().lower()
            if target_phase < 5 or status not in {"queued", "running"}:
                continue
            try:
                await _cancel_queue_job(
                    job,
                    reason=reason,
                    request=request,
                    invalidate=False,
                )
                cancelled.append(str(job.get("job_key") or ""))
            except Exception as exc:
                log_exception_with_context(
                    "Queue",
                    "reference_upload_downstream_cancel_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=str(job.get("job_key") or ""),
                    target_phase=target_phase,
                )
        return cancelled

    for job in list(ui_pipeline_jobs.values()):
        target_phase = int(job.get("targetPhase") or 0)
        status = str(job.get("status") or "").strip().lower()
        if target_phase < 5 or status not in {"queued", "running"}:
            continue
        try:
            await _cancel_ui_pipeline_job(job, reason=reason, invalidate=False)
            cancelled.append(str(job.get("id") or ""))
        except Exception as exc:
            log_exception_with_context(
                "UIJob",
                "reference_upload_downstream_cancel_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_id=str(job.get("id") or ""),
                target_phase=target_phase,
            )
    return cancelled


@app.post("/api/projects/{project_id}/entities/{entity_id}/upload")
async def upload_entity_image(
    project_id: str,
    entity_id: str,
    request: Request,
    image: UploadFile = File(...),
    label: Optional[str] = Form(None),
):
    _assert_project(project_id)
    entity = _project_entity_by_id(project_id, entity_id)

    # Normalize every upload to the canonical PNG path. Previously we
    # honoured the original filename suffix — a .jpeg upload landed at
    # `cast_<id>_ref.jpeg` while the pipeline kept generating
    # `cast_<id>_ref.png` next to it. The two files coexisted; Phase 4
    # reference_build (kicked off by `_ensure_pipeline_catchup` below)
    # regenerated the .png variant, which the frontend's signed-URL
    # resolver then preferred — making the user's uploaded image
    # "disappear" ~20 seconds after upload (the user-visible bug).
    #
    # Force every upload to the canonical .png path so it OVERWRITES
    # any prior generated composite. PIL handles JPEG/WEBP/etc. → PNG
    # transparently. Pure-PNG uploads round-trip with no quality loss.
    raw_bytes = await image.read()
    target, stale_rel_paths = _save_entity_upload_as_png(
        PROJECT_DIR,
        entity_id,
        entity["type"],
        raw_bytes,
    )
    # Lock the graph to the user upload immediately, before tagging and
    # Supabase sync. Those steps can take several seconds on large files;
    # without this early sentinel, an already-running Phase 4 request can
    # finish in the gap and overwrite the same canonical path.
    attach_entity_image(
        PROJECT_DIR,
        entity["type"],
        entity_id,
        target,
        modified_by="ui_upload",
    )

    # Tag the uploaded image with the entity name IN-LINE, before the
    # Supabase sync. The Sentinel watcher is race-prone (watchdog fires
    # on a background thread after a 0.5s debounce) and may not tag the
    # file in time — if sync wins the race, the remote copy goes up
    # untagged and the worker then pulls an un-labeled reference, which
    # is the bug the user reported: the image model can't associate the
    # uploaded character ref with the character name. Doing it inline
    # guarantees: (1) local file carries the overlay before any
    # downstream reader sees it, (2) the Supabase mirror holds the
    # tagged bytes, not the raw upload, (3) verify_ref_images_tagged at
    # pipeline time short-circuits via the manifest.
    #
    # Label source: the graph-backed `entity["name"]` — same string the
    # UI renders on the entity card. Going through the graph (not
    # resolve_label's filename inference) keeps the overlay in lockstep
    # with the card the user sees: rename the card, the next re-upload
    # picks up the new name. `force=True` because re-uploading at the
    # same canonical path would otherwise be skipped by the tag manifest.
    card_label = (str(label or "").strip() or entity.get("name") or entity_id).strip() or entity_id
    try:
        from image_tagger import tag_image
        tag_image(target, card_label, PROJECT_DIR, force=True)
    except Exception as exc:
        log("ImageTagger", f"Inline tag failed for upload {target.name}: {exc}")

    asset_row = await _sync_project_asset_if_needed(PROJECT_DIR, target.relative_to(PROJECT_DIR))
    await _delete_stale_project_assets_if_needed(PROJECT_DIR, stale_rel_paths)
    # Re-apply after storage sync so graph/storage pointers are current
    # while preserving the `user_uploaded` lock tier.
    attach_entity_image(
        PROJECT_DIR,
        entity["type"],
        entity_id,
        target,
        modified_by="ui_upload",
        storage_object_path=str((asset_row or {}).get("storage_object_path") or "") or None,
        storage_bucket=str((asset_row or {}).get("storage_bucket") or "") or None,
    )
    cancelled_jobs = await _cancel_downstream_jobs_for_reference_upload(project_id, request)
    if cancelled_jobs:
        log_event(
            logging.getLogger("Queue"),
            logging.INFO,
            "reference_upload_cancelled_downstream_jobs",
            project_id=project_id,
            entity_type=str(entity.get("type") or ""),
            entity_id=entity_id,
            job_keys=cancelled_jobs,
        )
    await _sync_context_review_if_needed()
    await _ensure_pipeline_catchup(project_id)
    return {
        "imageUrl": _project_file_url(target.relative_to(PROJECT_DIR)),
        "cancelledJobs": cancelled_jobs,
    }


@app.get("/api/projects/{project_id}/storyboard")
async def get_project_storyboard(project_id: str):
    return _workspace_snapshot(project_id)["storyboardFrames"]


def _zip_safe_name(value: Any, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return (text or fallback)[:90]


def _cleanup_temp_file(path: Path) -> None:
    with suppress(OSError):
        path.unlink(missing_ok=True)


async def _read_project_export_asset(
    project_dir: Path,
    rel_path: str | None,
    persistence: Any,
) -> bytes | None:
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    if not normalized or normalized.startswith(("http://", "https://", "data:", "blob:")):
        return None
    target = (project_dir / normalized).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        return None
    if target.exists() and target.is_file():
        return target.read_bytes()
    if persistence is None or not should_persist_rel_path(normalized):
        return None
    try:
        row = await persistence.get_asset_by_rel_path(project_dir.name, normalized)
        if not row:
            return None
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            return None
        return await persistence.download_storage_object(bucket, object_path)
    except Exception as exc:  # noqa: BLE001
        log_exception_with_context(
            "StoryboardExport",
            "storyboard_export_asset_read_failed",
            exc,
            level=logging.WARNING,
            project_id=project_dir.name,
            asset_path=normalized,
        )
        return None


@app.get("/api/projects/{project_id}/storyboard/images.zip")
async def download_project_storyboard_images(project_id: str):
    project_dir = _assert_project(project_id)
    await _refresh_project_scaffold(project_id, force=True)
    snapshot = _workspace_snapshot(project_id)
    frames = sorted(
        [
            frame
            for frame in (snapshot.get("storyboardFrames") or [])
            if isinstance(frame, dict)
        ],
        key=lambda item: int(item.get("sequence") or 0),
    )
    persistence = get_supabase_persistence(http_client)
    tmp = tempfile.NamedTemporaryFile(
        prefix=f"{_zip_safe_name(project_id, 'project')}_storyboard_",
        suffix=".zip",
        delete=False,
    )
    tmp_path = Path(tmp.name)
    tmp.close()

    index_rows: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    image_count = 0
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for idx, frame in enumerate(frames, start=1):
            frame_id = str(frame.get("id") or f"frame_{idx:03d}")
            image_rel = _timeline_image_rel_from_url(str(frame.get("imageUrl") or ""))
            data = await _read_project_export_asset(project_dir, image_rel, persistence)
            ext = Path(image_rel or "").suffix.lower()
            if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
                ext = ".png"
            entry_name = f"storyboard/{idx:03d}_{_zip_safe_name(frame_id, f'frame_{idx:03d}')}{ext}"
            row = {
                "sequence": frame.get("sequence") or idx,
                "frameId": frame_id,
                "sceneId": frame.get("sceneId") or "",
                "shotType": frame.get("shotType") or "",
                "description": frame.get("description") or "",
                "imagePath": entry_name if data else None,
                "sourceImageRel": image_rel,
            }
            index_rows.append(row)
            if not data:
                missing.append(row)
                continue
            archive.writestr(entry_name, data)
            image_count += 1

        archive.writestr(
            "storyboard_index.json",
            json.dumps(
                {
                    "projectId": project_id,
                    "projectName": (snapshot.get("project") or {}).get("name") or project_id,
                    "generatedAt": datetime.now(timezone.utc).isoformat(),
                    "imageCount": image_count,
                    "missingCount": len(missing),
                    "frames": index_rows,
                    "missing": missing,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
        )

    if image_count <= 0:
        _cleanup_temp_file(tmp_path)
        raise HTTPException(status_code=404, detail="No storyboard images are available to export yet.")

    project_name = _zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
    return FileResponse(
        tmp_path,
        media_type="application/zip",
        filename=f"{project_name}_storyboard_images.zip",
        background=BackgroundTask(_cleanup_temp_file, tmp_path),
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/projects/{project_id}/storyboard/generate")
async def generate_project_storyboard(project_id: str):
    _assert_project(project_id)
    await _ensure_pipeline_catchup(project_id)
    return _workspace_snapshot(project_id)["storyboardFrames"]


@app.post("/api/projects/{project_id}/storyboard/approve")
async def approve_project_storyboard(project_id: str):
    snapshot = await _continue_workflow_gate(project_id, "references")
    return snapshot["storyboardFrames"]


@app.post("/api/projects/{project_id}/storyboard/{frame_id}/upload")
async def upload_storyboard_frame(project_id: str, frame_id: str, image: UploadFile = File(...)):
    _assert_project(project_id)
    target = frame_upload_path(PROJECT_DIR, frame_id, image.filename or ".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(await image.read())
    await _sync_project_asset_if_needed(PROJECT_DIR, target.relative_to(PROJECT_DIR))
    await _mark_frame_regeneration_dirty("storyboard_reference_uploaded", source="ui_storyboard_upload", subject_id=frame_id)
    await _ensure_pipeline_catchup(project_id)
    return {"imageUrl": _project_file_url(target.relative_to(PROJECT_DIR))}


@app.get("/api/projects/{project_id}/timeline")
async def get_project_timeline(project_id: str):
    return _workspace_snapshot(project_id)["timelineFrames"]


@app.get("/api/projects/{project_id}/timeline/dialogue")
async def get_project_timeline_dialogue(project_id: str):
    return _workspace_snapshot(project_id)["dialogueBlocks"]


@app.post("/api/projects/{project_id}/timeline/generate")
async def generate_project_timeline(project_id: str):
    snapshot = await _continue_workflow_gate(project_id, "references")
    return snapshot["timelineFrames"]


@app.post("/api/projects/{project_id}/timeline/approve")
async def approve_project_timeline(project_id: str):
    snapshot = await _continue_workflow_gate(project_id, "timeline")
    return snapshot["timelineFrames"]


@app.put("/api/projects/{project_id}/timeline/{frame_id}")
async def update_project_timeline_frame(project_id: str, frame_id: str, req: TimelineFrameUpdateRequest):
    _assert_project(project_id)
    overrides = _timeline_overrides()
    snapshot_before = _workspace_snapshot(project_id)
    current_frame = next((item for item in snapshot_before["timelineFrames"] if item["id"] == frame_id), None)
    if not current_frame:
        raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")

    previous_dialogue_id = current_frame.get("dialogueId")
    if req.prompt is not None:
        _set_timeline_frame_prompt(frame_id, req.prompt, overrides)

    if req.dialogueId is not None:
        new_dialogue_id = req.dialogueId or None
        if previous_dialogue_id and previous_dialogue_id != new_dialogue_id:
            previous_dialogue = next((item for item in snapshot_before["dialogueBlocks"] if item["id"] == previous_dialogue_id), None)
            if previous_dialogue and len(previous_dialogue.get("linkedFrameIds") or []) <= 1:
                raise HTTPException(status_code=400, detail="A dialogue block must keep at least one linked frame")
        _set_timeline_frame_dialogue(frame_id, new_dialogue_id, overrides)
        if previous_dialogue_id and previous_dialogue_id != new_dialogue_id:
            _redistribute_dialogue_frames(project_id, previous_dialogue_id, overrides)
        if new_dialogue_id:
            _redistribute_dialogue_frames(project_id, new_dialogue_id, overrides)

    if req.duration is not None:
        if previous_dialogue_id and req.dialogueId is None:
          _redistribute_dialogue_frames(
              project_id,
              previous_dialogue_id,
              overrides,
              pinned_frame_id=frame_id,
              pinned_duration=req.duration,
          )
        elif req.dialogueId:
            new_dialogue_id = req.dialogueId or None
            if new_dialogue_id:
                _redistribute_dialogue_frames(
                    project_id,
                    new_dialogue_id,
                    overrides,
                    pinned_frame_id=frame_id,
                    pinned_duration=req.duration,
                )
            else:
                _set_timeline_frame_duration(frame_id, req.duration, overrides)
        else:
            _set_timeline_frame_duration(frame_id, req.duration, overrides)

    if req.trimStart is not None or req.trimEnd is not None:
        _set_timeline_frame_trim(
            frame_id,
            overrides,
            trim_start=req.trimStart,
            trim_end=req.trimEnd,
        )

    _save_timeline_overrides(overrides)
    await _ensure_pipeline_catchup(project_id)

    timeline = _workspace_snapshot(project_id)["timelineFrames"]
    frame = next((item for item in timeline if item["id"] == frame_id), None)
    if not frame:
        raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
    return frame


@app.post("/api/projects/{project_id}/timeline/{frame_id}/regenerate")
async def regenerate_project_timeline_frame(project_id: str, frame_id: str):
    _assert_project(project_id)
    overrides = _timeline_overrides()
    expanded = next((item for item in overrides.get("expandedFrames") or [] if item.get("id") == frame_id), None)
    source_frame_id = expanded.get("sourceFrameId") if expanded else frame_id

    image_prompt_path = _timeline_prompt_path(source_frame_id, "image")
    prompt_data = load_json(image_prompt_path, {})
    if not prompt_data:
        raise HTTPException(status_code=404, detail=f"Prompt data for frame '{frame_id}' not found")

    prompt_text = expanded.get("prompt") if expanded else prompt_data.get("prompt")
    output_rel = frame_image_path(frame_id)
    request = GenerateFrameRequest(
        prompt=prompt_text or prompt_data.get("prompt") or "",
        size=prompt_data.get("size") or "landscape_16_9",
        output_path=output_rel,
        output_format="png",
        reference_images=list(prompt_data.get("reference_images") or prompt_data.get("ref_images") or []),
        storyboard_image=prompt_data.get("storyboard_image"),
        frame_id=frame_id,
        phase="ui_regenerate_frame",
    )
    result = await generate_frame(request)

    if expanded is not None:
        expanded["imageRel"] = output_rel
        _save_timeline_overrides(overrides)

    await _mark_timeline_video_dirty("timeline_frame_regenerated", source="ui_timeline_regenerate", subject_id=frame_id)
    await _ensure_pipeline_catchup(project_id)

    timeline = _workspace_snapshot(project_id)["timelineFrames"]
    frame = next((item for item in timeline if item["id"] == frame_id), None)
    return frame or result


@app.delete("/api/projects/{project_id}/timeline/{frame_id}")
async def remove_project_timeline_frame(project_id: str, frame_id: str):
    _assert_project(project_id)
    overrides = _timeline_overrides()
    snapshot = _workspace_snapshot(project_id)
    current_frame = next((item for item in snapshot["timelineFrames"] if item["id"] == frame_id), None)
    if not current_frame:
        raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
    dialogue_id = current_frame.get("dialogueId")
    if dialogue_id:
        dialogue = next((item for item in snapshot["dialogueBlocks"] if item["id"] == dialogue_id), None)
        if dialogue and len(dialogue.get("linkedFrameIds") or []) <= 1:
            raise HTTPException(status_code=400, detail="A dialogue block must keep at least one linked frame")

    expanded_frames = overrides.get("expandedFrames") or []
    existing_len = len(expanded_frames)
    overrides["expandedFrames"] = [item for item in expanded_frames if item.get("id") != frame_id]
    if len(overrides["expandedFrames"]) == existing_len:
        hidden = set(overrides.get("hiddenFrameIds") or [])
        hidden.add(frame_id)
        overrides["hiddenFrameIds"] = sorted(hidden)
    if dialogue_id:
        _redistribute_dialogue_frames(project_id, dialogue_id, overrides)
    _save_timeline_overrides(overrides)
    await _ensure_pipeline_catchup(project_id)
    return {"ok": True}


@app.post("/api/projects/{project_id}/timeline/{frame_id}/expand")
async def expand_project_timeline_frame(project_id: str, frame_id: str, req: TimelineExpandRequest):
    _assert_project(project_id)
    direction = "before" if str(req.direction).lower() == "before" else "after"
    timeline = _workspace_snapshot(project_id)["timelineFrames"]
    source_frame = next((item for item in timeline if item["id"] == frame_id), None)
    if not source_frame:
        raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")

    overrides = _timeline_overrides()
    expanded_frames = overrides.get("expandedFrames") or []
    suffix = len(expanded_frames) + 1
    new_id = f"{frame_id}_{direction}_{suffix:02d}"
    image_rel = _timeline_image_rel_from_url(source_frame.get("imageUrl"))

    expanded_frames.append(
        {
            "id": new_id,
            "sourceFrameId": source_frame.get("sourceFrameId") or frame_id,
            "storyboardId": source_frame.get("storyboardId"),
            "direction": direction,
            "prompt": source_frame.get("prompt") or "",
            "duration": source_frame.get("duration") or 5,
            "dialogueId": source_frame.get("dialogueId"),
            "imageRel": image_rel,
        }
    )
    overrides["expandedFrames"] = expanded_frames
    _save_timeline_overrides(overrides)
    await _ensure_pipeline_catchup(project_id)

    refreshed = _workspace_snapshot(project_id)["timelineFrames"]
    return [item for item in refreshed if item["id"] == new_id]


@app.put("/api/projects/{project_id}/timeline/dialogue/{dialogue_id}")
async def update_project_timeline_dialogue(project_id: str, dialogue_id: str, req: TimelineDialogueUpdateRequest):
    _assert_project(project_id)
    overrides = _timeline_overrides()
    if req.text is not None:
        _set_timeline_dialogue_override(dialogue_id, "text", req.text, overrides)
    if req.character is not None:
        _set_timeline_dialogue_override(dialogue_id, "character", req.character, overrides)
    if req.startFrame is not None:
        _set_timeline_dialogue_override(dialogue_id, "startFrame", req.startFrame, overrides)
    if req.endFrame is not None:
        _set_timeline_dialogue_override(dialogue_id, "endFrame", req.endFrame, overrides)
    if req.duration is not None:
        _set_timeline_dialogue_override(dialogue_id, "duration", max(0.5, float(req.duration)), overrides)
        _redistribute_dialogue_frames(project_id, dialogue_id, overrides)
    _save_timeline_overrides(overrides)
    await _ensure_pipeline_catchup(project_id)
    dialogue = _workspace_snapshot(project_id)["dialogueBlocks"]
    block = next((item for item in dialogue if item["id"] == dialogue_id), None)
    if not block:
        raise HTTPException(status_code=404, detail=f"Dialogue '{dialogue_id}' not found")
    return block


@app.post("/api/projects/{project_id}/timeline/{frame_id}/edit")
async def edit_project_timeline_frame(project_id: str, frame_id: str, req: TimelineFrameEditRequest):
    _assert_project(project_id)
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Edit prompt is required")

    timeline = _workspace_snapshot(project_id)["timelineFrames"]
    frame = next((item for item in timeline if item["id"] == frame_id), None)
    if not frame:
        raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
    image_rel = _timeline_image_rel_from_url(frame.get("imageUrl"))
    if not image_rel:
        raise HTTPException(status_code=400, detail="Frame has no image to edit")

    source_frame_id = frame.get("sourceFrameId") or frame_id
    image_prompt = load_json(_timeline_prompt_path(source_frame_id, "image"), {})
    base_prompt = str(image_prompt.get("prompt") or frame.get("prompt") or "").strip()
    edit_prompt = req.prompt.strip()
    if base_prompt:
        edit_prompt = (
            f"{edit_prompt}\n\n"
            f"Preserve continuity with the existing frame. Original frame intent:\n{base_prompt[:2000]}"
        )

    output_rel = frame_image_path(frame_id)
    request = EditImageRequest(
        input_path=image_rel,
        prompt=edit_prompt,
        size=image_prompt.get("size") or "landscape_16_9",
        output_path=output_rel,
        output_format="png",
        phase="ui_edit_frame",
    )
    result = await edit_image(request)

    overrides = _timeline_overrides()
    _set_timeline_frame_image(frame_id, output_rel, overrides)
    _save_timeline_overrides(overrides)
    await _ensure_pipeline_catchup(project_id)

    refreshed = _workspace_snapshot(project_id)["timelineFrames"]
    updated = next((item for item in refreshed if item["id"] == frame_id), None)
    return updated or result


@app.post("/api/projects/{project_id}/timeline/{frame_id}/upload")
async def upload_timeline_frame(project_id: str, frame_id: str, image: UploadFile = File(...)):
    _assert_project(project_id)
    target = frame_upload_path(PROJECT_DIR, frame_id, image.filename or ".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(await image.read())
    await _sync_project_asset_if_needed(PROJECT_DIR, target.relative_to(PROJECT_DIR))
    overrides = _timeline_overrides()
    for item in overrides.get("expandedFrames") or []:
        if item.get("id") == frame_id:
            item["imageRel"] = target.relative_to(PROJECT_DIR).as_posix()
            _save_timeline_overrides(overrides)
            break
    await _mark_timeline_video_dirty("timeline_frame_uploaded", source="ui_timeline_upload", subject_id=frame_id)
    await _ensure_pipeline_catchup(project_id)
    return {"imageUrl": _project_file_url(target.relative_to(PROJECT_DIR))}


@app.get("/api/projects/{project_id}/workers")
async def get_project_workers(project_id: str):
    _assert_project(project_id)
    await _ensure_pipeline_catchup(project_id)
    return await _project_workers_payload_async(project_id)


@app.get("/api/projects/{project_id}/events")
async def get_project_events(
    project_id: str,
    level: str | None = None,
    event: str | None = None,
    since: str | None = None,
    limit: int = 50,
):
    """Read recent structured pipeline events for this project. Backs the
    Recent Failures / activity panel in the worker overlay. Returns [] when
    the screenwire_pipeline_events table has not been created yet (graceful
    degrade during migration rollout)."""
    _assert_project(project_id)
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        return {"items": [], "supported": False}
    try:
        rows = await persistence.list_pipeline_events(
            project_id,
            level=level,
            event=event,
            since=since,
            limit=max(1, min(int(limit or 50), 500)),
        )
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "pipeline_events_read_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        return {"items": [], "supported": True, "error": "read_failed"}
    return {"items": [_promote_event_trace_fields(r) for r in rows], "supported": True}


def _promote_event_trace_fields(row: dict) -> dict:
    """Pull correlation_id and trace_id out of the JSONB details column to
    the top-level response so the UI can render deep-link badges without
    parsing nested JSONB.  details is left intact for backwards compat."""
    details: dict = row.get("details") or {}
    promoted = dict(row)
    if "correlation_id" not in promoted:
        cid = details.get("correlation_id")
        if cid:
            promoted["correlation_id"] = cid
    if "trace_id" not in promoted:
        tid = details.get("trace_id")
        if tid:
            promoted["trace_id"] = tid
    return promoted


@app.get("/api/projects/{project_id}/events/{event_id}")
async def get_project_event_detail(project_id: str, event_id: str):
    """Return the full event row (including complete details JSONB) for a
    single pipeline event.  Used by the Worker Overlay when the user clicks
    a failure row to inspect the full trace bundle."""
    _assert_project(project_id)
    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        raise HTTPException(status_code=503, detail="Persistence unavailable")
    try:
        rows = await persistence.select_rows(
            SCREENWIRE_PIPELINE_EVENTS_TABLE,
            filters={"id": f"eq.{event_id}", "project_id": f"eq.{project_id}", "limit": "1"},
        )
    except Exception as exc:
        log_exception_with_context(
            "SupabasePersistence",
            "pipeline_event_detail_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        raise HTTPException(status_code=500, detail="read_failed")
    if not rows:
        raise HTTPException(status_code=404, detail="Event not found")
    return _promote_event_trace_fields(rows[0])


@app.post("/api/projects/{project_id}/workers/cancel")
async def cancel_project_workers(project_id: str, request: Request):
    _assert_project(project_id)
    cancelled_ids: list[str] = []
    if _queue_execution_enabled():
        for job in await _active_queue_jobs(project_id):
            if _queue_job_stop_phase_and_approvals(job) is None:
                continue
            await _cancel_queue_job(job, request=request)
            cancelled_ids.append(str(job.get("job_key") or ""))
        return {"cancelled": cancelled_ids}

    for job in list(_running_cancellable_jobs()):
        await _cancel_ui_pipeline_job(job)
        cancelled_ids.append(str(job.get("id") or ""))
    return {"cancelled": cancelled_ids}


@app.post("/api/workers/{worker_id}/cancel")
async def cancel_worker(worker_id: str, request: Request):
    if _queue_execution_enabled():
        persistence = get_supabase_persistence(http_client)
        if persistence is None:
            raise HTTPException(status_code=503, detail="Queue persistence is unavailable")
        job = await persistence.find_pipeline_job_by_key(worker_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
        status = str(job.get("status") or "")
        if status not in {"queued", "running"} or _queue_job_stop_phase_and_approvals(job) is None:
            raise HTTPException(status_code=409, detail=f"Worker '{worker_id}' cannot be stopped")
        await _cancel_queue_job(job, request=request)
        return {"cancelled": worker_id}

    job = ui_pipeline_jobs.get(worker_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
    if job.get("status") != "running" or _job_stop_phase_and_approvals(job) is None:
        raise HTTPException(status_code=409, detail=f"Worker '{worker_id}' cannot be stopped")
    await _cancel_ui_pipeline_job(job)
    return {"cancelled": worker_id}


@app.post("/api/projects/{project_id}/heal-rep-converge")
async def heal_rep_converge_block(project_id: str):
    """Operator escape hatch: force-clear a Phase-2 ``rep_did_not_converge``
    block and wipe the failed `preproduction_build` queue row so the next
    catch-up tick re-runs Phase 2 under the current REP round cap.

    Bypasses the cap-version-stale predicate and the idempotency tag —
    useful when an operator wants to retry independent of automatic
    self-heal (which fires once per cap version per project). The
    automatic version that runs from `_ensure_pipeline_catchup` is the
    primary path; this endpoint is the manual override.
    """
    _assert_project(project_id)
    persistence = get_supabase_persistence(http_client)
    manifest = load_json(PROJECT_DIR / "project_manifest.json", {})
    result = await _maybe_heal_stale_rep_converge_block(
        project_id, manifest, persistence, force=True
    )
    if result is None:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "not_blocked_on_rep_converge",
                "message": (
                    "Project is not currently blocked on phase_2 with "
                    "reason='rep_did_not_converge'."
                ),
            },
        )
    # Bust the catch-up debounce cache so the next request re-evaluates.
    _catchup_last_run.pop(project_id, None)
    return {
        "projectId": project_id,
        "healed": True,
        "fromVersion": result["from_version"],
        "toVersion": result["to_version"],
        "priorCap": result["prior_cap"],
        "clearedJobKeys": result["cleared_job_keys"],
        "healedAt": result["healed_at"],
        "nextStep": (
            "Catch-up will re-queue Phase 2 (preproduction_build) on the "
            "next workspace poll."
        ),
    }


@app.post("/api/projects/{project_id}/workers/{worker_id}/clear-failure")
async def clear_worker_failure(project_id: str, worker_id: str):
    """Explicit operator action to clear the dead_lettered flag and reset
    attempt_count so a subsequent /retry is allowed.

    Phase-3 loop fix (2026-04-24). Without this endpoint, the retry
    workflow silently flipped dead-lettered rows back to status='queued'
    with attempt_count still at the cap — the claim RPC would bump the
    counter and the reclaim policy would dead-letter without running,
    producing the observed "3 dead-letters in 13 minutes" symptom on
    `interknotted_*`. Calling this endpoint before /retry forces
    attempt_count to 0 and wipes the dead_lettered stamp as an atomic
    operation so the follow-up retry starts from a clean slate.

    Response: the updated row (for operator confirmation).
    """
    _assert_project(project_id)

    if not _queue_execution_enabled():
        raise HTTPException(
            status_code=503,
            detail="Queue execution is disabled; clear-failure only applies to queue-mode jobs.",
        )

    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        raise HTTPException(status_code=503, detail="Queue persistence is unavailable")

    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        raise HTTPException(status_code=503, detail="Queue persistence is unavailable")

    row = await get_pipeline_job(project_id, worker_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")

    payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
    status = str(row.get("status") or "").strip().lower()
    is_dead_lettered = bool(payload.get("dead_lettered"))
    is_error = status == "error"

    if not is_dead_lettered and not is_error:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "not_failed",
                "job_key": worker_id,
                "status": status,
                "message": (
                    f"Worker '{worker_id}' has status '{status}' — "
                    "clear-failure only applies to failed / dead-lettered rows."
                ),
            },
        )

    # Wipe the failure markers AND reset attempt_count so the next claim
    # gets a fresh counter. Preserve the prior failure cause under
    # `prior_failure_cause` so the observability UI can still narrate the
    # underlying symptom that led here.
    prior_failure_cause = (
        str(payload.get("failure_cause") or "").strip() or None
    )
    prior_attempt_count = int(payload.get("attempt_count") or row.get("attempt_count") or 0)
    cleared_payload = {
        key: value
        for key, value in payload.items()
        if key not in {
            "dead_lettered",
            "dead_lettered_at",
            "dead_lettered_by",
            "failure_cause",
            "attempt_count",
            "last_claim_at",
        }
    }
    if prior_failure_cause:
        cleared_payload["prior_failure_cause"] = prior_failure_cause
    cleared_payload["failure_cleared_at"] = datetime.now(timezone.utc).isoformat()
    cleared_payload["failure_cleared_prior_attempts"] = prior_attempt_count
    # Preserve the worker_origin tag across clear/retry so the claim RPC
    # keeps routing the row to the right worker class (local-dev vs
    # deploy). If the prior row lacked the tag (pre-filter rows), stamp
    # it fresh from the current environment.
    if not cleared_payload.get("worker_origin"):
        cleared_payload["worker_origin"] = _resolve_worker_origin()

    active_phase = int(row.get("active_phase") or 0) or None
    target_phase = int(row.get("target_phase") or 0) or None

    _clear_owner = current_request_user_ctx()
    updated = await persistence.update_pipeline_job(
        project_id=project_id,
        job_key=worker_id,
        status="error",
        progress=int(row.get("progress") or 0),
        message=(
            f"Failure cleared (prior attempts: {prior_attempt_count}). "
            "Call /retry to re-queue."
        ),
        active_phase=active_phase,
        target_phase=target_phase,
        cancel_requested=False,
        payload=cleared_payload,
        result=dict(row.get("result") or {}) if isinstance(row.get("result"), dict) else {},
        worker_name=str(row.get("worker_name") or ""),
        owner_user_id=_clear_owner.get("id") or None,
        owner_email=_clear_owner.get("email") or None,
        attempt_count=0,
        next_eligible_at=None,
    )

    try:
        await persistence.append_pipeline_event(
            project_id=project_id,
            event="worker_job_failure_cleared",
            level="info",
            job_key=worker_id,
            message=(
                f"Operator cleared failure on '{worker_id}' "
                f"(prior_attempts={prior_attempt_count}, "
                f"prior_failure_cause={prior_failure_cause or 'none'})"
            ),
            details={
                "prior_attempts": prior_attempt_count,
                "prior_failure_cause": prior_failure_cause,
                "dead_lettered_was": is_dead_lettered,
            },
        )
    except Exception as exc:  # pragma: no cover - observability only
        log_exception_with_context(
            "Queue",
            "worker_job_failure_cleared_event_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=worker_id,
        )

    return {
        "jobKey": worker_id,
        "projectId": project_id,
        "status": str(updated.get("status") or "error"),
        "priorAttemptCount": prior_attempt_count,
        "priorFailureCause": prior_failure_cause,
        "deadLetteredCleared": is_dead_lettered,
        "nextStep": f"POST /api/projects/{project_id}/workers/{worker_id}/retry",
    }


@app.post("/api/projects/{project_id}/workers/{worker_id}/retry")
async def retry_worker(project_id: str, worker_id: str):
    _assert_project(project_id)

    if _queue_execution_enabled():
        failed_job = await _failed_queue_job(project_id, worker_id)
        if failed_job is None:
            persistence = get_supabase_persistence(http_client)
            if persistence is None:
                raise HTTPException(status_code=503, detail="Queue persistence is unavailable")
            get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
            job = (
                await get_pipeline_job(project_id, worker_id)
                if get_pipeline_job is not None
                else None
            )
            if job is None:
                raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
            raise HTTPException(
                status_code=409,
                detail=f"Worker '{worker_id}' is not in a retryable failed state",
            )

        target_phase = int(failed_job.get("target_phase") or 0)
        if target_phase <= 0:
            raise HTTPException(
                status_code=409,
                detail=f"Worker '{worker_id}' does not have a retryable target phase",
            )
        return await _spawn_pipeline_phase_job(
            worker_id,
            target_phase,
            **_pipeline_spawn_kwargs(worker_id, target_phase),
        )

    job = ui_pipeline_jobs.get(worker_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
    if str(job.get("status") or "").strip().lower() != "error":
        raise HTTPException(
            status_code=409,
            detail=f"Worker '{worker_id}' is not in a retryable failed state",
        )
    target_phase = int(job.get("targetPhase") or 0)
    if target_phase <= 0:
        raise HTTPException(
            status_code=409,
            detail=f"Worker '{worker_id}' does not have a retryable target phase",
        )
    return await _spawn_pipeline_phase_job(
        worker_id,
        target_phase,
        **_pipeline_spawn_kwargs(worker_id, target_phase),
    )


@app.get("/api/projects/{project_id}/chat")
async def get_project_chat(project_id: str, conversation_id: str | None = None):
    _assert_project(project_id)
    conv_id = _resolve_conversation_id(conversation_id)
    return {
        "conversation_id": conv_id,
        "messages": _load_conversation_history(conv_id),
    }


@app.post("/api/projects/{project_id}/chat")
async def send_project_chat(project_id: str, req: UIChatMessageRequest):
    project_dir = _assert_project(project_id)
    conv_id = _resolve_conversation_id(req.conversationId)
    history = _load_conversation_history(conv_id)
    user_message = {
        "id": f"user-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "role": "user",
        "content": req.content,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": req.mode,
        "focusTarget": req.focusTarget,
        "focusTargets": req.focusTargets,
    }
    history.append(user_message)

    # Wallclock the morpheus chat call so we can distinguish "hung" from
    # "LLM is just slow". Both the start and end lines flush to Railway logs
    # so we can see request-in-flight even if the LLM hangs forever.
    _chat_start = time.monotonic()
    LOGGER.info(
        "morpheus_chat_request_received project=%s mode=%s content_len=%d focus=%s conv=%s",
        project_id,
        req.mode,
        len(req.content or ""),
        bool(req.focusTarget or req.focusTargets),
        conv_id,
    )
    coordination_before = _coordination_file_signature(project_dir)
    try:
        response_text = _run_morpheus_chat(
            req.content,
            req.focusTarget,
            req.focusTargets,
            req.mode,
            conversation_history=history,
        )
    except Exception as chat_exc:
        LOGGER.exception("morpheus_chat_failed project=%s error=%s", project_id, chat_exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": "Agent failed",
                "detail": str(chat_exc),
                "recovery": "Please retry. If the error persists, check that XAI_API_KEY is set and the sidecar is healthy.",
            },
        )
    finally:
        await _sync_changed_chat_coordination_files(project_dir, coordination_before)
    LOGGER.info(
        "morpheus_chat_request_completed project=%s elapsed=%.2fs response_len=%d conv=%s",
        project_id,
        time.monotonic() - _chat_start,
        len(response_text or ""),
        conv_id,
    )
    # MorpheusResult gives us structured data; no more regex-parsing hidden markers.
    agent_message = {
        "id": f"agent-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "role": "agent",
        "content": response_text.text,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": req.mode,
        "attachments": response_text.attachments,
    }
    if response_text.approval_plan:
        agent_message["approvalPlan"] = response_text.approval_plan
    history.append(agent_message)
    _save_conversation_history(conv_id, history)
    # Auto-title from the first user message — only if title is still the
    # placeholder. Keeps the dropdown readable without forcing the user
    # to name every conversation by hand.
    index = _load_conversations_index()
    entry = next((e for e in index if e.get("id") == conv_id), None)
    auto_title = None
    if entry and entry.get("title") in {None, "", "New conversation"}:
        first_user = next((m.get("content") for m in history if m.get("role") == "user"), "")
        if first_user:
            auto_title = str(first_user).strip().split("\n", 1)[0][:60]
    _touch_conversation_in_index(
        conv_id,
        title=auto_title,
        preview=_conversation_preview(history),
        message_count=len(history),
    )
    return {"response": agent_message, "conversation_id": conv_id}


@app.post("/api/projects/{project_id}/chat/focus")
async def set_project_chat_focus(project_id: str, req: UIFocusRequest):
    _assert_project(project_id)
    _save_chat_focus(req.focus)
    return {"ok": True}


@app.delete("/api/projects/{project_id}/chat")
async def clear_project_chat(project_id: str, conversation_id: str | None = None):
    """Wipe one conversation's messages (defaults to current). Keeps the
    conversation row in the index so the user doesn't lose its slot in
    the dropdown — to remove entirely, hit DELETE on the conversation
    resource itself."""
    _assert_project(project_id)
    conv_id = _resolve_conversation_id(conversation_id)
    _save_conversation_history(conv_id, [])
    _touch_conversation_in_index(conv_id, preview="", message_count=0)
    _save_chat_focus(None)
    return {"ok": True, "conversation_id": conv_id}


@app.get("/api/projects/{project_id}/chat/conversations")
async def list_project_chat_conversations(project_id: str):
    _assert_project(project_id)
    # Seed at least one conversation so the UI has something to render
    # on first project open (also handles the legacy-history migration).
    _ensure_default_conversation()
    index = sorted(
        _load_conversations_index(),
        key=lambda entry: entry.get("updated_at") or "",
        reverse=True,
    )
    return {"conversations": index}


@app.post("/api/projects/{project_id}/chat/conversations")
async def create_project_chat_conversation(project_id: str, req: UIConversationCreateRequest):
    _assert_project(project_id)
    conv_id = _new_conversation_id()
    _save_conversation_history(conv_id, [])
    entry = _touch_conversation_in_index(
        conv_id,
        title=(req.title or "").strip() or "New conversation",
        preview="",
        message_count=0,
    )
    return {"conversation": entry}


@app.patch("/api/projects/{project_id}/chat/conversations/{conv_id}")
async def rename_project_chat_conversation(
    project_id: str,
    conv_id: str,
    req: UIConversationRenameRequest,
):
    _assert_project(project_id)
    if not _conversation_path(conv_id).exists():
        raise HTTPException(status_code=404, detail="Conversation not found")
    title = (req.title or "").strip() or "New conversation"
    entry = _touch_conversation_in_index(conv_id, title=title)
    return {"conversation": entry}


@app.delete("/api/projects/{project_id}/chat/conversations/{conv_id}")
async def delete_project_chat_conversation(project_id: str, conv_id: str):
    _assert_project(project_id)
    path = _conversation_path(conv_id)
    if path.exists():
        path.unlink()
    index = [entry for entry in _load_conversations_index() if entry.get("id") != conv_id]
    _save_conversations_index(index)
    # If we deleted the last one, seed a fresh default so the UI never
    # finds itself with zero conversations to render.
    if not index:
        _ensure_default_conversation()
    return {"ok": True}


@app.websocket("/ws/projects/{project_id}")
async def project_events_socket(websocket: WebSocket, project_id: str):
    project_dir = await _ensure_project_dir_async(project_id)
    token = _set_project_context(project_dir)
    await websocket.accept()
    try:
        log("WebSocket", "Accepted project websocket", project_id=project_id)
        await websocket.send_json({"type": "connected", "data": {"projectId": project_id}})
        ws_seq_counter = 0
        snapshot = await _workspace_snapshot_async(project_id)
        worker_snapshot = snapshot["workers"]
        ws_seq_counter += 1
        await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
        await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
        await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
        last_asset_revision = project_asset_revision
        last_full_push = time.monotonic()
        last_worker_push = last_full_push
        last_worker_snapshot = worker_snapshot
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=1.0)
            except asyncio.TimeoutError:
                if project_asset_revision != last_asset_revision:
                    last_asset_revision = project_asset_revision
                    snapshot = await _workspace_snapshot_async(project_id)
                    worker_snapshot = snapshot["workers"]
                    ws_seq_counter += 1
                    await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
                    await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                    await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
                    if project_asset_event is not None:
                        await websocket.send_json(project_asset_event)
                    last_full_push = time.monotonic()
                    last_worker_push = last_full_push
                    last_worker_snapshot = worker_snapshot
                    continue
                if time.monotonic() - last_worker_push >= 1.0:
                    worker_snapshot = await _project_workers_payload_async(project_id)
                    if worker_snapshot != last_worker_snapshot:
                        await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                        for worker in worker_snapshot:
                            await websocket.send_json({"type": "worker_update", "data": worker})
                        last_worker_snapshot = worker_snapshot
                    last_worker_push = time.monotonic()
                if time.monotonic() - last_full_push < 5.0:
                    continue
                snapshot = await _workspace_snapshot_async(project_id)
                worker_snapshot = snapshot["workers"]
                ws_seq_counter += 1
                await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
                await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
                for worker in worker_snapshot:
                    await websocket.send_json({"type": "worker_update", "data": worker})
                last_full_push = time.monotonic()
                last_worker_push = last_full_push
                last_worker_snapshot = worker_snapshot
    except WebSocketDisconnect:
        log("WebSocket", "Project websocket disconnected", project_id=project_id)
        return
    except Exception:
        logging.getLogger("WebSocket").exception(
            "Project websocket failed",
            extra={"event": "websocket_failed", "project_id": project_id},
        )
        return
    finally:
        _project_dir_var.reset(token)


@app.post("/api/images/tag-all")
async def tag_all_images():
    """Tag all existing cast/location/prop/mood images with entity name overlays."""
    try:
        from image_tagger import tag_all_project_images
        count = tag_all_project_images(PROJECT_DIR)
        return {"success": True, "tagged": count}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# Agent Management Routes
# ---------------------------------------------------------------------------

@app.post("/api/agents/spawn")
async def api_spawn_agent(req: SpawnAgentRequest):
    proc = await agent_mgr.spawn_agent(req.agent_id, req.system_prompt, req.cwd, req.model)
    return {"agent_id": req.agent_id, "pid": proc.pid, "status": "alive"}


@app.post("/api/agents/directive")
async def api_send_directive(req: SendDirectiveRequest):
    try:
        await agent_mgr.send_directive(req.agent_id, req.message)
        return {"agent_id": req.agent_id, "sent": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/agents/kill")
async def api_kill_agent(req: KillAgentRequest):
    await agent_mgr.kill_agent(req.agent_id)
    return {"agent_id": req.agent_id, "killed": True}


@app.post("/api/agents/kill-all")
async def api_kill_all_agents():
    await agent_mgr.kill_all()
    return {"killed": True}


@app.get("/api/agents/{agent_id}/status")
async def api_agent_status(agent_id: str):
    status = agent_mgr.get_status(agent_id)
    return {"agent_id": agent_id, "status": status}


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-image
# ---------------------------------------------------------------------------

@app.post("/internal/generate-image")
async def generate_image(req: GenerateImageRequest):
    """Reference image generation via cast_image handler (prunaai/p-image + optional upscale)."""
    output = _resolve_output(req.output_path)
    cast_id = req.cast_id or cast_id_from_composite_path(output)
    descriptor = None
    try:
        descriptor = entity_descriptor_from_relative_path(output.relative_to(PROJECT_DIR))
    except ValueError:
        descriptor = entity_descriptor_from_relative_path(output)
    asset_kind = str((descriptor or ("cast_asset", cast_id))[0])
    entity_id = str((descriptor or ("cast_asset", cast_id))[1] or cast_id)
    entity_type = _entity_type_for_asset_kind(asset_kind)
    if entity_type in {"cast", "prop"} and _entity_reference_is_locked(PROJECT_DIR, entity_type, entity_id, output):
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "upscaled": False,
            "locked_reference": True,
        }

    handler = get_handler(
        "cast_image",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    temp_output_dir = _temp_handler_output_dir(PROJECT_DIR, entity_type, entity_id)
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(CastImageInput(
                cast_id=cast_id,
                prompt=req.prompt,
                media_style=req.media_style or "",
                output_dir=temp_output_dir,
                seed=req.seed,
                run_id=req.run_id,
                phase=req.phase,
            ))
    finally:
        await handler.close()

    if not result.success:
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        emit_event(
            PROJECT_DIR,
            event="asset_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            asset_id=cast_id,
            handler="cast_image",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    if entity_type in {"cast", "prop"} and _entity_reference_is_locked(PROJECT_DIR, entity_type, entity_id, output):
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "upscaled": False,
            "locked_reference": True,
        }

    _publish_handler_output(result.image_path, output, handler="cast_image", asset_id=cast_id)
    shutil.rmtree(temp_output_dir, ignore_errors=True)

    emit_event(
        PROJECT_DIR,
        event="asset_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        asset_id=cast_id,
        handler="cast_image",
        details={"path": str(output), "model": result.model_used, "upscaled": result.upscaled},
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "upscaled": result.upscaled,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-frame
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Fallback chain: nano-banana-2 → nano-banana-pro → nano-banana
# ---------------------------------------------------------------------------

IMAGE_MODEL_CHAIN = [
    "google/nano-banana-2",
    "google/nano-banana-pro",
]


def _adapt_input_for_model(model: str, base_input: dict[str, Any]) -> dict[str, Any]:
    """Adapt prediction input params for each model's supported schema.

    nano-banana-2:  prompt, image_input, aspect_ratio, resolution, google_search, image_search, output_format
    nano-banana-pro: prompt, image_input, aspect_ratio, resolution, safety_filter_level, allow_fallback_model, output_format
    nano-banana:     prompt, image_input, aspect_ratio, output_format
    """
    inp = dict(base_input)
    if model == "google/nano-banana-2":
        # nano-banana-2 supports google_search + image_search natively
        # Strip params it doesn't know about
        inp.pop("safety_filter_level", None)
        inp.pop("allow_fallback_model", None)
    elif model == "google/nano-banana-pro":
        # Pro has safety_filter_level but NOT google_search/image_search
        inp.pop("google_search", None)
        inp.pop("image_search", None)
        inp.setdefault("safety_filter_level", "block_only_high")
    elif model == "google/nano-banana":
        # Base model only supports: prompt, image_input, aspect_ratio, output_format
        allowed = {"prompt", "image_input", "aspect_ratio", "output_format"}
        inp = {k: v for k, v in inp.items() if k in allowed}
    return inp


async def _generate_with_fallback(
    pred_input: dict[str, Any],
    headers: dict,
    output: Path,
    prompt: str,
    reference_images: list[str],
    aspect_ratio: str,
    t0: float,
) -> dict:
    """Try each model in IMAGE_MODEL_CHAIN until one succeeds."""
    import time as _time
    max_retries = 3
    last_error = None
    last_error_status: int | None = None

    for model in IMAGE_MODEL_CHAIN:
        adapted = _adapt_input_for_model(model, pred_input)
        succeeded = False
        for attempt in range(1, max_retries + 1):
            try:
                log("Fallback", f"Trying {model}..." + (f" (attempt {attempt})" if attempt > 1 else ""))
                pred_data = await _replicate_predict(model, adapted, headers)
            except httpx.HTTPStatusError as exc:
                log("Fallback", f"{model} HTTP error: {exc.response.status_code}")
                _log_composition(
                    output_path=str(output), prompt=prompt, model=model,
                    prediction_id="", reference_images=reference_images, success=False,
                    aspect_ratio=aspect_ratio, error=str(exc),
                    duration_ms=int((_time.monotonic() - t0) * 1000),
                )
                last_error = exc
                last_error_status = exc.response.status_code
                if exc.response.status_code in (502, 503, 429) and attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
                    continue
                break

            prediction_id = pred_data.get("id", "")
            if pred_data.get("status") != "succeeded":
                pred_data = await _poll_replicate_prediction(prediction_id, headers)

            if pred_data.get("status") != "succeeded":
                error_detail = _build_prediction_error(pred_data, prompt)
                err_type = error_detail.get("failure_type", "UNKNOWN")
                err_msg = str(pred_data.get("error", ""))
                log("Fallback", f"{model} failed: {err_type}")
                _log_composition(
                    output_path=str(output), prompt=prompt, model=model,
                    prediction_id=prediction_id, reference_images=reference_images, success=False,
                    aspect_ratio=aspect_ratio, error=err_type,
                    duration_ms=int((_time.monotonic() - t0) * 1000),
                )
                last_error = error_detail
                last_error_status = 503 if error_detail.get("failure_type") == "UPSTREAM_TRANSIENT" else 502
                if _is_retryable_prediction_failure(error_detail, err_msg) and attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
                    continue
                break
            succeeded = True
            break

        if not succeeded and _can_use_pro_capacity_rescue(model, adapted, last_error if isinstance(last_error, dict) else {}):
            rescue_input = _build_pro_capacity_rescue_input(adapted)
            log("Fallback", f"{model} transient 4K failure -> retrying with 2K + allow_fallback_model=true")
            try:
                pred_data = await _replicate_predict(model, rescue_input, headers)
                prediction_id = pred_data.get("id", "")
                if pred_data.get("status") != "succeeded":
                    pred_data = await _poll_replicate_prediction(prediction_id, headers)
                if pred_data.get("status") == "succeeded":
                    succeeded = True
                    log("Fallback", f"{model} rescue path succeeded")
                else:
                    error_detail = _build_prediction_error(pred_data, prompt)
                    last_error = error_detail
                    last_error_status = 503 if error_detail.get("failure_type") == "UPSTREAM_TRANSIENT" else 502
                    log("Fallback", f"{model} rescue path failed: {error_detail.get('failure_type', 'UNKNOWN')}")
            except httpx.HTTPStatusError as exc:
                last_error = exc
                last_error_status = 503 if exc.response.status_code in (429, 502, 503) else exc.response.status_code
                log("Fallback", f"{model} rescue HTTP error: {exc.response.status_code}")
        if not succeeded:
            continue

        # Success
        output_url = pred_data.get("output")
        if isinstance(output_url, list):
            output_url = output_url[0]

        seed_val = pred_data.get("metrics", {}).get("seed") or pred_data.get("input", {}).get("seed")
        await _download_file(output_url, output)

        elapsed = int((_time.monotonic() - t0) * 1000)
        _log_composition(
            output_path=str(output), prompt=prompt, model=model,
            prediction_id=prediction_id, reference_images=reference_images, success=True,
            aspect_ratio=aspect_ratio, seed=seed_val, duration_ms=elapsed,
        )

        return {"success": True, "path": str(output), "seed": seed_val,
                "prediction_id": prediction_id, "model": model}

    # All models exhausted
    if isinstance(last_error, httpx.HTTPStatusError):
        if last_error.response.status_code in (429, 502, 503):
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "Replicate image service is temporarily unavailable",
                    "failure_type": "UPSTREAM_TRANSIENT",
                    "is_retryable": True,
                    "upstream_status": last_error.response.status_code,
                },
            )
        raise HTTPException(status_code=last_error.response.status_code, detail=last_error.response.text)
    raise HTTPException(
        status_code=last_error_status or 502,
        detail=last_error if isinstance(last_error, dict) else {"error": "All models failed"},
    )


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-frame (nano-banana-2 + fallback chain)
# ---------------------------------------------------------------------------

class GenerateFrameRequest(BaseModel):
    prompt: str
    prompt_sheet_nodes_text: str = ""
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)  # paths to cast/location/prop ref images
    storyboard_image: Optional[str] = None  # explicit storyboard cell path (PRIMARY composition ref)
    frame_id: Optional[str] = ""  # handler: identifies frame for output naming and ledger
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False


@app.post("/internal/generate-frame")
async def generate_frame(req: GenerateFrameRequest):
    """Frame generation via frame handler (nano-banana-2 → nano-banana-pro, 4K, capacity rescue)."""
    output = _resolve_output(req.output_path)
    frame_id = req.frame_id or frame_id_from_frame_image_path(output)

    def _resolve_ref_path(ref: str) -> Path | None:
        p = Path(ref)
        if not p.is_absolute():
            p = PROJECT_DIR / p
        return p if p.exists() else None

    # Separate storyboard cell from generic reference images.
    # Priority: explicit storyboard_image field > auto-detect from reference_images[0]
    # (resolve_ref_images always puts the storyboard cell/composite first).
    storyboard_path: Path | None = None
    remaining_refs: list[str] = list(req.reference_images)

    if req.storyboard_image:
        storyboard_path = _resolve_ref_path(req.storyboard_image)
        if not storyboard_path:
            log("FrameGen", f"WARNING: Storyboard image not found: {req.storyboard_image}")
    elif remaining_refs and "storyboards/" in remaining_refs[0].replace("\\", "/"):
        # Auto-extract: first ref is a storyboard cell/composite
        storyboard_path = _resolve_ref_path(remaining_refs.pop(0))
        if not storyboard_path:
            log("FrameGen", "WARNING: Auto-detected storyboard ref not found on disk")

    ref_paths: list[Path] = []
    for ref in remaining_refs:
        p = _resolve_ref_path(ref)
        if p:
            ref_paths.append(p)
        else:
            log("FrameGen", f"WARNING: Reference image not found: {ref}")

    handler = get_handler(
        "frame",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(FrameInput(
                frame_id=frame_id,
                prompt=req.prompt,
                prompt_sheet_nodes_text=req.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                storyboard_image=storyboard_path,
                output_dir=_current_project_dir(),
                seed=req.seed,
                output_format=req.output_format if req.output_format in ("jpg", "png") else "png",
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
            ))
    finally:
        await handler.close()

    if not result.success:
        emit_event(
            PROJECT_DIR,
            event="frame_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=frame_id,
            handler="frame",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    _publish_handler_output(result.image_path, output, handler="frame", asset_id=frame_id)

    emit_event(
        PROJECT_DIR,
        event="frame_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        handler="frame",
        details={
            "path": str(output),
            "model": result.model_used,
            "downshifted": result.downshifted,
            "reference_count": len(ref_paths) + (1 if storyboard_path else 0),
        },
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "downshifted": result.downshifted,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/edit-image (nano-banana-2 image editing)
# ---------------------------------------------------------------------------

@app.post("/internal/edit-image")
async def edit_image(req: EditImageRequest):
    """Edit an existing image with fallback chain: nano-banana-2 → nano-banana-pro → nano-banana.

    The source image is passed as the primary image_input. The prompt describes
    the desired modification (e.g. "Add heavy sweat streaking through face paint").
    """
    import time as _time
    _t0 = _time.monotonic()

    output = _resolve_output(req.output_path)

    # Resolve and upload the source image
    input_path = Path(req.input_path)
    if not input_path.is_absolute():
        input_path = PROJECT_DIR / input_path
    if not input_path.exists():
        raise HTTPException(status_code=400, detail=f"Source image not found: {input_path}")

    source_uri = await _upload_to_replicate(input_path)

    aspect_map = {
        "landscape_16_9": "16:9", "landscape_4_3": "4:3", "landscape_3_2": "3:2",
        "portrait_9_16": "9:16", "portrait_3_4": "3:4", "portrait_2_3": "2:3",
        "square": "1:1", "square_hd": "1:1",
    }
    aspect_ratio = aspect_map.get(req.size, "16:9")

    pred_input: dict[str, Any] = {
        "prompt": req.prompt,
        "image_input": [source_uri],
        "aspect_ratio": aspect_ratio,
        "resolution": "1K",
        "output_format": req.output_format if req.output_format in ("jpg", "png") else "png",
    }
    if req.seed is not None:
        pred_input["seed"] = req.seed
    if req.image_search:
        pred_input["image_search"] = True
    if req.google_search:
        pred_input["google_search"] = True

    headers = {
        "Authorization": f"Bearer {REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    with activate_run_context(run_id=req.run_id or "", phase=req.phase):
        result = await _generate_with_fallback(
            pred_input, headers, output, req.prompt,
            [], aspect_ratio, _t0,
        )

    grounding = []
    if req.image_search:
        grounding.append("image_search")
    if req.google_search:
        grounding.append("google_search")

    log("EditImage", f"Edited {input_path.name} → {output.name}" + (f" (grounding: {','.join(grounding)})" if grounding else ""))
    result["source"] = str(input_path)
    result["grounding"] = grounding
    return result


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/fresh-generation (nano-banana-2 from scratch)
# ---------------------------------------------------------------------------

@app.post("/internal/fresh-generation")
async def fresh_generation(req: FreshGenerationRequest):
    """Generate a new image with fallback chain: nano-banana-2 → nano-banana-pro → nano-banana.

    Higher quality than p-image for hero assets. Optionally accepts reference
    images for style/subject guidance.
    """
    import time as _time
    _t0 = _time.monotonic()

    output = _resolve_output(req.output_path)

    aspect_map = {
        "landscape_16_9": "16:9", "landscape_4_3": "4:3", "landscape_3_2": "3:2",
        "portrait_9_16": "9:16", "portrait_3_4": "3:4", "portrait_2_3": "2:3",
        "square": "1:1", "square_hd": "1:1",
    }
    aspect_ratio = aspect_map.get(req.size, "16:9")

    pred_input: dict[str, Any] = {
        "prompt": req.prompt,
        "aspect_ratio": aspect_ratio,
        "resolution": "1K",
        "output_format": req.output_format if req.output_format in ("jpg", "png") else "png",
    }
    if req.seed is not None:
        pred_input["seed"] = req.seed
    if req.image_search:
        pred_input["image_search"] = True
    if req.google_search:
        pred_input["google_search"] = True

    # Attach reference images if provided
    if req.reference_images:
        image_input = []
        for ref in req.reference_images:
            ref_path = Path(ref)
            if not ref_path.is_absolute():
                ref_path = PROJECT_DIR / ref_path
            if ref_path.exists():
                data_uri = await _upload_to_replicate(ref_path)
                image_input.append(data_uri)
                log("FreshGen", f"Attached reference: {ref_path.name}")
            else:
                log("FreshGen", f"WARNING: Reference image not found: {ref}")
        if image_input:
            pred_input["image_input"] = image_input

    headers = {
        "Authorization": f"Bearer {REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    with activate_run_context(run_id=req.run_id or "", phase=req.phase):
        result = await _generate_with_fallback(
            pred_input, headers, output, req.prompt,
            req.reference_images, aspect_ratio, _t0,
        )

    grounding = []
    if req.image_search:
        grounding.append("image_search")
    if req.google_search:
        grounding.append("google_search")

    log("FreshGen", f"Generated → {output.name}" + (f" (grounding: {','.join(grounding)})" if grounding else ""))
    result["reference_count"] = len(req.reference_images)
    result["grounding"] = grounding
    return result


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-image-xai
# ---------------------------------------------------------------------------

@app.post("/internal/generate-image-xai")
async def generate_image_xai(req: XAIImageRequest):
    """Standalone xAI image generation/editing handler.

    Text-only requests call xAI /images/generations. Requests with local
    reference images collapse those references into one sheet and call
    /images/edits so this path stays independent from the Replicate
    nano-banana schema.
    """
    output = _resolve_output(req.output_path)
    aspect_ratio = _infer_xai_image_aspect_ratio(
        output,
        size=req.size,
        frame_id=req.frame_id or "",
        asset_id=req.asset_id or "",
    )

    ref_paths: list[Path] = []
    for ref in req.reference_images:
        p = Path(ref)
        if not p.is_absolute():
            p = PROJECT_DIR / p
        if p.exists():
            ref_paths.append(p)
        else:
            log("XAIImage", f"WARNING: Reference image not found: {ref}")

    handler = get_handler(
        "xai_image",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(XAIImageInput(
                prompt=req.prompt,
                output_path=output,
                reference_images=ref_paths,
                aspect_ratio=aspect_ratio,
                resolution=req.resolution,
                output_format=req.output_format if req.output_format in ("jpg", "png") else "png",
                model=req.model,
                frame_id=req.frame_id or "",
                asset_id=req.asset_id or "",
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
                rescue_reason=req.rescue_reason,
            ))
    finally:
        await handler.close()

    if not result.success:
        emit_event(
            PROJECT_DIR,
            event="xai_image_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=req.frame_id or "",
            handler="xai_image",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "XAI_IMAGE_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    emit_event(
        PROJECT_DIR,
        event="xai_image_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=req.frame_id or "",
        handler="xai_image",
        details={
            "path": str(output),
            "model": result.model_used,
            "endpoint": result.endpoint,
            "reference_count": result.reference_count,
            "aspect_ratio": aspect_ratio,
        },
    )
    return {
        "success": True,
        "path": str(output),
        "model": result.model_used,
        "response_id": result.response_id or "",
        "endpoint": result.endpoint,
        "reference_count": result.reference_count,
        "aspect_ratio": aspect_ratio,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-video
# ---------------------------------------------------------------------------

@app.post("/internal/generate-video")
async def generate_video(req: GenerateVideoRequest):
    """Video generation via video_clip handler (xai/grok-imagine-r2v)."""
    output = _resolve_output(req.output_path)
    frame_id = req.frame_id or frame_id_from_frame_video_path(output)

    # Resolve frame image path
    frame_image: Path | None = None
    if req.image_path:
        frame_image = Path(req.image_path)
        if not frame_image.is_absolute():
            frame_image = PROJECT_DIR / frame_image

    if not frame_image or not frame_image.exists():
        raise HTTPException(
            status_code=400,
            detail="image_path is required and must exist for video generation",
        )

    ref_paths: list[Path] = []
    for ref in req.reference_images:
        p = Path(ref)
        if not p.is_absolute():
            p = PROJECT_DIR / p
        if p.exists():
            ref_paths.append(p)

    duration = max(2, min(10, _normalize_video_request_duration(req.duration)))

    handler = get_handler(
        "video_clip",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(VideoClipInput(
                frame_id=frame_id,
                dialogue_text=req.dialogue_text or "",
                motion_prompt=req.prompt,
                frame_image_path=frame_image,
                reference_images=ref_paths,
                prompt_sheet_video_text=req.prompt_sheet_video_text,
                suggested_duration=duration,
                output_dir=_current_project_dir(),
                run_id=req.run_id,
                phase=req.phase,
            ))
    finally:
        await handler.close()

    if not result.success:
        emit_event(
            PROJECT_DIR,
            event="video_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=frame_id,
            handler="video_clip",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        if isinstance(error_detail, dict):
            error_detail = dict(error_detail)
            if result.error:
                error_detail.setdefault("error", result.error)
            if result.model_used:
                error_detail.setdefault("model", result.model_used)
        raise HTTPException(status_code=502, detail=error_detail)

    _publish_handler_output(result.video_path, output, handler="video_clip", asset_id=frame_id)

    emit_event(
        PROJECT_DIR,
        event="video_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        handler="video_clip",
        details={"path": str(output), "model": result.model_used, "duration": result.duration},
    )
    return {
        "success": True,
        "path": str(output),
        "prediction_id": "",
        "model": result.model_used,
        "duration": result.duration or duration,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/extend-video
# ---------------------------------------------------------------------------

@app.post("/internal/extend-video")
async def extend_video(req: ExtendVideoRequest):
    """Extend a generated Grok video clip via Replicate."""
    output = _resolve_output(req.output_path)
    input_video = Path(req.video_path)
    if not input_video.is_absolute():
        input_video = PROJECT_DIR / input_video
    if not input_video.exists():
        raise HTTPException(
            status_code=400,
            detail="video_path is required and must exist for video extension",
        )

    duration = _normalize_video_request_duration(req.duration)

    try:
        video_uri = await _upload_to_replicate(input_video)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to upload video for extension: {exc}") from exc

    pred_input: dict[str, Any] = {
        "video": video_uri,
        "duration": duration,
    }
    if req.prompt.strip():
        pred_input["prompt"] = req.prompt.strip()
    if isinstance(req.extra_params, dict):
        pred_input.update(req.extra_params)

    headers = {
        "Authorization": f"Bearer {REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    with activate_run_context(run_id=req.run_id or "", phase=req.phase):
        try:
            pred_data = await _replicate_predict(
                "xai/grok-imagine-video-extension",
                pred_input,
                headers,
            )
            prediction_id = pred_data.get("id")
            if pred_data.get("status") not in ("succeeded", "failed", "canceled"):
                pred_data = await _poll_replicate_prediction(prediction_id, headers)
        except httpx.HTTPError as exc:
            detail = exc.response.text if getattr(exc, "response", None) is not None else str(exc)
            raise HTTPException(status_code=502, detail=detail) from exc

    if pred_data.get("status") != "succeeded":
        detail = pred_data.get("error") or pred_data
        raise HTTPException(status_code=502, detail=detail)

    out = pred_data.get("output")
    if isinstance(out, list):
        output_url = next((item for item in out if isinstance(item, str)), "")
    else:
        output_url = out if isinstance(out, str) else ""
    if not output_url:
        raise HTTPException(status_code=502, detail="Video extension returned no output URL")

    output.parent.mkdir(parents=True, exist_ok=True)
    await _download_file(output_url, output)

    emit_event(
        PROJECT_DIR,
        event="video_extended",
        run_id=req.run_id or "",
        phase=req.phase,
        handler="video_extension",
        details={
            "path": str(output),
            "model": "xai/grok-imagine-video-extension",
            "duration": duration,
            "source": str(input_video),
        },
    )
    return {
        "success": True,
        "path": str(output),
        "prediction_id": pred_data.get("id", ""),
        "model": "xai/grok-imagine-video-extension",
        "duration": duration,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-location-grid
# ---------------------------------------------------------------------------

class GenerateLocationGridRequest(BaseModel):
    prompt: str
    location_id: str
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    template_type: str = "exterior"  # Preset template key (see location_grid.py)
    media_style: str = ""  # Optional style instructions for prompt
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False


@app.post("/internal/generate-location-grid")
async def generate_location_grid(req: GenerateLocationGridRequest):
    """Location reference grid via location_grid handler (nano-banana-pro, 16:9, 2K, no fallback)."""
    output = _resolve_output(req.output_path)
    if _entity_reference_is_locked(PROJECT_DIR, "location", req.location_id, output):
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "resolution": "",
            "locked_reference": True,
        }

    handler = get_handler(
        "location_grid",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    temp_output_dir = _temp_handler_output_dir(PROJECT_DIR, "location", req.location_id)
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(LocationGridInput(
                location_id=req.location_id,
                prompt=req.prompt,
                template_type=req.template_type,
                media_style=req.media_style,
                output_dir=temp_output_dir,
                seed=req.seed,
                output_format=req.output_format,
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
            ))
    finally:
        await handler.close()

    if not result.success:
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        emit_event(
            PROJECT_DIR,
            event="location_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            asset_id=req.location_id,
            handler="location_grid",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    if _entity_reference_is_locked(PROJECT_DIR, "location", req.location_id, output):
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "resolution": "",
            "locked_reference": True,
        }

    _publish_handler_output(result.image_path, output, handler="location_grid", asset_id=req.location_id)
    shutil.rmtree(temp_output_dir, ignore_errors=True)

    emit_event(
        PROJECT_DIR,
        event="location_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        asset_id=req.location_id,
        handler="location_grid",
        details={"path": str(output), "model": result.model_used, "resolution": result.resolution},
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "resolution": result.resolution,
    }


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/generate-storyboard
# ---------------------------------------------------------------------------

class GenerateStoryboardRequest(BaseModel):
    prompt: str
    prompt_sheet_nodes_text: str = ""
    grid_id: str
    layout: str = "2x2"
    output_path: str
    reference_images: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    seed: Optional[int] = None
    output_format: str = "png"
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False


@app.post("/internal/generate-storyboard")
async def generate_storyboard(req: GenerateStoryboardRequest):
    """Storyboard composite via storyboard handler (nano-banana-2 → pro, cell extraction)."""
    output = _resolve_output(req.output_path)

    # Resolve reference image paths
    ref_paths: list[Path] = []
    for ref in req.reference_images:
        p = Path(ref)
        if not p.is_absolute():
            p = PROJECT_DIR / p
        if p.exists():
            ref_paths.append(p)

    handler = get_handler(
        "storyboard",
        replicate_token=REPLICATE_API_TOKEN,
        xai_key=XAI_API_KEY,
        http_client=http_client,
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase):
            result = await handler.generate(StoryboardInput(
                grid_id=req.grid_id,
                prompt=req.prompt,
                prompt_sheet_nodes_text=req.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                layout=req.layout,
                frame_ids=req.frame_ids,
                output_dir=_current_project_dir(),
                seed=req.seed,
                output_format=req.output_format,
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
            ))
    finally:
        await handler.close()

    if not result.success:
        emit_event(
            PROJECT_DIR,
            event="storyboard_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            asset_id=req.grid_id,
            handler="storyboard",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    _publish_handler_output(result.composite_path, output, handler="storyboard", asset_id=req.grid_id)

    emit_event(
        PROJECT_DIR,
        event="storyboard_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        asset_id=req.grid_id,
        handler="storyboard",
        details={
            "composite_path": str(output),
            "cell_count": len(result.cell_paths),
            "model": result.model_used,
        },
    )
    return {
        "success": True,
        "composite_path": str(output),
        "cell_paths": [str(p) for p in result.cell_paths],
        "grid_id": result.grid_id,
        "model": result.model_used,
        "resolution": result.resolution,
    }


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Batch Generation Endpoints
#  Semaphore-capped at 10 concurrent. Individual failures are graceful.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class BatchGenerateImageRequest(BaseModel):
    items: list[GenerateImageRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateFrameRequest(BaseModel):
    items: list[GenerateFrameRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateVideoRequest(BaseModel):
    items: list[GenerateVideoRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateLocationGridRequest(BaseModel):
    items: list[GenerateLocationGridRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateStoryboardRequest(BaseModel):
    items: list[GenerateStoryboardRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


@app.post("/internal/batch-generate-image")
async def batch_generate_image(req: BatchGenerateImageRequest):
    """Batch cast image generation — up to 10 concurrent. Graceful per-item failures."""
    handler = get_handler(
        "cast_image", replicate_token=REPLICATE_API_TOKEN, http_client=http_client,
    )
    try:
        inputs = []
        for item in req.items:
            output = _resolve_output(item.output_path)
            cast_id = item.cast_id or cast_id_from_composite_path(output)
            inputs.append(CastImageInput(
                cast_id=cast_id,
                prompt=item.prompt,
                media_style=item.media_style or "",
                output_dir=_current_project_dir(),
                seed=item.seed,
            ))
        batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = _resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if _publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="cast_image",
                asset_id=item.cast_id or cast_id_from_composite_path(output),
            ):
                entry["model"] = result.model_used
                entry["upscaled"] = getattr(result, "upscaled", False)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return _batch_response(results)


@app.post("/internal/batch-generate-frame")
async def batch_generate_frame(req: BatchGenerateFrameRequest):
    """Batch frame generation — up to 10 concurrent. Graceful per-item failures."""
    handler = get_handler(
        "frame", replicate_token=REPLICATE_API_TOKEN, http_client=http_client,
    )
    try:
        def _resolve_batch_ref(ref: str) -> Path | None:
            p = Path(ref)
            if not p.is_absolute():
                p = PROJECT_DIR / p
            return p if p.exists() else None

        inputs = []
        for item in req.items:
            output = _resolve_output(item.output_path)
            frame_id = item.frame_id or frame_id_from_frame_image_path(output)

            # Separate storyboard from generic refs (mirrors single-frame logic)
            item_storyboard: Path | None = None
            remaining: list[str] = list(item.reference_images)
            if item.storyboard_image:
                item_storyboard = _resolve_batch_ref(item.storyboard_image)
            elif remaining and "storyboards/" in remaining[0].replace("\\", "/"):
                item_storyboard = _resolve_batch_ref(remaining.pop(0))

            ref_paths: list[Path] = [p for ref in remaining if (p := _resolve_batch_ref(ref))]
            inputs.append(FrameInput(
                frame_id=frame_id,
                prompt=item.prompt,
                prompt_sheet_nodes_text=item.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                storyboard_image=item_storyboard,
                output_dir=_current_project_dir(),
                seed=item.seed,
                output_format=item.output_format if item.output_format in ("jpg", "png") else "png",
                run_id=item.run_id,
                phase=item.phase,
            ))
        batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = _resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if _publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="frame",
                asset_id=item.frame_id or frame_id_from_frame_image_path(output),
            ):
                entry["model"] = result.model_used
                entry["downshifted"] = getattr(result, "downshifted", False)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return _batch_response(results)


@app.post("/internal/batch-generate-video")
async def batch_generate_video(req: BatchGenerateVideoRequest):
    """Batch video clip generation — up to 10 concurrent. Graceful per-item failures."""
    handler = get_handler(
        "video_clip", replicate_token=REPLICATE_API_TOKEN, http_client=http_client,
    )
    try:
        inputs = []
        for item in req.items:
            output = _resolve_output(item.output_path)
            frame_id = item.frame_id or frame_id_from_frame_video_path(output)
            frame_image: Path | None = None
            if item.image_path:
                frame_image = Path(item.image_path)
                if not frame_image.is_absolute():
                    frame_image = PROJECT_DIR / frame_image
            ref_paths: list[Path] = []
            for ref in item.reference_images:
                p = Path(ref)
                if not p.is_absolute():
                    p = PROJECT_DIR / p
                if p.exists():
                    ref_paths.append(p)
            duration = _normalize_video_request_duration(item.duration)
            inputs.append(VideoClipInput(
                frame_id=frame_id,
                dialogue_text=item.dialogue_text or "",
                motion_prompt=item.prompt,
                frame_image_path=frame_image,
                reference_images=ref_paths,
                prompt_sheet_video_text=item.prompt_sheet_video_text,
                suggested_duration=duration,
                output_dir=_current_project_dir(),
                run_id=item.run_id,
                phase=item.phase,
            ))
        batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = _resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if _publish_batch_handler_output(
                entry,
                result.video_path,
                output,
                handler="video_clip",
                asset_id=item.frame_id or frame_id_from_frame_video_path(output),
            ):
                entry["model"] = result.model_used
                entry["duration"] = getattr(result, "duration", 0)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return _batch_response(results)


@app.post("/internal/batch-generate-location-grid")
async def batch_generate_location_grid(req: BatchGenerateLocationGridRequest):
    """Batch location grid generation — up to 10 concurrent. Graceful per-item failures."""
    handler = get_handler(
        "location_grid", replicate_token=REPLICATE_API_TOKEN, http_client=http_client,
    )
    try:
        inputs = []
        for item in req.items:
            inputs.append(LocationGridInput(
                location_id=item.location_id,
                prompt=item.prompt,
                template_type=item.template_type,
                media_style=item.media_style,
                output_dir=_current_project_dir(),
                seed=item.seed,
                output_format=item.output_format,
                run_id=item.run_id,
                phase=item.phase,
            ))
        batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = _resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if _publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="location_grid",
                asset_id=item.location_id,
            ):
                entry["model"] = result.model_used
                entry["resolution"] = getattr(result, "resolution", "")
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return _batch_response(results)


@app.post("/internal/batch-generate-storyboard")
async def batch_generate_storyboard(req: BatchGenerateStoryboardRequest):
    """Batch storyboard generation — up to 10 concurrent. Graceful per-item failures."""
    handler = get_handler(
        "storyboard", replicate_token=REPLICATE_API_TOKEN, http_client=http_client,
    )
    try:
        inputs = []
        for item in req.items:
            ref_paths: list[Path] = []
            for ref in item.reference_images:
                p = Path(ref)
                if not p.is_absolute():
                    p = PROJECT_DIR / p
                if p.exists():
                    ref_paths.append(p)
            inputs.append(StoryboardInput(
                grid_id=item.grid_id,
                prompt=item.prompt,
                prompt_sheet_nodes_text=item.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                layout=item.layout,
                frame_ids=item.frame_ids,
                output_dir=_current_project_dir(),
                seed=item.seed,
                output_format=item.output_format,
                run_id=item.run_id,
                phase=item.phase,
            ))
        batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = _resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "composite_path": str(output)}
        if result.success:
            if _publish_batch_handler_output(
                entry,
                result.composite_path,
                output,
                handler="storyboard",
                asset_id=item.grid_id,
            ):
                entry["cell_paths"] = [str(p) for p in getattr(result, "cell_paths", [])]
                entry["grid_id"] = getattr(result, "grid_id", "")
                entry["model"] = result.model_used
                entry["resolution"] = getattr(result, "resolution", "")
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return _batch_response(results)


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/upload-to-replicate
# ---------------------------------------------------------------------------

@app.post("/internal/upload-to-replicate")
async def api_upload_to_replicate(req: UploadToReplicateRequest):
    file_path = Path(req.file_path)
    if not file_path.is_absolute():
        file_path = PROJECT_DIR / file_path
    url = await _upload_to_replicate(file_path)
    return {"url": url}


# ---------------------------------------------------------------------------
# Layer 1: POST /internal/refine-video-prompts
# ---------------------------------------------------------------------------

class RefineVideoPromptsRequest(BaseModel):
    frame_ids: Optional[list[str]] = None  # None = all frames
    concurrency: int = 3


@app.post("/internal/refine-video-prompts")
async def api_refine_video_prompts(req: RefineVideoPromptsRequest):
    """Run Grok vision refinement on video prompts.

    Reads each video prompt JSON, sends the frame image + graph prompt
    to grok-2-vision, and writes back a refined prompt grounded in what
    the frame actually shows.
    """
    from graph.frame_prompt_refiner import refine_video_prompt, refine_all_video_prompts

    if req.frame_ids:
        # Refine specific frames
        import json as _json
        prompt_dir = PROJECT_DIR / "video" / "prompts"
        results = {"refined": 0, "skipped": 0, "failed": 0}
        for fid in req.frame_ids:
            jp = prompt_dir / f"{fid}_video.json"
            if not jp.exists():
                results["skipped"] += 1
                continue
            data = _json.loads(jp.read_text(encoding="utf-8"))
            if data.get("refined_by") == "grok-vision":
                results["skipped"] += 1
                continue
            refined = await refine_video_prompt(data, PROJECT_DIR)
            jp.write_text(
                _json.dumps(refined, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            if refined.get("refined_by") == "grok-vision":
                results["refined"] += 1
            elif "failed" in refined.get("refined_by", ""):
                results["failed"] += 1
            else:
                results["skipped"] += 1
        return results
    else:
        return await refine_all_video_prompts(
            PROJECT_DIR, concurrency=req.concurrency
        )


# ---------------------------------------------------------------------------
# Internal helpers: Replicate prediction error reporting
# ---------------------------------------------------------------------------

# Known Replicate error codes and their meanings
_REPLICATE_ERROR_CODES = {
    "E005": "NSFW/safety filter triggered — the prompt or generated output was flagged as sensitive content",
    "E004": "Model timeout — prediction took too long",
    "E003": "Service unavailable or model at capacity — retry later",
    "PA": "Prediction interrupted before execution — retry later",
}


def _extract_replicate_error_code(error_msg: str) -> str:
    """Extract Replicate's symbolic error code from an error message."""
    error_msg = error_msg or ""
    import re as _re

    code_match = _re.search(r"\((E\d+)\)", error_msg)
    if code_match:
        return code_match.group(1)

    pa_match = _re.search(r"\(code:\s*([A-Z]+)\)", error_msg)
    if pa_match:
        return pa_match.group(1)

    return "UNKNOWN"


def _classify_replicate_error(error_msg: str, logs: str) -> dict:
    """Parse Replicate error message and logs to classify the failure type."""
    error_msg = error_msg or ""
    logs = logs or ""
    error_code = _extract_replicate_error_code(error_msg)

    # Detect specific failure types
    is_safety = ("NSFW" in logs or "flagged as sensitive" in error_msg or error_code == "E005"
                 or "Content Blocked" in error_msg or "IMAGE_SAFETY" in error_msg
                 or "blockReason" in error_msg)
    is_timeout = "timeout" in error_msg.lower() or error_code == "E004"
    is_capacity = ("high demand" in error_msg.lower() or "at capacity" in error_msg.lower()
                   or error_code in {"E003", "PA"})
    is_retryable_transient = ("please retry" in error_msg.lower() or is_capacity)

    if is_safety:
        failure_type = "SAFETY_FILTER"
    elif is_timeout:
        failure_type = "TIMEOUT"
    elif is_retryable_transient:
        failure_type = "UPSTREAM_TRANSIENT"
    else:
        failure_type = "MODEL_ERROR"

    # Build trigger words list for safety failures
    trigger_hints = []
    if is_safety:
        # Common words that trigger safety filters in military/action contexts
        trigger_hints = [
            "Avoid: blood, wound, gunshot, gore, corpse, dead body, kill",
            "Avoid: weapon aimed at camera, violence in progress",
            "Rephrase: 'injured soldier' → 'battle-worn soldier with torn uniform'",
            "Rephrase: 'gunshot wound' → 'damaged combat gear'",
            "Rephrase: 'blood' → 'dirt and grime'",
            "Tip: Focus on emotion and atmosphere rather than explicit injury",
            "Tip: Use 'war photography' or 'documentary style' framing",
        ]

    return {
        "failure_type": failure_type,
        "error_code": error_code,
        "description": _REPLICATE_ERROR_CODES.get(error_code, error_msg),
        "is_retryable": is_safety or is_retryable_transient,
        "rephrase_hints": trigger_hints,
    }


def _is_retryable_prediction_failure(error_detail: dict, error_msg: str) -> bool:
    """Return True when Replicate explicitly indicates the prediction should be retried."""
    return bool(error_detail.get("is_retryable")) or "please retry" in (error_msg or "").lower()


def _can_use_pro_capacity_rescue(model: str, pred_input: dict[str, Any], error_detail: dict) -> bool:
    """Use Replicate Pro's fallback model path only for transient 4K failures."""
    return (
        model == "google/nano-banana-pro"
        and pred_input.get("resolution") == "4K"
        and error_detail.get("failure_type") == "UPSTREAM_TRANSIENT"
    )


def _build_pro_capacity_rescue_input(pred_input: dict[str, Any]) -> dict[str, Any]:
    """Downshift a 1K Pro request so Replicate can use its fallback capacity path.

    Historically rescued 4K → 2K. Now generations start at 1K already
    (RESOLUTION_SPECS) so the rescue stays at 1K and just toggles the
    `allow_fallback_model` + permissive safety flag for the bytedance/seedream-5
    rescue path.
    """
    rescue = dict(pred_input)
    rescue["resolution"] = "1K"
    rescue["allow_fallback_model"] = True
    rescue.setdefault("safety_filter_level", "block_only_high")
    return rescue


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
    """Write a composition ledger entry for every frame generation attempt.

    Creates two outputs:
    1. Individual prompt file: frames/composed/prompts/{frameId}_prompt.txt
    2. Append to ledger JSONL: logs/production_coordinator/composition_ledger.jsonl
    """
    out_p = Path(output_path)
    frame_id = out_p.stem.replace("_gen", "").split("_v")[0]  # f_001_gen.png → f_001
    timestamp = datetime.now().isoformat()

    # --- Individual prompt file ---
    prompts_dir = out_p.parent / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    prompt_file = prompts_dir / f"{out_p.stem}_prompt.txt"
    try:
        prompt_file.write_text(prompt, encoding="utf-8")
    except Exception as exc:
        log("CompositionLedger", f"Failed to write prompt file: {exc}")

    # --- Ledger JSONL entry ---
    ledger_dir = PROJECT_DIR / "logs" / "production_coordinator"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = ledger_dir / "composition_ledger.jsonl"

    # Shorten ref image paths for readability
    short_refs = [Path(r).name for r in reference_images]

    entry = {
        "timestamp": timestamp,
        "run_id": current_run_id() or None,
        "phase": current_phase() or None,
        "frame_id": frame_id,
        "output_path": output_path,
        "model": model,
        "prediction_id": prediction_id,
        "success": success,
        "prompt": prompt,
        "prompt_length": len(prompt),
        "prompt_language": "zh" if any("\u4e00" <= c <= "\u9fff" for c in prompt[:50]) else "en",
        "reference_images": short_refs,
        "ref_count": len(short_refs),
        "aspect_ratio": aspect_ratio,
        "seed": seed,
    }
    if error:
        entry["error"] = error
    if duration_ms is not None:
        entry["duration_ms"] = duration_ms

    try:
        with open(ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log("CompositionLedger", f"{'✓' if success else '✗'} {frame_id} [{model.split('/')[-1]}] refs={len(short_refs)} lang={entry['prompt_language']}")
    except Exception as exc:
        log("CompositionLedger", f"Failed to write ledger: {exc}")


def _build_prediction_error(pred_data: dict, original_prompt: str) -> dict:
    """Build a structured error response from a failed Replicate prediction."""
    error_msg = pred_data.get("error", "Unknown error")
    logs = pred_data.get("logs", "")
    prediction_id = pred_data.get("id", "")
    model = pred_data.get("model", "")

    classification = _classify_replicate_error(error_msg, logs)

    # Write failure report to project dispatch for agent visibility
    report = {
        "run_id": current_run_id() or None,
        "phase": current_phase() or None,
        "prediction_id": prediction_id,
        "model": model,
        "original_prompt": original_prompt,
        "error": error_msg,
        "failure_type": classification["failure_type"],
        "error_code": classification["error_code"],
        "is_retryable": classification["is_retryable"],
        "rephrase_hints": classification["rephrase_hints"],
        "timestamp": datetime.now().isoformat(),
    }

    # Write to project failures log
    failures_dir = PROJECT_DIR / "logs" / "prediction_failures"
    failures_dir.mkdir(parents=True, exist_ok=True)
    failure_path = failures_dir / f"{prediction_id or 'unknown'}.json"
    try:
        failure_path.write_text(json.dumps(report, indent=2))
        log("PredictionError", f"{classification['failure_type']} → {failure_path.name}")
        emit_event(
            PROJECT_DIR,
            event="prediction_failure",
            level="ERROR",
            run_id=report.get("run_id") or "",
            phase=report.get("phase") or "",
            handler=model,
            details={
                "prediction_id": prediction_id,
                "failure_type": classification["failure_type"],
                "error_code": classification["error_code"],
                "failure_path": str(failure_path),
            },
        )
    except Exception as exc:
        log("PredictionError", f"Failed to write failure report: {exc}")

    return report


# ---------------------------------------------------------------------------
# Internal helpers: Replicate API
# ---------------------------------------------------------------------------

@_gateway_retry
async def _replicate_predict(model: str, pred_input: dict, headers: dict) -> dict:
    """Create a Replicate prediction with retry on 429/500/503."""
    logger = logging.getLogger("Replicate")
    log_event(
        logger,
        logging.DEBUG,
        "replicate_prediction_create",
        model=model,
        input_keys=sorted(str(key) for key in pred_input.keys()),
        **_replicate_trace_fields(headers),
    )
    try:
        resp = await http_client.post(
            f"https://api.replicate.com/v1/models/{model}/predictions",
            json={"input": pred_input},
            headers=headers,
        )
        if resp.status_code in (429, 500, 503):
            resp.raise_for_status()
        elif resp.status_code >= 400:
            resp.raise_for_status()
        payload = resp.json()
        log_event(
            logger,
            logging.INFO,
            "replicate_prediction_created",
            model=model,
            prediction_id=str(payload.get("id") or ""),
            status=str(payload.get("status") or ""),
            **_replicate_trace_fields(headers),
        )
        return payload
    except Exception as exc:
        response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
        log_exception(
            logger,
            "replicate_prediction_create_failed",
            exc,
            model=model,
            input_keys=sorted(str(key) for key in pred_input.keys()),
            status_code=response.status_code if response is not None else None,
            response_preview=_tail_text(response.text if response is not None else ""),
            **_replicate_trace_fields(headers),
        )
        raise


async def _upload_to_replicate(file_path: Path) -> str:
    """Convert a local file to a data URI for Replicate prediction inputs.

    Replicate's files API returns metadata URLs that models cannot fetch directly.
    Data URIs work reliably across all Replicate-hosted models.
    """
    if not file_path.exists():
        raise HTTPException(status_code=400, detail=f"File not found: {file_path}")

    logger = logging.getLogger("Replicate")
    try:
        mime_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        file_bytes = file_path.read_bytes()
        size_mb = len(file_bytes) / (1024 * 1024)
        log_event(
            logger,
            logging.DEBUG,
            "replicate_upload_prepare",
            file_path=str(file_path),
            file_name=file_path.name,
            mime_type=mime_type,
            size_bytes=len(file_bytes),
            size_mb=round(size_mb, 3),
        )
        if size_mb > 10:
            log("Upload", f"WARNING: Large file ({size_mb:.1f} MB) being sent as data URI: {file_path.name}")
        b64 = base64.b64encode(file_bytes).decode()
        return f"data:{mime_type};base64,{b64}"
    except Exception as exc:
        log_exception_with_context(
            "Replicate",
            "replicate_upload_prepare_failed",
            exc,
            file_path=str(file_path),
            file_name=file_path.name,
        )
        raise


async def _poll_replicate_prediction(prediction_id: str, headers: dict) -> dict:
    """Poll a Replicate prediction until terminal state."""
    url = f"https://api.replicate.com/v1/predictions/{prediction_id}"
    logger = logging.getLogger("Replicate")
    for attempt in range(1, 121):  # up to 10 minutes
        await asyncio.sleep(5)
        try:
            resp = await http_client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
            log_exception(
                logger,
                "replicate_prediction_poll_failed",
                exc,
                prediction_id=prediction_id,
                attempt=attempt,
                status_code=response.status_code if response is not None else None,
                response_preview=_tail_text(response.text if response is not None else ""),
                **_replicate_trace_fields(headers),
            )
            raise
        status = data.get("status")
        log_event(
            logger,
            logging.INFO,
            "replicate_prediction_status",
            prediction_id=prediction_id,
            status=status,
            attempt=attempt,
            **_replicate_trace_fields(headers),
        )
        if status in ("succeeded", "failed", "canceled"):
            return data
    return {"status": "timeout", "error": "Polling timed out after 10 minutes"}


# ---------------------------------------------------------------------------
# Internal helpers: File download
# ---------------------------------------------------------------------------

async def _download_file(url: str, output: Path) -> None:
    """Download a URL to a local path using atomic write."""
    tmp = output.with_suffix(output.suffix + ".tmp")
    async with http_client.stream("GET", url) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            async for chunk in resp.aiter_bytes(8192):
                f.write(chunk)
    os.replace(tmp, output)
    log("Download", f"Saved {output}")


# ---------------------------------------------------------------------------
# Static web hosting
# ---------------------------------------------------------------------------

if WEB_DIST_DIR.exists():
    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    @app.get("/", include_in_schema=False)
    async def serve_root_index():
        return FileResponse(WEB_DIST_DIR / "index.html")


    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_web_app(full_path: str):
        normalized = str(full_path or "").lstrip("/")
        if (
            normalized.startswith(("api/", "internal/", "ws/", "health"))
            or normalized == "health"
        ):
            raise HTTPException(status_code=404, detail="Route not found")
        candidate = (WEB_DIST_DIR / normalized).resolve()
        if str(candidate).startswith(str(WEB_DIST_DIR)) and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(WEB_DIST_DIR / "index.html")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("SW_PORT", "8000")))
