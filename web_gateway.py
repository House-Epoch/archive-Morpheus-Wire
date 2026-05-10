from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import re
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
import websockets

# Load .env / .env.local BEFORE importing any local module that reads env vars
# at module scope (media_mirror reads SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY
# at import time to decide is_available()). On Railway these are preset in the
# shell, but locally they only materialize after load_dotenv runs.
#
# Guard with MORPHEUSWIRE_DOTENV_LOADED so subprocesses (server.py sidecars,
# run_pipeline.py workers) inherit the parent's env verbatim instead of
# re-overriding values the parent deliberately mutated per-call (e.g.
# SCREENWIRE_PROJECTS_ROOT pointing at the per-owner project subtree).
from dotenv import load_dotenv
_APP_DIR_FOR_ENV = Path(__file__).resolve().parent
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(_APP_DIR_FOR_ENV / ".env")
    load_dotenv(_APP_DIR_FOR_ENV / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

import media_mirror
from media_paths import indexed_asset_kind_for_media_kind, relative_media_path_candidates
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from graph.api import (
    bind_correlation_id,
    current_correlation_id,
    install_correlation_log_filter,
    new_correlation_id,
    reset_correlation_id,
)
from runtime_logging import configure_logging, log_event
from supabase_persistence import (
    SCREENWIRE_PIPELINE_EVENTS_TABLE,
    SCREENWIRE_PIPELINE_JOBS_TABLE,
    get_supabase_persistence,
    install_pipeline_event_sink,
)
from workspace_api import (
    _normalize_pipeline_invalidations,
    phase_completion_state,
    pipeline_artifact_progress,
    pipeline_runtime_progress,
    resolve_clean_phase_status,
    resolve_dirty_phase_status,
)

# Pillar 2.2B — application-level webhook alert dispatcher. All imports
# from alerts.py are safe even when MORPHEUSWIRE_ALERTS_WEBHOOK_URL is
# unset; dispatch_alert() no-ops silently in that case.
from alerts import (
    close_alert_client,
    dispatch_alert,
    register_circuit_breaker_alerts,
    stalled_sweep_interval_seconds,
    stalled_threshold_minutes,
)


APP_DIR = _APP_DIR_FOR_ENV
# .env / .env.local are already loaded above — before `import media_mirror`
# so that module-level env reads (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
# see the real values on local dev.
LOGGER = configure_logging("screenwire-gateway")

USER_PROJECT_APPROVAL_COLUMNS = {
    "skeletonApprovedAt": "skeleton_approved_at",
    "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at",
    "timelineApprovedAt": "timeline_approved_at",
    "videoApprovedAt": "video_approved_at",
}
USER_PROJECT_SELECT_COLUMNS = (
    "id,owner_user_id,owner_email,name,description,status,progress,concept,"
    "manifest_summary,cover_image_url,current_gate,skeleton_approved_at,"
    "pre_assets_approved_at,references_approved_at,timeline_approved_at,"
    "video_approved_at,created_at,updated_at,last_opened_at"
)


class _Unset:
    pass


_UNSET = _Unset()


def _env_truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _allow_local_media_backfill_on_read() -> bool:
    """Legacy escape hatch for local-only user-media reads.

    Default is off so a deployed web request never repairs missing Storage
    objects from whatever happens to exist on that replica's disk.
    """
    return _env_truthy("MORPHEUSWIRE_ALLOW_LOCAL_MEDIA_BACKFILL_ON_READ")

# Pillar 3.1 — Server-owned trace context. Configure OpenTelemetry FIRST so
# the CorrelationLogFilter installed below can stamp trace_id/span_id from
# the active span on every record. configure_otel() is idempotent and
# tolerates missing OTel packages (logs a warning, returns False), which
# keeps local dev / minimal-deps containers booting.
try:
    from observability.otel_setup import configure_otel as _configure_otel
    _service_version = (
        os.getenv("RAILWAY_GIT_COMMIT_SHA")
        or os.getenv("MORPHEUSWIRE_GATEWAY_VERSION")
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
# AGENT_READ_HERE_FIRST/OBSERVABILITY.md section 1.3.
install_correlation_log_filter(logging.getLogger())
DEFAULT_PROJECTS_ROOT = Path("/data/projects") if Path("/data").exists() else APP_DIR / "projects"
PROJECTS_ROOT = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT", str(DEFAULT_PROJECTS_ROOT))).resolve()
TEMPLATE_ROOT = Path(os.getenv("SCREENWIRE_TEMPLATE_ROOT", APP_DIR / "projects" / "_template")).resolve()
FRONTEND_DIST = APP_DIR / "apps" / "morpheus-studio" / "dist"
BACKEND_SCRIPT = APP_DIR / "server.py"
CREATE_PROJECT_SCRIPT = APP_DIR / "create_project.py"
SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL") or "info@morpheuswire.io"
SUPER_ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.getenv("SUPER_ADMIN_EMAILS", "").split(",")
    if email.strip()
}
ROLE_PRIORITY = {
    "locked": 0,
    "trial": 1,
    "beta_user": 2,
    "member": 3,
    "basic": 4,
    "premium": 5,
    # Internal staff roles. Promoter is the lightest staff tier — granted
    # to operators who handle community / outreach / launch trials but
    # don't need full admin write access. Sits above premium (a customer
    # tier) and below admin in the priority ladder.
    "promoter": 6,
    "admin": 7,
    "super_admin": 8,
}
ROLE_PERMISSIONS = {
    "locked": [],
    "trial": ["view_directory", "view_beta_news"],
    "beta_user": ["view_directory", "view_beta_news"],
    "member": ["view_directory", "view_beta_news"],
    "basic": ["view_directory", "view_beta_news"],
    "premium": ["view_directory", "view_beta_news"],
    # Promoter — internal community / outreach staff. Gets Team Console
    # entry only for trial invite creation. It must not inherit request,
    # usage, project, member, or site-metric visibility.
    "promoter": [
        "view_beta_news",
        "advertising_trials",
    ],
    "admin": [
        "view_directory",
        "view_beta_news",
        "manage_members",
        "front_house",
        "manage_projects",
        "review_requests",
        "advertising_trials",
    ],
    "super_admin": [
        "view_directory",
        "view_beta_news",
        "manage_members",
        "front_house",
        "manage_projects",
        "review_requests",
        "advertising_trials",
    ],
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
# Large projects can exceed the `websockets` client default 1 MiB frame size
# when the sidecar emits a full workspace snapshot. Keep the gateway-side
# proxy bounded but high enough for active production projects.
RUNTIME_WS_MAX_SIZE_BYTES = int(os.getenv("RUNTIME_WS_MAX_SIZE_BYTES", str(16 * 1024 * 1024)))
http_client: httpx.AsyncClient | None = None
_inflight_requests: int = 0
_shutdown_event: asyncio.Event | None = None
_SCREENWIRE_SESSION_ID_HEADER = "x-screenwire-session-id"
_WRITE_LEASE_TTL_SECONDS = max(
    15.0,
    float(os.getenv("SCREENWIRE_WRITE_LEASE_TTL_SECONDS", "60") or 60.0),
)
# Jitter range (0–5s) added to each lease renewal to prevent thundering
# herd when multiple blocked writers retry simultaneously on expiry.
_WRITE_LEASE_JITTER_MAX_SECONDS = float(
    os.getenv("SCREENWIRE_WRITE_LEASE_JITTER_MAX_SECONDS", "5") or 5.0
)
_WRITE_LEASE_MAX_SIZE = 500


def _parse_allowed_origins() -> list[str]:
    raw = str(os.getenv("SCREENWIRE_ALLOWED_ORIGINS") or "").strip()
    if raw:
        return [item.strip() for item in raw.split(",") if item.strip()]
    return [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "https://app.morpheuswire.io",
        "https://web-production-8fa2c.up.railway.app",
    ]


ALLOWED_ORIGINS = _parse_allowed_origins()
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS


def gateway_log(level: int, event: str, /, **fields: Any) -> None:
    log_event(LOGGER, level, event, **fields)


def _require_env(label: str, resolved_value: str) -> None:
    """Abort startup if a required environment variable resolved to an empty string."""
    if not resolved_value.strip():
        gateway_log(logging.CRITICAL, "required_env_missing", missing_var=label)
        sys.exit(1)


@dataclass(slots=True)
class WriteLeaseState:
    project_id: str
    owner_user_id: str
    owner_email: str
    session_id: str
    claimed_at: str
    renewed_at: str
    expires_at: str
    expires_monotonic: float

    def is_owned_by(self, user_id: str, session_id: str) -> bool:
        if self.session_id and session_id:
            return self.session_id == session_id
        return bool(self.owner_user_id and user_id and self.owner_user_id == user_id)


_write_leases: dict[str, WriteLeaseState] = {}


class BridgeCreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    creativityLevel: str = "balanced"
    frameBudget: str | int = "auto"
    mediaStyle: str = "live_clear"
    seedFile: str | None = None


def auth_enabled() -> bool:
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY)


def get_http_client() -> httpx.AsyncClient:
    global http_client
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=HTTP_CLIENT_TIMEOUT, limits=HTTP_CLIENT_LIMITS)
    return http_client


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def session_id_from_request(request: Request | WebSocket) -> str:
    try:
        headers = request.headers
    except AttributeError:
        # Synthetic/mock request objects in tests may not expose .headers;
        # real Request / WebSocket instances always do.
        return ""
    raw = str(
        headers.get(_SCREENWIRE_SESSION_ID_HEADER)
        or headers.get("x-client-session-id")
        or ""
    ).strip()
    if not raw:
        return ""
    # Header is generated client-side and echoed back in responses; keep it
    # printable + bounded so it is safe to log and serialize.
    return re.sub(r"[^A-Za-z0-9._:-]", "", raw)[:160]


def _implicit_session_id(user_id: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._:-]", "", str(user_id or "").strip())[:120]
    return f"user:{normalized}" if normalized else ""


def _active_write_lease(project_id: str) -> WriteLeaseState | None:
    lease = _write_leases.get(project_id)
    if lease is None:
        return None
    if lease.expires_monotonic > time.monotonic():
        return lease
    _write_leases.pop(project_id, None)
    return None


def _prune_write_lease_cache() -> None:
    expired = [project_id for project_id, lease in _write_leases.items() if lease.expires_monotonic <= time.monotonic()]
    for project_id in expired:
        _write_leases.pop(project_id, None)
    if len(_write_leases) <= _WRITE_LEASE_MAX_SIZE:
        return
    oldest = sorted(_write_leases, key=lambda key: _write_leases[key].expires_monotonic)
    for project_id in oldest[: len(_write_leases) - _WRITE_LEASE_MAX_SIZE]:
        _write_leases.pop(project_id, None)


def _upsert_write_lease(
    project_id: str,
    user_id: str,
    email: str,
    session_id: str,
    *,
    force: bool = False,
    claim_if_missing: bool = False,
    renew: bool = False,
) -> WriteLeaseState | None:
    normalized_session_id = session_id or _implicit_session_id(user_id)
    lease = _active_write_lease(project_id)
    if force:
        lease = None
    if lease is None:
        if not (force or claim_if_missing or renew):
            return None
        now_iso = now_utc().isoformat()
        next_lease = WriteLeaseState(
            project_id=project_id,
            owner_user_id=user_id,
            owner_email=email,
            session_id=normalized_session_id,
            claimed_at=now_iso,
            renewed_at=now_iso,
            expires_at=isoformat_from_timestamp(time.time() + _WRITE_LEASE_TTL_SECONDS + random.uniform(0, _WRITE_LEASE_JITTER_MAX_SECONDS)),
            expires_monotonic=time.monotonic() + _WRITE_LEASE_TTL_SECONDS + random.uniform(0, _WRITE_LEASE_JITTER_MAX_SECONDS),
        )
        _write_leases[project_id] = next_lease
        _prune_write_lease_cache()
        return next_lease
    if lease.is_owned_by(user_id, normalized_session_id):
        if renew:
            lease = WriteLeaseState(
                project_id=lease.project_id,
                owner_user_id=lease.owner_user_id,
                owner_email=lease.owner_email,
                session_id=lease.session_id,
                claimed_at=lease.claimed_at,
                renewed_at=now_utc().isoformat(),
                expires_at=isoformat_from_timestamp(time.time() + _WRITE_LEASE_TTL_SECONDS + random.uniform(0, _WRITE_LEASE_JITTER_MAX_SECONDS)),
                expires_monotonic=time.monotonic() + _WRITE_LEASE_TTL_SECONDS + random.uniform(0, _WRITE_LEASE_JITTER_MAX_SECONDS),
            )
            _write_leases[project_id] = lease
        return lease
    return lease


def _write_lease_payload(
    project_id: str,
    user_id: str,
    session_id: str,
) -> dict[str, Any] | None:
    lease = _active_write_lease(project_id)
    if lease is None:
        return None
    normalized_session_id = session_id or _implicit_session_id(user_id)
    return {
        "projectId": project_id,
        "holderUserId": lease.owner_user_id,
        "holderEmail": lease.owner_email,
        "holderSessionId": lease.session_id,
        "mine": lease.is_owned_by(user_id, normalized_session_id),
        "claimedAt": lease.claimed_at,
        "renewedAt": lease.renewed_at,
        "expiresAt": lease.expires_at,
    }


def _write_lease_headers(project_id: str, user_id: str, session_id: str) -> dict[str, str]:
    payload = _write_lease_payload(project_id, user_id, session_id)
    if payload is None:
        return {"X-Writer-Lease-State": "none"}
    headers = {
        "X-Writer-Lease-State": "active",
        "X-Writer-Lease-Mine": "1" if payload["mine"] else "0",
        "X-Writer-Lease-User-Id": str(payload["holderUserId"] or ""),
        "X-Writer-Lease-Email": str(payload["holderEmail"] or ""),
        "X-Writer-Lease-Session-Id": str(payload["holderSessionId"] or ""),
        "X-Writer-Lease-Claimed-At": str(payload["claimedAt"] or ""),
        "X-Writer-Lease-Renewed-At": str(payload["renewedAt"] or ""),
        "X-Writer-Lease-Expires-At": str(payload["expiresAt"] or ""),
    }
    return headers


def _writer_lease_conflict_response(
    project_id: str,
    user_id: str,
    session_id: str,
    lease: WriteLeaseState,
) -> JSONResponse:
    holder = lease.owner_email or lease.owner_user_id or "another session"
    return JSONResponse(
        status_code=409,
        content={
            "detail": f"Read-only. {holder} currently holds the write lease for this project.",
            "error": "write_lease_held",
            "lease": _write_lease_payload(project_id, user_id, session_id),
        },
        headers=_write_lease_headers(project_id, user_id, session_id),
    )


def _runtime_workspace_request(project_id: str, full_path: str, method: str) -> bool:
    normalized_path = full_path.lstrip("/")
    expected = f"api/projects/{project_id}/workspace"
    return method.upper() == "GET" and normalized_path == expected


def _runtime_mutation_request(method: str) -> bool:
    normalized = method.upper()
    return normalized not in {"GET", "HEAD", "OPTIONS"}


def is_grant_active(grant: dict[str, Any]) -> bool:
    if grant.get("revoked_at"):
        return False
    expires_at = parse_datetime(grant.get("expires_at"))
    return expires_at is None or expires_at > now_utc()


def resolve_viewer_capabilities(role: str, permissions: list[str]) -> dict[str, Any]:
    resolved_permissions = permissions if role != "locked" else []
    can_access_directory = "view_directory" in resolved_permissions
    can_access_beta_news = "view_beta_news" in resolved_permissions
    can_manage_members = role == "super_admin" or "manage_members" in resolved_permissions
    can_manage_projects = role == "super_admin" or "manage_projects" in resolved_permissions
    can_review_requests = role == "super_admin" or "review_requests" in resolved_permissions
    can_grant_trial_access = role == "super_admin" or "advertising_trials" in resolved_permissions
    can_whitelist_member_tiers = role == "super_admin" or "front_house" in resolved_permissions
    can_see_admin_panel = role in {"super_admin", "admin", "promoter"} and (
        can_manage_members
        or can_manage_projects
        or can_review_requests
        or can_grant_trial_access
    )
    return {
        "permissions": resolved_permissions,
        "canAccessDirectory": can_access_directory,
        "canAccessBetaNews": can_access_beta_news,
        "canManageMembers": can_manage_members,
        "canManageProjects": can_manage_projects,
        "canReviewRequests": can_review_requests,
        "canGrantTrialAccess": can_grant_trial_access,
        "canWhitelistMemberTiers": can_whitelist_member_tiers,
        "canSeeAdminPanel": can_see_admin_panel,
        "canEditPermissions": role == "super_admin",
    }


def build_locked_viewer(
    email: str = "",
    locked_reason: str = "awaiting_whitelist",
    trial_expired_at: str | None = None,
) -> dict[str, Any]:
    return {
        "email": email,
        "role": "locked",
        "effectiveRole": "locked",
        "grantExpiresAt": None,
        "trialExpired": locked_reason == "trial_expired",
        "trialExpiredAt": trial_expired_at,
        "lockedReason": locked_reason,
        "allowed": False,
        "isAdmin": False,
        "isSuperAdmin": False,
        **resolve_viewer_capabilities("locked", []),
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
    client = get_http_client()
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
        # constraint names, and row values into error responses; surfacing that
        # to the browser leaks DB-internal schema (and occasionally another
        # session's user data on concurrent-conflict 502s). Keep the full body
        # server-side, return an opaque message + correlation_id to the client.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "supabase_rest_write_failed",
            method=method.upper(),
            table=table,
            status_code=response.status_code,
            body=response.text[:2000],
            correlation_id=cid,
        )
        raise HTTPException(
            status_code=502,
            detail="Upstream persistence error.",
            headers={"x-correlation-id": cid},
        )
    # Invalidate cached reads for this table after a successful write.
    try:
        from supabase_cache import invalidate_table
        invalidate_table(table)
    except Exception:  # noqa: bare-except-ok
        pass

    try:
        payload = response.json()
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
            from supabase_cache import get_cached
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

    client = get_http_client()
    response = await client.get(url, headers=headers, params=params, timeout=10.0)

    if response.status_code >= 400:
        # HIGH-1 (inspection §4) — do NOT leak the upstream body into the
        # client-visible detail. Keep the full body in the structured
        # server-side log; return opaque message + correlation_id.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "supabase_rest_select_failed",
            table=table,
            status_code=response.status_code,
            params=params,
            body=response.text[:2000],
            correlation_id=cid,
        )
        raise HTTPException(
            status_code=502,
            detail="Upstream persistence error.",
            headers={"x-correlation-id": cid},
        )

    payload = response.json()
    rows = payload if isinstance(payload, list) else []

    if cache_ttl > 0:
        try:
            from supabase_cache import put_cached
            put_cached(table, params, rows, ttl=cache_ttl)
        except Exception:  # noqa: bare-except-ok
            pass

    return rows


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


