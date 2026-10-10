from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import uvicorn

# Load .env / .env.local BEFORE importing any local module that reads env vars
# at module scope (media_mirror reads SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY
# at import time to decide is_available()). On Railway these are preset in the
# shell, but locally they only materialize after load_dotenv runs.
#
# Guard with MORPHEUSWIRE_DOTENV_LOADED so subprocesses (runtime sidecars,
# pipeline/orchestrator.py workers) inherit the parent's env verbatim instead of
# re-overriding values the parent deliberately mutated per-call (e.g.
# MORPHEUSWIRE_PROJECTS_ROOT pointing at the per-owner project subtree).
from dotenv import load_dotenv
_APP_DIR_FOR_ENV = Path(__file__).resolve().parents[1]
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(_APP_DIR_FOR_ENV / ".env")
    # Explicit process configuration must remain authoritative.  Overriding it
    # here can silently point the gateway at a different projects root than the
    # worker, making healthy jobs appear stalled after a restart.
    load_dotenv(_APP_DIR_FOR_ENV / ".env.local", override=False)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

# The legacy MORPHEUSWIRE_* env-var compat layer (core/env_compat.py) was
# retired in C.1 step 5. All readers now reference canonical MORPHEUSWIRE_*
# names directly; the Railway dev env was scrubbed of legacy keys in step 4.

import media.mirror as media_mirror
from access.tiers import (
    ROLE_PERMISSIONS,
    ROLE_PRIORITY,
    build_locked_viewer,
    build_self_serve_viewer,
    is_grant_active,
    parse_datetime,
    resolve_viewer_capabilities,
)
from alpha_gating.routes import access as _alpha_access_routes
from alpha_gating.routes import feedback as _alpha_feedback_routes
from fastapi import FastAPI, HTTPException, Request, WebSocket
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from core.request_metrics import (
    begin_request_metrics,
    current_request_metrics,
    end_request_metrics,
)
from core.correlation import (
    bind_correlation_id,
    current_correlation_id,
    install_correlation_log_filter,
    new_correlation_id,
    reset_correlation_id,
)
from pipeline import project_cover as _project_cover
from persistence import (
    get_assets_persistence,
    get_pipeline_events_persistence,
    get_pipeline_jobs_persistence,
    get_projects_persistence,
)
from persistence.pipeline_events import MORPHEUSWIRE_PIPELINE_EVENTS_TABLE
from persistence.pipeline_jobs import (
    MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
    service_build_revision,
)
from core.logging import configure_logging, log_event
from core.economy_orders import reconcile_stale_payment_orders
from core.project_paths import (
    default_projects_root,
    project_template_root,
    resolve_owner_user_id,
)
from core.telemetry import generate_run_id
from persistence.runtime import install_pipeline_event_sink
from web.workspace_api import (
    phase_completion_state,
)
from web import auth_middleware as _auth_middleware
from web import gateway_project_summary as _gateway_project_summary
from web import project_share_links as _project_share_links
from web import proxy as _gateway_proxy
from web import ws as _gateway_ws
from web.gateway_write_leases import (
    WriteLeaseState,
    active_write_lease as _active_write_lease,
    implicit_session_id as _implicit_session_id,
    runtime_mutation_request as _runtime_mutation_request,
    runtime_workspace_request as _runtime_workspace_request,
    session_id_from_request,
    upsert_write_lease as _upsert_write_lease,
    write_lease_headers as _write_lease_headers,
    write_lease_payload as _write_lease_payload,
    writer_lease_conflict_response as _writer_lease_conflict_response,
)
from web.routes import gateway_auth as _gateway_auth
from web.routes import gateway_privacy as _gateway_privacy
from web.routes import gateway_bridge_covers as _gateway_bridge_covers
from web.routes import gateway_bridge_jobs as _gateway_bridge_jobs
from web.routes import gateway_bridge_leases as _gateway_bridge_leases
from web.routes import gateway_bridge_media as _gateway_bridge_media
from web.routes import gateway_bridge_projects as _gateway_bridge_projects
from web.routes import gateway_bridge_state as _gateway_bridge_state
from web.routes import gateway_diagnostics as _gateway_diagnostics
from web.routes import gateway_health as _gateway_health
from web.routes import gateway_profile as _gateway_profile
from web.routes import gateway_public as _gateway_public
from web.routes import gateway_share_links as _gateway_share_links
from web.routes import gateway_static as _gateway_static

# Pillar 2.2B — application-level webhook alert dispatcher. All imports
# from core.alerts are safe even when MORPHEUSWIRE_ALERTS_WEBHOOK_URL is
# unset; dispatch_alert() no-ops silently in that case.
from core.alerts import (
    dispatch_alert,
    register_circuit_breaker_alerts,
    stalled_sweep_interval_seconds,
    stalled_threshold_minutes,
)


APP_DIR = _APP_DIR_FOR_ENV
# .env / .env.local are already loaded above — before `import media_mirror`
# so that module-level env reads (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
# see the real values on local dev.
LOGGER = configure_logging("morpheuswire-gateway")

USER_PROJECT_APPROVAL_COLUMNS = {
    "skeletonApprovedAt": "skeleton_approved_at",
    "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at",
    "scriptApprovedAt": "script_approved_at",
    "timelineApprovedAt": "timeline_approved_at",
    "videoApprovedAt": "video_approved_at",
}
USER_PROJECT_SELECT_COLUMNS = (
    "id,ulid,owner_user_id,owner_email,name,metadata_revision,description,status,progress,concept,"
    "manifest_summary,cover_image_url,storage_prefix,current_gate,skeleton_approved_at,"
    "pre_assets_approved_at,references_approved_at,script_approved_at,timeline_approved_at,"
    "video_approved_at,created_at,updated_at,last_opened_at"
)


# Status stamped by supabase/migrations/20260903090000_archive_v5_projects.sql
# on projects the retired v5 engine authored. Hidden from lists, 410 on open.
ARCHIVED_V5_STATUS = "archived_v5"


class _Unset:
    pass


_UNSET = _Unset()


def _env_truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def sidecar_launch_command(port: int) -> list[str]:
    return [
        sys.executable,
        "-m",
        "uvicorn",
        SIDECAR_APP_MODULE,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]


# Pillar 3.1 — Server-owned trace context. Configure OpenTelemetry FIRST so
# the CorrelationLogFilter installed below can stamp trace_id/span_id from
# the active span on every record. configure_otel() is idempotent and
# tolerates missing OTel packages (logs a warning, returns False), which
# keeps local dev / minimal-deps containers booting.
try:
    from observability.otel_setup import configure_otel as _configure_otel
    _service_version = (
        os.getenv("MORPHEUSWIRE_BUILD_REVISION")
        or os.getenv("RAILWAY_GIT_COMMIT_SHA")
        or os.getenv("MORPHEUSWIRE_GATEWAY_VERSION")
        or os.getenv("RAILWAY_DEPLOYMENT_ID")
        or "dev"
    )
    _configure_otel("morpheuswire-gateway", _service_version)
except Exception as _otel_exc:  # pragma: no cover - defensive boot guard
    logging.getLogger("gateway").warning(
        "otel_configure_failed error=%s", _otel_exc
    )

# Pillar 1.3 — Cross-service correlation tracing. Stamp every stdout record
# with [cid=<uuid>] whenever a request has bound a correlation_id via the
# correlation_middleware below. Same ID threads browser -> gateway -> sidecar
# -> worker so `grep <id> <railway_log>` is a one-step operator drill. See
# docs/01-architecture/Observability.md section 1.3.
install_correlation_log_filter(logging.getLogger())
DEFAULT_PROJECTS_ROOT = default_projects_root()
PROJECTS_ROOT = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", str(DEFAULT_PROJECTS_ROOT))).resolve()
# project_template_root ignores a missing/stale MORPHEUSWIRE_TEMPLATE_ROOT and
# uses the scaffold shipped with this checkout (pipeline/project_template).
TEMPLATE_ROOT = project_template_root(APP_DIR)
FRONTEND_DIST = APP_DIR / "apps" / "morpheus-studio" / "dist"
SIDECAR_APP_MODULE = os.getenv("MORPHEUSWIRE_SIDECAR_APP_MODULE", "web.sidecar:app")
CREATE_PROJECT_SCRIPT = APP_DIR / "scripts" / "create_project.py"
SKILLS_DIR = APP_DIR / "pipeline" / "agent" / "skills"
SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL") or "info@morpheuswire.io"
SUPER_ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.getenv("SUPER_ADMIN_EMAILS", "").split(",")
    if email.strip()
}
HOP_BY_HOP_HEADERS = {
    "connection",
    "content-length",
    "host",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
HTTP_CLIENT_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=15.0)
HTTP_CLIENT_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=20)
SUPABASE_HTTP_CLIENT_LIMITS = httpx.Limits(max_connections=40, max_keepalive_connections=20)
# Large projects can exceed the `websockets` client default 1 MiB frame size
# when the sidecar emits a full workspace snapshot. Keep the gateway-side
# proxy bounded but high enough for active production projects.
RUNTIME_WS_MAX_SIZE_BYTES = int(os.getenv("RUNTIME_WS_MAX_SIZE_BYTES", str(16 * 1024 * 1024)))
http_client: httpx.AsyncClient | None = None
supabase_http_client: httpx.AsyncClient | None = None


def _parse_allowed_origins() -> list[str]:
    raw = str(os.getenv("MORPHEUSWIRE_ALLOWED_ORIGINS") or "").strip()
    if not raw:
        # The 2026-05-26 SCREENWIRE_*→MORPHEUSWIRE_* callsite migration
        # (8d07a2f3) dropped the old name without a fallback, so deployments
        # whose env still carries SCREENWIRE_ALLOWED_ORIGINS silently fell
        # back to the defaults below and 400'd preflights from their own
        # origin (observed live on web-dev-7e7d 2026-07-16).
        raw = str(os.getenv("SCREENWIRE_ALLOWED_ORIGINS") or "").strip()
        if raw:
            logging.getLogger("morpheuswire-gateway").warning(
                "SCREENWIRE_ALLOWED_ORIGINS is deprecated; rename it to MORPHEUSWIRE_ALLOWED_ORIGINS"
            )
    if raw:
        # Trailing slashes never appear in the browser Origin header, so a
        # configured "https://foo.example/" would otherwise silently fail to
        # match. Normalize and de-duplicate while preserving order.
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
            "https://app.morpheuswire.io",
            "https://web-production-8fa2c.up.railway.app",
        ]
    # A deployment must always accept its own public origin; Railway injects
    # RAILWAY_PUBLIC_DOMAIN for every service with a public domain.
    public_domain = str(os.getenv("RAILWAY_PUBLIC_DOMAIN") or "").strip().rstrip("/")
    if public_domain:
        self_origin = f"https://{public_domain.removeprefix('https://').removeprefix('http://')}"
        if self_origin not in origins:
            origins.append(self_origin)
    return origins


ALLOWED_ORIGINS = _parse_allowed_origins()
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS


def gateway_log(level: int, event: str, /, **fields: Any) -> None:
    log_event(LOGGER, level, event, **fields)


# Bodies at or above this size are decoded in a worker thread. The owner's
# `user_projects` page carries manifest_summary and concept JSON per row, and
# admin routes pull whole tables through the same helper; decoding those on
# the loop is the same stall class #634 removed from the persistence client
# (2026-09-04 audit, S-9).
_REST_DECODE_OFF_LOOP_BYTES = 128 * 1024


async def _decode_json_off_loop(response: httpx.Response) -> Any:
    if len(response.content) >= _REST_DECODE_OFF_LOOP_BYTES:
        return await asyncio.to_thread(response.json)
    return response.json()


# Explicit opt-in for booting the gateway with no Supabase project attached.
# Meant for offline harnesses only: the CI package-smoke walkthrough boots the
# real gateway on a runner that has no secrets, and the frozen Story Atom
# fixture it serves never touches auth, persistence, or providers. Nothing is
# fabricated when this is set — ``auth_enabled()`` stays False, so every
# Supabase-backed route keeps answering 503 ``auth_not_configured`` and
# ``/healthz`` keeps reporting ``supabaseConfigured: false``.
ALLOW_UNCONFIGURED_SUPABASE_ENV = "MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE"


def allow_unconfigured_supabase() -> bool:
    if os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1":
        return True
    return os.getenv(ALLOW_UNCONFIGURED_SUPABASE_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _require_env(label: str, resolved_value: str) -> None:
    """Abort startup if a required environment variable resolved to an empty string.

    With ``MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE`` set the gap is logged at
    WARNING and startup continues in auth-disabled mode instead of exiting.
    """
    if resolved_value.strip():
        return
    if allow_unconfigured_supabase():
        gateway_log(
            logging.WARNING,
            "required_env_missing_tolerated",
            missing_var=label,
            opt_in=ALLOW_UNCONFIGURED_SUPABASE_ENV,
        )
        return
    gateway_log(logging.CRITICAL, "required_env_missing", missing_var=label)
    sys.exit(1)


BridgeCreateProjectRequest = _gateway_bridge_projects.BridgeCreateProjectRequest


def auth_enabled() -> bool:
    if os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1":
        return False
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY)


def get_http_client() -> httpx.AsyncClient:
    global http_client
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=HTTP_CLIENT_TIMEOUT, limits=HTTP_CLIENT_LIMITS)
    return http_client


def get_supabase_http_client() -> httpx.AsyncClient:
    """Keep user-facing Supabase reads isolated from proxy/background traffic."""
    global supabase_http_client
    if supabase_http_client is None:
        supabase_http_client = httpx.AsyncClient(
            timeout=HTTP_CLIENT_TIMEOUT,
            limits=SUPABASE_HTTP_CLIENT_LIMITS,
        )
    return supabase_http_client


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _upstream_error_evidence(response: httpx.Response) -> dict[str, Any]:
    """Content-free evidence for a failed upstream persistence response."""
    error_code: str | None = None
    try:
        payload = response.json()
        if isinstance(payload, dict):
            error_code = str(payload.get("code") or "").strip() or None
    except ValueError:
        pass
    content = response.content or b""
    return {
        "upstream_error_code": error_code,
        "response_bytes": len(content),
        "response_sha256": hashlib.sha256(content).hexdigest() if content else None,
    }