class SupabaseAuthTransientError(RuntimeError):
    """Supabase GoTrue was unreachable or returned 5xx/429.

    Distinct from a genuine auth rejection (401/403). The caller should
    translate this into a 503 Retry-After so the client retries instead
    of treating a transient Supabase blip as an auth failure. Before this
    distinction existed, a single Cloudflare 502 between the gateway and
    Supabase would 401 every `/bridge/*` request for the whole blip
    window — which is the polling-401-flood symptom seen on 2026‑04‑23.
    """


async def fetch_supabase_user(access_token: str | None) -> dict[str, Any] | None:
    """Resolve the Supabase user for `access_token`.

    Returns:
        dict  — user payload (authenticated)
        None  — no token OR Supabase returned a genuine 401/403

    Raises:
        SupabaseAuthTransientError — Supabase network/5xx/429. Caller
            should surface 503, not 401.
    """
    if not auth_enabled() or not access_token:
        return None

    headers = {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {access_token}",
    }
    url = f"{SUPABASE_URL}/auth/v1/user"

    max_attempts = 3
    last_transient: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            client = get_http_client()
            response = await client.get(url, headers=headers, timeout=10.0)
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_transient = exc
            if attempt < max_attempts:
                await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
                continue
            raise SupabaseAuthTransientError(f"transport: {exc}") from exc

        status = response.status_code
        if 200 <= status < 300:
            try:
                payload = response.json()
            except ValueError as exc:
                # A 2xx with a non-JSON body is almost always an upstream
                # proxy glitch (Cloudflare HTML error page sneaking past
                # the status code). Treat as transient and retry rather
                # than mis-classifying a healthy session as unauth — the
                # exact failure mode this function is trying to avoid.
                last_transient = exc
                if attempt < max_attempts:
                    await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
                    continue
                raise SupabaseAuthTransientError(
                    f"non-JSON 2xx body from /auth/v1/user: {exc}"
                ) from exc
            if isinstance(payload, dict):
                return payload
            # 2xx that parses but isn't a dict — unexpected shape, not a
            # retryable upstream issue. Treat as a hard auth failure.
            return None
        if status in (401, 403):
            # Genuine auth rejection — token is invalid/expired. Do not
            # retry; the caller should 401 the upstream request so the
            # client can refresh and re-issue.
            return None
        if status == 429 or 500 <= status < 600:
            last_transient = RuntimeError(f"auth endpoint {status}")
            if attempt < max_attempts:
                await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
                continue
            raise SupabaseAuthTransientError(f"status={status}")
        # Any other 4xx (e.g. 400 bad request) — treat as client error,
        # don't retry, don't raise transient. Caller returns 401.
        return None

    if last_transient is not None:
        raise SupabaseAuthTransientError(str(last_transient)) from last_transient
    return None


async def supabase_admin_has_user(email: str) -> bool:
    """Check whether an `auth.users` row exists for `email`.

    Uses the Auth Admin REST API with the service-role key — PostgREST
    doesn't expose the `auth` schema, so we have to go through the admin
    endpoint. Returns False on any transport failure so the UX falls
    back to Supabase's own "silent no-op" behavior rather than raising.

    Called from `/auth/lookup` so the client can distinguish
    "whitelisted and signed up" from "whitelisted but never signed up".
    That second case is the one that makes forgot-password silently
    succeed without sending email — the fix is to route those users to
    the sign-up flow instead.

    Implementation note: GoTrue's `/admin/users?email=X` query param is
    currently ignored on this Supabase version (confirmed empirically —
    the call returned the first user in the table regardless of the
    email value). The `?filter=email.eq.X` PostgREST-style syntax
    returns zero rows even for existing users. The only reliable path
    today is "list users + filter client-side". `per_page=1000` covers
    the small-beta user count; scale this to a paginated loop if the
    table ever grows past 1k rows.
    """
    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    normalized = normalize_email(email)
    if not normalized:
        return False
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }
    page = 1
    per_page = 1000
    try:
        client = get_http_client()
        while True:
            response = await client.get(
                f"{SUPABASE_URL}/auth/v1/admin/users",
                headers=headers,
                params={"page": str(page), "per_page": str(per_page)},
                timeout=10.0,
            )
            if response.status_code >= 400:
                gateway_log(
                    logging.WARNING,
                    "supabase_admin_user_lookup_failed",
                    email=normalized,
                    status_code=response.status_code,
                    body=response.text[:200],
                )
                return False
            try:
                payload = response.json()
            except ValueError:
                # Malformed / non-JSON admin response — treat as "user not found"
                # rather than crashing auth. The isinstance guard below handles
                # shape mismatches.
                return False
            users = payload.get("users") if isinstance(payload, dict) else None
            if not isinstance(users, list):
                return False
            # The admin endpoint treats the `email` query as a prefix
            # match, so re-verify equality before returning True.
            for row in users:
                row_email = str((row or {}).get("email") or "").lower()
                if row_email == normalized:
                    return True
            # If this page was not full, there are no more pages.
            if len(users) < per_page:
                return False
            page += 1
    except httpx.HTTPError as exc:
        gateway_log(logging.WARNING, "supabase_admin_user_lookup_transport", email=normalized, error=str(exc))
        return False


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
        expired_trial = await fetch_latest_expired_trial_grant(normalized)
        if expired_trial:
            return build_locked_viewer(
                normalized,
                locked_reason="trial_expired",
                trial_expired_at=expired_trial.get("expires_at"),
            )
        return build_locked_viewer(normalized)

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
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        # Fallback: accept access_token query param for browser-initiated
        # requests (img src, file downloads) where Authorization headers
        # cannot be set. Programmatic fetch() calls should always prefer
        # the Authorization header — query params leak into logs and
        # Referer headers.
        query_token = request.query_params.get("access_token")
        return query_token.strip() or None if query_token else None
    return authorization.split(" ", 1)[1].strip() or None


def read_json_if_exists(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # OSError: race between exists() and read_text (file vanished / perm).
        # ValueError: json.JSONDecodeError on corrupt manifest.
        return fallback


def _should_force_cloud_scaffold() -> bool:
    """Whether to re-pull project scaffold files from Supabase Storage on every
    /bridge/projects/{id}/select.

    The product is designed web-first: Supabase Storage is the source of truth
    for every project's manifest/graph/onboarding scaffold, and the on-disk
    project tree is a per-request cache. Defaulting this to ON in every
    environment makes local hosts behave identically to a cold Railway pod —
    the local server is a thin optional router (for extensions/mods) and does
    not act as authoritative storage.

    Override with ``MORPHEUSWIRE_CLOUD_FIRST_SCAFFOLD=0`` to keep the legacy
    behaviour (rehydrate only when the local manifest is missing).
    """
    raw = os.getenv("MORPHEUSWIRE_CLOUD_FIRST_SCAFFOLD")
    if raw is None:
        return True
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _legacy_local_projects_allowed() -> bool:
    return str(os.getenv("MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def slugify_project_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]", "", re.sub(r"\s+", "_", name.lower()))
    slug = slug.strip("_") or "project"
    return f"{slug}_{int(time.time() * 1000)}"


def normalize_creativity(value: str | None) -> str:
    if value in {"strict", "balanced", "creative", "unbounded"}:
        return value
    return "balanced"


def latest_completed_at(manifest: dict[str, Any]) -> str | None:
    latest = None
    for phase in (manifest.get("phases") or {}).values():
        completed_at = phase.get("completedAt")
        if isinstance(completed_at, str) and completed_at:
            if latest is None or completed_at > latest:
                latest = completed_at
    return latest


def count_registry_items(graph: dict[str, Any], key: str) -> int:
    registry = graph.get(key)
    if isinstance(registry, dict):
        return len(registry)
    return 0


def isoformat_from_timestamp(timestamp: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))


def update_onboarding_description(project_dir: Path, description: str) -> None:
    """Persist the description the user typed in the new-project modal.

    Stored as `initialDescription` (a wizard pre-fill hint), NOT `extraDetails`.
    Writing the modal text directly into `extraDetails` used to trip
    derive_workflow_status's "concept submitted" heuristic, so the project
    came back as `generating_assets` and the OnboardingWizard never rendered
    \u2014 the user got dropped straight into the project workspace.
    """
    normalized = description.strip()
    if not normalized:
        return

    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding = read_json_if_exists(onboarding_path, {})
    if isinstance(onboarding, dict):
        onboarding["initialDescription"] = normalized
        onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")


def count_completed_reference_assets(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_items = manifest.get("cast") or []
    location_items = manifest.get("locations") or []
    prop_items = manifest.get("props") or []

    cast_ready = len([item for item in cast_items if item.get("compositePath") or item.get("compositeStatus") == "complete"])
    location_ready = len([item for item in location_items if item.get("primaryImagePath") or item.get("imagePath") or item.get("imageStatus") == "complete"])
    prop_ready = len([item for item in prop_items if item.get("imagePath") or item.get("imageStatus") == "complete"])

    return cast_ready + location_ready + prop_ready


def expected_reference_entity_count(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_expected = len(manifest.get("cast") or []) or count_registry_items(graph, "cast")
    location_expected = len(manifest.get("locations") or []) or count_registry_items(graph, "locations")
    prop_expected = len(manifest.get("props") or []) or count_registry_items(graph, "props")
    return cast_expected + location_expected + prop_expected


def derive_workflow_status(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any], workspace_state: dict[str, Any]) -> dict[str, Any]:
    """Status string + 0-100 progress for a project row.

    CONCURRENCY_ROADMAP F1 — single source of truth for the progress
    number. This function now delegates the 0-100 computation to
    `workspace_api.pipeline_runtime_progress`, which is the same
    function the sidecar uses when building the workspace snapshot.
    Previously the gateway used uniform phase counting
    (`completed/7 * 100`) pegged to hardcoded per-stage floors (45 for
    reference_review, 58 for generating_frames, etc.), which meant the
    home-screen card and the in-project navbar routinely disagreed by
    10-25% for the same project. Using the weighted PHASE_WEIGHTS
    math for both surfaces keeps them in sync.

    The status STRING logic is unchanged — it's based on approval
    gates + artifact presence (correct semantic for "what stage is
    this in") and doesn't depend on the progress number at all.
    """
    phases = manifest.get("phases") or {}

    approvals = workspace_state.get("approvals") or {}
    creative_output = project_dir / "creative_output" / "creative_output.md"
    skeleton = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc = project_dir / "creative_output" / "manifest.md"
    has_skeleton = skeleton.exists() or creative_output.exists() or manifest_doc.exists()
    reference_expected = expected_reference_entity_count(manifest, graph)
    reference_ready = count_completed_reference_assets(manifest, graph)
    has_reference_assets = reference_expected > 0 and reference_ready >= reference_expected
    completion = phase_completion_state(project_dir, manifest)
    phase_2_complete = bool(completion.get(2))
    phase_3_complete = bool(completion.get(3))
    pre_assets_approved = bool(approvals.get("preAssetsApprovedAt") or approvals.get("referencesApprovedAt"))

    # Weighted progress from the canonical pipeline_runtime_progress
    # function. target_phase=7 (the final phase) so we get the full
    # 0-100 range; subProgress + activePhase are discarded here since
    # callers of this function only use status + progress.
    try:
        runtime = pipeline_runtime_progress(project_dir, manifest, target_phase=7)
        progress = int(runtime.get("progress") or 0)
    except Exception as exc:
        # Defensive fallback: if anything blows up inside the runtime
        # computation (e.g. a malformed manifest on a brand-new
        # project), fall back to a conservative uniform estimate. The
        # status string below still resolves correctly.
        gateway_log(
            logging.WARNING,
            "pipeline_runtime_progress_fallback",
            project_dir=str(project_dir),
            error=str(exc)[:300],
        )
        completed = sum(1 for idx in range(8) if completion.get(idx))
        progress = round((completed / 8) * 100)

    # An onboarding config with `conceptSubmittedAt` means the user reached the
    # end of the OnboardingWizard and clicked Create Project. We need an
    # explicit marker because `extraDetails`/`logline`/`synopsis` can be
    # populated by the create-modal description, the seed file scaffolder, or
    # other automation \u2014 and inferring "concept submitted" from any of those
    # would make the wizard get skipped on freshly created projects.
    # phase_1_started is kept as a defensive fallback for legacy projects that
    # were created before the explicit marker existed.
    onboarding_cfg = read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {})
    has_submitted_concept = bool((onboarding_cfg.get("conceptSubmittedAt") or "").strip())
    phase_1_started = (phases.get("phase_1") or {}).get("status") in {"running", "in_progress", "complete"}

    # Audit finding I1: when `pipelineInvalidations` marks a phase
    # dirty, we must apply the same dirty-phase resolution the sidecar
    # uses (`workspace_api._status_from_phase_files`). Otherwise the
    # gateway and sidecar can disagree — e.g. the sidecar correctly
    # reports `reference_review` after a phase_4 invalidation while
    # the gateway here would still say `complete` from leftover clips
    # on disk. The shared helper `resolve_dirty_phase_status` is the
    # single source of truth.
    invalidations = _normalize_pipeline_invalidations(workspace_state.get("pipelineInvalidations"))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)
    if invalidations:
        dirty_status = resolve_dirty_phase_status(
            approvals,
            invalidations,
            artifact_progress,
            has_skeleton=has_skeleton,
            has_reference_assets=has_reference_assets,
            phase_2_complete=phase_2_complete,
            phase_3_complete=phase_3_complete,
            pre_assets_approved=pre_assets_approved,
            has_submitted_concept=has_submitted_concept,
            phase_1_started=phase_1_started,
        )
        if dirty_status is not None:
            return {"status": dirty_status, "progress": progress}

    # Clean-state resolution is also delegated to a shared helper. The
    # gateway used to use ad-hoc disk checks (`has_clips`, `has_composed_frames`)
    # and a flatter fall-through that returned "generating_video" the
    # moment `timelineApprovedAt` was set, even when the composed frames
    # weren't fully on disk yet. The sidecar correctly rolled back to
    # "generating_frames" in that case using the richer `artifact_progress`
    # signals — which produced the live drift observed on
    # `frame_budget_test_*` (home card "Rendering Film", project view
    # "Generating Frames"). Routing both paths through
    # `resolve_clean_phase_status` keeps them aligned.
    clean_status = resolve_clean_phase_status(
        approvals,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
        has_submitted_concept=has_submitted_concept,
        phase_1_started=phase_1_started,
    )
    return {"status": clean_status, "progress": progress}


def current_gate_for_status(status: str) -> str | None:
    mapping = {
        "skeleton_review": "skeleton",
        "entity_review": "pre_assets",
        "reference_review": "references",
        "timeline_review": "timeline",
    }
    return mapping.get(str(status or "").strip().lower())


def workspace_state_with_user_project_row(
    workspace_state: dict[str, Any],
    row: dict[str, Any] | None,
) -> dict[str, Any]:
    """Overlay durable user_projects approvals onto the local UI state cache."""
    if not isinstance(row, dict):
        return workspace_state
    state = dict(workspace_state or {})
    approvals = dict(state.get("approvals") or {})
    for approval_key, column_name in USER_PROJECT_APPROVAL_COLUMNS.items():
        value = row.get(column_name)
        if value:
            approvals[approval_key] = value
    if approvals:
        state["approvals"] = approvals
    return state


def project_cover_url(project_id: str, cover_path: Path) -> str | None:
    """Return a stable URL for the project cover, whether or not the file
    exists on this pod's local disk.

    After we moved web to scaffold-only hydrate, `reports/project_cover.png`
    no longer lands under `/data` — bulk media lives exclusively on
    Supabase Storage now. If we only returned a URL when the file was
    local, the home-screen project cards would all render without cover
    art after the volume detach.

    The `/bridge/projects/{id}/cover` endpoint itself now falls through
    to a Supabase signed-URL redirect when the local file is missing,
    so it's safe to hand out the URL and let the endpoint decide. If the
    cover still has not been generated, the endpoint degrades to a bundled
    placeholder rather than breaking the project card.
    Use the project manifest's updated_at (if we have it) as the
    cache-buster; fall back to the local mtime; last resort is a fixed
    version tag so the browser still caches across reloads.
    """
    if cover_path.exists():
        return f"/bridge/projects/{project_id}/cover?v={cover_path.stat().st_mtime_ns}"
    # Local file missing — common post-volume-detach case. Still hand
    # back the bridge URL; the endpoint handles the Supabase fallback.
    manifest_path = cover_path.parent.parent / "project_manifest.json"
    cache_buster = "remote"
    if manifest_path.exists():
        try:
            cache_buster = str(manifest_path.stat().st_mtime_ns)
        except OSError:
            pass
    return f"/bridge/projects/{project_id}/cover?v={cache_buster}"


def build_project_summary_scoped(
    owner_user_id: str,
    project_id: str,
    *,
    user_project_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Per-user variant of build_project_summary. Resolves the project dir
    under the owner's namespace and returns the same payload shape."""
    project_dir = user_project_dir(owner_user_id, project_id)
    if not project_dir.exists() or not project_dir.is_dir():
        raise HTTPException(status_code=404, detail="Project not found.")
    return _build_project_summary_from_dir(project_id, project_dir, user_project_row=user_project_row)


def _sentence_limited_summary(*parts: Any) -> str:
    fragments: list[str] = []
    for part in parts:
        text = str(part or "").strip()
        if text:
            fragments.append(text)
    if not fragments:
        return ""
    summary = " ".join(fragments)
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", summary) if item.strip()]
    if not sentences:
        sentences = [summary]
    return " ".join(sentences[:2]).strip()


def _project_selection_description_from_dir(
    project_dir: Path,
    *,
    onboarding: dict[str, Any],
    cover_meta: dict[str, Any],
    graph: dict[str, Any],
) -> str:
    world = graph.get("world") if isinstance(graph, dict) else {}
    if isinstance(world, dict):
        world_description = _sentence_limited_summary(
            world.get("world_description"),
            world.get("culture"),
            world.get("era"),
        )
        if world_description:
            return world_description

    bible_summary = read_json_if_exists(project_dir / "bible" / "bible_summary.json", {})
    if isinstance(bible_summary, dict):
        bible_description = _sentence_limited_summary(
            bible_summary.get("story_premise"),
            bible_summary.get("foundation_excerpt"),
        )
        if bible_description:
            return bible_description

    cover_description = _sentence_limited_summary(cover_meta.get("summary"))
    if cover_description:
        return cover_description

    # Fallback only. Built projects should show their generated world
    # description instead of the uploaded source text.
    return _sentence_limited_summary(onboarding.get("initialDescription") or onboarding.get("extraDetails"))


def _build_project_summary_from_dir(
    project_id: str,
    project_dir: Path,
    *,
    user_project_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest = read_json_if_exists(project_dir / "project_manifest.json", {})
    onboarding = read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {})
    cover_meta = read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
    graph = read_json_if_exists(project_dir / "graph" / "narrative_graph.json", {})
    workspace_state = workspace_state_with_user_project_row(
        read_json_if_exists(project_dir / "logs" / "ui_workspace_state.json", {}),
        user_project_row,
    )
    phase_summary = derive_workflow_status(project_dir, manifest, graph, workspace_state)
    project_stat = project_dir.stat()
    created_at = (
        ((manifest.get("phases") or {}).get("phase_0") or {}).get("completedAt")
        or latest_completed_at(manifest)
        or isoformat_from_timestamp(project_stat.st_ctime)
    )
    updated_at = (
        manifest.get("updatedAt")
        or cover_meta.get("generatedAt")
        or latest_completed_at(manifest)
        or isoformat_from_timestamp(project_stat.st_mtime)
        or created_at
    )
    cover_path = project_dir / "reports" / "project_cover.png"
    description = _project_selection_description_from_dir(
        project_dir,
        onboarding=onboarding,
        cover_meta=cover_meta,
        graph=graph,
    )
    return {
        "id": project_id,
        "name": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "description": description,
        "status": phase_summary["status"],
        "createdAt": created_at,
        "updatedAt": updated_at,
        "creativityLevel": normalize_creativity(onboarding.get("creativeFreedom")),
        "generationMode": "assisted",
        "progress": phase_summary["progress"],
        "currentGate": current_gate_for_status(phase_summary["status"]),
        "coverImageUrl": project_cover_url(project_id, cover_path),
        "coverSummary": cover_meta.get("summary") if isinstance(cover_meta.get("summary"), str) else None,
    }


def build_project_summary(project_id: str) -> dict[str, Any]:
    project_dir = PROJECTS_ROOT / project_id
    if not project_dir.exists() or not project_dir.is_dir():
        raise HTTPException(status_code=404, detail="Project not found.")
    return _build_project_summary_from_dir(project_id, project_dir)


def list_projects() -> list[dict[str, Any]]:
    if not PROJECTS_ROOT.exists():
        return []

    projects = []
    for project_dir in PROJECTS_ROOT.iterdir():
        if not project_dir.is_dir() or project_dir.name == "_template":
            continue
        try:
            projects.append(build_project_summary(project_dir.name))
        except HTTPException:
            continue

    projects.sort(key=lambda item: item.get("updatedAt") or "", reverse=True)
    return projects


def user_project_dir(owner_user_id: str, project_id: str) -> Path:
    """Resolve the on-disk project directory under the owner's namespace.

    Layout: PROJECTS_ROOT / {owner_user_id} / {project_id} / ...
    Rejects any traversal that escapes the owner's namespace.
    """
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    owner_root = (PROJECTS_ROOT / owner_user_id).resolve()
    if not str(owner_root).startswith(str(PROJECTS_ROOT.resolve())):
        raise HTTPException(status_code=403, detail="Owner path escapes the project root.")
    project_dir = (owner_root / project_id).resolve()
    if not str(project_dir).startswith(str(owner_root)):
        raise HTTPException(status_code=403, detail="Project path escapes the owner root.")
    return project_dir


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
    3. Flat legacy layout only when explicitly enabled by
       MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS=1.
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
    if _legacy_local_projects_allowed():
        project_dir = (PROJECTS_ROOT / project_id).resolve()
        if not str(project_dir).startswith(str(PROJECTS_ROOT.resolve())):
            raise HTTPException(status_code=403, detail="Project path escapes the project root.")
        if project_dir.exists() and project_dir.is_dir():
            return project_dir
    raise HTTPException(status_code=404, detail="Project not found.")


# ---------------------------------------------------------------------------
# public.user_projects helpers — ownership index for per-user workspace projects.
# ---------------------------------------------------------------------------


async def fetch_user_projects_rows(owner_user_id: str) -> list[dict[str, Any]]:
    if not owner_user_id:
        return []
    return await supabase_rest_select(
        "user_projects",
        {
            "select": USER_PROJECT_SELECT_COLUMNS,
            "owner_user_id": f"eq.{owner_user_id}",
            "order": "updated_at.desc",
        },
    )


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
) -> dict[str, Any]:
    body = {
        "id": project_id,
        "owner_user_id": owner_user_id,
        "owner_email": owner_email,
        "name": name,
        "description": description,
        "status": status,
        "progress": progress,
        "concept": concept or {},
        "manifest_summary": manifest_summary or {},
        "cover_image_url": cover_image_url,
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
    # Mirror the project into screenwire_projects with team_id stamped so
    # the Team Console (Operations / Reports / Usage hubs) can roll up
    # jobs + costs for this project. Without this mirror, every new
    # project landed in user_projects only and silently disappeared from
    # the Team Console — the day's work showed nothing tracked even
    # though writes were happening. Best-effort: failures here log and
    # don't abort project creation.
    try:
        await _mirror_project_to_team_console(
            owner_user_id=owner_user_id,
            project_id=project_id,
            name=name,
            status=status,
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "team_console_project_mirror_failed",
            project_id=project_id,
            error=str(exc),
        )
    return rows[0] if rows else body


async def _mirror_project_to_team_console(
    *,
    owner_user_id: str,
    project_id: str,
    name: str,
    status: str,
) -> None:
    """Insert/update the screenwire_projects row that Team Console reads.

    Resolves the owner's team via screenwire_team_members so jobs +
    token usage roll up to the right team. No-op when the user has no
    team membership yet (returns silently to keep solo-mode users
    untouched).
    """
    if not owner_user_id or not project_id:
        return
    member_rows = await supabase_rest_select(
        "screenwire_team_members",
        params={
            "user_id": f"eq.{owner_user_id}",
            "select": "team_id",
            "limit": "1",
        },
    )
    team_id: str | None = None
    if isinstance(member_rows, list) and member_rows:
        team_id = member_rows[0].get("team_id")
    if not team_id:
        # Solo mode (no team yet) — skip the mirror; usage will still
        # land on the project_id and a future team-bind backfill can
        # stamp team_id retroactively.
        return
    payload = {
        "id": project_id,
        "slug": project_id,
        "name": name or project_id,
        "manifest_project_id": project_id,
        "owner_user_id": owner_user_id,
        "team_id": team_id,
        "status": status or "ready",
        "storage_prefix": project_id,
    }
    await supabase_rest_write(
        "POST",
        "screenwire_projects",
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
    """FastAPI dependency: resolves the Supabase user from the bearer token.

    Raises 401 when the caller is anonymous. Raises 503 when auth is not
    configured. Web-only usage requires Supabase auth for all environments.

    Fast path: when SUPABASE_JWT_SECRET is configured, validates the JWT
    locally (no network call) and returns a minimal user dict. Falls back
    to the Supabase /auth/v1/user round-trip only when local validation
    is unavailable or fails. This reduces auth egress by ~90%.

    Caches the resolved user on ``request.state.auth_user`` for the lifetime
    of the single request.
    """
    cached = getattr(getattr(request, "state", None), "auth_user", None)
    if isinstance(cached, dict) and cached.get("id"):
        return cached

    token = bearer_token_from_request(request)

    # Fast path: local JWT validation (no Supabase round-trip).
    from jwt_local import validate_access_token as _jwt_local_validate
    local_user = _jwt_local_validate(token) if token else None
    if local_user is not None:
        state = getattr(request, "state", None)
        if state is not None:
            try:
                state.auth_user = local_user
            except AttributeError:
                pass
        return local_user

    # Slow path: remote Supabase validation.
    try:
        user = await fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        # Supabase GoTrue is temporarily unreachable (5xx/timeout).
        # 503 with Retry-After keeps the session state intact and lets
        # the client poll through the blip.
        gateway_log(
            logging.WARNING,
            "supabase_auth_transient",
            error=str(exc),
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication backend temporarily unavailable. Please retry.",
            headers={"Retry-After": "2"},
        ) from exc
    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    resolved = user

    state = getattr(request, "state", None)
    if state is not None:
        try:
            state.auth_user = resolved
        except AttributeError:  # pragma: no cover - defensive; WebSocket state etc.
            pass
    return resolved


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

    def backend_env(self, project_dir: Path, port: int) -> dict[str, str]:
        env = os.environ.copy()
        # Derive the owner from the per-user layout: PROJECTS_ROOT/{owner}/{id}/.
        # The media-mirror hook in server.py reads SCREENWIRE_OWNER_USER_ID to
        # prefix Supabase Storage object keys with the correct auth.uid() so
        # the bucket RLS accepts the upload. Empty string means legacy flat
        # layout — the mirror is a no-op in that case.
        owner_user_id = ""
        try:
            candidate = project_dir.resolve().parent
            if str(candidate).startswith(str(PROJECTS_ROOT.resolve())) and candidate != PROJECTS_ROOT.resolve():
                owner_user_id = candidate.name
        except (OSError, RuntimeError):
            # Broken symlinks / loops / perm errors — fall back to the legacy
            # flat layout (empty owner means media-mirror is a no-op).
            owner_user_id = ""
        env.update(
            {
                "PYTHONUNBUFFERED": "1",
                "PROJECT_DIR": str(project_dir),
                "SW_PORT": str(port),
                "SCREENWIRE_APP_ROOT": str(APP_DIR),
                "SCREENWIRE_PROJECTS_ROOT": str(PROJECTS_ROOT),
                "SCREENWIRE_TEMPLATE_ROOT": str(TEMPLATE_ROOT),
                "SCREENWIRE_OWNER_USER_ID": owner_user_id,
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
                    payload = response.json()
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
                from infra_cost_tracker import get_infra_tracker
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
                [sys.executable, str(BACKEND_SCRIPT)],
                cwd=str(APP_DIR),
                env=self.backend_env(project_dir, port),
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            infra_handle = None
            try:
                from infra_cost_tracker import get_infra_tracker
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
_RUNTIME_IDLE_TTL_SECONDS = max(
    60.0,
    float(os.getenv("SCREENWIRE_RUNTIME_IDLE_TTL_SECONDS", "900") or 900.0),
)
_RUNTIME_MAX_BACKENDS = max(
    1,
    int(os.getenv("SCREENWIRE_RUNTIME_MAX_BACKENDS", "3") or 3),
)


async def _hydrate_project_assets_for_replica(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
    *,
    force: bool = False,
) -> None:
    """Pull any `screenwire_project_assets` rows whose local file is missing.

    The web replica only ever got scaffold files (via
    media_mirror.download_project_tree from user-media/_fs/). Every artifact
    the worker wrote post-scaffold lives in the project-assets bucket,
    tracked in screenwire_project_assets. Without this pass, any endpoint
    that reads local /data on a cold replica (workspace snapshot, status
    detection, entity listing) sees only the scaffold and renders blank.

    Debounced per-project to avoid pegging the sidecar event loop. See
    module-level _HYDRATE_TTL_SECONDS comment. Callers that need a
    guaranteed fresh hydrate (e.g., /select endpoint on first project
    open) can pass `force=True`.
    """
    persistence = get_supabase_persistence(None)
    if persistence is None:
        return
    now = time.monotonic()
    if not force:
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
        await persistence.hydrate_project_tree(project_id, owner_root, scaffold_only=True)
        _hydrate_last_run[project_id] = now
        if len(_hydrate_last_run) > _HYDRATE_LAST_RUN_MAX_SIZE:
            oldest = sorted(_hydrate_last_run, key=lambda k: _hydrate_last_run[k])
            for k in oldest[: len(_hydrate_last_run) - _HYDRATE_LAST_RUN_MAX_SIZE]:
                _hydrate_last_run.pop(k, None)
    except Exception as exc:  # noqa: BLE001
        gateway_log(
            logging.WARNING,
            "assets_hydrate_on_spawn_failed",
            project_id=project_id,
            project_dir=str(project_dir),
            error=str(exc),
        )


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
    effective_owner = owner_user_id or (project_dir.parent.name if project_dir else "")
    await _hydrate_project_assets_for_replica(
        project_id, effective_owner, project_dir, force=force_hydrate
    )
    try:
        return await runtime_manager.ensure_backend(project_id, project_root=project_dir)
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
# Every N seconds (default 300) we query screenwire_pipeline_jobs for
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
    """Return ``screenwire_pipeline_jobs`` rows that have been in
    ``status='running'`` for longer than ``threshold_minutes``. Silently
    returns ``[]`` on any Supabase failure."""
    persistence = get_supabase_persistence(None)
    if persistence is None:
        return []
    cutoff = (
        datetime.now(timezone.utc) - timedelta(minutes=max(1, int(threshold_minutes)))
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        # NOTE: ``correlation_id`` and ``failure_cause`` are not columns on
        # ``screenwire_pipeline_jobs`` (see migration
        # 20260415180000_screenwire_persistence.sql — no migration has ever
        # added them, and ``update_pipeline_job`` never writes them). The
        # worker identity column is ``worker_name``, not ``worker_id``.
        # Requesting any of those three columns made PostgREST return
        # ``42703 column ... does not exist`` every sweep pass, so this loop
        # never fired an alert. Selecting only real columns here; the
        # downstream alert builder falls back to ``None`` / ``"unknown"``
        # for correlation_id and failure_cause.
        return await persistence.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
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
    """Return the newest ``screenwire_pipeline_events`` row for the
    project. Caller inspects ``level`` to decide whether the project is
    stuck-after-error (the sweep's target condition)."""
    persistence = get_supabase_persistence(None)
    if persistence is None or not project_id:
        return None
    try:
        rows = await persistence.select_rows(
            SCREENWIRE_PIPELINE_EVENTS_TABLE,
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


def _attach_alerts_to_registered_breakers() -> int:
    """Attach alert listeners to every breaker currently in the
    process-wide registry. Safe to call once at startup; no-op if the
    registry is empty (gateway-level code paths don't yet create
    breakers at import time — the hook is in place so any future
    gateway breaker trip flows through the alert channel).

    Returns the count of breakers wired (useful for the startup log).
    """
    try:
        import circuit_breaker as _cb_module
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


app = FastAPI(title="ScreenWire Web Gateway", version="0.1.0")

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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Correlation-ID",
        "X-Screenwire-Correlation-ID",
        "X-Screenwire-Session-ID",
        "X-Idempotency-Key",
        "X-Requested-With",
    ],
)

# SEC-01: Security headers — CSP, HSTS, X-Content-Type-Options, X-Frame-Options,
# Referrer-Policy, Permissions-Policy. Pure ASGI, no BaseHTTPMiddleware wrapping.
try:
    from security_headers import SecurityHeadersMiddleware
    app.add_middleware(SecurityHeadersMiddleware)
except Exception as _sec_headers_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "security_headers_middleware_import_failed: %s", _sec_headers_exc,
    )

# SEC-02: Request body size limit — rejects payloads exceeding the configured
# maximum (default 10 MiB) with a 413 response. Protects against memory
# exhaustion / DoS via oversized POST bodies.
try:
    from body_limit import MaxBodySizeMiddleware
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
    from gateway_metrics import MetricsMiddleware
    app.add_middleware(MetricsMiddleware)
except Exception as _metrics_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "gateway_metrics_middleware_import_failed: %s", _metrics_exc,
    )

# OBJ-018b: Idempotency-Key middleware, re-enabled as a pure ASGI class
# (`IdempotencyASGIMiddleware` in idempotency.py). Non-eligible requests
# are passed straight through `self.app(scope, receive, send)` with no
# response wrapping, so GETs on /bridge/* and /runtime/* (the regression
# that forced the 7431471 hotfix) behave exactly as if the middleware
# were absent. The cache path only activates for
# POST/PUT/PATCH/DELETE with an `Idempotency-Key` header.
try:
    from idempotency import IdempotencyASGIMiddleware, prune_expired_idempotency_cache
    app.add_middleware(IdempotencyASGIMiddleware)
except Exception as _idempotency_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "idempotency_middleware_import_failed: %s", _idempotency_exc,
    )
    prune_expired_idempotency_cache = None  # type: ignore[assignment]

# Team Console router (usage / quotas / alerts / export). Registered after
# CORS so its routes inherit the same headers policy the rest of the
# gateway uses. Import is lazy-safe — the router module only imports from
# web_gateway inside its helpers, so this is a one-way dependency.
try:
    from team_console_api import router as _team_console_router
    app.include_router(_team_console_router)
except Exception as _tc_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "team_console_router_import_failed: %s", _tc_exc
    )