async def supabase_rest_write(
    method: str,
    table: str,
    *,
    body: dict[str, Any] | list[dict[str, Any]] | None = None,
    params: dict[str, str] | None = None,
    prefer: str = "return=representation",
) -> list[dict[str, Any]]:
    """Issue an authenticated Postgrest write (POST/PATCH/DELETE) to Supabase.

    Uses the service-role key, so RLS is bypassed. The caller is responsible for
    scoping queries (e.g. passing owner_user_id) to the correct user.
    """
    if not (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY):
        raise HTTPException(status_code=503, detail="Supabase is not configured.")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    client = get_supabase_http_client()
    response = await client.request(
        method.upper(),
        url,
        headers=headers,
        params=params,
        json=body,
        timeout=10.0,
    )
    if response.status_code >= 400:
        # HIGH-1 (inspection §4) — do NOT embed response.text in the
        # HTTPException.detail. PostgREST payloads routinely echo column names,
        # constraint names, and row values into error responses. Keep only a
        # non-reversible fingerprint and the PostgREST error code.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "supabase_rest_write_failed",
            method=method.upper(),
            table=table,
            status_code=response.status_code,
            correlation_id=cid,
            **_upstream_error_evidence(response),
        )
        raise HTTPException(
            status_code=502,
            detail="Upstream persistence error.",
            headers={"x-correlation-id": cid},
        )
    # Invalidate cached reads for this table after a successful write.
    try:
        from persistence.supabase_cache import invalidate_table
        invalidate_table(table)
    except Exception:  # noqa: bare-except-ok
        pass

    try:
        payload = await _decode_json_off_loop(response)
    except ValueError:
        # httpx raises ValueError (JSONDecodeError) on non-JSON bodies; on a
        # 2xx with an empty body we treat it as "no rows affected".
        return []
    return payload if isinstance(payload, list) else [payload]


async def supabase_rest_select(
    table: str,
    params: dict[str, str],
    *,
    cache_ttl: float = 0,
) -> list[dict[str, Any]]:
    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")

    if cache_ttl > 0:
        try:
            from persistence.supabase_cache import get_cached
            hit = get_cached(table, params)
            if hit is not None:
                return hit
        except Exception:  # noqa: bare-except-ok
            pass

    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }

    client = get_supabase_http_client()
    try:
        response = await client.get(url, headers=headers, params=params, timeout=10.0)
    except httpx.PoolTimeout as exc:
        cid = current_correlation_id()
        gateway_log(
            logging.WARNING,
            "supabase_frontend_pool_exhausted",
            table=table,
            correlation_id=cid,
        )
        raise HTTPException(
            status_code=503,
            detail="Persistence is temporarily busy. Please retry.",
            headers={"x-correlation-id": cid, "retry-after": "1"},
        ) from exc

    if response.status_code >= 400:
        # HIGH-1 (inspection §4) — do NOT leak the upstream body into the
        # client-visible detail or operational logs.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "supabase_rest_select_failed",
            table=table,
            status_code=response.status_code,
            param_keys=sorted(params),
            correlation_id=cid,
            **_upstream_error_evidence(response),
        )
        raise HTTPException(
            status_code=502,
            detail="Upstream persistence error.",
            headers={"x-correlation-id": cid},
        )

    payload = await _decode_json_off_loop(response)
    rows = payload if isinstance(payload, list) else []

    if cache_ttl > 0:
        try:
            from persistence.supabase_cache import put_cached
            put_cached(table, params, rows, ttl=cache_ttl)
        except Exception:  # noqa: bare-except-ok
            pass

    return rows


async def supabase_admin_delete_user(user_id: str) -> None:
    """Delete a Supabase auth user via the GoTrue admin API (service-role key).

    A 404 (user already gone) is treated as success so the call is idempotent.
    """
    if not (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY):
        raise HTTPException(status_code=503, detail="Supabase is not configured.")
    if not user_id:
        return
    url = f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }
    client = get_http_client()
    response = await client.request("DELETE", url, headers=headers, timeout=10.0)
    if response.status_code >= 400 and response.status_code != 404:
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "supabase_admin_delete_user_failed",
            status_code=response.status_code,
            correlation_id=cid,
            **_upstream_error_evidence(response),
        )
        raise HTTPException(
            status_code=502,
            detail="Upstream auth deletion error.",
            headers={"x-correlation-id": cid},
        )


async def fetch_access_grants(email: str) -> list[dict[str, Any]]:
    normalized = normalize_email(email)
    if not normalized:
        return []

    grants = await supabase_rest_select(
        "access_grants",
        {
            "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at",
            "email": f"eq.{normalized}",
            "revoked_at": "is.null",
            "order": "created_at.desc",
        },
        cache_ttl=30,
    )
    return [grant for grant in grants if is_grant_active(grant)]


async def fetch_latest_expired_trial_grant(email: str) -> dict[str, Any] | None:
    normalized = normalize_email(email)
    if not normalized:
        return None

    grants = await supabase_rest_select(
        "access_grants",
        {
            "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at",
            "email": f"eq.{normalized}",
            "role": "eq.trial",
            "revoked_at": "is.null",
            "order": "created_at.desc",
            "limit": "1",
        },
    )
    if not grants:
        return None
    grant = grants[0]
    expires_at = parse_datetime(grant.get("expires_at"))
    if expires_at and expires_at <= now_utc():
        return grant
    return None


SupabaseAuthTransientError = _auth_middleware.SupabaseAuthTransientError


def _auth_dependencies() -> _auth_middleware.AuthMiddlewareDependencies:
    return _auth_middleware.AuthMiddlewareDependencies(
        auth_enabled=auth_enabled,
        supabase_url=SUPABASE_URL,
        supabase_anon_key=SUPABASE_ANON_KEY,
        supabase_service_role_key=SUPABASE_SERVICE_ROLE_KEY,
        get_http_client=get_http_client,
        normalize_email=normalize_email,
        gateway_log=gateway_log,
    )


async def fetch_supabase_user(access_token: str | None) -> dict[str, Any] | None:
    return await _auth_middleware.fetch_supabase_user(access_token, deps=_auth_dependencies())


async def supabase_admin_has_user(email: str) -> bool:
    return await _auth_middleware.supabase_admin_has_user(email, deps=_auth_dependencies())


async def resolve_viewer_from_email(email: str) -> dict[str, Any]:
    normalized = normalize_email(email)
    if not normalized:
        return build_locked_viewer()

    active_grants = await fetch_access_grants(normalized)
    bootstrap_role = "super_admin" if normalized in SUPER_ADMIN_EMAILS else None
    strongest_grant = active_grants[0] if active_grants else None
    effective_role = strongest_grant.get("role") if strongest_grant else "locked"
    if bootstrap_role and ROLE_PRIORITY[bootstrap_role] >= ROLE_PRIORITY.get(effective_role, 0):
        effective_role = bootstrap_role

    if effective_role == "locked":
        # Signup is open. An account with no live grant — never had one, or
        # its trial window closed — is a self-serve customer, not a locked
        # applicant: it keeps its projects and buys credits to keep going.
        return build_self_serve_viewer(normalized)

    permissions = strongest_grant.get("permissions") if strongest_grant else ROLE_PERMISSIONS.get(effective_role, [])
    if effective_role == "super_admin":
        permissions = ROLE_PERMISSIONS["super_admin"]

    return {
        "email": normalized,
        "role": effective_role,
        "effectiveRole": effective_role,
        "grantExpiresAt": strongest_grant.get("expires_at") if strongest_grant else None,
        "trialExpired": False,
        "trialExpiredAt": None,
        "lockedReason": None,
        "allowed": True,
        "isAdmin": effective_role in {"admin", "super_admin"},
        "isSuperAdmin": effective_role == "super_admin",
        **resolve_viewer_capabilities(effective_role, permissions or []),
    }


def bearer_token_from_request(request: Request | WebSocket) -> str | None:
    return _auth_middleware.bearer_token_from_request(request)


def access_token_from_request(request: Request | WebSocket) -> str | None:
    return _auth_middleware.access_token_from_request(request)


def _gateway_project_summary_dependencies() -> _gateway_project_summary.GatewayProjectSummaryDependencies:
    return _gateway_project_summary.GatewayProjectSummaryDependencies(
        projects_root=PROJECTS_ROOT,
        user_project_approval_columns=USER_PROJECT_APPROVAL_COLUMNS,
        user_project_dir=user_project_dir,
        gateway_log=gateway_log,
    )


def read_json_if_exists(path: Path, fallback: Any) -> Any:
    return _gateway_project_summary.read_json_if_exists(path, fallback)


_COVER_REGENERATION_ASSET_KINDS = (
    "source_file",
    "creative_output",
    "graph_artifact",
    "project_file",
    "cast_asset",
    "location_asset",
    "prop_asset",
    "reference_asset",
    "state_asset",
)