# RFC 7807 Problem Details — consistent error response format across all
# endpoints. Handles HTTPException, RequestValidationError, and unhandled
# exceptions with structured application/problem+json bodies.
try:
    from error_responses import install_error_handlers
    install_error_handlers(app)
except Exception as _err_handler_exc:  # pragma: no cover - defensive import guard
    logging.getLogger("gateway").warning(
        "error_response_handlers_import_failed: %s", _err_handler_exc,
    )

# Pillar 1.3 + Pillar 3.1 — Cross-service correlation tracing middleware.
#
# Trust policy (Pillar 3.1, 2026-04-24): the gateway ALWAYS mints the
# authoritative ``correlation_id`` server-side. The inbound
# ``X-Correlation-ID`` / ``X-Screenwire-Correlation-ID`` header is read
# ONLY for logging / debugging — it travels through ``trace_fields()``
# as ``client_cid_claim`` so on-call can correlate "what the browser
# thought the ID was" with the server-owned value, but it never
# overrides the authoritative ID. ``bind_correlation_id`` enforces this
# trust policy at the helper layer; the middleware passes the claim
# through so the helper records it. See AGENT_READ_HERE_FIRST/
# OBSERVABILITY.md "Server-owned trace IDs".
@app.middleware("http")
async def correlation_middleware(request: Request, call_next):
    client_claim = (
        request.headers.get("x-correlation-id")
        or request.headers.get("x-screenwire-correlation-id")
        or ""
    )
    # Pass the claim through so bind_correlation_id can stamp it as
    # client_cid_claim while STILL minting an authoritative server cid.
    correlation_tokens = bind_correlation_id(client_claim, "gateway")
    cid = current_correlation_id()
    try:
        response = await call_next(request)
    finally:
        reset_correlation_id(correlation_tokens)
    # Echo only the server-owned authoritative cid back to the client.
    response.headers["x-correlation-id"] = cid
    return response


@app.middleware("http")
async def inflight_tracking_middleware(request: Request, call_next):
    """Track in-flight requests for graceful shutdown draining."""
    global _inflight_requests
    _inflight_requests += 1
    try:
        return await call_next(request)
    finally:
        _inflight_requests -= 1


@app.on_event("startup")
async def startup_event() -> None:
    get_http_client()
    _require_env("SUPABASE_URL", SUPABASE_URL)
    _require_env("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY)
    _require_env("SUPABASE_ANON_KEY", SUPABASE_ANON_KEY)
    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    gateway_log(
        logging.INFO,
        "gateway_startup",
        projects_root=str(PROJECTS_ROOT),
        template_root=str(TEMPLATE_ROOT),
        allowed_origins=ALLOWED_ORIGINS,
    )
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
    install_pipeline_event_sink()

    # Team Console usage tracker: the gateway is the read-path for the
    # console dashboards and also fires alert writes, so the drain task
    # must be live here too. No-op when Supabase env vars are absent.
    try:
        from usage_tracking import install_usage_tracker
        install_usage_tracker()
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "usage_tracker_install_failed",
            error=str(exc)[:300],
        )

    # Infrastructure cost tracker: records Railway compute sessions for
    # the Team Console cost dashboard. No-op when Supabase is absent.
    try:
        from infra_cost_tracker import install_infra_tracker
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
    # the alert channel without touching circuit_breaker.py.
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


@app.on_event("shutdown")
async def shutdown_event() -> None:
    global http_client
    gateway_log(logging.INFO, "gateway_shutdown_start", inflight=_inflight_requests)
    # Drain in-flight requests (up to 10s) before tearing down resources.
    _drain_deadline = 10.0
    _drain_poll = 0.25
    _drain_elapsed = 0.0
    while _inflight_requests > 0 and _drain_elapsed < _drain_deadline:
        await asyncio.sleep(_drain_poll)
        _drain_elapsed += _drain_poll
    if _inflight_requests > 0:
        gateway_log(
            logging.WARNING,
            "gateway_shutdown_drain_timeout",
            remaining=_inflight_requests,
        )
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
    await runtime_manager.stop()
    if http_client is not None:
        await http_client.aclose()
        http_client = None
    await close_alert_client()
    gateway_log(logging.INFO, "gateway_shutdown_complete")


auth_client_logger = logging.getLogger("auth.client")
if not auth_client_logger.handlers:
    auth_client_logger.setLevel(logging.INFO)
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    auth_client_logger.addHandler(_handler)
    auth_client_logger.propagate = False


_EMAIL_MAX_LEN = 320
_NAME_MAX_LEN = 200
_TEXT_MAX_LEN = 2000
_SHORT_TEXT_MAX_LEN = 500


class AuthTelemetryEvent(BaseModel):
    event: str = Field(max_length=_SHORT_TEXT_MAX_LEN)
    email: str | None = Field(default=None, max_length=_EMAIL_MAX_LEN)
    errorMessage: str | None = Field(default=None, max_length=_TEXT_MAX_LEN)
    errorCode: str | None = Field(default=None, max_length=100)
    status: int | None = Field(default=None, ge=100, le=599)
    path: str | None = Field(default=None, max_length=_SHORT_TEXT_MAX_LEN)
    context: dict[str, Any] | None = None


class AlphaFeedbackEvent(BaseModel):
    note: str = Field(max_length=_TEXT_MAX_LEN)
    severity: str = Field(default="suggestion", max_length=50)
    project_id: str | None = Field(default=None, max_length=200)
    surface: str | None = Field(default=None, max_length=100)
    metadata: dict[str, Any] | None = None


class BetaAccessRequest(BaseModel):
    """Public-form payload — non-whitelisted user asks for beta access.

    Lands in the `beta_signups` table. The Team Console Requests hub
    polls that table; an operator approves by creating an
    `access_grants` row, which the existing whitelist lookup respects.
    """
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    name: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    company: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    interest: str | None = Field(default=None, max_length=_TEXT_MAX_LEN)
    source_role: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address")
        return v


class TrialInviteRedeemRequest(BaseModel):
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    token: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address")
        return v


class ContactRequest(BaseModel):
    """Public-form payload — anyone asks a question / wants direct contact.

    Lands in the `contact_requests` table. Same review queue as
    beta_signups; operators triage from the Team Console.
    """
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    name: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    company: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    message: str = Field(max_length=_TEXT_MAX_LEN)
    viewer_role: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address")
        return v


# In-process IP rate limiter for the public ingress endpoints. Keeps
# (ip → list[timestamp]) for two buckets: 'beta' and 'contact'. Each
# bucket reads its window + max from env vars (which were already in
# the .env even before any endpoint consumed them — see commit
# 3cd7320). Pure in-memory: a single-replica gateway is enough for
# beta scale; bump to Redis if/when we run >1 web pod.
_RATE_LIMIT_BUCKETS: dict[str, dict[str, list[float]]] = {
    "beta": {},
    "contact": {},
    "lookup": {},
    "telemetry": {},
}


def _ingress_rate_check(bucket: str, ip: str) -> bool:
    """Return True when the request is allowed, False when rate-limited.

    Reads BETA_SIGNUP_RATE_LIMIT_MAX / WINDOW_SECONDS for bucket='beta'
    (CONTACT_* equivalents for bucket='contact'). Defaults are
    intentionally generous — the rate-limit is here to stop floods,
    not legitimate traffic.
    """
    if bucket == "beta":
        max_per_window = int(os.getenv("BETA_SIGNUP_RATE_LIMIT_MAX") or "20")
        window_s = int(os.getenv("BETA_SIGNUP_RATE_LIMIT_WINDOW_SECONDS") or "3600")
    elif bucket == "lookup":
        max_per_window = int(os.getenv("AUTH_LOOKUP_RATE_LIMIT_MAX") or "30")
        window_s = int(os.getenv("AUTH_LOOKUP_RATE_LIMIT_WINDOW_SECONDS") or "300")
    elif bucket == "telemetry":
        max_per_window = int(os.getenv("AUTH_TELEMETRY_RATE_LIMIT_MAX") or "60")
        window_s = int(os.getenv("AUTH_TELEMETRY_RATE_LIMIT_WINDOW_SECONDS") or "300")
    else:
        max_per_window = int(os.getenv("CONTACT_RATE_LIMIT_MAX") or "10")
        window_s = int(os.getenv("CONTACT_RATE_LIMIT_WINDOW_SECONDS") or "3600")
    now = time.time()
    history = _RATE_LIMIT_BUCKETS[bucket].setdefault(ip, [])
    cutoff = now - window_s
    history[:] = [t for t in history if t >= cutoff]
    if len(history) >= max_per_window:
        return False
    history.append(now)
    return True


def _normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


@app.post("/api/feedback/alpha")
async def submit_alpha_feedback(payload: AlphaFeedbackEvent, request: Request) -> dict[str, Any]:
    """Any authenticated user can drop an alpha-tester note. Internal
    admins can read + triage all of them via the Team Console feedback queue. RLS on alpha_feedback
    enforces both rules at the row level.
    """
    user = await require_authenticated_user(request)
    user_id = str(user.get("id") or "") or None
    user_email = str(user.get("email") or "") or None

    note_body = (payload.note or "").strip()
    if not note_body:
        raise HTTPException(status_code=400, detail="note_required")
    if len(note_body) > 5000:
        raise HTTPException(status_code=400, detail="note_too_long")

    severity = (payload.severity or "suggestion").strip().lower()
    if severity not in {"info", "suggestion", "bug", "blocker"}:
        severity = "suggestion"

    row = {
        "user_id": user_id,
        "user_email": user_email,
        "project_id": (payload.project_id or "").strip() or None,
        "surface": (payload.surface or "").strip()[:120] or None,
        "severity": severity,
        "note": note_body,
        "metadata": payload.metadata or {},
    }
    rows = await supabase_rest_write(
        "POST",
        "alpha_feedback",
        body=row,
        prefer="return=representation",
    )
    return {"feedback": rows[0] if rows else row}


@app.get("/api/feedback/alpha")
async def list_alpha_feedback(
    request: Request,
    limit: int = 50,
    project_id: str | None = None,
    only_open: bool = True,
) -> dict[str, Any]:
    """Staff-only feedback queue. Filtering: project_id (optional),
    only_open=True excludes resolved notes. Limit clamped to 200."""
    user = await require_authenticated_user(request)
    email = normalize_email(str(user.get("email") or ""))
    if email not in SUPER_ADMIN_EMAILS:
        grants = await fetch_access_grants(email)
        role = (grants[0].get("role") if grants else "locked") or "locked"
        if role not in {"super_admin", "admin"}:
            raise HTTPException(status_code=403, detail="staff_only")
    params: dict[str, str] = {
        "select": "id,user_email,user_id,project_id,surface,severity,note,resolved_at,resolved_by,resolved_note,metadata,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(max(1, min(int(limit or 50), 200))),
    }
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if only_open:
        params["resolved_at"] = "is.null"
    rows = await supabase_rest_select("alpha_feedback", params=params)
    return {"feedback": rows or []}


@app.post("/api/access/request-beta")
async def submit_beta_access_request(payload: BetaAccessRequest, request: Request) -> dict[str, Any]:
    """Public ingress: a non-whitelisted user asks for beta access.

    Capture lands in beta_signups; the Team Console Requests hub picks
    it up. We do NOT echo the row back — the response is intentionally
    opaque so a probe can't enumerate which emails are already
    whitelisted by checking for "duplicate" errors.
    """
    email = _normalize_email(payload.email)
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email required.")
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("beta", ip):
        raise HTTPException(
            status_code=429,
            detail="Too many requests from this address. Try again later.",
        )
    body = {
        "requester_email": email,
        "name": (payload.name or "").strip() or None,
        "company": (payload.company or "").strip() or None,
        "interest": (payload.interest or "").strip() or None,
        "source_role": (payload.source_role or "").strip() or None,
        "status": "new",
    }
    try:
        await supabase_rest_write(
            "POST",
            "beta_signups",
            body=body,
            prefer="return=minimal",
        )
    except HTTPException:
        # Don't leak DB-internal errors; return success-ish anyway so
        # a duplicate email or transient persistence hiccup doesn't
        # punish the user. The row either lands or it doesn't; the
        # Team Console operator can chase missing entries via the
        # Railway log of supabase_rest_write_failed events.
        gateway_log(
            logging.WARNING,
            "beta_signup_persist_failed",
            email_masked=f"{email[:2]}***@{email.partition('@')[2]}",
            ip=ip,
        )
    return {"ok": True}