async def regenerate_project_cover_for_bridge(project_id: str, project_dir: Path) -> dict[str, Any]:
    """Hydrate this project's graph + plates, then render a random SA narrative.

    ``generate_project_cover_art`` picks one ``nar_`` / ``arc_`` from the
    hydrated Story Atom graph and composes the usual poster preset against
    the plates that narrative edges. The home-screen regen button is just
    this function, run as a background job.
    """
    persistence = get_assets_persistence(None)
    if persistence is not None:
        try:
            await persistence.hydrate_project_tree(
                project_id,
                project_dir.parent,
                asset_kinds=_COVER_REGENERATION_ASSET_KINDS,
            )
        except Exception as exc:  # noqa: BLE001
            gateway_log(
                logging.WARNING,
                "bridge_cover_regenerate_hydrate_warn",
                project_id=project_id,
                error=str(exc)[:300],
            )

    run_id = current_correlation_id() or generate_run_id()

    def cover_log(level: int, event: str, message: str) -> None:
        gateway_log(level, event, project_id=project_id, message=message[:500])

    # sw_fresh_generation posts to SW_SERVER_URL, defaulting to
    # localhost:8000. That default is a worker-pod address: the worker runs its
    # sidecar in-process on 8000, the web pod does not, and the worker's bind is
    # loopback so it isn't reachable cross-service either. Left alone, every
    # cover regenerate served by the gateway died on
    # "[Errno 111] Connection refused" and fell through to the placeholder
    # poster. The gateway spawns a per-project sidecar of its own -- point the
    # subprocess at that port instead.
    sidecar_env = dict(os.environ)
    try:
        sidecar_port = await ensure_runtime_backend(project_id, project_dir)
        sidecar_env["SW_SERVER_URL"] = f"http://127.0.0.1:{sidecar_port}"
    except Exception as exc:  # noqa: BLE001 - fall through to the caller's fallback
        cover_log(
            logging.WARNING,
            "bridge_cover_regenerate_sidecar_unavailable",
            f"Could not start a project sidecar for cover generation: {exc}",
        )

    def cover_subprocess(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
        kwargs.setdefault("env", sidecar_env)
        return _project_cover.run_project_cover_subprocess(*args, **kwargs)

    context = _project_cover.ProjectCoverContext(
        skills_dir=SKILLS_DIR,
        pipeline_run_id=run_id,
        phase="cover_regenerate",
        stream_subprocess=cover_subprocess,
        log=lambda message, *_args, **_kwargs: cover_log(logging.INFO, "bridge_cover_regenerate_log", str(message)),
        log_ok=lambda message: cover_log(logging.INFO, "bridge_cover_regenerate_ok", str(message)),
        log_warn=lambda message: cover_log(logging.WARNING, "bridge_cover_regenerate_warn", str(message)),
        sync_outputs=lambda cover_project_dir, status: _project_cover.sync_project_cover_outputs(
            cover_project_dir,
            status=status,
            log_warn=lambda message: cover_log(logging.WARNING, "bridge_cover_regenerate_sync_warn", str(message)),
        ),
    )
    await asyncio.to_thread(
        _project_cover.generate_project_cover_art,
        project_dir,
        dry_run=False,
        context=context,
        force_reference_refresh=True,
        force_regenerate=True,
    )
    meta = read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
    return meta if isinstance(meta, dict) else {}


def _should_force_cloud_scaffold() -> bool:
    return _gateway_project_summary.should_force_cloud_scaffold()


def slugify_project_id(name: str) -> str:
    return _gateway_project_summary.slugify_project_id(name)


def normalize_creativity(value: str | None) -> str:
    return _gateway_project_summary.normalize_creativity(value)


def latest_completed_at(manifest: dict[str, Any]) -> str | None:
    return _gateway_project_summary.latest_completed_at(manifest)


def count_registry_items(graph: dict[str, Any], key: str) -> int:
    return _gateway_project_summary.count_registry_items(graph, key)


def isoformat_from_timestamp(timestamp: float) -> str:
    return _gateway_project_summary.isoformat_from_timestamp(timestamp)


def update_onboarding_description(project_dir: Path, description: str) -> None:
    _gateway_project_summary.update_onboarding_description(project_dir, description)


def count_completed_reference_assets(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    return _gateway_project_summary.count_completed_reference_assets(manifest, graph)


def expected_reference_entity_count(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    return _gateway_project_summary.expected_reference_entity_count(manifest, graph)


def derive_workflow_status(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any], workspace_state: dict[str, Any]) -> dict[str, Any]:
    return _gateway_project_summary.derive_workflow_status(
        project_dir,
        manifest,
        graph,
        workspace_state,
        deps=_gateway_project_summary_dependencies(),
    )


def current_gate_for_status(status: str) -> str | None:
    return _gateway_project_summary.current_gate_for_status(status)


def workspace_state_with_user_project_row(
    workspace_state: dict[str, Any],
    row: dict[str, Any] | None,
) -> dict[str, Any]:
    return _gateway_project_summary.workspace_state_with_user_project_row(
        workspace_state,
        row,
        deps=_gateway_project_summary_dependencies(),
    )


def project_cover_url(project_id: str, cover_path: Path) -> str | None:
    return _gateway_project_summary.project_cover_url(project_id, cover_path)


def build_project_summary_scoped(
    owner_user_id: str,
    project_id: str,
    *,
    user_project_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _gateway_project_summary.build_project_summary_scoped(
        owner_user_id,
        project_id,
        user_project_row=user_project_row,
        deps=_gateway_project_summary_dependencies(),
    )


def _sentence_limited_summary(*parts: Any) -> str:
    return _gateway_project_summary.sentence_limited_summary(*parts)


def _project_selection_description_from_dir(
    project_dir: Path,
    *,
    onboarding: dict[str, Any],
    cover_meta: dict[str, Any],
    graph: dict[str, Any],
) -> str:
    return _gateway_project_summary.project_selection_description_from_dir(
        project_dir,
        onboarding=onboarding,
        cover_meta=cover_meta,
        graph=graph,
    )


def _build_project_summary_from_dir(
    project_id: str,
    project_dir: Path,
    *,
    user_project_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _gateway_project_summary.build_project_summary_from_dir(
        project_id,
        project_dir,
        user_project_row=user_project_row,
        deps=_gateway_project_summary_dependencies(),
    )


def build_project_summary(project_id: str) -> dict[str, Any]:
    return _gateway_project_summary.build_project_summary(
        project_id,
        deps=_gateway_project_summary_dependencies(),
    )


def list_projects() -> list[dict[str, Any]]:
    return _gateway_project_summary.list_projects(
        deps=_gateway_project_summary_dependencies(),
    )


def user_project_dir(owner_user_id: str, project_id: str) -> Path:
    """Resolve the on-disk project directory under the owner's namespace.

    Layout: PROJECTS_ROOT / {owner_user_id} / {project_id} / ...
    Rejects any traversal that escapes the owner's namespace.
    """
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    # Lexical, not ``Path.resolve()``: resolve() stats every path component on
    # the projects volume, and this runs on the request loop for every card
    # and every media URL. Under sidecar I/O the loop watchdog sampled it as
    # the blocking frame 16 times in 2 000 log lines (2026-09-04). The ids are
    # single path segments by contract, so the traversal check is a string
    # check; PROJECTS_ROOT is resolved once at import.
    root = str(PROJECTS_ROOT)
    owner_root = os.path.normpath(os.path.join(root, owner_user_id))
    if _is_single_segment(owner_user_id) is False or not owner_root.startswith(root + os.sep):
        raise HTTPException(status_code=403, detail="Owner path escapes the project root.")
    project_dir = os.path.normpath(os.path.join(owner_root, project_id))
    if _is_single_segment(project_id) is False or not project_dir.startswith(owner_root + os.sep):
        raise HTTPException(status_code=403, detail="Project path escapes the owner root.")
    return Path(project_dir)


def _is_single_segment(value: str) -> bool:
    """True when ``value`` names one directory: no separators, not ``.``/``..``, not empty."""
    text = str(value or "")
    return bool(text) and text not in {".", ".."} and "/" not in text and "\\" not in text and "\x00" not in text


async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
    try:
        row = await fetch_user_project_row(owner_user_id, project_id)
    except HTTPException as exc:
        gateway_log(
            logging.WARNING,
            "project_access_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            status_code=exc.status_code,
            reason=str(exc.detail),
        )
        raise

    if row is not None:
        if str(row.get("status") or "") == ARCHIVED_V5_STATUS:
            # The v5 narrative engine was retired without a read fallback
            # (2026-09-03). The row stays for accounting; the project cannot open.
            raise HTTPException(
                status_code=410,
                detail=(
                    "This project was authored by the retired narrative engine and is archived. "
                    "Create a new project to run it through Story Atom."
                ),
            )
        return user_project_dir(owner_user_id, project_id)

    raise HTTPException(status_code=404, detail="Project not found.")


def resolve_project_dir(project_id: str, owner_user_id: str | None = None) -> Path:
    """Resolve a project's on-disk dir across layouts.

    Search order:
    1. Per-user: PROJECTS_ROOT/{owner_user_id}/{project_id}/ (new layout).
    2. Any owner: scan PROJECTS_ROOT/*/{project_id}/ — needed because the
       runtime proxy (proxy_runtime_http / proxy_runtime_ws) is hit without
       auth context but still has to route to the right per-user directory.
       The project_id is already a signed unique slug so cross-user collision
       isn't possible.
    """
    if owner_user_id:
        project_dir = user_project_dir(owner_user_id, project_id)
        if project_dir.exists() and project_dir.is_dir():
            return project_dir
    if PROJECTS_ROOT.exists():
        for owner_dir in PROJECTS_ROOT.iterdir():
            if not owner_dir.is_dir() or owner_dir.name == "_template":
                continue
            candidate = (owner_dir / project_id).resolve()
            if not str(candidate).startswith(str(owner_dir.resolve())):
                continue
            if candidate.exists() and candidate.is_dir() and (candidate / "project_manifest.json").exists():
                return candidate
    raise HTTPException(status_code=404, detail="Project not found.")


# ---------------------------------------------------------------------------
# public.user_projects helpers — ownership index for per-user workspace projects.
# ---------------------------------------------------------------------------


_PROJECT_ROWS_CACHE_TTL_SECONDS = 5.0
_PROJECT_ROWS_STALE_FALLBACK_SECONDS = 120.0
_PROJECT_ROWS_CACHE_MAX_SIZE = 200
_project_rows_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_project_rows_locks: dict[str, asyncio.Lock] = {}
_project_rows_locks_guard = asyncio.Lock()


async def _project_rows_lock(owner_user_id: str) -> asyncio.Lock:
    async with _project_rows_locks_guard:
        lock = _project_rows_locks.get(owner_user_id)
        if lock is None:
            lock = asyncio.Lock()
            _project_rows_locks[owner_user_id] = lock
        return lock


async def fetch_user_projects_rows(
    owner_user_id: str,
    *,
    fresh: bool = False,
) -> list[dict[str, Any]]:
    """Fetch one owner's directory rows without duplicating concurrent reads.

    Home requests created-order and recent-order views together, but both are
    sorted in this gateway after the same Supabase query. Serializing a miss
    prevents those reads from competing with project hydration for the shared
    HTTP pool. A recently successful value is an availability fallback only
    when the upstream read fails.
    """
    if not owner_user_id:
        return []
    lock = await _project_rows_lock(owner_user_id)
    async with lock:
        now = time.monotonic()
        cached = _project_rows_cache.get(owner_user_id)
        if (
            not fresh
            and cached is not None
            and now - cached[0] < _PROJECT_ROWS_CACHE_TTL_SECONDS
        ):
            return [dict(row) for row in cached[1]]

        try:
            rows = await supabase_rest_select(
                "user_projects",
                {
                    "select": USER_PROJECT_SELECT_COLUMNS,
                    "owner_user_id": f"eq.{owner_user_id}",
                    "order": "created_at.desc",
                },
                cache_ttl=0.0 if fresh else _PROJECT_ROWS_CACHE_TTL_SECONDS,
            )
        except Exception as exc:
            if (
                not fresh
                and cached is not None
                and now - cached[0] < _PROJECT_ROWS_STALE_FALLBACK_SECONDS
            ):
                gateway_log(
                    logging.WARNING,
                    "project_list_served_from_stale_cache",
                    owner_user_id=owner_user_id,
                    cache_age_seconds=round(now - cached[0], 2),
                    error_type=type(exc).__name__,
                )
                return [dict(row) for row in cached[1]]
            raise

        stored_rows = [dict(row) for row in rows]
        _project_rows_cache[owner_user_id] = (time.monotonic(), stored_rows)
        if len(_project_rows_cache) > _PROJECT_ROWS_CACHE_MAX_SIZE:
            oldest = sorted(_project_rows_cache, key=lambda key: _project_rows_cache[key][0])
            trim = len(_project_rows_cache) - _PROJECT_ROWS_CACHE_MAX_SIZE
            for key in oldest[:trim]:
                _project_rows_cache.pop(key, None)
                lock_for_key = _project_rows_locks.get(key)
                if lock_for_key is not None and not lock_for_key.locked():
                    _project_rows_locks.pop(key, None)
        return [dict(row) for row in stored_rows]


async def fetch_user_project_row(owner_user_id: str, project_id: str) -> dict[str, Any] | None:
    if not (owner_user_id and project_id):
        return None
    rows = await supabase_rest_select(
        "user_projects",
        {
            "select": USER_PROJECT_SELECT_COLUMNS,
            "owner_user_id": f"eq.{owner_user_id}",
            "id": f"eq.{project_id}",
            "limit": "1",
        },
    )
    return rows[0] if rows else None


async def upsert_user_project_row(
    owner_user_id: str,
    owner_email: str,
    project_id: str,
    *,
    name: str,
    description: str = "",
    status: str = "onboarding",
    progress: int = 0,
    concept: dict[str, Any] | None = None,
    manifest_summary: dict[str, Any] | None = None,
    cover_image_url: str | None = None,
    current_gate: str | None = None,
    ulid: str | None = None,
    storage_prefix: str | None = None,
) -> dict[str, Any]:
    body = {
        "id": project_id,
        "ulid": ulid,
        "owner_user_id": owner_user_id,
        "owner_email": owner_email,
        "name": name,
        "description": description,
        "status": status,
        "progress": progress,
        "concept": concept or {},
        "manifest_summary": manifest_summary or {},
        "cover_image_url": cover_image_url,
        "storage_prefix": storage_prefix or f"{owner_user_id}/{project_id}",
        "current_gate": current_gate,
    }
    # on_conflict=id upserts by primary key, keeping row stable across saves.
    rows = await supabase_rest_write(
        "POST",
        "user_projects",
        body=body,
        params={"on_conflict": "id"},
        prefer="resolution=merge-duplicates,return=representation",
    )
    # Mirror the project into morpheuswire_projects with team_id stamped so
    # the Admin Console (Operations / Reports / Usage hubs) can roll up
    # jobs + costs for this project. Without this mirror, every new
    # project landed in user_projects only and silently disappeared from
    # the Admin Console — the day's work showed nothing tracked even
    # though writes were happening. Best-effort: failures here log and
    # don't abort project creation.
    try:
        await _mirror_project_to_admin_console(
            owner_user_id=owner_user_id,
            project_id=project_id,
            ulid=ulid,
            name=name,
            status=status,
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "admin_console_project_mirror_failed",
            project_id=project_id,
            error=str(exc),
        )
    return rows[0] if rows else body


async def _mirror_project_to_admin_console(
    *,
    owner_user_id: str,
    project_id: str,
    ulid: str | None = None,
    name: str,
    status: str,
) -> None:
    """Insert/update the morpheuswire_projects row that Admin Console reads.

    Always writes the mirror row — even for solo users with no team —
    because graph snapshots, pipeline jobs, and asset rows all FK to
    ``morpheuswire_projects``. Skipping solo users left those writes
    failing with PostgREST 409 (FK 23503) while the graph still traveled
    as a storage asset.

    When the owner has a team membership, ``team_id`` is stamped so
    Operations / Reports / Usage hubs can roll up jobs + costs. Solo
    users get ``team_id`` null; a later team-bind backfill can stamp it.
    """
    if not owner_user_id or not project_id:
        return
    team_id: str | None = None
    try:
        member_rows = await supabase_rest_select(
            "morpheuswire_team_members",
            params={
                "user_id": f"eq.{owner_user_id}",
                "select": "team_id",
                "limit": "1",
            },
        )
        if isinstance(member_rows, list) and member_rows:
            team_id = member_rows[0].get("team_id") or None
    except Exception as exc:
        # Team lookup is enrichment only — never block the parent-row
        # write that unblocks graph-snapshot FKs.
        gateway_log(
            logging.WARNING,
            "admin_console_team_lookup_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            error=str(exc),
        )
    payload: dict[str, Any] = {
        "id": project_id,
        "slug": project_id,
        "name": name or project_id,
        "manifest_project_id": project_id,
        "ulid": ulid,
        "owner_user_id": owner_user_id,
        "status": status or "ready",
        "storage_prefix": f"{owner_user_id}/{project_id}",
    }
    if team_id:
        payload["team_id"] = team_id
    await supabase_rest_write(
        "POST",
        "morpheuswire_projects",
        body=payload,
        params={"on_conflict": "id"},
        prefer="resolution=merge-duplicates,return=minimal",
    )


async def touch_user_project_row(
    owner_user_id: str,
    project_id: str,
    *,
    description: str | None = None,
    status: str | None = None,
    progress: int | None = None,
    cover_image_url: str | None = None,
    manifest_summary: dict[str, Any] | None = None,
    current_gate: str | None | _Unset = _UNSET,
    mark_opened: bool = False,
) -> None:
    patch: dict[str, Any] = {}
    if description is not None:
        patch["description"] = description
    if status is not None:
        patch["status"] = status
    if progress is not None:
        patch["progress"] = progress
    if cover_image_url is not None:
        patch["cover_image_url"] = cover_image_url
    if manifest_summary is not None:
        patch["manifest_summary"] = manifest_summary
    if not isinstance(current_gate, _Unset):
        patch["current_gate"] = (str(current_gate).strip() or None) if current_gate is not None else None
    if mark_opened:
        patch["last_opened_at"] = datetime.now(timezone.utc).isoformat()
    if not patch:
        return
    await supabase_rest_write(
        "PATCH",
        "user_projects",
        body=patch,
        params={
            "id": f"eq.{project_id}",
            "owner_user_id": f"eq.{owner_user_id}",
        },
    )


async def delete_user_project_row(owner_user_id: str, project_id: str) -> None:
    await supabase_rest_write(
        "DELETE",
        "user_projects",
        params={
            "id": f"eq.{project_id}",
            "owner_user_id": f"eq.{owner_user_id}",
        },
    )


async def require_authenticated_user(request: Request | WebSocket) -> dict[str, Any]:
    return await _auth_middleware.require_authenticated_user(request, deps=_auth_dependencies())


# FastAPI Depends shorthand — use as a route parameter type annotation:
#     async def my_route(user: AuthUser = Depends(require_authenticated_user)):
# Existing routes that call `await require_authenticated_user(request)` inline
# continue to work; new routes should prefer the Depends pattern for cleaner
# separation of auth from business logic.
AuthUser = dict[str, Any]


def allocate_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return sock.getsockname()[1]


class RuntimeManager:
    def __init__(self) -> None:
        self.backends: dict[str, RuntimeHandle] = {}
        self.last_selected_project_id: str | None = None
        self.lock = asyncio.Lock()

    def _handle(self, project_id: str) -> "RuntimeHandle | None":
        handle = self.backends.get(project_id)
        if handle and handle.process.poll() is not None:
            gateway_log(
                logging.WARNING,
                "backend_process_exited",
                project_id=project_id,
                port=handle.port,
                return_code=handle.process.returncode,
            )
            self.backends.pop(project_id, None)
            return None
        return handle

    def is_running(self, project_id: str) -> bool:
        return self._handle(project_id) is not None

    def port_for(self, project_id: str) -> int | None:
        handle = self._handle(project_id)
        return handle.port if handle else None

    def current_project_id(self) -> str | None:
        if self.last_selected_project_id and self.is_running(self.last_selected_project_id):
            return self.last_selected_project_id
        active_ids = sorted(self.backends.keys())
        return active_ids[0] if active_ids else None

    def running_count(self) -> int:
        for project_id in list(self.backends.keys()):
            self._handle(project_id)
        return len(self.backends)

    def backend_env(
        self,
        project_dir: Path,
        port: int,
        *,
        owner_user_id: str = "",
    ) -> dict[str, str]:
        env = os.environ.copy()
        # Owner resolution priority:
        #   1. Explicit caller (authenticated select / ensure_runtime_backend)
        #   2. Existing non-empty env (operator override)
        #   3. On-disk layout PROJECTS_ROOT/{owner}/{id} (or owner-scoped root)
        # The media-mirror hook in server.py reads MORPHEUSWIRE_OWNER_USER_ID to
        # prefix Supabase Storage object keys with the correct auth.uid() so
        # the bucket RLS accepts the upload. Empty string means legacy flat
        # layout — the mirror is a no-op in that case.
        #
        # Critical: never treat a blank env value as "already set". Path
        # derivation used to stamp "" into the child env, after which
        # worker subprocesses refused to overwrite with the job's real
        # owner (`if key not in env` is true for empty strings).
        resolved_owner = resolve_owner_user_id(
            owner_user_id,
            env.get("MORPHEUSWIRE_OWNER_USER_ID"),
            project_dir=project_dir,
            projects_root=PROJECTS_ROOT,
        )
        env.update(
            {
                "PYTHONUNBUFFERED": "1",
                "PROJECT_DIR": str(project_dir),
                "SW_PORT": str(port),
                # The sidecar IS the runtime backend: media tools resolve their
                # target via SW_SERVER_URL first (media_tools_agent._sidecar_url)
                # and the install_runtime_backend_resolver fallback only exists
                # in the gateway process. Without this, every media-tools
                # mutation inside the sidecar dies with "runtime backend
                # resolver unavailable". Mirrors sidecar_app.py's own child_env.
                "SW_SERVER_URL": f"http://127.0.0.1:{port}",
                "MORPHEUSWIRE_APP_ROOT": str(APP_DIR),
                "MORPHEUSWIRE_PROJECTS_ROOT": str(PROJECTS_ROOT),
                "MORPHEUSWIRE_TEMPLATE_ROOT": str(TEMPLATE_ROOT),
                "MORPHEUSWIRE_OWNER_USER_ID": resolved_owner,
                # Every teardown path for this child (explicit stop, idle reap,
                # backend cap, shutdown hook) runs inside this process, so a
                # kill we cannot handle leaks the child: it keeps its port and
                # its project tree with no parent left to reap it. Hand it our
                # pid so it can notice and exit on its own.
                "MORPHEUSWIRE_GATEWAY_PID": str(os.getpid()),
                "PYTHONPATH": os.pathsep.join(
                    value for value in [str(APP_DIR), env.get("PYTHONPATH", "")] if value
                ),
            }
        )
        return env

    async def wait_until_ready(self, project_id: str, port: int, timeout_seconds: float = 15.0) -> None:
        url = f"http://127.0.0.1:{port}/api/project/current"
        start = asyncio.get_running_loop().time()
        last_probe_error = ""
        gateway_log(logging.INFO, "backend_wait_start", project_id=project_id, port=port, url=url)
        client = get_http_client()
        while asyncio.get_running_loop().time() - start < timeout_seconds:
            handle = self.backends.get(project_id)
            if handle and handle.process.poll() is not None:
                self.backends.pop(project_id, None)
                gateway_log(
                    logging.ERROR,
                    "backend_wait_exit_early",
                    project_id=project_id,
                    port=port,
                    return_code=handle.process.returncode,
                )
                raise RuntimeError(f"Backend exited early with code {handle.process.returncode}")
            try:
                response = await client.get(url, timeout=2.0)
                if response.is_success:
                    payload = await _decode_json_off_loop(response)
                    manifest_project_id = str(payload.get("projectId") or "")
                    slug = str(payload.get("slug") or "")
                    # @AI_WARN: bare-except-ok suppression (inspection report
                    # §3 item B-1). This inner try wraps pure string
                    # comparisons and a gateway_log call; none of those raise
                    # under normal conditions. The except pre-dates the
                    # response-shape validation above and is effectively dead
                    # defensive code. Kept as-is to avoid behavior change.
                    try:
                        if (
                            manifest_project_id.endswith(f"_{project_id}")
                            or manifest_project_id == project_id
                            or slug == project_id.replace("_", "-")
                            or not manifest_project_id
                        ):
                            gateway_log(logging.INFO, "backend_ready", project_id=project_id, port=port)
                            return
                    except Exception:  # noqa: bare-except-ok
                        pass
                last_probe_error = f"status {response.status_code}: {response.text[:200]}"
            except Exception as exc:
                last_probe_error = f"{type(exc).__name__}: {exc}"
                gateway_log(
                    logging.DEBUG,
                    "backend_wait_probe_error",
                    project_id=project_id,
                    port=port,
                    error=last_probe_error[:300],
                )
            await asyncio.sleep(0.4)
        gateway_log(
            logging.ERROR,
            "backend_wait_timeout",
            project_id=project_id,
            port=port,
            timeout_seconds=timeout_seconds,
            last_probe_error=last_probe_error,
        )
        detail = f"Backend for {project_id} did not become healthy in time."
        if last_probe_error:
            detail = f"{detail} Last probe: {last_probe_error}"
        raise RuntimeError(detail)

    async def stop(self) -> None:
        async with self.lock:
            for project_id in list(self.backends.keys()):
                await self._stop_locked(project_id)

    async def stop_project(self, project_id: str) -> None:
        async with self.lock:
            await self._stop_locked(project_id)

    async def _stop_locked(self, project_id: str) -> None:
        handle = self._handle(project_id)
        if handle is None:
            if self.last_selected_project_id == project_id:
                self.last_selected_project_id = None
            return

        process = handle.process
        process.terminate()
        gateway_log(logging.INFO, "backend_stop_requested", project_id=project_id, port=handle.port)
        try:
            await asyncio.wait_for(asyncio.to_thread(process.wait), timeout=5.0)
        except asyncio.TimeoutError:
            process.kill()
            await asyncio.to_thread(process.wait)

        if handle.infra_cost_handle is not None:
            try:
                from observability.infra_cost_tracker import get_infra_tracker
                tracker = get_infra_tracker()
                if tracker is not None:
                    await tracker.end_session(handle.infra_cost_handle)
            except Exception as _exc:
                gateway_log(logging.DEBUG, "infra_cost_end_failed", error=str(_exc)[:200])
        self.backends.pop(project_id, None)
        if self.last_selected_project_id == project_id:
            self.last_selected_project_id = None

    async def _reap_idle_locked(self, *, keep_project_id: str | None = None) -> None:
        now = time.monotonic()
        for project_id, handle in list(self.backends.items()):
            active = self._handle(project_id)
            if active is None:
                continue
            if keep_project_id and project_id == keep_project_id:
                continue
            if active.last_used_monotonic and (now - active.last_used_monotonic) > _RUNTIME_IDLE_TTL_SECONDS:
                gateway_log(
                    logging.INFO,
                    "backend_idle_reap",
                    project_id=project_id,
                    port=active.port,
                    idle_seconds=round(now - active.last_used_monotonic, 2),
                )
                await self._stop_locked(project_id)

    async def _enforce_backend_cap_locked(self, *, keep_project_id: str | None = None) -> None:
        while len(self.backends) >= _RUNTIME_MAX_BACKENDS:
            candidates = [
                handle
                for project_id, handle in self.backends.items()
                if project_id != keep_project_id and self._handle(project_id) is not None
            ]
            if not candidates:
                break
            victim = min(
                candidates,
                key=lambda handle: handle.last_used_monotonic or handle.spawned_monotonic or 0.0,
            )
            gateway_log(
                logging.WARNING,
                "backend_capacity_reap",
                project_id=victim.project_id,
                port=victim.port,
                max_backends=_RUNTIME_MAX_BACKENDS,
            )
            await self._stop_locked(victim.project_id)

    async def ensure_backend(
        self,
        project_id: str,
        *,
        project_root: Path | None = None,
        owner_user_id: str = "",
    ) -> int:
        async with self.lock:
            # project_root is the per-user path resolved by the caller (select
            # endpoint). When omitted, fall back to the legacy resolver for
            # internal callers that don't yet know the owner.
            project_dir = project_root or resolve_project_dir(project_id)
            await self._reap_idle_locked(keep_project_id=project_id)

            existing = self._handle(project_id)
            if existing is not None:
                existing.last_used_monotonic = time.monotonic()
                self.last_selected_project_id = project_id
                return existing.port

            await self._enforce_backend_cap_locked(keep_project_id=project_id)
            port = allocate_port()
            process = subprocess.Popen(
                sidecar_launch_command(port),
                cwd=str(APP_DIR),
                env=self.backend_env(
                    project_dir,
                    port,
                    owner_user_id=owner_user_id,
                ),
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            infra_handle = None
            try:
                from observability.infra_cost_tracker import get_infra_tracker
                tracker = get_infra_tracker()
                if tracker is not None:
                    infra_handle = await tracker.start_session(
                        project_id=project_id,
                        service_kind="runtime_sidecar",
                    )
            except Exception as _exc:
                gateway_log(logging.DEBUG, "infra_cost_start_failed", error=str(_exc)[:200])
            self.backends[project_id] = RuntimeHandle(
                project_id=project_id,
                port=port,
                project_dir=project_dir,
                process=process,
                spawned_monotonic=time.monotonic(),
                last_used_monotonic=time.monotonic(),
                infra_cost_handle=infra_handle,
            )
            gateway_log(
                logging.INFO,
                "backend_spawned",
                project_id=project_id,
                port=port,
                project_dir=str(project_dir),
                pid=process.pid,
            )
            self.last_selected_project_id = project_id
            try:
                await self.wait_until_ready(project_id, port)
            except Exception:
                await self._stop_locked(project_id)
                raise
            return port


# Per-project hydration debounce. The user reported the UI going "always
# busy" (45-50s workspace GETs) with uploads failing. Traced it to
# ensure_runtime_backend running _hydrate_project_assets_for_replica on
# every /runtime/.../* HTTP call AND every /workers poll AND every
# WebSocket reconnect. Each hydrate:
#   1. Fires list_project_assets against Supabase (one row per file)
#   2. Iterates every row, stat()s the local file
#   3. Downloads anything missing
# For a mid-pipeline project with 230+ assets growing every 30s (worker
# keeps syncing new video prompts, composite refs, etc.), each hydrate
# costs a couple hundred ms minimum. The UI polls /workers every ~3s
# with overlapping retries — the sidecar's event loop saturates and
# every request queues behind the backlog, including the user's
# entity-image upload POST.
#
# Fix: hydrate at most once per HYDRATE_TTL_SECONDS per project. First
# hit after backend spawn pays full cost (files are genuinely missing
# on a cold replica); subsequent calls within the TTL no-op. Worker's
# mid-phase sync runs on a 30s cadence, so setting TTL = 30s means the
# web picks up new files within one tick of them landing in Supabase
# without re-polling on every proxy call.
_HYDRATE_TTL_SECONDS = 30.0
_HYDRATE_LAST_RUN_MAX_SIZE = 200
_hydrate_last_run: dict[str, float] = {}
_hydrate_tasks: dict[str, asyncio.Task[None]] = {}
_hydrate_tasks_guard = asyncio.Lock()


def _hydrate_timeout_seconds() -> float:
    raw = str(os.getenv("MORPHEUSWIRE_HYDRATE_TIMEOUT_SECONDS") or "").strip()
    try:
        value = float(raw) if raw else 20.0
    except ValueError:
        return 20.0
    return value if value > 0 else 20.0


# 10s was too tight for a cold scaffold pull whenever Supabase was under load,
# and the timeout is swallowed -- so the pod silently fell back to deriving
# status from a stale local graph. Raised and made tunable; the outcome map
# below records whether the local tree can be trusted for derivations.
_HYDRATE_TIMEOUT_SECONDS = _hydrate_timeout_seconds()
_hydrate_last_outcome: dict[str, bool] = {}


def project_local_state_is_fresh(project_id: str) -> bool:
    """False when the last hydrate for this project failed or timed out.

    Unknown projects return True: never having hydrated is not evidence of
    staleness (single-pod and local-dev deployments never hydrate at all).
    """
    return _hydrate_last_outcome.get(project_id, True)
# Web replicas render from the manifest, graph, creative-output and source
# files; they never read a project's local log files (log viewing hits
# Storage/DB directly). The generic scaffold set (ASSET_SCAFFOLD_KINDS in
# persistence/assets/core.py) also includes "log_artifact", which for a
# mature project is the overwhelming majority of files — e.g. 396 of ~500 for
# the featured project. Pulling them made open-project (force_hydrate) and
# back-to-studio (bridge_list_projects) spend their whole 10s/5s hydrate
# budget downloading logs the UI never shows, so both routinely hit the cap
# and degraded. Hydrate the scaffold minus logs: same coordination files,
# ~5x fewer downloads. Kept in sync with ASSET_SCAFFOLD_KINDS by hand (the
# only intentional difference is the dropped "log_artifact").
_WEB_SCAFFOLD_ASSET_KINDS = (
    "source_file",
    "creative_output",
    "graph_artifact",
    "project_file",
    "review",
)
_RUNTIME_IDLE_TTL_SECONDS = max(
    60.0,
    float(os.getenv("MORPHEUSWIRE_RUNTIME_IDLE_TTL_SECONDS", "900") or 900.0),
)
# Open-project no longer starts a sidecar (GET /bridge/.../workspace).
# This cap only bounds chat/mutate runtimes, not Studio reads.
_RUNTIME_MAX_BACKENDS = max(
    1,
    int(os.getenv("MORPHEUSWIRE_RUNTIME_MAX_BACKENDS", "8") or 8),
)


async def _hydrate_project_assets_for_replica_once(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
    *,
    force: bool = False,
    asset_kinds: tuple[str, ...] | None = None,
) -> None:
    """Pull any `morpheuswire_project_assets` rows whose local file is missing.

    The web replica only ever got scaffold files (via
    media_mirror.download_project_tree from user-media/_fs/). Every artifact
    the worker wrote post-scaffold lives in the project-assets bucket,
    tracked in morpheuswire_project_assets. Without this pass, any endpoint
    that reads local /data on a cold replica (workspace snapshot, status
    detection, entity listing) sees only the scaffold and renders blank.

    Debounced per-project to avoid pegging the sidecar event loop. See
    module-level _HYDRATE_TTL_SECONDS comment. Callers that need a
    guaranteed fresh hydrate (e.g., /select endpoint on first project
    open) can pass `force=True`.
    """
    persistence = get_assets_persistence(None)
    if persistence is None:
        return
    now = time.monotonic()
    # Targeted mode: caller wants only a specific set of asset kinds (e.g. the
    # featured-demo public read, which needs just the manifest + graph, not
    # the full ~500-file scaffold). Always run it — it's cheap — and never
    # touch the scaffold TTL cache, so a narrow pull can't mask a later
    # full-scaffold hydrate that another code path needs.
    targeted = asset_kinds is not None
    if not force and not targeted:
        last = _hydrate_last_run.get(project_id)
        # Use explicit None check — monotonic() after a fresh process
        # start can be smaller than _HYDRATE_TTL_SECONDS, which would
        # wrongly short-circuit the first hydrate. Absent entry = must
        # hydrate; present entry = honour TTL.
        if last is not None and (now - last) < _HYDRATE_TTL_SECONDS:
            return
    try:
        owner_root = PROJECTS_ROOT / owner_user_id if owner_user_id else PROJECTS_ROOT
        owner_root.mkdir(parents=True, exist_ok=True)
        # Web-side rehydration is scaffold-only — frames/videos/composites
        # stay on Supabase Storage and the browser fetches them via signed
        # URLs direct from the CDN. The per-project sidecar + runtime
        # backend do their own full hydration via server.py when they
        # actually need the bytes on local disk.
        #
        # Bounded wait -- this call has no internal timeout, and a stalled
        # Supabase REST/transport connection was observed live hanging it
        # for ~10 minutes (assets_hydrate_on_spawn_failed eventually fired,
        # but only after the caller had long since given up). force=True
        # callers (bridge_select_project on first project open) block on
        # this directly, so an unbounded hang here is exactly the "could
        # not start project" / upstream-timeout symptom on brand-new
        # projects. Same fallback shape as bridge_list_projects's hydrate
        # cap: on timeout we skip straight to the except block below (log
        # + return) instead of blocking the caller indefinitely.
        if targeted:
            hydrate_coro = persistence.hydrate_project_tree(
                project_id, owner_root, asset_kinds=asset_kinds
            )
        else:
            # Web scaffold pull, minus log_artifact (see
            # _WEB_SCAFFOLD_ASSET_KINDS). project_manifest.json /
            # onboarding_config.json are still guaranteed by
            # hydrate_project_tree's required-scaffolds re-download pass.
            # force_refresh: scaffold files (manifest, graph) are MUTABLE —
            # the worker rewrites them every phase. Presence-based hydration
            # froze this replica's copies at first pull, so status/summary
            # derivations here trailed the pipeline until pod restart. The
            # mtime-vs-updated_at check inside keeps the per-call cost to
            # O(changed files).
            hydrate_coro = persistence.hydrate_project_tree(
                project_id,
                owner_root,
                asset_kinds=_WEB_SCAFFOLD_ASSET_KINDS,
                force_refresh=True,
            )
        await asyncio.wait_for(hydrate_coro, timeout=_HYDRATE_TIMEOUT_SECONDS)
        if not targeted:
            # Cooldown begins when the work finishes. Stamping at entry meant
            # a slow hydrate could already be expired when it returned.
            _hydrate_last_run[project_id] = time.monotonic()
            if len(_hydrate_last_run) > _HYDRATE_LAST_RUN_MAX_SIZE:
                oldest = sorted(_hydrate_last_run, key=lambda k: _hydrate_last_run[k])
                for k in oldest[: len(_hydrate_last_run) - _HYDRATE_LAST_RUN_MAX_SIZE]:
                    _hydrate_last_run.pop(k, None)
        _hydrate_last_outcome[project_id] = True
    except Exception as exc:  # noqa: BLE001
        # A failed hydrate means every local-file derivation for this project
        # (status, progress, entity listings) is now computed from state we
        # KNOW is stale. Record that so callers can refuse to write a derived
        # checkpoint back to user_projects on the strength of it. Do NOT
        # re-raise: serving a stale read is still better than failing the
        # request outright.
        _hydrate_last_outcome[project_id] = False
        # asyncio.TimeoutError (the expected case once the wait_for bound
        # above trips) stringifies to "" -- error_type is what actually
        # distinguishes a hydrate timeout from a genuine transport/auth
        # failure in the logs.
        gateway_log(
            logging.WARNING,
            "assets_hydrate_on_spawn_failed",
            project_id=project_id,
            project_dir=str(project_dir),
            error_type=type(exc).__name__,
            error=str(exc),
        )


async def _hydrate_project_assets_for_replica(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
    *,
    force: bool = False,
    asset_kinds: tuple[str, ...] | None = None,
) -> None:
    """Single-flight wrapper around the replica asset hydrate.

    The lower persistence layer serializes downloads, but followers still
    performed another force-refresh after acquiring its lock. Joining the
    active task here means concurrent list/select/workspace requests share the
    result instead of repeating the Storage and PostgREST pass.
    """
    key = project_id
    if asset_kinds is not None:
        key = f"{project_id}::{'|'.join(sorted(asset_kinds))}"
    async with _hydrate_tasks_guard:
        task = _hydrate_tasks.get(key)
        if task is None or task.done():
            task = asyncio.create_task(
                _hydrate_project_assets_for_replica_once(
                    project_id,
                    owner_user_id,
                    project_dir,
                    force=force,
                    asset_kinds=asset_kinds,
                )
            )
            _hydrate_tasks[key] = task
    try:
        # A disconnected browser request must not cancel the shared refresh
        # that another live request is already awaiting.
        await asyncio.shield(task)
    finally:
        if task.done():
            async with _hydrate_tasks_guard:
                if _hydrate_tasks.get(key) is task:
                    _hydrate_tasks.pop(key, None)


async def ensure_runtime_backend(
    project_id: str,
    project_dir: Path,
    *,
    owner_user_id: str = "",
    force_hydrate: bool = False,
) -> int:
    # Hydrate before checking the backend, but debounced — see
    # _HYDRATE_TTL_SECONDS. bridge_select (first project open) can pass
    # force_hydrate=True to guarantee a cold replica's first render
    # waits for the pull; all other callers piggyback on the cache.
    effective_owner = resolve_owner_user_id(
        owner_user_id,
        project_dir=project_dir,
        projects_root=PROJECTS_ROOT,
    )
    # A warm sidecar already has its tree. Hydrating on every /runtime proxy
    # (chat/focus, workers polls) is what made the Studio feel "always busy"
    # and turned cancelled focus posts into 5–8s 499s (live 2026-08-12).
    if force_hydrate or not runtime_manager.is_running(project_id):
        await _hydrate_project_assets_for_replica(
            project_id, effective_owner, project_dir, force=force_hydrate
        )
    try:
        return await runtime_manager.ensure_backend(
            project_id,
            project_root=project_dir,
            owner_user_id=effective_owner,
        )
    except HTTPException:
        raise
    except Exception as exc:
        # Do NOT leak str(exc) into the client-facing detail. Exception text
        # here routinely embeds 127.0.0.1:<port> sidecar URLs, subprocess
        # stderr, and other topology details. Keep the trace server-side,
        # return opaque detail + correlation_id.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "backend_unavailable",
            project_id=project_id,
            project_dir=str(project_dir),
            error_type=type(exc).__name__,
            error=str(exc),
            correlation_id=cid,
        )
        raise HTTPException(
            status_code=502,
            detail="Runtime backend unavailable.",
            headers={"x-correlation-id": cid},
        ) from exc


@dataclass(slots=True)
class RuntimeHandle:
    project_id: str
    port: int
    project_dir: Path
    process: subprocess.Popen[bytes]
    spawned_monotonic: float = 0.0
    last_used_monotonic: float = 0.0
    infra_cost_handle: Any = None


runtime_manager = RuntimeManager()


# ----------------------------------------------------------------------
# Pillar 2.4C / graph-stall Fix 5 — stalled-project sweep.
#
# Every N seconds (default 300) we query morpheuswire_pipeline_jobs for
# rows where status='running' and updated_at is older than
# MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN (default 10 minutes). For
# each stalled row we also look at the most recent pipeline_events row
# for that project; if it's level='error', the pipeline is stuck after
# having failed and will not self-recover — fire an alert.
#
# Fail-open at every layer: Supabase unreachable → log WARNING and
# schedule next pass. Alert dispatch → already fail-open internally.
# ----------------------------------------------------------------------


async def _fetch_stalled_running_jobs(threshold_minutes: int) -> list[dict[str, Any]]:
    """Return ``morpheuswire_pipeline_jobs`` rows that have been in
    ``status='running'`` for longer than ``threshold_minutes``. Silently
    returns ``[]`` on any Supabase failure."""
    persistence = get_pipeline_jobs_persistence(None)
    if persistence is None:
        return []
    cutoff = (
        datetime.now(timezone.utc) - timedelta(minutes=max(1, int(threshold_minutes)))
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        # NOTE: ``correlation_id`` and ``failure_cause`` are not columns on
        # the pipeline jobs table (see migration
        # 20260415180000_morpheuswire_persistence.sql — no migration has ever
        # added them, and ``update_pipeline_job`` never writes them). The
        # worker identity column is ``worker_name``, not ``worker_id``.
        # Requesting any of those three columns made PostgREST return
        # ``42703 column ... does not exist`` every sweep pass, so this loop
        # never fired an alert. Selecting only real columns here; the
        # downstream alert builder falls back to ``None`` / ``"unknown"``
        # for correlation_id and failure_cause.
        return await persistence.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "status": "eq.running",
                "updated_at": f"lt.{cutoff}",
                "order": "updated_at.asc",
                "limit": "100",
            },
            columns=(
                "id,project_id,job_key,status,updated_at,created_at,worker_name"
            ),
        )
    except Exception as exc:  # pragma: no cover - best-effort
        gateway_log(
            logging.WARNING,
            "stalled_sweep_fetch_failed",
            error=str(exc)[:300],
        )
        return []


async def _latest_error_event_for_project(project_id: str) -> dict[str, Any] | None:
    """Return the newest ``morpheuswire_pipeline_events`` row for the
    project. Caller inspects ``level`` to decide whether the project is
    stuck-after-error (the sweep's target condition)."""
    persistence = get_pipeline_events_persistence(None)
    if persistence is None or not project_id:
        return None
    try:
        rows = await persistence.select_rows(
            MORPHEUSWIRE_PIPELINE_EVENTS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc",
                "limit": "1",
            },
            columns="level,event,message,created_at,details",
        )
    except Exception as exc:  # pragma: no cover - best-effort
        gateway_log(
            logging.WARNING,
            "stalled_sweep_event_lookup_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )
        return None
    return rows[0] if rows else None


def _age_minutes(iso_timestamp: str | None) -> float | None:
    if not iso_timestamp:
        return None
    try:
        # PostgREST returns ISO 8601 with ``+00:00`` or a trailing ``Z``.
        normalised = iso_timestamp.replace("Z", "+00:00")
        then = datetime.fromisoformat(normalised)
        if then.tzinfo is None:
            then = then.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    delta = datetime.now(timezone.utc) - then
    return round(delta.total_seconds() / 60.0, 1)


async def _run_stalled_project_sweep_once() -> int:
    """Execute a single pass. Returns the number of alerts fired (mostly
    useful for tests / metrics)."""
    threshold_min = stalled_threshold_minutes()
    jobs = await _fetch_stalled_running_jobs(threshold_min)
    if not jobs:
        return 0
    alerts_fired = 0
    for job in jobs:
        project_id = str(job.get("project_id") or "").strip()
        if not project_id:
            continue
        job_key = str(job.get("job_key") or "unknown")
        latest_event = await _latest_error_event_for_project(project_id)
        if not latest_event:
            continue
        level = str(latest_event.get("level") or "").lower()
        if level != "error":
            # Project is running and the last event is info/debug — it's
            # still making progress, skip it.
            continue
        last_age = _age_minutes(str(job.get("updated_at") or ""))
        row_cid = str(job.get("correlation_id") or "") or None
        failure_cause = str(job.get("failure_cause") or latest_event.get("event") or "unknown")

        # Rebind the correlation_id of the stalled row so the alert's
        # auto-stamp carries it — operators grep Railway with that one ID
        # to jump straight to the stuck job's history (OBSERVABILITY §1.3).
        tokens = bind_correlation_id(row_cid, "web")
        try:
            await dispatch_alert(
                "ERROR",
                "stalled_project",
                service_origin="web",
                project_id=project_id,
                job_key=job_key,
                failure_cause=failure_cause,
                last_event_age_minutes=last_age,
                worker_id=job.get("worker_name"),
                last_event=str(latest_event.get("event") or ""),
                message=(
                    f"Project {project_id} job={job_key} running >"
                    f" {threshold_min}m after last event level=error"
                ),
                dedupe_key=f"stalled:{project_id}:{job_key}",
            )
        finally:
            reset_correlation_id(tokens)
        alerts_fired += 1
    if alerts_fired:
        gateway_log(
            logging.WARNING,
            "stalled_sweep_alerts_fired",
            count=alerts_fired,
            threshold_minutes=threshold_min,
        )
    return alerts_fired


async def _stalled_project_sweep_loop() -> None:
    """Background task — sleep, sweep, repeat. Never dies; every
    exception is swallowed and the next pass proceeds on cadence."""
    interval = stalled_sweep_interval_seconds()
    gateway_log(
        logging.INFO,
        "stalled_sweep_started",
        interval_seconds=interval,
        threshold_minutes=stalled_threshold_minutes(),
    )
    while True:
        try:
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            gateway_log(logging.INFO, "stalled_sweep_cancelled")
            raise
        try:
            await _run_stalled_project_sweep_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - loop must never die
            gateway_log(
                logging.WARNING,
                "stalled_sweep_pass_failed",
                error=str(exc)[:300],
            )


def _payment_reconcile_interval_seconds() -> float:
    raw = str(os.getenv("MORPHEUSWIRE_PAYMENT_RECONCILE_INTERVAL_SECONDS") or "300")
    try:
        return max(60.0, float(raw))
    except ValueError:
        return 300.0


def _payment_reconcile_stale_minutes() -> int:
    raw = str(os.getenv("MORPHEUSWIRE_PAYMENT_RECONCILE_STALE_MINUTES") or "30")
    try:
        return max(5, int(raw))
    except ValueError:
        return 30


async def _payment_order_reconcile_loop() -> None:
    """Reconcile stale checkout rows even when the buyer never polls again."""
    interval = _payment_reconcile_interval_seconds()
    stale_minutes = _payment_reconcile_stale_minutes()
    gateway_log(
        logging.INFO,
        "payment_order_reconcile_started",
        interval_seconds=interval,
        stale_minutes=stale_minutes,
    )
    while True:
        try:
            stats = await reconcile_stale_payment_orders(
                older_than_minutes=stale_minutes,
                limit=50,
            )
            if stats["checked"] or stats["transient_errors"]:
                gateway_log(
                    logging.INFO if not stats["transient_errors"] else logging.WARNING,
                    "payment_order_reconcile_completed",
                    **stats,
                )
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            gateway_log(logging.INFO, "payment_order_reconcile_cancelled")
            raise
        except Exception as exc:  # noqa: BLE001 - scheduler must survive provider outages
            gateway_log(
                logging.WARNING,
                "payment_order_reconcile_failed",
                error_type=type(exc).__name__,
                error=str(exc)[:300],
            )
            await asyncio.sleep(interval)


def _attach_alerts_to_registered_breakers() -> int:
    """Attach alert listeners to every breaker currently in the
    process-wide registry. Safe to call once at startup; no-op if the
    registry is empty (gateway-level code paths don't yet create
    breakers at import time — the hook is in place so any future
    gateway breaker trip flows through the alert channel).

    Returns the count of breakers wired (useful for the startup log).
    """
    try:
        import core.circuit_breaker as _cb_module
    except Exception as exc:  # pragma: no cover - defensive
        gateway_log(
            logging.WARNING,
            "alerts_breaker_registry_import_failed",
            error=str(exc)[:200],
        )
        return 0
    registry = getattr(_cb_module, "_registry", None)
    if not isinstance(registry, dict) or not registry:
        return 0
    wired = 0
    for breaker in list(registry.values()):
        try:
            register_circuit_breaker_alerts(breaker, service_origin="web")
            wired += 1
        except Exception as exc:  # pragma: no cover - fail-open
            gateway_log(
                logging.WARNING,
                "alerts_breaker_listener_attach_failed",
                breaker=getattr(breaker, "name", "<unknown>"),
                error=str(exc)[:200],
            )
    return wired


# The interactive docs and the 157 KB OpenAPI document describe every
# internal route to anyone who asks; production serves them only when an
# operator sets MORPHEUSWIRE_EXPOSE_API_DOCS=1 (2026-09-04 audit, A-4).
_EXPOSE_API_DOCS = (os.getenv("MORPHEUSWIRE_EXPOSE_API_DOCS") or "").strip().lower() in {"1", "true", "yes"}
app = FastAPI(
    title="MorpheusWire Web Gateway",
    version="0.1.0",
    docs_url="/docs" if _EXPOSE_API_DOCS else None,
    redoc_url="/redoc" if _EXPOSE_API_DOCS else None,
    openapi_url="/openapi.json" if _EXPOSE_API_DOCS else None,
)


# The frozen walkthrough is deterministic for a given fixture, but building it
# replans every package against the full Story Atom graph, which takes tens of
# seconds of CPU. Build it once per process, off the event loop, and serve the
# cached payload afterwards; the CI walkthrough warms this before Playwright
# opens the page. Keyed on the state file's mtime so editing the fixture
# locally still rebuilds.
_PACKAGE_SMOKE_CACHE: dict[tuple[str, str, int], dict[str, Any]] = {}
_PACKAGE_SMOKE_BUILD_LOCK = asyncio.Lock()


def _build_frozen_package_smoke_payload(
    fixture: Path, state_path: Path, *, scope: str
) -> dict[str, Any]:
    from pipeline.storyatom.package_smoke_studio import (
        build_smoke_studio_walkthrough,
    )

    production_state = json.loads(state_path.read_text(encoding="utf-8"))
    return build_smoke_studio_walkthrough(
        fixture,
        scope=scope,
        production_state=production_state,
    )


@app.get("/api/dev/storyatom-package-smoke")
async def frozen_storyatom_package_smoke() -> dict[str, Any]:
    """Return the canonical media-free gate walkthrough in explicit dev mode."""
    if os.getenv("MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        raise HTTPException(status_code=404, detail="Package smoke is disabled")

    fixture = (
        APP_DIR
        / "tests"
        / "fixtures"
        / "storyatom_package_smoke"
        / "orchid_confident_short_film_20260818"
    )
    state_path = fixture / "smoke_production_state.json"
    if not state_path.is_file():
        raise HTTPException(status_code=503, detail="Frozen package smoke fixture is missing")
    scope = "short-film"
    cache_key = (str(fixture), scope, state_path.stat().st_mtime_ns)
    cached = _PACKAGE_SMOKE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    # One build at a time: a browser retry storm must not replan the graph
    # once per request, and the planner must not block the event loop.
    async with _PACKAGE_SMOKE_BUILD_LOCK:
        cached = _PACKAGE_SMOKE_CACHE.get(cache_key)
        if cached is None:
            started = time.perf_counter()
            cached = await run_in_threadpool(
                _build_frozen_package_smoke_payload,
                fixture,
                state_path,
                scope=scope,
            )
            _PACKAGE_SMOKE_CACHE.clear()
            _PACKAGE_SMOKE_CACHE[cache_key] = cached
            gateway_log(
                logging.INFO,
                "package_smoke_walkthrough_built",
                fixture=fixture.name,
                seconds=round(time.perf_counter() - started, 1),
            )
    return cached

# Pillar 3.1 — Wrap every FastAPI route in an OTel span so the active
# span context (and therefore traceparent / trace_id / span_id) is
# populated for the duration of the request. The instrumentor is a soft
# dependency: when the package is missing we just skip wiring rather
# than crash the gateway boot.
try:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    FastAPIInstrumentor.instrument_app(app)
except Exception as _otel_instr_exc:  # pragma: no cover - optional dep
    logging.getLogger("gateway").warning(
        "otel_fastapi_instrument_failed error=%s", _otel_instr_exc,
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# SEC-01: Security headers — CSP, HSTS, X-Content-Type-Options, X-Frame-Options,
# Referrer-Policy, Permissions-Policy. Pure ASGI, no BaseHTTPMiddleware wrapping.
try:
    from web.security_headers import SecurityHeadersMiddleware
    app.add_middleware(SecurityHeadersMiddleware)
except Exception as _sec_headers_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "security_headers_middleware_import_failed: %s", _sec_headers_exc,
    )

# SEC-02: Request body size limit — rejects payloads exceeding the configured
# maximum (default 10 MiB) with a 413 response. Protects against memory
# exhaustion / DoS via oversized POST bodies.
try:
    from web.body_limit import MaxBodySizeMiddleware
    app.add_middleware(MaxBodySizeMiddleware)
except Exception as _body_limit_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "body_limit_middleware_import_failed: %s", _body_limit_exc,
    )

# Request metrics middleware — lightweight in-memory request counters,
# error rates, and latency percentiles.  Must be added AFTER CORS so
# CORS preflight responses are still tracked, and BEFORE the
# correlation middleware so timing includes the full request lifecycle.
try:
    from core.gateway_metrics import MetricsMiddleware
    app.add_middleware(MetricsMiddleware)
except Exception as _metrics_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "gateway_metrics_middleware_import_failed: %s", _metrics_exc,
    )

# OBJ-018b: Idempotency-Key middleware, re-enabled as a pure ASGI class
# (`IdempotencyASGIMiddleware` in core/idempotency.py). Non-eligible requests
# are passed straight through `self.app(scope, receive, send)` with no
# response wrapping, so GETs on /bridge/* and /runtime/* (the regression
# that forced the 7431471 hotfix) behave exactly as if the middleware
# were absent. The cache path only activates for
# POST/PUT/PATCH/DELETE with an `Idempotency-Key` header.
try:
    from core.idempotency import IdempotencyASGIMiddleware, prune_expired_idempotency_cache
    app.add_middleware(IdempotencyASGIMiddleware)
except Exception as _idempotency_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "idempotency_middleware_import_failed: %s", _idempotency_exc,
    )
    prune_expired_idempotency_cache = None  # type: ignore[assignment]

# Admin Console router (usage / quotas / alerts / export). Registered after
# CORS so its routes inherit the same headers policy the rest of the
# gateway uses. Import is lazy-safe — the router module only imports from
# web_gateway inside its helpers, so this is a one-way dependency.
if auth_enabled():
    try:
        from web.admin_console_api import admin_router as _admin_console_admin_router
        from web.admin_console_api import router as _admin_console_router

        app.include_router(_admin_console_router)
        app.include_router(_admin_console_admin_router)
    except Exception as _tc_exc:  # pragma: no cover - defensive import guard
        logging.getLogger("gateway").warning(
            "admin_console_router_import_failed: %s", _tc_exc
        )

# Economy API router (credit balance, tiers, packs, transactions, estimates).
if auth_enabled():
    try:
        from web.economy_api import router as _economy_router
        app.include_router(_economy_router)
    except Exception as _econ_exc:  # pragma: no cover - defensive import guard
        logging.getLogger("gateway").warning(
            "economy_router_import_failed: %s", _econ_exc
        )

# RFC 7807 Problem Details — consistent error response format across all
# endpoints. Handles HTTPException, RequestValidationError, and unhandled
# exceptions with structured application/problem+json bodies.
try:
    from web.error_responses import install_error_handlers
    install_error_handlers(app)
except Exception as _err_handler_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "error_response_handlers_import_failed: %s", _err_handler_exc,
    )

# Pillar 1.3 + Pillar 3.1 — Cross-service correlation tracing middleware.
#
# Trust policy (Pillar 3.1, 2026-04-24): the gateway ALWAYS mints the
# authoritative ``correlation_id`` server-side. The inbound
# ``X-Correlation-ID`` / ``X-Morpheuswire-Correlation-ID`` header is read
# ONLY for logging / debugging — it travels through ``trace_fields()``
# as ``client_cid_claim`` so on-call can correlate "what the browser
# thought the ID was" with the server-owned value, but it never
# overrides the authoritative ID. ``bind_correlation_id`` enforces this
# trust policy at the helper layer; the middleware passes the claim
# through so the helper records it. See docs/01-architecture/Observability.md
# ("Server-owned trace IDs").
# Routes that answer every few seconds from health checks and the probe and
# would drown the request log without saying anything. Everything else, one
# `gateway_request` line per request: uvicorn's access log is off, and on
# 2026-09-04 a session-loss incident could not be reconstructed server-side
# because nothing recorded which requests the browser made or how they ended
# (docs/05-reports/2026-09-04 Production Audit.md, O-1; Gateway invariant 6).
_REQUEST_LOG_SKIP_PATHS = frozenset(
    {"/ready", "/readyz", "/health", "/healthz", "/api/health", "/metrics", "/ops/metrics", "/version"}
)