@app.post("/api/access/contact")
async def submit_contact_request(payload: ContactRequest, request: Request) -> dict[str, Any]:
    """Public ingress: someone wants to contact the team.

    Lands in contact_requests; same review queue as beta_signups.
    Rate-limited separately so the message form (richer payload, less
    casual) doesn't share its budget with one-tap email captures.
    """
    email = _normalize_email(payload.email)
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email required.")
    message = (payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message required.")
    if len(message) > 5000:
        raise HTTPException(status_code=400, detail="Message too long.")
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("contact", ip):
        raise HTTPException(
            status_code=429,
            detail="Too many requests from this address. Try again later.",
        )
    body = {
        "requester_email": email,
        "name": (payload.name or "").strip() or None,
        "company": (payload.company or "").strip() or None,
        "message": message,
        "viewer_role": (payload.viewer_role or "").strip() or None,
        "status": "new",
    }
    try:
        await supabase_rest_write(
            "POST",
            "contact_requests",
            body=body,
            prefer="return=minimal",
        )
    except HTTPException:
        gateway_log(
            logging.WARNING,
            "contact_request_persist_failed",
            email_masked=f"{email[:2]}***@{email.partition('@')[2]}",
            ip=ip,
        )
    return {"ok": True}


@app.post("/auth/telemetry")
async def auth_telemetry(payload: AuthTelemetryEvent, request: Request) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("telemetry", ip):
        raise HTTPException(status_code=429, detail="Too many requests.")
    # Client-side auth failures get surfaced to Railway logs for debugging.
    # Emails are masked to the local-part prefix so logs stay privacy-safe.
    masked_email: str | None = None
    if payload.email:
        normalized = payload.email.strip().lower()
        if "@" in normalized:
            local, _, domain = normalized.partition("@")
            masked_email = f"{local[:2]}***@{domain}"
        else:
            masked_email = "***"

    log_record = {
        "event": payload.event,
        "email": masked_email,
        "errorCode": payload.errorCode,
        "errorMessage": (payload.errorMessage or "")[:500],
        "status": payload.status,
        "path": payload.path,
        "context": payload.context,
        "ip": request.client.host if request.client else None,
        "ua": request.headers.get("user-agent", "")[:200],
    }
    auth_client_logger.info("auth_client_event %s", json.dumps(log_record, default=str))
    return {"ok": True}


@app.get("/auth/config")
async def auth_config() -> dict[str, Any]:
    return {
        "authEnabled": auth_enabled(),
        "supabaseUrl": SUPABASE_URL,
        "supabaseAnonKey": SUPABASE_ANON_KEY,
        "supportEmail": SUPPORT_EMAIL,
    }


def _serialize_public_news_more_post(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "eyebrow": row.get("eyebrow") or "Update",
        "summary": row.get("summary") or "",
        "body_html": row.get("body_html") or "",
        "code_block": row.get("code_block") or "",
        "code_language": row.get("code_language") or "html",
        "featured": bool(row.get("featured")),
        "sort_order": int(row.get("sort_order") or 100),
        "published_at": row.get("published_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


@app.get("/api/news-more/posts")
async def public_news_more_posts(limit: int = 20) -> dict[str, Any]:
    """Published News & More posts for the studio-facing page.

    If the migration has not reached an environment yet, the page falls back
    to its built-in starter posts instead of failing the whole app shell.
    """
    try:
        rows = await supabase_rest_select(
            "news_more_posts",
            {
                "select": (
                    "id,title,eyebrow,summary,body_html,code_block,code_language,"
                    "featured,sort_order,published_at,created_at,updated_at"
                ),
                "status": "eq.published",
                "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
                "limit": str(max(1, min(int(limit or 20), 100))),
            },
        )
    except HTTPException as exc:
        gateway_log(
            logging.WARNING,
            "news_more_posts_unavailable",
            status_code=exc.status_code,
            detail=str(exc.detail)[:200],
        )
        return {"posts": []}
    safe_limit = max(1, min(int(limit or 20), 100))
    posts = [_serialize_public_news_more_post(row) for row in rows]
    return {
        "posts": posts,
        "total": len(posts),
        "limit": safe_limit,
        "offset": 0,
    }


# CONCURRENCY_ROADMAP E3 — /version endpoint. Railway sets
# RAILWAY_GIT_COMMIT_SHA on every build; we surface it (truncated) so
# the frontend footer + ops queries can answer "which build is live?"
# without grepping logs. `built_at` falls back to process start time
# if the env didn't carry it.
_VERSION_COMMIT = (
    os.getenv("RAILWAY_GIT_COMMIT_SHA")
    or os.getenv("GIT_COMMIT_SHA")
    or os.getenv("SOURCE_COMMIT")
    or ""
)[:12] or "dev"
_VERSION_BUILT_AT = os.getenv("RAILWAY_DEPLOYMENT_ID") or isoformat_from_timestamp(time.time())


API_VERSION = "1"


@app.get("/version")
async def app_version() -> dict[str, str]:
    return {
        "commit": _VERSION_COMMIT,
        "builtAt": _VERSION_BUILT_AT,
        "service": "screenwire-gateway",
        "apiVersion": API_VERSION,
    }


@app.post("/auth/trial-invite/redeem")
async def redeem_trial_invite(payload: TrialInviteRedeemRequest) -> dict[str, Any]:
    normalized = normalize_email(payload.email)
    token = str(payload.token or "").strip()
    if not normalized or not token:
        raise HTTPException(status_code=400, detail="Email and invite token are required.")

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    invites = await supabase_rest_select(
        "trial_invite_tokens",
        {
            "select": "id,access_grant_id,email,expires_at,redeemed_at,created_at",
            "token_hash": f"eq.{token_hash}",
            "limit": "1",
        },
    )
    if not invites:
        gateway_log(logging.WARNING, "trial_invite_redeem_missing", email=normalized)
        raise HTTPException(status_code=404, detail="Trial invite link is invalid.")

    invite = invites[0]
    if normalize_email(str(invite.get("email") or "")) != normalized:
        gateway_log(logging.WARNING, "trial_invite_redeem_email_mismatch", email=normalized)
        raise HTTPException(status_code=404, detail="Trial invite link is invalid.")

    if invite.get("redeemed_at"):
        raise HTTPException(status_code=409, detail="Trial invite link has already been used.")

    invite_expires_at = parse_datetime(invite.get("expires_at"))
    if invite_expires_at and invite_expires_at <= now_utc():
        raise HTTPException(status_code=410, detail="Trial invite link has expired.")

    grant_id = str(invite.get("access_grant_id") or "")
    grants = await supabase_rest_select(
        "access_grants",
        {
            "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at",
            "id": f"eq.{grant_id}",
            "email": f"eq.{normalized}",
            "role": "eq.trial",
            "revoked_at": "is.null",
            "limit": "1",
        },
    )
    if not grants or not is_grant_active(grants[0]):
        raise HTTPException(status_code=410, detail="Trial access is no longer active.")

    grant = grants[0]
    redeemed_at = datetime.now(timezone.utc).isoformat()
    redeemed_rows = await supabase_rest_write(
        "PATCH",
        "trial_invite_tokens",
        body={
            "redeemed_at": redeemed_at,
            "redeemed_by_email": normalized,
        },
        params={"id": f"eq.{invite.get('id')}", "redeemed_at": "is.null"},
    )
    if not redeemed_rows:
        raise HTTPException(status_code=409, detail="Trial invite link has already been used.")

    has_account = await supabase_admin_has_user(normalized)
    gateway_log(
        logging.INFO,
        "trial_invite_redeemed",
        email=normalized,
        grant_id=grant.get("id"),
        invite_id=invite.get("id"),
    )
    return {
        "ok": True,
        "email": normalized,
        "role": "trial",
        "grantExpiresAt": grant.get("expires_at"),
        "hasAccount": has_account,
    }


@app.get("/auth/lookup")
async def auth_lookup(email: str, request: Request) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("lookup", ip):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    normalized = normalize_email(email)
    if not normalized:
        raise HTTPException(status_code=400, detail="Email is required.")

    grants = await fetch_access_grants(normalized)
    strongest_grant = grants[0] if grants else None
    has_grant = bool(strongest_grant or normalized in SUPER_ADMIN_EMAILS)
    expired_trial = None if has_grant else await fetch_latest_expired_trial_grant(normalized)
    # Run the account check only when the email is actually whitelisted —
    # no reason to spend an admin-API call for unknown emails that will
    # be routed to the invitation page regardless.
    has_account = await supabase_admin_has_user(normalized) if has_grant else False
    return {
        "email": normalized,
        "hasGrant": has_grant,
        "hasAccount": has_account,
        "role": strongest_grant.get("role") if strongest_grant else ("trial" if expired_trial else ("super_admin" if normalized in SUPER_ADMIN_EMAILS else None)),
        "grantExpiresAt": strongest_grant.get("expires_at") if strongest_grant else (expired_trial.get("expires_at") if expired_trial else None),
        "recommendedFlow": "credentials" if has_grant else "invite_only",
    }


# Backwards-compat aliases for stale frontend bundles. Older builds called
# /api/auth/email-status (singular path under /api). Without these, a tab
# loaded against the prior bundle silently 200s with the SPA HTML body and
# the email input shows a JSON-parse error. Both aliases proxy straight to
# auth_lookup so the response shape is identical.
@app.get("/api/auth/email-status")
async def api_auth_email_status_alias(email: str, request: Request) -> dict[str, Any]:
    return await auth_lookup(email, request)


@app.get("/api/auth/lookup")
async def api_auth_lookup_alias(email: str, request: Request) -> dict[str, Any]:
    return await auth_lookup(email, request)


@app.get("/auth/bootstrap")
async def auth_bootstrap(request: Request) -> dict[str, Any]:
    if not auth_enabled():
        return {
            "authenticated": False,
            "viewer": build_locked_viewer(locked_reason="auth_misconfigured"),
            "supportEmail": SUPPORT_EMAIL,
        }

    token = bearer_token_from_request(request)
    try:
        user = await fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        # Match the /bridge/* contract: surface Supabase GoTrue blips
        # as 503 Retry-After so the client retries once with the same
        # session instead of interpreting it as a fresh signed-out
        # state. Without this branch, the bootstrap endpoint would 500
        # during a Supabase outage and bounce the user back to the
        # access portal.
        gateway_log(logging.WARNING, "auth_bootstrap_transient", error=str(exc))
        raise HTTPException(
            status_code=503,
            detail="Authentication backend temporarily unavailable. Please retry.",
            headers={"Retry-After": "2"},
        ) from exc
    if not user or not user.get("email"):
        return {
            "authenticated": False,
            "viewer": build_locked_viewer(),
            "supportEmail": SUPPORT_EMAIL,
        }

    viewer = await resolve_viewer_from_email(str(user["email"]))
    return {
        "authenticated": True,
        "viewer": viewer,
        "supportEmail": SUPPORT_EMAIL,
    }


def _health_base_payload() -> dict[str, Any]:
    service_role = str(os.getenv("SCREENWIRE_SERVICE_ROLE") or os.getenv("SERVICE_MODE") or "web").strip().lower() or "web"
    inline_worker_enabled = str(os.getenv("ENABLE_INLINE_WORKER") or "").strip().lower() in {"1", "true", "yes", "on"}
    running_project_count = runtime_manager.running_count()
    return {
        "mode": "screenwire-web-gateway",
        "serviceRole": service_role,
        "executionMode": str(os.getenv("SCREENWIRE_EXECUTION_MODE") or "queue").strip().lower(),
        "supabaseConfigured": bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY),
        "replicateConfigured": bool(str(os.getenv("REPLICATE_API_TOKEN") or "").strip()),
        "xaiConfigured": bool(str(os.getenv("XAI_API_KEY") or "").strip()),
        "inlineWorkerEnabled": inline_worker_enabled,
        "activeProjectId": runtime_manager.current_project_id(),
        "running": running_project_count > 0,
        "runningProjectCount": running_project_count,
    }


async def _probe_supabase_readiness() -> str:
    if not (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY):
        return "initializing"
    try:
        probe_url = f"{SUPABASE_URL}/rest/v1/user_projects"
        probe_headers = {
            "apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        }
        client = get_http_client()
        probe = await client.get(
            probe_url,
            headers=probe_headers,
            params={"select": "id", "limit": "1"},
            timeout=4.0,
        )
        if probe.status_code >= 500:
            return f"error:{probe.status_code}"
        return "ok"
    except Exception as exc:
        gateway_log(
            logging.DEBUG,
            "supabase_readiness_probe_unreachable",
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        return f"unreachable:{type(exc).__name__}"


@app.get("/health")
@app.get("/api/health")
@app.get("/healthz")
async def health() -> JSONResponse:
    # Railway liveness endpoint: never blocks on upstream dependencies.
    return JSONResponse(content={"ok": True, **_health_base_payload()})


@app.get("/ready")
@app.get("/readyz")
async def ready() -> JSONResponse:
    base = _health_base_payload()
    supabase_status = await _probe_supabase_readiness()
    base["supabaseStatus"] = supabase_status
    if supabase_status != "ok":
        return JSONResponse(
            status_code=503,
            content={"ok": False, "degraded": ["supabase"], **base},
        )
    return JSONResponse(content={"ok": True, **base})


@app.post("/api/client-errors")
async def ingest_client_error(request: Request) -> JSONResponse:
    """Capture frontend errors reported by the studio ErrorBoundary.

    Public endpoint — no auth required since errors can fire before the
    session is fully bootstrapped. PII is redacted server-side before
    insert. Rate-limited to prevent abuse.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_json")

    error_message = str(body.get("error_message") or "")[:2000]
    if not error_message:
        raise HTTPException(status_code=422, detail="error_message_required")

    from observability.pii_redactor import redact_payload

    entry = redact_payload({
        "error_message": error_message,
        "error_stack": str(body.get("error_stack") or "")[:10000],
        "component_stack": str(body.get("component_stack") or "")[:5000],
        "url": str(body.get("url") or "")[:2000],
        "user_agent": str(request.headers.get("user-agent") or "")[:500],
        "user_id": str(body.get("user_id") or "")[:100] or None,
        "session_id": str(body.get("session_id") or "")[:100] or None,
        "metadata": body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
    })

    try:
        from team_console_api import _pgrest_write
        await _pgrest_write("POST", "screenwire_client_errors", body=entry)
    except Exception as exc:
        LOGGER.debug("client_error_ingest_failed: %s", exc)

    return JSONResponse({"ok": True}, status_code=201)


@app.get("/ops/metrics")
async def ops_metrics(request: Request) -> Response:
    """Prometheus-compatible metrics endpoint for external scraping.

    Protected: requires either a MORPHEUSWIRE_OPS_TOKEN bearer token or
    an authenticated super-admin session. Anonymous access would leak
    request rates, error rates, and latency distributions.
    """
    ops_token = os.getenv("MORPHEUSWIRE_OPS_TOKEN", "").strip()
    bearer = bearer_token_from_request(request)
    if ops_token and bearer == ops_token:
        pass  # static ops token auth — for Prometheus scraper
    else:
        try:
            user = await require_authenticated_user(request)
            email = normalize_email(str(user.get("email") or ""))
            if email not in SUPER_ADMIN_EMAILS:
                raise HTTPException(status_code=403, detail="Admin access required.")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        from gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        return Response(
            content=collector.prometheus_text(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
    except Exception:  # noqa: bare-except-ok
        return Response(content="# metrics unavailable\n", media_type="text/plain")


@app.get("/bridge/projects")
async def bridge_list_projects(
    request: Request,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """List only the authenticated user's projects, paginated.

    Source of truth is the public.user_projects Postgres table (survives
    redeploys and supports horizontal scale). Filesystem under
    PROJECTS_ROOT/{owner_user_id}/{project_id} provides the live summary
    (status, progress) when it exists; falls back to the persisted
    manifest_summary when the Railway Volume hasn't synced yet.

    Response: { items: [...], total, limit, offset, nextOffset } — the
    frontend paginates via offset/limit and gets a reliable next pointer
    without having to count items client-side.
    """
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    try:
        all_rows = await fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        gateway_log(
            logging.WARNING,
            "bridge_list_projects_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    total = len(all_rows)
    page_rows = all_rows[offset : offset + limit]

    # Trigger scaffold-only hydrate for every project in the page so
    # project_dir + the manifest it reads from both exist when we build
    # summaries. Without this, cold replicas fall through to
    # _summary_from_row whose status comes straight from the stale
    # user_projects.status column — which was never back-filled when
    # pipeline phases completed, so every old project renders as
    # "onboarding" forever. The hydrate is debounced per project
    # (_HYDRATE_TTL_SECONDS) so repeated list calls don't spam.
    hydrate_targets = [
        (str(row.get("id") or ""), user_project_dir(owner_user_id, str(row.get("id") or "")))
        for row in page_rows
        if row.get("id")
    ]
    if hydrate_targets:
        import asyncio as _asyncio
        await _asyncio.gather(
            *(
                _hydrate_project_assets_for_replica(project_id, owner_user_id, project_dir, force=False)
                for project_id, project_dir in hydrate_targets
            ),
            return_exceptions=True,
        )

    summaries: list[dict[str, Any]] = []
    for row in page_rows:
        project_id = str(row.get("id") or "")
        if not project_id:
            continue
        project_dir = user_project_dir(owner_user_id, project_id)
        if project_dir.exists() and project_dir.is_dir():
            try:
                summary = build_project_summary_scoped(owner_user_id, project_id, user_project_row=row)
            except HTTPException:
                summary = _summary_from_row(row)
        else:
            summary = _summary_from_row(row)
        summaries.append(summary)
        if project_dir.exists() and project_dir.is_dir():
            try:
                await touch_user_project_row(
                    owner_user_id,
                    project_id,
                    description=str(summary.get("description") or ""),
                    status=str(summary.get("status") or "onboarding"),
                    progress=int(summary.get("progress") or 0),
                    current_gate=summary.get("currentGate"),
                    manifest_summary={
                        **((row.get("manifest_summary") or {}) if isinstance(row.get("manifest_summary"), dict) else {}),
                        "description": str(summary.get("description") or ""),
                        "coverSummary": summary.get("coverSummary"),
                    },
                )
            except Exception as exc:
                gateway_log(
                    logging.WARNING,
                    "user_project_checkpoint_summary_patch_failed",
                    project_id=project_id,
                    error=str(exc)[:300],
                )

    next_offset = offset + limit if offset + limit < total else None
    return {
        "items": summaries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "nextOffset": next_offset,
    }


def _summary_from_row(row: dict[str, Any]) -> dict[str, Any]:
    """Synthesize a project summary from the Postgres row when the on-disk
    artifacts aren't present on this replica (e.g. cold start, different
    Railway instance, pre-volume migration)."""
    summary = row.get("manifest_summary") or {}
    project_id = str(row.get("id") or "")
    # user_projects.cover_image_url is null for historical projects
    # (the column was added later and never back-filled). Prefer that
    # when populated; otherwise hand out the bridge cover URL so the
    # home-screen card still gets a real cover — the /bridge/cover
    # endpoint falls through to a Supabase-signed CDN URL when the
    # file isn't on local disk (post-volume-detach default). Without
    # this fallback, every card renders the PROJECT_COVERS mock
    # placeholders on cold replicas.
    cover_image_url = row.get("cover_image_url")
    if not cover_image_url and project_id:
        cover_image_url = f"/bridge/projects/{project_id}/cover?v=remote"
    manifest_summary = summary if isinstance(summary, dict) else {}
    return {
        "id": project_id or row.get("id"),
        "name": row.get("name") or row.get("id"),
        "description": (
            manifest_summary.get("description")
            or manifest_summary.get("worldDescription")
            or row.get("description")
            or ""
        ),
        "status": row.get("status") or "onboarding",
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
        "creativityLevel": (row.get("concept") or {}).get("creativeFreedom") or "balanced",
        "generationMode": "assisted",
        "progress": int(row.get("progress") or 0),
        "currentGate": row.get("current_gate") or current_gate_for_status(str(row.get("status") or "")),
        "coverImageUrl": cover_image_url,
        "coverSummary": manifest_summary.get("coverSummary"),
    }


@app.get("/bridge/backend-state")
async def bridge_backend_state(request: Request) -> dict[str, Any]:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        rows = await fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        gateway_log(
            logging.WARNING,
            "bridge_backend_state_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise
    sorted_rows = sorted(
        rows,
        key=lambda item: (
            str(item.get("last_opened_at") or ""),
            str(item.get("updated_at") or ""),
        ),
        reverse=True,
    )
    current_project_id: str | None = None
    for row in sorted_rows:
        candidate = str(row.get("id") or "")
        if candidate and runtime_manager.is_running(candidate):
            current_project_id = candidate
            break
    running = current_project_id is not None
    # Fallback to the most-recently-opened project even if its runtime
    # backend isn't booted yet — the /runtime/<id>/... proxy lazily
    # spawns it via ensure_runtime_backend on first hit. Returning the
    # bare gateway origin here meant the studio's first poll concatenated
    # /api/projects/<id>/workspace onto a URL the gateway has no native
    # route for, fell through to the SPA static fallback, and got
    # index.html with HTTP 200 — silently freezing pipeline tracking.
    most_recent_project_id: str | None = current_project_id
    if most_recent_project_id is None:
        for row in sorted_rows:
            candidate = str(row.get("id") or "")
            if candidate:
                most_recent_project_id = candidate
                break
    # Return a *relative* runtime path (no scheme/host) so the browser
    # resolves it against whatever origin it's currently on. In prod the
    # gateway serves SPA + API on the same origin (app.morpheuswire.io),
    # in local dev Vite at :5173 proxies /runtime/* to the gateway, and
    # in containerized browsers (REP-Box, e2e harnesses) the page's own
    # origin is correct by definition. Hard-coding request.base_url here
    # leaked the gateway's own bind address (e.g. 127.0.0.1:3000) into
    # the SPA, which then 404'd from any host that wasn't the gateway
    # itself (the entire reason the studio froze with ERR_CONNECTION_REFUSED
    # when reached via host.docker.internal).
    api_base_url = (
        f"/runtime/{most_recent_project_id}"
        if most_recent_project_id
        else ""
    )
    return {
        "currentProjectId": current_project_id,
        "apiBaseUrl": api_base_url,
        "running": running,
        # Tells the studio whether `apiBaseUrl` points at a running
        # backend (running=True), or at a runtime that will spawn on
        # first hit (running=False but apiBaseUrl set), or has no
        # binding at all (apiBaseUrl == ""). Lets the UI stop polling
        # phase state when there is genuinely nothing to poll.
        "runtimeAvailable": most_recent_project_id is not None,
    }


@app.post("/bridge/return-to-projects")
async def bridge_return_to_projects(request: Request) -> dict[str, Any]:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        rows = await fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        gateway_log(
            logging.WARNING,
            "bridge_return_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("last_opened_at") or ""),
            str(item.get("updated_at") or ""),
        ),
        reverse=True,
    ):
        candidate = str(row.get("id") or "")
        if candidate and runtime_manager.is_running(candidate):
            await runtime_manager.stop_project(candidate)
            break
    # Same same-origin contract as bridge_backend_state — return an
    # empty apiBaseUrl rather than the gateway's bind address, so the
    # studio resolves all subsequent fetches against its own origin.
    return {
        "currentProjectId": None,
        "apiBaseUrl": "",
        "running": False,
    }


@app.post("/bridge/projects")
async def bridge_create_project(
    payload: BridgeCreateProjectRequest,
    request: Request,
) -> dict[str, Any]:
    """Create a project owned by the authenticated user.

    On-disk artifacts go under PROJECTS_ROOT/{owner_user_id}/{project_id}/,
    and a public.user_projects row is upserted so the project appears in the
    owner's listing from any replica.
    """
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")

    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required.")

    # `slugify_project_id` already appends a millisecond timestamp so the id is
    # unique per-user even when two users pick the same name. No extra suffix.
    project_id = slugify_project_id(payload.name)
    owner_root = (PROJECTS_ROOT / owner_user_id).resolve()
    owner_root.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable,
        str(CREATE_PROJECT_SCRIPT),
        "--name",
        payload.name.strip(),
        "--id",
        project_id,
        "--creative-freedom",
        normalize_creativity(payload.creativityLevel),
        "--frame-budget",
        str(payload.frameBudget or "auto"),
        "--media-style",
        payload.mediaStyle or "live_clear",
    ]
    if payload.seedFile:
        args.extend(["--seed", payload.seedFile])

    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(APP_DIR),
        env={
            **os.environ,
            "SCREENWIRE_APP_ROOT": str(APP_DIR),
            # Point create_project.py at the per-user namespace so artifacts
            # land under PROJECTS_ROOT/{owner_user_id}/{project_id}/ from the
            # start — no migration of a legacy flat layout required.
            "SCREENWIRE_PROJECTS_ROOT": str(owner_root),
            "SCREENWIRE_TEMPLATE_ROOT": str(TEMPLATE_ROOT),
            "PYTHONPATH": os.pathsep.join(value for value in [str(APP_DIR), os.environ.get("PYTHONPATH", "")] if value),
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        detail = stderr.decode("utf-8", errors="ignore").strip() or stdout.decode("utf-8", errors="ignore").strip()
        raise HTTPException(status_code=500, detail=detail or "Project creation failed.")

    project_dir = user_project_dir(owner_user_id, project_id)
    if payload.description.strip():
        update_onboarding_description(project_dir, payload.description)

    summary = build_project_summary_scoped(owner_user_id, project_id)
    await upsert_user_project_row(
        owner_user_id,
        owner_email,
        project_id,
        name=summary["name"],
        description=summary["description"],
        status=summary["status"],
        progress=int(summary["progress"] or 0),
        concept=read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {}),
        manifest_summary={"coverSummary": summary.get("coverSummary")},
        cover_image_url=summary.get("coverImageUrl"),
        current_gate=summary.get("currentGate"),
    )
    # Mirror the freshly-scaffolded project tree to Supabase Storage so
    # another replica (or the worker on a different container) can hydrate
    # from Storage on claim. Previously this was fire-and-forget which made
    # the worker claim an incomplete tree and raise "project_manifest.json
    # missing" — we now block on the upload and fail the create if the
    # worker-critical files (project_manifest.json + onboarding_config.json)
    # didn't land. Everything else is still best-effort.
    required_rel_paths = {"project_manifest.json", "source_files/onboarding_config.json"}
    if media_mirror.is_available():
        try:
            mirror_result = await media_mirror.upload_project_tree(
                owner_user_id, project_id, project_dir
            )
            failed_rel_paths = {
                item.split(":", 1)[0] if isinstance(item, str) else ""
                for item in (mirror_result.get("failed") or [])
            }
            required_missing = required_rel_paths & failed_rel_paths
            if required_missing:
                gateway_log(
                    logging.ERROR,
                    "mirror_create_required_file_missing",
                    project_id=project_id,
                    missing=sorted(required_missing),
                )
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "Project scaffold did not fully sync to storage; the worker "
                        f"will not be able to claim this project (missing: {', '.join(sorted(required_missing))}). "
                        "Retry the create to regenerate the tree."
                    ),
                )
            gateway_log(
                logging.INFO,
                "mirror_create_complete",
                project_id=project_id,
                uploaded=mirror_result["uploaded"],
                failed=len(mirror_result["failed"]),
                bytes=mirror_result["bytes"],
            )
        except HTTPException:
            raise
        except Exception as exc:  # pragma: no cover - best-effort
            gateway_log(
                logging.WARNING,
                "mirror_create_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
    # Dual-storage bootstrap: create_project.py syncs these into the
    # user-media mirror, but the worker hydrates from screenwire_project_assets.
    # Ensure the required files land in the logical-asset table too so the
    # worker's hydrate_project_tree finds them with a non-null
    # storage_object_path instead of silently skipping them.
    _pers = get_supabase_persistence(None)
    if _pers is not None:
        for _rel in sorted(required_rel_paths):
            _local = project_dir / _rel
            if _local.is_file():
                try:
                    await _pers.ensure_asset_synced(project_dir, _rel, local_path=_local)
                except Exception as exc:  # pragma: no cover - best-effort
                    gateway_log(
                        logging.WARNING,
                        "required_asset_sync_failed",
                        project_id=project_id,
                        rel_path=_rel,
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
    return summary


@app.post("/bridge/projects/{project_id}/select")
async def bridge_select_project(project_id: str, request: Request) -> dict[str, Any]:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
    manifest_path = project_dir / "project_manifest.json"
    manifest_missing = not manifest_path.exists()
    force_cloud_refresh = _should_force_cloud_scaffold()
    if manifest_missing or force_cloud_refresh:
        # Web-first semantics: Supabase Storage is the source of truth. We
        # always refresh the scaffold (manifest, graph, onboarding, workspace
        # state) on project open so the local server matches a cold Railway
        # pod — disk is a per-request cache, not authoritative. The media
        # payloads themselves (frame PNGs, video clips) stay in Storage and
        # are loaded by the UI via signed CDN URLs.
        if media_mirror.is_available():
            try:
                project_dir.mkdir(parents=True, exist_ok=True)
                # skip_if_local_newer is gated to the force-refresh path only:
                # on a true cold start (manifest_missing=True) we always want
                # the full scaffold from Storage. When we're just refreshing a
                # live session, skip any file where the local copy is already
                # at-or-ahead of the cloud object — prevents a concurrent
                # pipeline writer (e.g. Phase 2 enriching narrative_graph.json)
                # from seeing its fresh write clobbered by a slightly-older
                # Storage copy on the next UI poll.
                result = await media_mirror.download_project_tree(
                    owner_user_id,
                    project_id,
                    project_dir,
                    scaffold_only=True,
                    skip_if_local_newer=(force_cloud_refresh and not manifest_missing),
                )
                gateway_log(
                    logging.INFO,
                    "mirror_rehydrate_complete",
                    project_id=project_id,
                    downloaded=result["downloaded"],
                    missing=result["missing"],
                    skipped_media=result.get("skipped_media", 0),
                    skipped_stale=result.get("skipped_stale", 0),
                    failed=len(result["failed"]),
                    bytes=result["bytes"],
                    scaffold_only=True,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
            except media_mirror.MediaMirrorUnavailable as exc:
                cid = current_correlation_id()
                gateway_log(
                    logging.ERROR if manifest_missing else logging.WARNING,
                    "mirror_rehydrate_unavailable",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                    error=str(exc)[:500],
                    correlation_id=cid,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
                # Only hard-fail when the manifest is actually missing.
                # On force-refresh the existing on-disk copy is good enough
                # to serve the session — log the miss and degrade gracefully.
                if manifest_missing:
                    raise HTTPException(
                        status_code=503,
                        detail="Storage rehydration unavailable.",
                        headers={"x-correlation-id": cid},
                    )
            except Exception as exc:
                cid = current_correlation_id()
                gateway_log(
                    logging.ERROR if manifest_missing else logging.WARNING,
                    "mirror_rehydrate_failed",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                    error=str(exc)[:500],
                    correlation_id=cid,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
                if manifest_missing:
                    raise HTTPException(
                        status_code=502,
                        detail="Storage rehydration failed.",
                        headers={"x-correlation-id": cid},
                    )
        if not manifest_path.exists():
            # Rehydration came back empty — Storage has no mirror for this
            # project. Could be a brand new project that hasn't yet finished
            # initial scaffolding, or an abandoned row from before mirroring
            # was enabled. Return the explicit error so the UI knows to wait
            # or retry instead of silently starting a broken backend.
            raise HTTPException(
                status_code=409,
                detail=(
                    "Project artifacts are not present on this replica and "
                    "no Storage mirror exists yet. Wait a few seconds for "
                    "initial files to be written, then retry."
                ),
            )

    # ensure_runtime_backend now internally pulls missing
    # project-assets via _hydrate_project_assets_for_replica, so every
    # spawn site (bridge_select + /runtime/... HTTP + WS) self-heals
    # the on-disk tree before the sidecar comes up.
    await ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id, force_hydrate=True)
    try:
        await touch_user_project_row(owner_user_id, project_id, mark_opened=True)
    except HTTPException as exc:
        if exc.status_code < 500:
            raise
        gateway_log(
            logging.WARNING,
            "touch_user_project_row_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc.detail),
        )
    return {
        "projectId": project_id,
        # Relative path: see bridge_backend_state for why we don't bake
        # the gateway's request.base_url into client-bound URLs.
        "apiBaseUrl": f"/runtime/{project_id}",
    }


@app.get("/bridge/projects/{project_id}/media/signed-url")
async def bridge_media_signed_url(
    project_id: str,
    request: Request,
    kind: str,
    filename: str,
    ttl: int = 3600,
    width: int | None = None,
    height: int | None = None,
    resize: str | None = None,
    quality: int | None = None,
    format: str | None = None,
) -> dict[str, Any]:
    """Issue a Supabase Storage signed URL for one media object in this
    project. The browser calls this on demand (and on expiry) instead of going
    through the Railway proxy for every <img> / <video>.

    When width/height/resize/quality/format are supplied, the URL is signed
    against Supabase's image transformation endpoint so the browser pulls a
    resized image straight from the CDN. That keeps thumbnail-heavy panels
    (cast strip, frame grid) snappy without us proxying bytes through Railway.

    Ownership is enforced two ways: we look up the project in public.user_projects
    scoped to the caller, and the object key begins with the caller's user id so
    Storage RLS would reject cross-user reads even if the row check were bypassed.
    """
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

    kind_norm = (kind or "").strip().lower()
    if kind_norm not in {"covers", "cast", "locations", "props", "frames", "clips", "exports", "misc"}:
        raise HTTPException(status_code=400, detail=f"Unsupported media kind: {kind}")
    safe_filename = Path(filename).name
    if not safe_filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    ttl_seconds = max(60, min(int(ttl or 3600), 24 * 3600))
    transform_kwargs: dict[str, Any] = {
        "width": width,
        "height": height,
        "resize": resize,
        "quality": quality,
        "output_format": format,
    }

    # DB-first branch: cast / locations / props / frames / covers / clips / exports
    # are stored in screenwire_project_assets + project-assets bucket, not user-media.
    # 'misc' has no indexed project-asset kind and falls through to user-media.
    indexed_asset_kind = indexed_asset_kind_for_media_kind(kind_norm)
    indexed_candidates = relative_media_path_candidates(kind_norm, safe_filename)
    if indexed_asset_kind and indexed_candidates:
        persistence = get_supabase_persistence(None)
        if persistence is not None:
            row = None
            for candidate in indexed_candidates:
                try:
                    row = await persistence.get_asset_by_rel_path(project_id, candidate)
                except Exception as exc:
                    gateway_log(
                        logging.WARNING,
                        "media_signed_url_db_lookup_failed",
                        project_id=project_id,
                        kind=kind_norm,
                        candidate=candidate,
                        error=str(exc)[:300],
                    )
                    row = None
                if row:
                    break
            if row and row.get("storage_bucket") and row.get("storage_object_path"):
                try:
                    signed = await persistence.create_signed_url(
                        row["storage_bucket"],
                        row["storage_object_path"],
                        expires_in=ttl_seconds,
                        response_content_type=str(row.get("content_type") or "") or None,
                    )
                    return {
                        "url": signed,
                        "signedUrl": signed,
                        "object_key": row["storage_object_path"],
                        "objectKey": row["storage_object_path"],
                        "bucket": row["storage_bucket"],
                        "ttlSeconds": ttl_seconds,
                    }
                except Exception as exc:
                    gateway_log(
                        logging.WARNING,
                        "media_signed_url_db_sign_failed",
                        project_id=project_id,
                        kind=kind_norm,
                        filename=safe_filename,
                        logical_path=row.get("logical_path"),
                        error=str(exc)[:500],
                    )
                    # fall through to 404 — these kinds don't live in user-media
            gateway_log(
                logging.WARNING,
                "media_signed_url_db_not_found",
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                candidates=indexed_candidates,
            )
            raise HTTPException(status_code=404, detail="Media asset not found.")

    object_key = media_mirror.object_path(owner_user_id, project_id, kind_norm, safe_filename)
    local_path = media_mirror.local_media_path(project_dir, kind_norm, safe_filename)
    try:
        result = await media_mirror.create_signed_url(
            object_key,
            ttl_seconds=ttl_seconds,
            **transform_kwargs,
        )
    except media_mirror.MediaMirrorUnavailable:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        can_backfill = (
            _allow_local_media_backfill_on_read()
            and status_code in {400, 404}
            and local_path is not None
            and local_path.exists()
            and local_path.is_file()
        )
        if not can_backfill:
            if local_path is not None and not local_path.exists():
                gateway_log(
                    logging.WARNING,
                    "media_signed_url_missing",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    kind=kind_norm,
                    filename=safe_filename,
                    storage_status=status_code,
                )
                raise HTTPException(status_code=404, detail="Media asset not found.")
            cid = current_correlation_id()
            gateway_log(
                logging.ERROR,
                "media_signed_url_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                storage_status=status_code,
                error=str(exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage sign failed.",
                headers={"x-correlation-id": cid},
            )
        try:
            await media_mirror.upload_media_file(
                owner_user_id,
                project_id,
                kind_norm,
                local_path,
                filename=safe_filename,
            )
            result = await media_mirror.create_signed_url(
                object_key,
                ttl_seconds=ttl_seconds,
                **transform_kwargs,
            )
            gateway_log(
                logging.INFO,
                "media_signed_url_backfilled",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
            )
        except media_mirror.MediaMirrorUnavailable:
            raise HTTPException(status_code=503, detail="Media storage is not configured.")
        except httpx.HTTPStatusError as retry_exc:
            cid = current_correlation_id()
            gateway_log(
                logging.ERROR,
                "media_signed_url_backfill_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                storage_status=retry_exc.response.status_code if retry_exc.response is not None else None,
                error=str(retry_exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage sign failed.",
                headers={"x-correlation-id": cid},
            )
        except Exception as backfill_exc:
            cid = current_correlation_id()
            gateway_log(
                logging.ERROR,
                "media_signed_url_backfill_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                error_type=type(backfill_exc).__name__,
                error=str(backfill_exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage backfill failed.",
                headers={"x-correlation-id": cid},
            )
    return result


async def _cancel_and_drain_project_jobs(
    project_id: str,
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Set cancel_requested on all queued/running jobs and wait for them to exit.

    The worker's poll loop checks cancel_requested every ~2 seconds and
    SIGTERM's the subprocess when it sees the flag. We PATCH the rows,
    then poll until no 'running' rows remain (or the timeout fires).

    Returns a report with the number of jobs flagged, whether drain
    succeeded, and how long it took.
    """
    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")

    # Queued rows have no worker subprocess attached, so they transition
    # straight to the terminal "cancel_requested" status. Running rows
    # must keep status="running" — the worker's poll loop observes the
    # cancel_requested flag, SIGTERMs the subprocess, and flips the row
    # to "error". If we also flip status on running rows, the drain loop
    # below has nothing to wait on and would return drained=True even
    # while the subprocess is still holding file handles to the project
    # directory we're about to rmtree.
    #
    # Best-effort: the PATCHes and the drain poll must not abort the
    # deletion flow on transient Supabase errors, so any exception
    # (HTTPException from supabase_rest_*, transport-level httpx errors,
    # etc.) is swallowed.
    try:
        queued_rows = await supabase_rest_write(
            "PATCH",
            "screenwire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.queued",
            },
            body={
                "status": "cancel_requested",
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_queued_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        queued_rows = []

    try:
        running_rows = await supabase_rest_write(
            "PATCH",
            "screenwire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.running",
            },
            body={
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_running_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        running_rows = []

    queued_flagged = len(queued_rows) if isinstance(queued_rows, list) else 0
    running_flagged = len(running_rows) if isinstance(running_rows, list) else 0
    flagged = queued_flagged + running_flagged
    if running_flagged == 0:
        # No running workers to wait for — queued rows are already terminal.
        return {"flagged": flagged, "drained": True, "elapsed_ms": 0}

    start = time.monotonic()
    drained = False
    while time.monotonic() - start < timeout_seconds:
        try:
            running = await supabase_rest_select(
                "screenwire_pipeline_jobs",
                params={
                    "project_id": f"eq.{project_id}",
                    "status": "eq.running",
                    "select": "job_key",
                },
            )
        except Exception as exc:  # noqa: bare-except-ok
            # Transient select failure — retry, don't falsely claim drained.
            # Log at DEBUG so operators can trace retry cadence without
            # changing the retry-then-fail behaviour the outer loop relies on.
            gateway_log(
                logging.DEBUG,
                "cancel_and_drain_select_transient",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            running = None
        if running == []:
            drained = True
            break
        await asyncio.sleep(1.0)

    elapsed_ms = int((time.monotonic() - start) * 1000)
    return {
        "flagged": flagged,
        "drained": drained,
        "elapsed_ms": elapsed_ms,
    }


async def _cascade_delete_project_state(
    owner_user_id: str,
    project_id: str,
    project_dir: Path | None,
) -> dict[str, Any]:
    """Wipe every trace of a project across the storage surfaces it touches.

    Before this existed, `bridge_delete_project` only deleted the
    `user_projects` row. That cleared the directory listing but left
    orphans in `screenwire_projects`, `screenwire_project_assets`,
    `screenwire_project_graph_snapshots`, `screenwire_pipeline_jobs`,
    `screenwire_pipeline_events`, both Storage buckets, and the Railway
    volume. Operators could see they "disappeared" from the UI but the
    backend accumulated dead state. This helper cascades cleanly.

    Returns a report dict with counts per surface so the response is
    self-describing.
    """
    result: dict[str, Any] = {
        "project_id": project_id,
        "owner_user_id": owner_user_id,
        "rows_cleared": {},
        "storage_objects_cleared": {},
        "local_dir_removed": False,
        "jobs_cancelled": {},
        "backend_stopped": False,
    }

    # 0. Cancel any queued/running pipeline jobs so the worker doesn't
    #    keep burning compute against a project we're about to erase.
    result["jobs_cancelled"] = await _cancel_and_drain_project_jobs(project_id)

    # 0b. Stop the runtime backend if it's active locally.  The sidecar
    #     holds open file handles and in-memory workspace state; killing
    #     it before we rm -rf the directory prevents file-busy errors
    #     and gives the backend a chance to flush any pending writes.
    try:
        await runtime_manager.stop_project(project_id)
        result["backend_stopped"] = True
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "delete_project_backend_stop_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )

    # 1. Kill the Railway /data volume copy first so the worker stops
    #    hitting it mid-cascade.
    if project_dir is not None and project_dir.exists() and project_dir.is_dir():
        import shutil

        shutil.rmtree(project_dir, ignore_errors=True)
        result["local_dir_removed"] = True

    # 2. Storage — list + bulk-delete everything under owner/project_id in
    #    both buckets. user-media uses owner-prefixed keys; project-assets
    #    uses the legacy project-id-prefixed layout. Try both.
    if media_mirror.is_available():
        client = get_http_client()
        for bucket in ("user-media", "project-assets"):
            for prefix in (
                f"{owner_user_id}/{project_id}/",
                f"{project_id}/",
            ):
                keys: list[str] = []
                offset = 0
                try:
                    while True:
                        resp = await client.post(
                            f"{SUPABASE_URL}/storage/v1/object/list/{bucket}",
                            headers={
                                "apikey": SUPABASE_SERVICE_ROLE_KEY,
                                "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                                "Content-Type": "application/json",
                            },
                            json={"prefix": prefix, "limit": 1000, "offset": offset},
                            timeout=30.0,
                        )
                        if resp.status_code >= 400:
                            break
                        page = resp.json() or []
                        if not isinstance(page, list) or not page:
                            break
                        keys.extend(
                            f"{prefix}{item['name']}"
                            for item in page
                            if isinstance(item, dict) and item.get("name") and item.get("id") is not None
                        )
                        # Recurse into subfolders (id is None for folders).
                        subfolders = [
                            item["name"]
                            for item in page
                            if isinstance(item, dict) and item.get("id") is None and item.get("name")
                        ]
                        for sub in subfolders:
                            sub_offset = 0
                            while True:
                                sub_resp = await client.post(
                                    f"{SUPABASE_URL}/storage/v1/object/list/{bucket}",
                                    headers={
                                        "apikey": SUPABASE_SERVICE_ROLE_KEY,
                                        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                                        "Content-Type": "application/json",
                                    },
                                    json={"prefix": f"{prefix}{sub}/", "limit": 1000, "offset": sub_offset},
                                    timeout=30.0,
                                )
                                if sub_resp.status_code >= 400:
                                    break
                                sub_page = sub_resp.json() or []
                                if not isinstance(sub_page, list) or not sub_page:
                                    break
                                keys.extend(
                                    f"{prefix}{sub}/{item['name']}"
                                    for item in sub_page
                                    if isinstance(item, dict) and item.get("name") and item.get("id") is not None
                                )
                                if len(sub_page) < 1000:
                                    break
                                sub_offset += 1000
                        if len(page) < 1000:
                            break
                        offset += 1000
                except Exception as exc:
                    gateway_log(
                        logging.WARNING,
                        "delete_project_storage_list_failed",
                        owner_user_id=owner_user_id,
                        project_id=project_id,
                        bucket=bucket,
                        prefix=prefix,
                        error=str(exc)[:300],
                    )
                    continue

                if not keys:
                    continue

                # Batch delete — Supabase's DELETE /object/{bucket} accepts
                # a prefixes list in the JSON body.
                deleted = 0
                for chunk_start in range(0, len(keys), 200):
                    chunk = keys[chunk_start : chunk_start + 200]
                    try:
                        del_resp = await client.request(
                            "DELETE",
                            f"{SUPABASE_URL}/storage/v1/object/{bucket}",
                            headers={
                                "apikey": SUPABASE_SERVICE_ROLE_KEY,
                                "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                                "Content-Type": "application/json",
                            },
                            json={"prefixes": chunk},
                            timeout=30.0,
                        )
                        if del_resp.status_code < 400:
                            deleted += len(chunk)
                    except Exception as exc:
                        gateway_log(
                            logging.WARNING,
                            "delete_project_storage_chunk_failed",
                            owner_user_id=owner_user_id,
                            project_id=project_id,
                            bucket=bucket,
                            chunk_size=len(chunk),
                            error=str(exc)[:300],
                        )
                result["storage_objects_cleared"].setdefault(bucket, 0)
                result["storage_objects_cleared"][bucket] += deleted

    # 3. Supabase SQL rows — every table that references the project_id.
    #    Order matters if FKs existed, but these tables aren't FK-linked,
    #    so ordering is forgiving. Delete in a stable order anyway.
    tables_to_clear = [
        ("screenwire_pipeline_events", "project_id"),
        ("screenwire_pipeline_jobs", "project_id"),
        ("screenwire_project_graph_ops", "project_id"),
        ("screenwire_project_graph_snapshots", "project_id"),
        ("screenwire_project_exports", "project_id"),
        ("screenwire_project_memberships", "project_id"),
        ("screenwire_project_assets", "project_id"),
        ("screenwire_projects", "id"),
    ]
    for table, key_col in tables_to_clear:
        try:
            rows = await supabase_rest_write(
                "DELETE",
                table,
                params={f"{key_col}": f"eq.{project_id}"},
                prefer="return=representation",
            )
            result["rows_cleared"][table] = len(rows) if isinstance(rows, list) else 0
        except HTTPException as exc:
            if exc.status_code == 404:
                result["rows_cleared"][table] = 0
            else:
                gateway_log(
                    logging.WARNING,
                    "delete_project_table_failed",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    table=table,
                    error=str(exc.detail)[:300],
                )
                result["rows_cleared"][table] = None

    # 4. Finally the user_projects row itself so the UI list updates last
    #    (after related state is already gone, the UI never displays a
    #    partially-deleted project).
    await delete_user_project_row(owner_user_id, project_id)
    result["user_projects_deleted"] = True

    gateway_log(
        logging.INFO,
        "project_deleted",
        owner_user_id=owner_user_id,
        project_id=project_id,
        rows_cleared=result["rows_cleared"],
        storage_objects_cleared=result["storage_objects_cleared"],
    )
    return result


@app.patch("/bridge/projects/{project_id}")
async def bridge_update_project(project_id: str, request: Request) -> dict[str, Any]:
    """Patch fields on a project the caller owns.

    Currently honours `name` (display name in the projects list). Other
    fields can be added by adding allowed-keys to ALLOWED below — keeping
    the list narrow so the studio can't accidentally overwrite pipeline
    state through the rename surface.
    """
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    # Verify ownership — same check the delete path uses.
    await resolve_authorized_project_dir(owner_user_id, project_id)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    ALLOWED = {"name"}
    patch = {k: v for k, v in body.items() if k in ALLOWED and isinstance(v, str) and v.strip()}
    if not patch:
        raise HTTPException(status_code=400, detail=f"No allowed fields in payload (allowed: {sorted(ALLOWED)})")

    persistence = get_supabase_persistence(http_client)
    if persistence is None:
        raise HTTPException(status_code=503, detail="Supabase persistence not configured")

    # Push the rename to both screenwire_projects (the home page reads from
    # this) AND user_projects (auth/ownership table — keeps the join'd name
    # consistent with the auth list).
    updated = {**patch, "updated_at": now_utc().isoformat()}
    # Convention is `json=` (forwarded to httpx.client.request) and the
    # auth headers must come from persistence._headers — _request does not
    # auto-attach them. Earlier draft used `json_payload=` and an empty
    # headers dict, which produced a successful PATCH against zero columns
    # (only updated_at moved via the row's auto-update trigger) so renames
    # appeared to work but silently no-op'd.
    try:
        await persistence._request(
            "PATCH",
            f"/rest/v1/screenwire_projects?id=eq.{project_id}",
            headers=persistence._headers({"Prefer": "return=representation", "Content-Type": "application/json"}),
            json=updated,
        )
        await persistence._request(
            "PATCH",
            f"/rest/v1/user_projects?id=eq.{project_id}",
            headers=persistence._headers({"Prefer": "return=minimal", "Content-Type": "application/json"}),
            json=updated,
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "bridge_project_update_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            error=str(exc)[:200],
        )
        raise HTTPException(status_code=502, detail=f"Persistence update failed: {exc}")

    gateway_log(
        logging.INFO,
        "bridge_project_updated",
        project_id=project_id,
        owner_user_id=owner_user_id,
        patched=list(patch.keys()),
    )
    return {"updated": project_id, "patch": patch}


@app.delete("/bridge/projects/{project_id}")
async def bridge_delete_project(project_id: str, request: Request) -> dict[str, Any]:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    # Resolve-authorized will also verify ownership via user_projects; if
    # the row has already been deleted we still want to run the cascade to
    # clean up orphan state, so we fall back to a None project_dir.
    try:
        project_dir: Path | None = await resolve_authorized_project_dir(owner_user_id, project_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            project_dir = None
        else:
            raise
    return {
        "deleted": project_id,
        **await _cascade_delete_project_state(owner_user_id, project_id, project_dir),
    }


@app.post("/bridge/projects/{project_id}/lease/claim")
async def bridge_claim_write_lease(project_id: str, request: Request) -> dict[str, Any]:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")
    await resolve_authorized_project_dir(owner_user_id, project_id)
    session_id = session_id_from_request(request) or _implicit_session_id(owner_user_id)
    lease = _upsert_write_lease(
        project_id,
        owner_user_id,
        owner_email,
        session_id,
        force=True,
        claim_if_missing=True,
        renew=True,
    )
    gateway_log(
        logging.INFO,
        "writer_lease_claimed",
        project_id=project_id,
        owner_user_id=owner_user_id,
        owner_email=owner_email,
        session_id=session_id,
    )
    return {"lease": _write_lease_payload(project_id, owner_user_id, session_id), "ok": lease is not None}


@app.post("/bridge/projects/{project_id}/cancel-jobs")
async def bridge_cancel_project_jobs(
    project_id: str,
    request: Request,
) -> dict[str, Any]:
    """Fallback cancel path when the per-project runtime sidecar is 5xx/502.

    The primary Stop button posts to /runtime/{project_id}/api/projects/{project_id}/workers/cancel,
    which routes through the live sidecar. If the sidecar is wedged (e.g. a
    stuck ProjectBackend process, a Railway restart in progress, or an
    earlier 502 that poisoned the proxy) that cancel click silently fails —
    the Supabase job row stays in status=running forever, the Stop button
    keeps showing, and the user has no out.

    This endpoint lives on the web gateway itself (not on the runtime) so
    it's reachable even when the sidecar is dead. It sets
    cancel_requested=true + status=cancel_requested on every queued/running
    row for the project the caller owns. The queue worker's poll loop picks
    that up, kills the pipeline subprocess, and marks the row error.
    """
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")

    # Verify ownership via user_projects the same way bridge_delete_project
    # does; a 404 here means the project isn't ours OR doesn't exist, in
    # which case there's nothing to cancel.
    await resolve_authorized_project_dir(owner_user_id, project_id)

    cancellable_statuses = "in.(queued,running)"
    rows = await supabase_rest_write(
        "PATCH",
        "screenwire_pipeline_jobs",
        params={
            "project_id": f"eq.{project_id}",
            "status": cancellable_statuses,
        },
        body={
            "status": "cancel_requested",
            "cancel_requested": True,
            "message": "Cancellation requested from bridge fallback",
        },
    )
    cancelled_ids = [str(row.get("job_key") or row.get("id") or "") for row in rows]
    return {"cancelled": cancelled_ids, "count": len(cancelled_ids)}


@app.post("/bridge/projects/cleanup-orphans")
async def bridge_cleanup_orphan_projects(request: Request) -> dict[str, Any]:
    """Super-admin-only sweep: delete database/storage rows whose project_id
    has no matching user_projects row. Fixes historic residue from before
    the cascade delete was wired up.
    """
    user = await require_authenticated_user(request)
    email = normalize_email(str(user.get("email") or ""))
    if email not in SUPER_ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="Super-admin only.")

    live_rows = await supabase_rest_select(
        "user_projects",
        {"select": "id"},
    )
    live_ids = {row["id"] for row in live_rows if row.get("id")}

    orphan_ids: set[str] = set()
    for table, key_col in [
        ("screenwire_projects", "id"),
        ("screenwire_project_assets", "project_id"),
        ("screenwire_project_graph_snapshots", "project_id"),
        ("screenwire_project_graph_ops", "project_id"),
        ("screenwire_pipeline_jobs", "project_id"),
        ("screenwire_pipeline_events", "project_id"),
        ("screenwire_project_exports", "project_id"),
        ("screenwire_project_memberships", "project_id"),
    ]:
        try:
            rows = await supabase_rest_select(
                table,
                {"select": key_col, "limit": "5000"},
            )
        except HTTPException:
            continue
        for row in rows:
            pid = row.get(key_col)
            if pid and pid not in live_ids:
                orphan_ids.add(pid)

    report: list[dict[str, Any]] = []
    for pid in sorted(orphan_ids):
        cleared = await _cascade_delete_project_state(
            owner_user_id="",
            project_id=pid,
            project_dir=None,
        )
        report.append(cleared)
    return {"orphan_count": len(orphan_ids), "cleared": report}


# Browser cache-control for the cover redirect. 55 minutes keeps the
# redirect within the 1-hour signed-URL TTL window with a 5-minute
# safety margin, so a cached redirect never hands out an already-
# expired token. WITHOUT this header, a home screen with 4 cards
# would re-issue 4 fresh signed URLs on every render — live network
# capture showed 25+ pending Supabase requests from repeated
# renders, which saturated the HTTP connection pool to supabase.co;
# older pending requests then had their tokens expire in-queue and
# returned 400 "InvalidJWT signature verification failed". With
# browser-side caching the redirect + downstream signed URL resolve
# once per ~55 min per card, the queue stays clear, and tokens
# never age out before use.
_COVER_REDIRECT_CACHE_CONTROL = "private, max-age=3300"
_COVER_PLACEHOLDER_CACHE_CONTROL = "private, max-age=300"
_COVER_MIN_VALID_SIZE = 10240
_COVER_PLACEHOLDERS = (
    "/storyboard-01.jpg",
    "/storyboard-02.jpg",
    "/storyboard-03.jpg",
    "/storyboard-04.jpg",
    "/storyboard-05.jpg",
    "/storyboard-06.jpg",
    "/timeline-01.jpg",
    "/timeline-02.jpg",
    "/timeline-03.jpg",
)


def _placeholder_project_cover_url(project_id: str) -> str:
    seed = sum(ord(ch) for ch in str(project_id or "project"))
    return _COVER_PLACEHOLDERS[seed % len(_COVER_PLACEHOLDERS)]


def _bridge_cover_is_valid(project_dir: Path) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    try:
        return cover_path.exists() and cover_path.stat().st_size >= _COVER_MIN_VALID_SIZE
    except OSError:
        return False


def _bridge_cover_heal_allowed(project_dir: Path) -> bool:
    manifest = read_json_if_exists(project_dir / "project_manifest.json", {})
    if not isinstance(manifest, dict):
        manifest = {}
    phase4 = (manifest.get("phases") or {}).get("phase_4") or {}
    if isinstance(phase4, dict) and str(phase4.get("status") or "").strip().lower() == "complete":
        return True
    try:
        completion = phase_completion_state(project_dir, manifest)
        if completion.get(4):
            return True
    except Exception:  # noqa: bare-except-ok
        pass
    return False


def _bridge_cover_excerpt(project_dir: Path) -> str:
    candidates = (
        project_dir / "reports" / "project_cover_meta.json",
        project_dir / "source_files" / "onboarding_config.json",
        project_dir / "creative_output" / "creative_output.md",
        project_dir / "creative_output" / "outline_skeleton.md",
    )
    meta = read_json_if_exists(candidates[0], {})
    if isinstance(meta, dict) and isinstance(meta.get("summary"), str) and meta["summary"].strip():
        return meta["summary"].strip()
    onboarding = read_json_if_exists(candidates[1], {})
    if isinstance(onboarding, dict):
        for key in ("extraDetails", "initialDescription", "logline", "synopsis"):
            value = str(onboarding.get(key) or "").strip()
            if value:
                return value
    for path in candidates[2:]:
        if not path.exists():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        cleaned: list[str] = []
        for line in text.splitlines():
            stripped = re.sub(r"^\s*(?:#+|\*\*|///+|//:|/:|\||[-*])\s*", "", line).strip(" *`")
            if len(stripped) >= 24:
                cleaned.append(stripped)
            if len(" ".join(cleaned)) > 320:
                break
        if cleaned:
            return " ".join(cleaned)[:620]
    return "A cinematic Morpheus Wire project is ready for review."


def _bridge_cover_entities(project_dir: Path) -> list[dict[str, Any]]:
    graph = read_json_if_exists(project_dir / "graph" / "narrative_graph.json", {})
    if not isinstance(graph, dict):
        return []
    counts: dict[str, int] = {}
    for state in (graph.get("cast_frame_states") or {}).values():
        if isinstance(state, dict) and state.get("cast_id"):
            counts[str(state["cast_id"])] = counts.get(str(state["cast_id"]), 0) + 1
    entities: list[dict[str, Any]] = []
    for cast_id, node in (graph.get("cast") or {}).items():
        if not isinstance(node, dict):
            continue
        identity = node.get("identity") if isinstance(node.get("identity"), dict) else {}
        entities.append(
            {
                "name": str(node.get("display_name") or node.get("name") or cast_id),
                "entityType": "cast",
                "frameCount": counts.get(str(cast_id), 0),
                "description": str(
                    node.get("description")
                    or identity.get("physical_description")
                    or identity.get("wardrobe_description")
                    or ""
                ).strip(),
            }
        )
    for location_id, node in (graph.get("locations") or {}).items():
        if isinstance(node, dict):
            entities.append(
                {
                    "name": str(node.get("name") or location_id),
                    "entityType": "location",
                    "frameCount": 0,
                    "description": str(node.get("description") or node.get("atmosphere") or "").strip(),
                }
            )
    entities.sort(key=lambda item: (-int(item.get("frameCount") or 0), str(item.get("name") or "")))
    return entities[:3]


def _bridge_cover_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    names = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf") if bold else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:  # noqa: bare-except-ok
            continue
    return ImageFont.load_default()


def _bridge_cover_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    *,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = str(text or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(".") + "..."
    return lines


def _write_bridge_cover_fallback(project_dir: Path, payload: dict[str, Any]) -> Path:
    width, height = 1536, 2048
    image = Image.new("RGB", (width, height), (8, 11, 18))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(height - 1, 1)
        draw.line((0, y, width, y), fill=(int(9 + 30 * t), int(14 + 20 * t), int(24 + 36 * t)))

    accent = (94, 216, 255)
    warm = (255, 210, 138)
    draw.rectangle((78, 88, width - 78, height - 88), outline=(229, 237, 247), width=5)
    draw.rectangle((116, 126, width - 116, height - 126), outline=accent, width=2)
    draw.line((166, 346, width - 166, 346), fill=warm, width=4)
    draw.line((166, height - 374, width - 166, height - 374), fill=accent, width=4)

    title_font = _bridge_cover_font(106, bold=True)
    body_font = _bridge_cover_font(40)
    small_font = _bridge_cover_font(30, bold=True)

    y = 430
    title = str(payload.get("projectName") or project_dir.name).strip().upper()
    for line in _bridge_cover_lines(draw, title, title_font, max_width=width - 300, max_lines=4):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=title_font, fill=(246, 250, 255))
        y += (bbox[3] - bbox[1]) + 18

    summary = str(payload.get("summary") or "").strip()
    y = max(y + 110, 1110)
    for line in _bridge_cover_lines(draw, summary, body_font, max_width=width - 360, max_lines=8):
        draw.text((180, y), line, font=body_font, fill=(218, 228, 239))
        bbox = draw.textbbox((180, y), line, font=body_font)
        y += (bbox[3] - bbox[1]) + 12

    entity_names = " / ".join(
        str(item.get("name") or "").strip()
        for item in (payload.get("topEntities") or [])[:3]
        if item.get("name")
    )
    if entity_names:
        footer_y = height - 306
        for line in _bridge_cover_lines(draw, entity_names.upper(), small_font, max_width=width - 320, max_lines=2):
            draw.text((180, footer_y), line, font=small_font, fill=(170, 226, 255))
            bbox = draw.textbbox((180, footer_y), line, font=small_font)
            footer_y += (bbox[3] - bbox[1]) + 10

    draw.text((180, height - 188), "MORPHEUS WIRE PROJECT COVER", font=small_font, fill=(116, 132, 150))
    cover_path = project_dir / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(cover_path, format="PNG", optimize=True)
    return cover_path


def _write_bridge_cover_meta(project_dir: Path, payload: dict[str, Any], *, status: str) -> None:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = now_utc().isoformat()
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"
    summary_path.write_text(
        "\n".join(
            [
                "# Project Cover Summary",
                "",
                f"- Project: `{payload.get('projectName') or project_dir.name}`",
                "",
                str(payload.get("summary") or "").strip(),
                "",
            ]
        ),
        encoding="utf-8",
    )
    meta = dict(payload)
    meta.update(
        {
            "imagePath": "reports/project_cover.png",
            "summaryPath": "reports/project_cover_summary.md",
            "model": "local/bridge-fallback-poster",
            "generationStatus": status,
            "generatedAt": now,
        }
    )
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    manifest_path = project_dir / "project_manifest.json"
    manifest = read_json_if_exists(manifest_path, {})
    if isinstance(manifest, dict):
        project = manifest.setdefault("project", {})
        if not isinstance(project, dict):
            project = {}
            manifest["project"] = project
        cover = {
            "imagePath": "reports/project_cover.png",
            "summaryPath": "reports/project_cover_summary.md",
            "metaPath": "reports/project_cover_meta.json",
            "summary": str(payload.get("summary") or "").strip(),
            "generationStatus": status,
            "generatedAt": now,
        }
        project["cover"] = cover
        project["coverImagePath"] = cover["imagePath"]
        project["coverSummaryPath"] = cover["summaryPath"]
        project["coverMetaPath"] = cover["metaPath"]
        tmp_path = manifest_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, manifest_path)


def _build_bridge_cover_payload(project_dir: Path) -> dict[str, Any]:
    manifest = read_json_if_exists(project_dir / "project_manifest.json", {})
    onboarding = read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {})
    if not isinstance(manifest, dict):
        manifest = {}
    if not isinstance(onboarding, dict):
        onboarding = {}
    return {
        "projectName": manifest.get("projectName") or onboarding.get("projectName") or project_dir.name,
        "mediaStyle": onboarding.get("mediaStyle") or "live_clear",
        "summary": _bridge_cover_excerpt(project_dir),
        "tagline": "",
        "topEntities": _bridge_cover_entities(project_dir),
    }


async def _ensure_bridge_project_cover(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    sync_status = "existing"
    if not _bridge_cover_is_valid(project_dir):
        if not _bridge_cover_heal_allowed(project_dir):
            return False
        payload = _build_bridge_cover_payload(project_dir)
        _write_bridge_cover_fallback(project_dir, payload)
        _write_bridge_cover_meta(project_dir, payload, status="healed_fallback")
        sync_status = "healed_fallback"
        gateway_log(
            logging.INFO,
            "bridge_cover_auto_healed",
            project_id=project_id,
            cover_path=str(cover_path),
        )
    else:
        cover_meta = read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
        if isinstance(cover_meta, dict):
            sync_status = str(cover_meta.get("generationStatus") or sync_status).strip() or sync_status

    persistence = get_supabase_persistence(None)
    if persistence is not None:
        for rel in (
            "reports/project_cover.png",
            "reports/project_cover_summary.md",
            "reports/project_cover_meta.json",
            "project_manifest.json",
        ):
            path = project_dir / rel
            if not path.exists() or not path.is_file():
                continue
            try:
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    metadata={"source": "bridge_cover_heal", "status": sync_status},
                )
            except Exception as exc:
                gateway_log(
                    logging.WARNING,
                    "bridge_cover_heal_sync_failed",
                    project_id=project_id,
                    rel_path=rel,
                    error=str(exc)[:300],
                )
    try:
        await touch_user_project_row(
            owner_user_id,
            project_id,
            cover_image_url=f"/bridge/projects/{project_id}/cover?v={cover_path.stat().st_mtime_ns}",
        )
    except Exception as exc:
        gateway_log(
            logging.WARNING,
            "bridge_cover_heal_project_row_patch_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )
    return _bridge_cover_is_valid(project_dir)


@app.get("/bridge/projects/{project_id}/cover")
async def bridge_project_cover(project_id: str, request: Request):
    # Audit P0 fix: require auth + ownership. Previously anyone with a
    # guessed project_id could GET another user's cover.png because the
    # cross-owner resolver scan in resolve_project_dir() would find the
    # file under any owner prefix.
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

    # Cloud-first: always resolve the cover from Supabase Storage so
    # local dev matches the Railway web deployment exactly. The browser
    # follows the 307 redirect to the Supabase CDN signed URL.
    persistence = get_supabase_persistence(None)
    if persistence is not None:
        try:
            signed_url = await persistence.get_signed_url_for_rel_path(
                project_dir,
                "reports/project_cover.png",
            )
            return RedirectResponse(
                signed_url,
                status_code=307,
                headers={"Cache-Control": _COVER_REDIRECT_CACHE_CONTROL},
            )
        except FileNotFoundError:
            pass
        except Exception as exc:
            gateway_log(
                logging.WARNING,
                "bridge_cover_signed_url_failed",
                project_id=project_id,
                error=str(exc),
            )
        if await _ensure_bridge_project_cover(project_id, owner_user_id, project_dir):
            try:
                signed_url = await persistence.get_signed_url_for_rel_path(
                    project_dir,
                    "reports/project_cover.png",
                )
                return RedirectResponse(
                    signed_url,
                    status_code=307,
                    headers={"Cache-Control": _COVER_REDIRECT_CACHE_CONTROL},
                )
            except Exception as exc:
                gateway_log(
                    logging.WARNING,
                    "bridge_cover_healed_signed_url_failed",
                    project_id=project_id,
                    error=str(exc),
                )

    # Supabase not configured, or signed-url repair could not complete —
    # serve directly from disk when the heal produced a local cover.
    if await _ensure_bridge_project_cover(project_id, owner_user_id, project_dir):
        return FileResponse(
            project_dir / "reports" / "project_cover.png",
            headers={"Cache-Control": _COVER_REDIRECT_CACHE_CONTROL},
        )

    gateway_log(
        logging.INFO,
        "bridge_cover_placeholder",
        project_id=project_id,
    )
    return RedirectResponse(
        _placeholder_project_cover_url(project_id),
        status_code=307,
        headers={"Cache-Control": _COVER_PLACEHOLDER_CACHE_CONTROL},
    )


@app.api_route(
    "/api/projects/{project_id}/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
)
async def proxy_bare_project_api(project_id: str, full_path: str, request: Request) -> Response:
    # Some studio code paths fetch project-scoped APIs against the bare
    # gateway origin (e.g. when bridge_backend_state hands out an
    # apiBaseUrl without a /runtime/<id> prefix because no project is
    # currently bound to this gateway worker). The gateway has no native
    # /api/projects/... routes — those live on the sidecar — so without
    # this rewrite the request falls through to the SPA static fallback
    # and returns index.html with HTTP 200. The studio then JSON.parses
    # HTML, the parse fails silently, and pipeline polling stalls
    # ("phase tracking stuck"). Rewrite to the same authenticated runtime
    # proxy used by /runtime/<id>/... so hydration, write-leases,
    # correlation IDs, and the sidecar fan-out all behave identically.
    return await proxy_runtime_http(
        project_id,
        f"api/projects/{project_id}/{full_path}",
        request,
    )


@app.api_route(
    "/runtime/{project_id}/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
)
async def proxy_runtime_http(project_id: str, full_path: str, request: Request) -> Response:
    user = await require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")
    session_id = session_id_from_request(request) or _implicit_session_id(owner_user_id)
    project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

    port = await ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id)
    target_path = full_path.lstrip("/")
    target_url = f"http://127.0.0.1:{port}/{target_path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }
    # Forward the authenticated caller's identity so the sidecar (and
    # downstream persistence writes) can stamp owner context onto every
    # record. Before this, the sidecar only knew `owner_user_id` via an
    # env var set once at spawn time — no email, and no awareness of
    # which of potentially multiple simultaneous sessions on the same
    # project is currently making the request. See
    # AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md (auth architecture)
    # for the writeup; server.py:require_forwarded_user consumes these.
    if owner_user_id:
        headers["X-Screenwire-User-Id"] = owner_user_id
    if owner_email:
        headers["X-Screenwire-User-Email"] = owner_email
    if session_id:
        headers["X-Screenwire-Session-Id"] = session_id

    # Pillar 1.3 — thread the current correlation_id (bound by
    # correlation_middleware above) into the sidecar request so the
    # sidecar's ui_route_audit_middleware can adopt the same trace and
    # downstream logs/pipeline_events rows all stamp the same ID.
    _cid = current_correlation_id()
    if _cid:
        headers["x-correlation-id"] = _cid

    if _runtime_workspace_request(project_id, target_path, request.method):
        _upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=False,
        )
    elif _runtime_mutation_request(request.method):
        current_lease = _upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=True,
        )
        if current_lease is not None and not current_lease.is_owned_by(owner_user_id, session_id):
            gateway_log(
                logging.WARNING,
                "writer_lease_conflict",
                project_id=project_id,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
                holder_user_id=current_lease.owner_user_id,
                holder_email=current_lease.owner_email,
            )
            return _writer_lease_conflict_response(project_id, owner_user_id, session_id, current_lease)

    try:
        client = get_http_client()
        upstream = await client.request(
            request.method,
            target_url,
            headers=headers,
            content=await request.body(),
            timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=15.0),
        )
    except httpx.HTTPError as exc:
        # Do NOT leak str(exc) — it embeds the 127.0.0.1:<port> sidecar URL.
        # Log full exception server-side, return opaque detail + cid.
        cid = current_correlation_id()
        gateway_log(
            logging.ERROR,
            "proxy_runtime_http_upstream_failed",
            project_id=project_id,
            target_path=target_path,
            error_type=type(exc).__name__,
            error=str(exc)[:500],
            correlation_id=cid,
        )
        raise HTTPException(
            status_code=502,
            detail="Runtime request failed.",
            headers={"x-correlation-id": cid},
        ) from exc

    response_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }
    response_headers.update(_write_lease_headers(project_id, owner_user_id, session_id))
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=response_headers,
        media_type=upstream.headers.get("content-type"),
    )