def request_log_wanted(path: str) -> bool:
    if path in _REQUEST_LOG_SKIP_PATHS:
        return False
    if path.startswith("/assets/"):
        return False
    return True


@app.middleware("http")
async def correlation_middleware(request: Request, call_next):
    client_claim = (
        request.headers.get("x-correlation-id")
        or request.headers.get("x-morpheuswire-correlation-id")
        or ""
    )
    # Pass the claim through so bind_correlation_id can stamp it as
    # client_cid_claim while STILL minting an authoritative server cid.
    correlation_tokens = bind_correlation_id(client_claim, "gateway")
    cid = current_correlation_id()
    metrics_token = begin_request_metrics()
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = int(response.status_code)
    finally:
        duration_ms = (time.perf_counter() - started) * 1000.0
        metrics = current_request_metrics() or {}
        end_request_metrics(metrics_token)
        path = request.url.path
        if request_log_wanted(path):
            route = request.scope.get("route")
            auth_user = getattr(request.state, "auth_user", None)
            user_id = str(auth_user.get("id") or "") if isinstance(auth_user, dict) else ""
            gateway_log(
                logging.INFO,
                "gateway_request",
                method=request.method,
                route=getattr(route, "path", None) or path,
                path=path,
                status_code=status_code,
                duration_ms=round(duration_ms, 1),
                correlation_id=cid,
                user_id=user_id or None,
                story_atom_opens=int(metrics.get("story_atom_opens", 0) or 0),
                story_atom_open_ms=round(float(metrics.get("story_atom_open_ms", 0.0) or 0.0), 1),
                spans=metrics.get("spans") or None,
            )
        reset_correlation_id(correlation_tokens)
    # Echo only the server-owned authoritative cid back to the client.
    response.headers["x-correlation-id"] = cid
    return response


# Pillar 1.3 — Exception handlers that guarantee every 5xx response body
# carries a dedicated `correlation_id` field (NOT embedded inside the
# user-facing `detail`, where users mistake it for the error cause). The
# middleware above already echoes the ID on the response header; these
# handlers extend that contract to the JSON body so the UI can display
# it alongside the generic error copy ("support code: <cid>").
@app.exception_handler(StarletteHTTPException)
async def correlation_http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> Response:
    cid = current_correlation_id()
    headers = dict(exc.headers or {})
    headers.setdefault("x-correlation-id", cid)
    body: dict[str, Any] = {"detail": exc.detail}
    if exc.status_code >= 500:
        body["correlation_id"] = cid
        gateway_log(
            logging.ERROR,
            "gateway_http_exception_5xx",
            status_code=exc.status_code,
            path=str(request.url.path),
            method=request.method,
            correlation_id=cid,
        )
    return JSONResponse(status_code=exc.status_code, content=body, headers=headers)


@app.exception_handler(Exception)
async def correlation_unhandled_exception_handler(
    request: Request, exc: Exception
) -> Response:
    cid = current_correlation_id()
    error_type = type(exc).__name__
    # ClientDisconnect is benign — the browser closed the connection before
    # the server finished responding (tab close, navigation, timeout).
    # Log at WARNING instead of ERROR to avoid polluting the error feed.
    is_client_disconnect = error_type in ("ClientDisconnect", "ConnectionResetError", "BrokenPipeError")
    log_level = logging.WARNING if is_client_disconnect else logging.ERROR
    gateway_log(
        log_level,
        "gateway_unhandled_exception",
        path=str(request.url.path),
        method=request.method,
        error_type=error_type,
        error=str(exc)[:500],
        correlation_id=cid,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error.", "correlation_id": cid},
        headers={"x-correlation-id": cid},
    )