@app.websocket("/runtime/{project_id}/ws")
@app.websocket("/runtime/{project_id}/ws/projects/{socket_project_id}")
async def proxy_runtime_ws(project_id: str, websocket: WebSocket, socket_project_id: str | None = None) -> None:
    # Pillar 1.3 — FastAPI's HTTP middleware chain does NOT run for
    # websocket connections, so we bind the correlation_id manually
    # here and reset in finally. Honour an inbound x-correlation-id
    # header (browser forwarded from an earlier HTTP request) or mint
    # a fresh ID. Forward the ID to the sidecar via additional_headers
    # on the upstream websockets.connect so the sidecar ws handler
    # adopts the same trace.
    inbound_cid = (
        websocket.headers.get("x-correlation-id")
        or websocket.headers.get("x-screenwire-correlation-id")
        or new_correlation_id()
    )
    correlation_tokens = bind_correlation_id(inbound_cid, "gateway")
    try:
        try:
            user = await require_authenticated_user(websocket)
            owner_user_id = str(user.get("id") or "")
            project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
            port = await ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id)
            upstream_project_id = socket_project_id or project_id
            upstream_url = f"ws://127.0.0.1:{port}/ws/projects/{upstream_project_id}"

            async with websockets.connect(
                upstream_url,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=5,
                open_timeout=10,
                max_size=RUNTIME_WS_MAX_SIZE_BYTES,
                additional_headers={"x-correlation-id": current_correlation_id()},
            ) as upstream:
                await websocket.accept()

                async def client_to_upstream() -> None:
                    while True:
                        message = await websocket.receive()
                        if message["type"] == "websocket.disconnect":
                            break
                        if message.get("text") is not None:
                            await upstream.send(message["text"])
                        elif message.get("bytes") is not None:
                            await upstream.send(message["bytes"])

                async def upstream_to_client() -> None:
                    async for message in upstream:
                        if isinstance(message, bytes):
                            await websocket.send_bytes(message)
                        else:
                            await websocket.send_text(message)

                await asyncio.gather(client_to_upstream(), upstream_to_client())
        except HTTPException as exc:
            # HTTPException.detail on auth/runtime failures is now a stable
            # opaque string (see HIGH-1/HIGH-2 hardening) so forwarding it as
            # the close-frame reason no longer leaks upstream text. We still
            # cap at 120 chars to respect the RFC-6455 reason length limit and
            # append the correlation_id so support can cross-reference the
            # server-side log.
            cid = current_correlation_id()
            base_reason = str(exc.detail) if exc.detail else "Authentication required."
            reason = f"{base_reason} cid={cid}" if cid else base_reason
            code = 1008 if exc.status_code in {401, 403, 404} else 1011
            await websocket.close(code=code, reason=reason[:120])
            return
        except WebSocketDisconnect:
            return
        except Exception as exc:
            # HIGH-2 (inspection §4) — NEVER put str(exc) in the WS close-frame
            # reason. Browsers expose CloseEvent.reason to JS and intermediate
            # proxies log it; upstream httpx/websockets exceptions routinely
            # include the 127.0.0.1:<port> sidecar URL which leaks process
            # topology. Replace with a stable code + correlation_id; keep the
            # full structured log server-side for operator correlation.
            cid = current_correlation_id()
            gateway_log(
                logging.WARNING,
                "proxy_runtime_ws_unhandled",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:500],
                correlation_id=cid,
            )
            reason = f"internal error cid={cid}" if cid else "internal error"
            try:
                await websocket.close(code=1011, reason=reason[:120])
            except RuntimeError:
                return
    finally:
        reset_correlation_id(correlation_tokens)


_API_PREFIXES = ("api/", "auth/", "bridge/", "runtime/", "ops/", "team-console/", "healthz", "readyz", "ws/")


@app.get("/{full_path:path}")
async def frontend(full_path: str) -> Response:
    if not FRONTEND_DIST.exists():
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend build not found. Build apps/morpheus-studio before starting the gateway."},
        )

    # Reject unknown API-like paths with 404 instead of silently serving
    # index.html with 200 — prevents the frontend from JSON-parsing the
    # SPA shell and hiding real routing errors.
    if any(full_path.startswith(prefix) for prefix in _API_PREFIXES):
        raise HTTPException(status_code=404, detail="Not found.")

    relative_path = full_path or "index.html"
    target = (FRONTEND_DIST / relative_path).resolve()
    if str(target).startswith(str(FRONTEND_DIST.resolve())) and target.exists() and target.is_file():
        return FileResponse(target)

    index_path = FRONTEND_DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path)

    raise HTTPException(status_code=404, detail="Frontend entrypoint not found.")


if __name__ == "__main__":
    uvicorn.run(
        "web_gateway:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=False,
    )