@app.on_event("startup")
async def startup_event() -> None:
    from core.supabase_config import validate_supabase_environment

    validate_supabase_environment()
    get_http_client()
    get_supabase_http_client()
    _require_env("SUPABASE_URL", SUPABASE_URL)
    _require_env("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY)
    _require_env("SUPABASE_ANON_KEY", SUPABASE_ANON_KEY)
    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    # Stripe lazily imports its service graph while constructing the client.
    # Finish that CPU-heavy work before accepting traffic or starting the
    # payment sweeper; its first iteration must use the cached client.
    from core.payments import get_payment_gateway

    await asyncio.to_thread(get_payment_gateway)
    # Live 2026-09-02: /healthz took 3-12 s and Railway answered "Application
    # failed to respond" while Supabase was fast. Log what holds the loop.
    from core.loop_watchdog import install_loop_watchdog

    install_loop_watchdog("web-gateway")
    gateway_log(
        logging.INFO,
        "gateway_startup",
        projects_root=str(PROJECTS_ROOT),
        template_root=str(TEMPLATE_ROOT),
        allowed_origins=ALLOWED_ORIGINS,
    )
    # Same startup duties on every placement. Isolation from hosted jobs is
    # worker origin (local-dev vs railway-prod), not a skipped maintenance path.
    install_pipeline_event_sink()
    # Best-effort: make sure the Storage bucket used for media mirroring exists
    # on the current Supabase project. Failures are logged but do not abort
    # startup — the auth flows + /bridge/projects listing still work without
    # Storage, we just fall back to origin proxy URLs for media until Storage
    # recovers.
    try:
        await media_mirror.ensure_bucket_exists()
    except Exception as exc:  # pragma: no cover - defensive
        gateway_log(logging.WARNING, "media_mirror_bucket_check_failed", error=str(exc))
    # Route every WARNING/ERROR log_event across the gateway into the
    # structured Supabase events table so the UI + SQL queries see them
    # without having to tail Railway stdout.

    # Admin Console usage tracker: the gateway is the read-path for the
    # console dashboards and also fires alert writes, so the drain task
    # must be live here too. No-op when Supabase env vars are absent.
    try:
        from core.usage_tracking import install_usage_tracker
        install_usage_tracker()
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "usage_tracker_install_failed",
            error=str(exc)[:300],
        )

    # Infrastructure cost tracker: records Railway compute sessions for
    # the Admin Console cost dashboard. No-op when Supabase is absent.
    try:
        from observability.infra_cost_tracker import install_infra_tracker
        install_infra_tracker()
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "infra_tracker_install_failed",
            error=str(exc)[:300],
        )

    # OBJ-018: Drop any idempotency cache rows past their 24h TTL on
    # startup. Cheap insurance against an unbounded table if the drain
    # task below gets wedged.
    if prune_expired_idempotency_cache is not None:
        try:
            deleted = await prune_expired_idempotency_cache()
            if deleted:
                gateway_log(
                    logging.INFO,
                    "idempotency_cache_startup_prune",
                    deleted=deleted,
                )
        except Exception as exc:  # pragma: no cover - defensive
            gateway_log(
                logging.WARNING,
                "idempotency_cache_startup_prune_failed",
                error=str(exc),
            )

    # Pillar 2.2B — attach alert listeners to every circuit breaker in
    # the process-wide registry. No-op if none exist (gateway imports
    # don't yet create breakers at boot); leaves the hook in place so
    # any future gateway-level breaker open transition flows through
    # the alert channel without touching core/circuit_breaker.py.
    try:
        wired = _attach_alerts_to_registered_breakers()
        gateway_log(
            logging.INFO,
            "alerts_breaker_listeners_wired",
            count=wired,
        )
    except Exception as exc:  # pragma: no cover - fail-open
        gateway_log(
            logging.WARNING,
            "alerts_breaker_listener_wiring_failed",
            error=str(exc)[:300],
        )

    # Pillar 2.4C / Fix 5 — launch the stalled-project sweep as a
    # background task. Stored on app.state so it isn't GC'd; cancelled
    # in the shutdown hook below. Does NOT block startup: the first
    # pass happens after one sleep interval.
    try:
        task = asyncio.create_task(
            _stalled_project_sweep_loop(),
            name="morpheuswire_stalled_project_sweep",
        )
        app.state.stalled_sweep_task = task
    except Exception as exc:  # pragma: no cover - fail-open
        gateway_log(
            logging.WARNING,
            "stalled_sweep_scheduler_failed",
            error=str(exc)[:300],
        )

    try:
        app.state.payment_order_reconcile_task = asyncio.create_task(
            _payment_order_reconcile_loop(),
            name="morpheuswire_payment_order_reconcile",
        )
    except Exception as exc:  # pragma: no cover - fail-open at boot
        gateway_log(
            logging.WARNING,
            "payment_order_reconcile_scheduler_failed",
            error_type=type(exc).__name__,
        )

    # Publish transactional stage-commit outbox evidence to the staff-only
    # Supabase Broadcast channel. The RPC locks and marks each row atomically;
    # this loop only selects IDs and retries dependency outages.
    try:
        from persistence import get_persistence_bundle
        from persistence.outbox_publisher import outbox_publisher_loop

        bundle = get_persistence_bundle(http_client)
        if bundle is not None:
            app.state.outbox_publisher_task = asyncio.create_task(
                outbox_publisher_loop(bundle.client),
                name="morpheuswire_staff_outbox_publisher",
            )
    except Exception as exc:  # pragma: no cover - fail-open at boot, visible in logs
        gateway_log(
            logging.WARNING,
            "staff_outbox_publisher_scheduler_failed",
            error_type=type(exc).__name__,
        )


@app.on_event("shutdown")
async def shutdown_event() -> None:
    global http_client, supabase_http_client
    gateway_log(logging.INFO, "gateway_shutdown")
    # Cancel the stalled-project sweep before tearing down the HTTP
    # client so any in-flight Supabase request is aborted cleanly.
    sweep_task = getattr(app.state, "stalled_sweep_task", None)
    if sweep_task is not None:
        sweep_task.cancel()
        try:
            await sweep_task
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: bare-except-ok — shutdown best-effort; a failing sweep task must not prevent gateway shutdown.
            gateway_log(
                logging.WARNING,
                "stalled_sweep_shutdown_exception",
                error=str(exc)[:300],
            )
        app.state.stalled_sweep_task = None
    payment_reconcile_task = getattr(app.state, "payment_order_reconcile_task", None)
    if payment_reconcile_task is not None:
        payment_reconcile_task.cancel()
        try:
            await payment_reconcile_task
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 - shutdown remains best-effort
            gateway_log(
                logging.WARNING,
                "payment_order_reconcile_shutdown_exception",
                error_type=type(exc).__name__,
            )
        app.state.payment_order_reconcile_task = None
    outbox_task = getattr(app.state, "outbox_publisher_task", None)
    if outbox_task is not None:
        outbox_task.cancel()
        try:
            await outbox_task
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 - shutdown remains best-effort
            gateway_log(
                logging.WARNING,
                "staff_outbox_publisher_shutdown_exception",
                error_type=type(exc).__name__,
            )
        app.state.outbox_publisher_task = None
    await runtime_manager.stop()
    if http_client is not None:
        await http_client.aclose()
        http_client = None
    if supabase_http_client is not None:
        await supabase_http_client.aclose()
        supabase_http_client = None


AuthTelemetryEvent = _gateway_auth.AuthTelemetryEvent
TrialInviteRedeemRequest = _gateway_auth.TrialInviteRedeemRequest


def _gateway_auth_dependencies() -> _gateway_auth.GatewayAuthDependencies:
    return _gateway_auth.GatewayAuthDependencies(
        auth_enabled=auth_enabled,
        supabase_url=SUPABASE_URL,
        supabase_anon_key=SUPABASE_ANON_KEY,
        support_email=SUPPORT_EMAIL,
        super_admin_emails=SUPER_ADMIN_EMAILS,
        normalize_email=normalize_email,
        supabase_rest_select=supabase_rest_select,
        supabase_rest_write=supabase_rest_write,
        supabase_admin_has_user=supabase_admin_has_user,
        fetch_access_grants=fetch_access_grants,
        is_grant_active=is_grant_active,
        parse_datetime=parse_datetime,
        now_utc=now_utc,
        build_locked_viewer=build_locked_viewer,
        bearer_token_from_request=bearer_token_from_request,
        fetch_supabase_user=fetch_supabase_user,
        resolve_viewer_from_email=resolve_viewer_from_email,
        fetch_consent_status=lambda user_id, email: _gateway_privacy.fetch_consent_status(
            user_id, email, supabase_rest_select=supabase_rest_select
        ),
        gateway_log=gateway_log,
        local_dev_user=_auth_middleware.local_dev_user,
        build_self_serve_viewer=build_self_serve_viewer,
        fetch_profile=_gateway_profile.fetch_profile_for_bootstrap,
        fetch_improvement_preference=lambda user_id, email: _gateway_privacy.fetch_improvement_preference(
            user_id,
            email,
            supabase_rest_select=supabase_rest_select,
            now_utc=now_utc,
        ),
    )


def _gateway_profile_dependencies() -> _gateway_profile.GatewayProfileDependencies:
    return _gateway_profile.GatewayProfileDependencies(
        fetch_supabase_user=fetch_supabase_user,
        bearer_token_from_request=bearer_token_from_request,
        gateway_log=gateway_log,
    )


def _featured_demo_image_profiles(logical_path: str) -> dict[str, dict[str, Any]]:
    normalized = str(logical_path or "").strip().lstrip("/")
    if normalized.startswith("reports/project_cover"):
        return {
            "cover": {"width": 900, "height": 1200, "resize": "contain", "quality": 72, "output_format": "webp"},
            "thumb": {"width": 240, "height": 320, "resize": "cover", "quality": 58, "output_format": "webp"},
        }
    if normalized.startswith("frames/"):
        return {
            "frame": {"width": 960, "height": 540, "resize": "cover", "quality": 68, "output_format": "webp"},
            "thumb": {"width": 180, "height": 102, "resize": "cover", "quality": 56, "output_format": "webp"},
        }
    return {
        "entity": {"width": 360, "height": 480, "resize": "cover", "quality": 64, "output_format": "webp"},
        "thumb": {"width": 180, "height": 240, "resize": "cover", "quality": 56, "output_format": "webp"},
    }


async def _featured_demo_project_asset_urls(
    project_id: str,
    logical_paths: list[str] | None = None,
) -> dict[str, str]:
    persistence = get_assets_persistence(None)
    if persistence is None:
        return {}
    rows = await persistence.list_project_assets(project_id)
    restrict_to_requested = logical_paths is not None
    requested_paths = {
        str(path or "").strip().lstrip("/")
        for path in (logical_paths or [])
        if str(path or "").strip()
    }
    allowed_suffixes = _gateway_public.IMAGE_SUFFIXES | _gateway_public.VIDEO_SUFFIXES
    grouped: dict[str, list[tuple[str, str]]] = {}
    image_sign_requests: list[tuple[str, str, str, dict[str, Any]]] = []
    for row in rows:
        logical_path = str(row.get("logical_path") or "").strip().lstrip("/")
        object_path = str(row.get("storage_object_path") or "").strip().lstrip("/")
        bucket = str(row.get("storage_bucket") or "").strip()
        content_type = str(row.get("content_type") or "").strip().lower()
        if not logical_path or not object_path or not bucket:
            continue
        if restrict_to_requested and logical_path not in requested_paths:
            continue
        if Path(logical_path).suffix.lower() not in allowed_suffixes:
            continue
        if not (content_type.startswith("image/") or content_type.startswith("video/")):
            continue
        if content_type.startswith("image/"):
            for profile, transform in _featured_demo_image_profiles(logical_path).items():
                image_sign_requests.append(
                    (_gateway_public.remote_asset_profile_key(logical_path, profile), bucket, object_path, transform)
                )
        else:
            grouped.setdefault(bucket, []).append((logical_path, object_path))

    urls: dict[str, str] = {}
    for bucket, items in grouped.items():
        signed = await persistence.create_signed_urls(bucket, [object_path for _, object_path in items])
        for logical_path, object_path in items:
            url = signed.get(object_path)
            if url:
                urls[logical_path] = url
    if image_sign_requests:
        async def sign_image(key: str, bucket: str, object_path: str, transform: dict[str, Any]) -> tuple[str, str | None]:
            try:
                return key, await persistence.create_signed_url(bucket, object_path, **transform)
            except Exception as exc:  # noqa: BLE001
                gateway_log(
                    logging.WARNING,
                    "featured_demo_image_transform_sign_failed",
                    project_id=project_id,
                    bucket=bucket,
                    object_path=object_path,
                    profile_key=key,
                    error=str(exc)[:300],
                )
                return key, None

        for key, url in await asyncio.gather(
            *(sign_image(key, bucket, object_path, transform) for key, bucket, object_path, transform in image_sign_requests)
        ):
            if not url:
                continue
            urls[key] = url
            logical_path = key.split(_gateway_public.REMOTE_ASSET_PROFILE_SEPARATOR, 1)[0]
            urls.setdefault(logical_path, url)
    return urls


def _gateway_public_dependencies() -> _gateway_public.GatewayPublicDependencies:
    return _gateway_public.GatewayPublicDependencies(
        supabase_rest_select=supabase_rest_select,
        gateway_log=gateway_log,
        user_project_dir=user_project_dir,
        read_json_if_exists=read_json_if_exists,
        project_asset_urls=_featured_demo_project_asset_urls,
        hydrate_project_assets_for_replica=_hydrate_project_assets_for_replica,
    )


def _gateway_bridge_state_dependencies() -> _gateway_bridge_state.GatewayBridgeStateDependencies:
    return _gateway_bridge_state.GatewayBridgeStateDependencies(
        require_authenticated_user=require_authenticated_user,
        fetch_user_projects_rows=fetch_user_projects_rows,
        runtime_is_running=runtime_manager.is_running,
        runtime_stop_project=runtime_manager.stop_project,
        gateway_log=gateway_log,
    )


def _gateway_bridge_lease_dependencies() -> _gateway_bridge_leases.GatewayBridgeLeaseDependencies:
    return _gateway_bridge_leases.GatewayBridgeLeaseDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        session_id_from_request=session_id_from_request,
        implicit_session_id=_implicit_session_id,
        upsert_write_lease=_upsert_write_lease,
        write_lease_payload=_write_lease_payload,
        gateway_log=gateway_log,
    )


def _gateway_bridge_job_dependencies() -> _gateway_bridge_jobs.GatewayBridgeJobDependencies:
    return _gateway_bridge_jobs.GatewayBridgeJobDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        supabase_rest_write=supabase_rest_write,
    )


async def _gateway_project_workers_payload(project_id: str) -> list[dict[str, Any]]:
    """Read queue rows on the gateway's owned Supabase HTTP client."""
    from web.workspace_workers import workspace_queue_workers

    return await workspace_queue_workers(project_id, http_client=get_http_client())


def _gateway_bridge_cover_dependencies() -> _gateway_bridge_covers.GatewayBridgeCoverDependencies:
    return _gateway_bridge_covers.GatewayBridgeCoverDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        regenerate_project_cover=regenerate_project_cover_for_bridge,
        read_json_if_exists=read_json_if_exists,
        phase_completion_state=phase_completion_state,
        get_assets_persistence=get_assets_persistence,
        touch_user_project_row=touch_user_project_row,
        now_utc=now_utc,
        gateway_log=gateway_log,
    )


def _gateway_bridge_project_dependencies() -> _gateway_bridge_projects.GatewayBridgeProjectDependencies:
    from persistence.worker_origin import resolve_worker_origin

    return _gateway_bridge_projects.GatewayBridgeProjectDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        fetch_user_projects_rows=fetch_user_projects_rows,
        user_project_dir=user_project_dir,
        hydrate_project_assets_for_replica=_hydrate_project_assets_for_replica,
        build_project_summary_scoped=build_project_summary_scoped,
        touch_user_project_row=touch_user_project_row,
        project_local_state_is_fresh=project_local_state_is_fresh,
        current_gate_for_status=current_gate_for_status,
        get_projects_persistence=get_projects_persistence,
        http_client=http_client,
        auth_enabled=auth_enabled,
        supabase_rest_write=supabase_rest_write,
        supabase_rest_select=supabase_rest_select,
        runtime_stop_project=runtime_manager.stop_project,
        media_mirror=media_mirror,
        get_http_client=get_http_client,
        supabase_url=SUPABASE_URL,
        supabase_service_role_key=SUPABASE_SERVICE_ROLE_KEY,
        should_force_cloud_scaffold=_should_force_cloud_scaffold,
        ensure_runtime_backend=ensure_runtime_backend,
        current_correlation_id=current_correlation_id,
        projects_root=PROJECTS_ROOT,
        app_dir=APP_DIR,
        template_root=TEMPLATE_ROOT,
        create_project_script=CREATE_PROJECT_SCRIPT,
        slugify_project_id=slugify_project_id,
        normalize_creativity=normalize_creativity,
        update_onboarding_description=update_onboarding_description,
        upsert_user_project_row=upsert_user_project_row,
        read_json_if_exists=read_json_if_exists,
        get_assets_persistence=get_assets_persistence,
        delete_user_project_row=delete_user_project_row,
        normalize_email=normalize_email,
        super_admin_emails=SUPER_ADMIN_EMAILS,
        gateway_log=gateway_log,
        project_workers_payload=_gateway_project_workers_payload,
        resolve_worker_origin=resolve_worker_origin,
    )


def _gateway_bridge_media_dependencies() -> _gateway_bridge_media.GatewayBridgeMediaDependencies:
    return _gateway_bridge_media.GatewayBridgeMediaDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        get_assets_persistence=get_assets_persistence,
        media_mirror=media_mirror,
        current_correlation_id=current_correlation_id,
        gateway_log=gateway_log,
        resolve_share_access=_resolve_share_access,
    )


async def _ensure_project_workspace_ready(
    project_id: str,
    project_dir: Path,
    owner_user_id: str,
) -> None:
    await _gateway_bridge_projects.ensure_project_workspace_ready(
        project_id,
        project_dir,
        owner_user_id,
        deps=_gateway_bridge_project_dependencies(),
    )


def _gateway_share_link_dependencies() -> _gateway_share_links.GatewayShareLinkDependencies:
    return _gateway_share_links.GatewayShareLinkDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        fetch_user_project_row=fetch_user_project_row,
        project_summary_from_row=_summary_from_row,
        ensure_project_workspace_ready=_ensure_project_workspace_ready,
        supabase_rest_select=supabase_rest_select,
        supabase_rest_write=supabase_rest_write,
        now_utc=now_utc,
        gateway_log=gateway_log,
    )


async def _resolve_share_access(
    request: Request | WebSocket,
    project_id: str,
) -> _project_share_links.ShareAccess | None:
    return await _gateway_share_links.resolve_share_access(
        request,
        project_id,
        deps=_gateway_share_link_dependencies(),
    )


def _alpha_access_dependencies() -> _alpha_access_routes.AlphaAccessRouteDependencies:
    return _alpha_access_routes.AlphaAccessRouteDependencies(
        supabase_rest_write=supabase_rest_write,
        gateway_log=gateway_log,
    )


def _gateway_privacy_dependencies() -> _gateway_privacy.PrivacyRouteDependencies:
    return _gateway_privacy.PrivacyRouteDependencies(
        require_authenticated_user=require_authenticated_user,
        supabase_rest_write=supabase_rest_write,
        supabase_rest_select=supabase_rest_select,
        delete_auth_user=supabase_admin_delete_user,
        normalize_email=normalize_email,
        now_utc=now_utc,
        gateway_log=gateway_log,
    )


def _alpha_feedback_dependencies() -> _alpha_feedback_routes.AlphaFeedbackRouteDependencies:
    return _alpha_feedback_routes.AlphaFeedbackRouteDependencies(
        require_authenticated_user=require_authenticated_user,
        supabase_rest_write=supabase_rest_write,
        supabase_rest_select=supabase_rest_select,
        normalize_email=normalize_email,
        super_admin_emails=SUPER_ADMIN_EMAILS,
        fetch_access_grants=fetch_access_grants,
    )


if auth_enabled():
    _alpha_feedback_routes.register_alpha_feedback_routes(app, _alpha_feedback_dependencies)
    _alpha_access_routes.register_alpha_access_routes(app, _alpha_access_dependencies)
    _gateway_auth.register_gateway_auth_routes(app, _gateway_auth_dependencies)
    _gateway_profile.register_gateway_profile_routes(app, _gateway_profile_dependencies)
    _gateway_public.register_gateway_public_routes(app, _gateway_public_dependencies)
    _gateway_privacy.register_privacy_routes(app, _gateway_privacy_dependencies)
    _gateway_share_links.register_gateway_share_link_routes(app, _gateway_share_link_dependencies)

_gateway_diagnostics.register_diagnostics_routes(app)
_gateway_bridge_state.register_gateway_bridge_state_routes(app, _gateway_bridge_state_dependencies)
_gateway_bridge_leases.register_gateway_bridge_lease_routes(app, _gateway_bridge_lease_dependencies)
_gateway_bridge_jobs.register_gateway_bridge_job_routes(app, _gateway_bridge_job_dependencies)
_gateway_bridge_covers.register_gateway_bridge_cover_routes(app, _gateway_bridge_cover_dependencies)
_gateway_bridge_media.register_gateway_bridge_media_routes(app, _gateway_bridge_media_dependencies)
_gateway_bridge_projects.register_gateway_bridge_project_routes(app, _gateway_bridge_project_dependencies)
from web.routes.media_tools import register_media_tools_routes as _register_media_tools_routes
from pipeline.agent.operations.media_tools.sidecar import install_runtime_backend_resolver as _install_media_tools_runtime_backend_resolver
_install_media_tools_runtime_backend_resolver(ensure_runtime_backend)
from web.checkpoint_edit_runtime import CheckpointEditRuntime
_register_media_tools_routes(app, checkpoint_edits=CheckpointEditRuntime(lambda: get_assets_persistence(None)))


async def auth_telemetry(payload: AuthTelemetryEvent, request: Request) -> dict[str, Any]:
    return await _gateway_auth.auth_telemetry(payload, request, deps=_gateway_auth_dependencies())


async def auth_config() -> dict[str, Any]:
    return await _gateway_auth.auth_config(deps=_gateway_auth_dependencies())


async def public_news_more_posts(limit: int = 20) -> dict[str, Any]:
    return await _gateway_public.public_news_more_posts(limit, deps=_gateway_public_dependencies())


# CONCURRENCY_ROADMAP E3 — /version endpoint. Railway sets
# RAILWAY_GIT_COMMIT_SHA on every build; we surface it (truncated) so
# the frontend footer + ops queries can answer "which build is live?"
# without grepping logs.
#
# This resolves through the same helper the queue stamps jobs with, so
# /version cannot disagree with what workers actually match on. It used to
# resolve independently and fall back to RAILWAY_DEPLOYMENT_ID, which the claim
# path deliberately rejects — so /version could report a deployment UUID as the
# build while jobs carried "dev", and an operator confirming a rollout was
# reading a number no worker ever compared against.
_VERSION_COMMIT = service_build_revision()
# A deployment id is an identity, not a time. Reporting it as builtAt made the
# footer render a UUID where a timestamp belongs; it is surfaced under its own
# key instead.
_VERSION_BUILT_AT = isoformat_from_timestamp(time.time())
_VERSION_DEPLOYMENT_ID = os.getenv("RAILWAY_DEPLOYMENT_ID") or ""


API_VERSION = "1"


def _gateway_health_dependencies() -> _gateway_health.GatewayHealthDependencies:
    async def _write_client_error(entry: dict[str, Any]) -> Any:
        from web.admin_console_api import _pgrest_write

        return await _pgrest_write("POST", "morpheuswire_client_errors", body=entry)

    return _gateway_health.GatewayHealthDependencies(
        version_commit=_VERSION_COMMIT,
        version_built_at=_VERSION_BUILT_AT,
        version_deployment_id=_VERSION_DEPLOYMENT_ID,
        api_version=API_VERSION,
        supabase_url=SUPABASE_URL,
        supabase_service_role_key=SUPABASE_SERVICE_ROLE_KEY,
        supabase_anon_key=SUPABASE_ANON_KEY,
        # Readiness must not compete with proxy traffic or background sweeps.
        # If the shared pool is saturated, Railway still needs an independent
        # path to establish that Supabase and this process are healthy.
        get_http_client=get_supabase_http_client,
        gateway_log=gateway_log,
        runtime_running_count=runtime_manager.running_count,
        runtime_current_project_id=runtime_manager.current_project_id,
        logger=LOGGER,
        client_error_writer=_write_client_error,
    )


async def app_version() -> dict[str, Any]:
    return _gateway_health.version_payload(_gateway_health_dependencies())


async def redeem_trial_invite(payload: TrialInviteRedeemRequest) -> dict[str, Any]:
    return await _gateway_auth.redeem_trial_invite(payload, deps=_gateway_auth_dependencies())


async def auth_lookup(email: str) -> dict[str, Any]:
    return await _gateway_auth.auth_lookup(email, deps=_gateway_auth_dependencies())


# Backwards-compat aliases for stale frontend bundles. Older builds called
# /api/auth/email-status (singular path under /api). Without these, a tab
# loaded against the prior bundle silently 200s with the SPA HTML body and
# the email input shows a JSON-parse error. Both aliases proxy straight to
# auth_lookup so the response shape is identical.
async def api_auth_email_status_alias(email: str) -> dict[str, Any]:
    return await auth_lookup(email)


async def api_auth_lookup_alias(email: str) -> dict[str, Any]:
    return await auth_lookup(email)


async def auth_bootstrap(request: Request) -> dict[str, Any]:
    return await _gateway_auth.auth_bootstrap(request, deps=_gateway_auth_dependencies())


def _health_base_payload() -> dict[str, Any]:
    return _gateway_health.health_base_payload(_gateway_health_dependencies())


async def _probe_supabase_readiness() -> str:
    return await _gateway_health.probe_supabase_readiness(_gateway_health_dependencies())


_gateway_health.register_gateway_health_routes(app, _gateway_health_dependencies)



async def bridge_list_projects(
    request: Request,
    limit: int = 20,
    offset: int = 0,
    hydrate: bool = False,
) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_list_projects(
        request,
        limit=limit,
        offset=offset,
        hydrate=hydrate,
        deps=_gateway_bridge_project_dependencies(),
    )


def _summary_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return _gateway_bridge_projects.summary_from_row(
        row,
        deps=_gateway_bridge_project_dependencies(),
    )

async def bridge_backend_state(request: Request) -> dict[str, Any]:
    return await _gateway_bridge_state.bridge_backend_state(
        request,
        deps=_gateway_bridge_state_dependencies(),
    )


async def bridge_return_to_projects(request: Request) -> dict[str, Any]:
    return await _gateway_bridge_state.bridge_return_to_projects(
        request,
        deps=_gateway_bridge_state_dependencies(),
    )



async def bridge_create_project(
    payload: BridgeCreateProjectRequest,
    request: Request,
) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_create_project(
        payload,
        request,
        deps=_gateway_bridge_project_dependencies(),
    )

async def bridge_select_project(project_id: str, request: Request) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_select_project(
        project_id,
        request,
        deps=_gateway_bridge_project_dependencies(),
    )

async def bridge_media_signed_url(
    project_id: str,
    request: Request,
    *,
    kind: str,
    filename: str,
    ttl: int = 3600,
    width: int | None = None,
    height: int | None = None,
    resize: str | None = None,
    quality: int | None = None,
    format: str | None = None,
) -> dict[str, Any]:
    return await _gateway_bridge_media.bridge_media_signed_url(
        project_id,
        request,
        kind=kind,
        filename=filename,
        ttl=ttl,
        width=width,
        height=height,
        resize=resize,
        quality=quality,
        format=format,
        deps=_gateway_bridge_media_dependencies(),
    )



async def _cancel_and_drain_project_jobs(
    project_id: str,
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    return await _gateway_bridge_projects.cancel_and_drain_project_jobs(
        project_id,
        timeout_seconds=timeout_seconds,
        deps=_gateway_bridge_project_dependencies(),
    )


async def _cascade_delete_project_state(
    owner_user_id: str,
    project_id: str,
    project_dir: Path | None,
    audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await _gateway_bridge_projects.cascade_delete_project_state(
        owner_user_id,
        project_id,
        project_dir,
        deps=_gateway_bridge_project_dependencies(),
        audit=audit,
    )


async def bridge_update_project(project_id: str, request: Request) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_update_project(
        project_id,
        request,
        deps=_gateway_bridge_project_dependencies(),
    )


async def bridge_delete_project(project_id: str, request: Request) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_delete_project(
        project_id,
        request,
        deps=_gateway_bridge_project_dependencies(),
    )


async def bridge_claim_write_lease(project_id: str, request: Request) -> dict[str, Any]:
    return await _gateway_bridge_leases.bridge_claim_write_lease(
        project_id,
        request,
        deps=_gateway_bridge_lease_dependencies(),
    )


async def bridge_cancel_project_jobs(
    project_id: str,
    request: Request,
) -> dict[str, Any]:
    return await _gateway_bridge_jobs.bridge_cancel_project_jobs(
        project_id,
        request,
        deps=_gateway_bridge_job_dependencies(),
    )


async def bridge_cleanup_orphan_projects(request: Request) -> dict[str, Any]:
    return await _gateway_bridge_projects.bridge_cleanup_orphan_projects(
        request,
        deps=_gateway_bridge_project_dependencies(),
    )


async def _ensure_bridge_project_cover(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
) -> bool:
    return await _gateway_bridge_covers.ensure_bridge_project_cover(
        project_id,
        owner_user_id,
        project_dir,
        deps=_gateway_bridge_cover_dependencies(),
    )


async def bridge_project_cover(project_id: str, request: Request):
    return await _gateway_bridge_covers.bridge_project_cover(
        project_id,
        request,
        deps=_gateway_bridge_cover_dependencies(),
    )


def _runtime_proxy_context() -> _gateway_proxy.RuntimeProxyContext:
    return _gateway_proxy.RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=session_id_from_request,
        implicit_session_id=_implicit_session_id,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=get_http_client,
        current_correlation_id=current_correlation_id,
        runtime_workspace_request=_runtime_workspace_request,
        runtime_mutation_request=_runtime_mutation_request,
        upsert_write_lease=_upsert_write_lease,
        writer_lease_conflict_response=_writer_lease_conflict_response,
        write_lease_headers=_write_lease_headers,
        gateway_log=gateway_log,
        hop_by_hop_headers=HOP_BY_HOP_HEADERS,
        resolve_share_access=_resolve_share_access,
        stop_runtime_backend=runtime_manager.stop_project,
        running_runtime_port=runtime_manager.port_for,
    )


def _runtime_ws_context() -> _gateway_ws.RuntimeWebSocketContext:
    return _gateway_ws.RuntimeWebSocketContext(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        bind_correlation_id=bind_correlation_id,
        current_correlation_id=current_correlation_id,
        new_correlation_id=new_correlation_id,
        reset_correlation_id=reset_correlation_id,
        gateway_log=gateway_log,
        runtime_ws_max_size_bytes=RUNTIME_WS_MAX_SIZE_BYTES,
        resolve_share_access=_resolve_share_access,
    )


def _gateway_static_dependencies() -> _gateway_static.GatewayStaticDependencies:
    return _gateway_static.GatewayStaticDependencies(frontend_dist=FRONTEND_DIST)


_gateway_proxy.register_runtime_proxy_routes(app, _runtime_proxy_context)
_gateway_ws.register_runtime_ws_routes(app, _runtime_ws_context)
_gateway_static.register_gateway_static_routes(app, _gateway_static_dependencies)


async def frontend(full_path: str) -> Response:
    return await _gateway_static.frontend(full_path, deps=_gateway_static_dependencies())


if __name__ == "__main__":
    uvicorn.run(
        "web.gateway:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=False,
    )
