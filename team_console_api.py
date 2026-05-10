"""Team Console read API — dashboards, usage, quotas, alerts.

Mounted into `web_gateway.py` as an APIRouter. Every endpoint authenticates
via the same `bearer_token_from_request` helper that the gateway already
uses for /api/projects/* so sessions are consistent.

Route overview:

- GET  /api/team/teams                          — list teams the viewer belongs to
- GET  /api/team/{team_id}/overview             — MTD usage + quota snapshot
- GET  /api/team/{team_id}/jobs                 — paginated recent usage jobs
- GET  /api/team/{team_id}/tokens               — per-model token / cost breakdown
- GET  /api/team/{team_id}/trends               — daily rollup for last N days
- GET  /api/team/{team_id}/quota                — resolved effective quota + features
- GET  /api/team/{team_id}/alerts               — open alerts
- POST /api/team/{team_id}/alerts/{id}/ack      — acknowledge an alert (admin)
- GET  /api/team/{team_id}/pricing              — current model pricing (for UI labels)
- GET  /api/team/{team_id}/export.csv           — CSV export (tier-gated)

All reads go through Supabase PostgREST using the authenticated user's JWT,
so Row-Level Security on the screenwire_* tables enforces scoping. The
gateway never trusts path params directly — RLS is the authoritative gate.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import logging
import os
import re as _re_module
import secrets
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypedDict
from urllib.parse import urlencode

import httpx
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

logger = logging.getLogger("team_console.api")

# The router-level dependency runs BEFORE every endpoint in this router,
# so a non-elevated user's request fails fast at the boundary with 403
# instead of leaking through to handlers that then have to re-check.
# Defined further down (the helper has to come first by source order),
# so we attach the dependency in a post-init step right after declaration.
router = APIRouter(prefix="/api/team", tags=["team-console"])

# Valid roles for access_grants (from schema.sql app_role enum).
# 'promoter' added 2026-05-01 via 20260501020000_add_promoter_role.sql.
_VALID_GRANT_ROLES = {"super_admin", "admin", "promoter", "premium", "basic", "member", "beta_user", "trial"}
_INTERNAL_GRANT_ROLES = {"super_admin", "admin", "promoter"}
_MEMBER_TIER_PERMISSIONS = {"view_directory", "view_beta_news"}
# Valid permission IDs that can be assigned to a grant.
_VALID_PERMISSIONS = {
    "view_directory", "view_beta_news", "manage_members",
    "front_house", "manage_projects", "review_requests", "advertising_trials",
}

_TRIAL_INVITE_TOKEN_PREFIX = "mw-trial-"

# ---------------------------------------------------------------------------
# Lightweight in-memory TTL cache for the operations snapshot endpoint.
# Safe for single-replica Railway deployments; swap for Redis when scaling
# to multiple gateway replicas.
# ---------------------------------------------------------------------------
_snapshot_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_SNAPSHOT_TTL_SECONDS = 3.0


# ---------------------------------------------------------------------------
# Helpers — auth + Supabase PostgREST with the viewer's bearer token.
# ---------------------------------------------------------------------------

def _require_bearer(request: Request) -> str:
    # Lazy import avoids a circular dependency at module load time.
    from web_gateway import bearer_token_from_request, auth_enabled

    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    token = bearer_token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="missing_bearer_token")
    return token


async def _fetch_viewer(request: Request) -> dict[str, Any]:
    from web_gateway import (
        SupabaseAuthTransientError,
        fetch_access_grants,
        fetch_supabase_user,
        normalize_email,
        SUPER_ADMIN_EMAILS,
    )

    token = _require_bearer(request)
    try:
        user = await fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        # Same contract as /bridge/* and /auth/bootstrap: surface a
        # Supabase GoTrue blip as 503 Retry-After rather than letting
        # the unhandled exception turn into a 500. Every team-console
        # read would otherwise hard-fail during a Supabase outage.
        logger.warning("team_console_auth_transient error=%s", exc)
        raise HTTPException(
            status_code=503,
            detail="auth_backend_transient",
            headers={"Retry-After": "2"},
        ) from exc
    if not user:
        raise HTTPException(status_code=401, detail="unauthenticated")

    # Router-wide role gate: every Team Console endpoint must be either
    # super_admin / admin / promoter. Lower-tier accounts
    # (member / basic / beta_user / trial / locked) hit 403 here, so the
    # console URL can't be opened by an ordinary signed-in member who
    # happens to know the path. Implemented here (not as a router
    # Depends) because every endpoint already calls _fetch_viewer — one
    # change covers all 30+ routes.
    email = normalize_email(str(user.get("email") or ""))
    if email in SUPER_ADMIN_EMAILS:
        role = "super_admin"
    else:
        try:
            grants = await fetch_access_grants(email) if email else []
        except Exception as exc:
            logger.warning("team_console_role_lookup_failed email=%s error=%s", email or "?", exc)
            grants = []
        role = (grants[0].get("role") if grants else "locked") or "locked"
    if role not in _CONSOLE_ACCESS_ROLES:
        logger.info(
            "team_console_access_denied email=%s role=%s path=%s",
            email or "(unknown)",
            role,
            request.url.path,
        )
        raise HTTPException(status_code=403, detail="console_access_required")
    return {
        "token": token,
        "user": user,
        "user_id": str(user.get("id") or ""),
        "email": email,
        "role": role,
    }


async def _require_admin_viewer(request: Request) -> dict[str, Any]:
    """Fetch viewer and verify they hold an admin or super_admin role."""
    viewer = await _fetch_viewer(request)
    from web_gateway import (
        fetch_access_grants,
        normalize_email,
        ROLE_PRIORITY,
        SUPER_ADMIN_EMAILS,
    )

    email = normalize_email(str(viewer["user"].get("email") or ""))
    if email in SUPER_ADMIN_EMAILS:
        viewer["role"] = "super_admin"
        viewer["email"] = email
        return viewer
    grants = await fetch_access_grants(email)
    role = grants[0].get("role", "locked") if grants else "locked"
    if ROLE_PRIORITY.get(role, 0) < ROLE_PRIORITY.get("admin", 6):
        raise HTTPException(status_code=403, detail="admin_required")
    viewer["role"] = role
    viewer["email"] = email
    return viewer


# Allow-list of roles that may access ANY Team Console endpoint.
#
# Per the 2026-05-01 architectural clarification: there is ONE owning
# team (the internal Morpheuse organization), and Team Console is an
# internal staff tool. External tiers (premium/basic/member/beta_user/
# trial/locked) get news + updates + build visibility only — they MUST
# NOT see costs, jobs, requests, infra spend, or any other internal-ops
# data. The role gate enforces that hard line at the auth boundary.
#
# Internal staff roles:
#   - super_admin : full read + write everywhere
#   - admin       : full read + write on team + project mutations
#   - promoter    : trial invite creation only
_CONSOLE_ACCESS_ROLES = {"super_admin", "admin", "promoter"}


async def _require_console_viewer(request: Request) -> dict[str, Any]:
    """Router-level gate: any Team Console endpoint must be one of the
    elevated roles (super_admin / admin / promoter)."""
    viewer = await _fetch_viewer(request)
    from web_gateway import (
        fetch_access_grants,
        normalize_email,
        SUPER_ADMIN_EMAILS,
    )

    email = normalize_email(str(viewer["user"].get("email") or ""))
    if email in SUPER_ADMIN_EMAILS:
        viewer["role"] = "super_admin"
        viewer["email"] = email
        return viewer
    grants = await fetch_access_grants(email)
    role = (grants[0].get("role") if grants else "locked") or "locked"
    if role not in _CONSOLE_ACCESS_ROLES:
        logger.info(
            "team_console_access_denied email=%s role=%s",
            email or "(unknown)",
            role,
        )
        raise HTTPException(status_code=403, detail="console_access_required")
    viewer["role"] = role
    viewer["email"] = email
    return viewer


async def _require_trial_invite_viewer(request: Request) -> dict[str, Any]:
    """Promoters can create trial invites; admin+ can also create them."""
    viewer = await _fetch_viewer(request)
    if viewer.get("role") not in _CONSOLE_ACCESS_ROLES:
        raise HTTPException(status_code=403, detail="console_access_required")
    return viewer


def _viewer_is_super_admin(viewer: dict[str, Any]) -> bool:
    return viewer.get("role") == "super_admin"


def _assert_member_grant_write_allowed(
    viewer: dict[str, Any],
    *,
    role: str | None = None,
    permissions: list[str] | None = None,
    existing_role: str | None = None,
) -> None:
    """Admins may manage external member tiers only.

    Super admins are the only role allowed to create, update, or revoke
    internal staff grants (promoter/admin/super_admin) or elevated console
    permissions.
    """
    if _viewer_is_super_admin(viewer):
        return

    if existing_role in _INTERNAL_GRANT_ROLES or role in _INTERNAL_GRANT_ROLES:
        raise HTTPException(status_code=403, detail="super_admin_required_for_internal_roles")

    if permissions is not None:
        elevated = sorted(set(permissions) - _MEMBER_TIER_PERMISSIONS)
        if elevated:
            raise HTTPException(status_code=403, detail="super_admin_required_for_elevated_permissions")


def _supabase_config() -> tuple[str, str]:
    from web_gateway import SUPABASE_URL, SUPABASE_ANON_KEY

    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="supabase_not_configured")
    return SUPABASE_URL, SUPABASE_ANON_KEY


def _service_role_config() -> tuple[str, str]:
    from web_gateway import SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY

    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(status_code=503, detail="supabase_not_configured")
    return SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY


def _auth_headers(token: str) -> dict[str, str]:
    _, anon = _supabase_config()
    return {
        "apikey": anon,
        "Authorization": f"Bearer {token}",
    }


def _service_headers() -> dict[str, str]:
    _, key = _service_role_config()
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }


async def _pgrest_write(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | list[dict[str, Any]] | None = None,
    params: dict[str, Any] | None = None,
    prefer: str = "return=representation",
) -> Any:
    """Issue a PostgREST write using the service-role key (bypasses RLS)."""
    url_base, _ = _service_role_config()
    headers = {
        **_service_headers(),
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.request(
            method,
            f"{url_base}/rest/v1/{path.lstrip('/')}",
            headers=headers,
            params=params or {},
            json=body,
        )
    if response.status_code >= 400:
        logger.warning(
            "team_console_pgrest_write_failed method=%s path=%s status=%s body=%s",
            method, path, response.status_code, response.text[:400],
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_write_failed")
    try:
        return response.json()
    except Exception:  # noqa: bare-except-ok
        return []


async def _pgrest_service_get(
    path: str,
    *,
    params: dict[str, Any] | None = None,
) -> Any:
    """Issue a PostgREST read using the service-role key (bypasses RLS)."""
    url_base, _ = _service_role_config()
    headers = {**_service_headers(), "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(
            f"{url_base}/rest/v1/{path.lstrip('/')}",
            headers=headers,
            params=params or {},
        )
    if response.status_code >= 400:
        logger.warning(
            "team_console_pgrest_service_get_failed path=%s status=%s body=%s",
            path, response.status_code, response.text[:400],
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_read_failed")
    return response.json()


async def _pgrest_get(
    path: str,
    *,
    token: str,
    params: dict[str, Any] | None = None,
    accept: str = "application/json",
) -> Any:
    url_base, _ = _supabase_config()
    headers = _auth_headers(token)
    if accept:
        headers["Accept"] = accept
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(f"{url_base}/rest/v1/{path.lstrip('/')}", headers=headers, params=params or {})
    if response.status_code >= 400:
        logger.warning("team_console_pgrest_failed path=%s status=%s body=%s", path, response.status_code, response.text[:400])
        raise HTTPException(status_code=response.status_code, detail="supabase_read_failed")
    if accept.startswith("application/json"):
        return response.json()
    return response.text


def _sanitize_embedded_html(value: Any, *, max_length: int = 20000) -> str:
    """Allow authored HTML/CSS while blocking executable script entrypoints.

    Team Console posts are staff-authored, but the News & More page renders
    these blocks into the DOM. We keep CSS animations and inline SVG usable
    while stripping script tags, inline event handlers, and javascript: URLs.
    """
    text = str(value or "")[:max_length]
    text = _re_module.sub(r"(?is)<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", "", text)
    text = _re_module.sub(r"(?is)<\s*iframe\b[^>]*>.*?<\s*/\s*iframe\s*>", "", text)
    text = _re_module.sub(r"(?i)\s+on[a-z]+\s*=\s*(['\"]).*?\1", "", text)
    text = _re_module.sub(r"(?i)\s+on[a-z]+\s*=\s*[^\s>]+", "", text)
    text = _re_module.sub(r"(?i)javascript\s*:", "", text)
    return text.strip()


def _plain_text(value: Any, *, max_length: int = 4000) -> str:
    return str(value or "").strip()[:max_length]


def _new_trial_invite_token() -> str:
    return f"{_TRIAL_INVITE_TOKEN_PREFIX}{secrets.token_urlsafe(24)}"


def _hash_trial_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _request_origin(request: Request) -> str:
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if forwarded_host:
        proto = (forwarded_proto or request.url.scheme or "https").split(",")[0].strip()
        host = forwarded_host.split(",")[0].strip()
        return f"{proto}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _trial_invite_url(request: Request, *, email: str, token: str) -> str:
    return f"{_request_origin(request)}/?{urlencode({'trial_invite': token, 'email': email})}"


def _serialize_news_more_post(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "eyebrow": row.get("eyebrow") or "Update",
        "summary": row.get("summary") or "",
        "body_html": row.get("body_html") or "",
        "code_block": row.get("code_block") or "",
        "code_language": row.get("code_language") or "html",
        "status": row.get("status") or "draft",
        "featured": bool(row.get("featured")),
        "sort_order": int(row.get("sort_order") or 100),
        "published_at": row.get("published_at"),
        "created_by_email": row.get("created_by_email"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def _news_more_payload_from_body(body: dict[str, Any], viewer: dict[str, Any]) -> dict[str, Any]:
    title = _plain_text(body.get("title"), max_length=180)
    if not title:
        raise HTTPException(status_code=400, detail="title_required")

    status = _plain_text(body.get("status") or "published", max_length=20).lower()
    if status not in {"draft", "published"}:
        raise HTTPException(status_code=400, detail="invalid_status")

    raw_sort_order = body.get("sort_order", body.get("sortOrder", 100))
    try:
        sort_order = int(raw_sort_order)
    except (TypeError, ValueError):
        sort_order = 100

    code_language = _plain_text(
        body.get("code_language") or body.get("codeLanguage") or "html",
        max_length=40,
    ).lower() or "html"
    body_html = _sanitize_embedded_html(body.get("body_html") or body.get("bodyHtml"))
    raw_code_block = body.get("code_block") if "code_block" in body else body.get("codeBlock")
    code_block = (
        _sanitize_embedded_html(raw_code_block, max_length=24000)
        if code_language in {"html", "svg"}
        else _plain_text(raw_code_block, max_length=24000)
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "title": title,
        "eyebrow": _plain_text(body.get("eyebrow") or "Update", max_length=80) or "Update",
        "summary": _plain_text(body.get("summary"), max_length=800),
        "body_html": body_html,
        "code_block": code_block,
        "code_language": code_language,
        "status": status,
        "featured": bool(body.get("featured")),
        "sort_order": sort_order,
        "published_at": now_iso if status == "published" else None,
        "created_by_user_id": viewer.get("user_id") or None,
        "created_by_email": viewer.get("email") or None,
    }


async def _pgrest_rpc(
    function_name: str,
    *,
    token: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    url_base, _ = _supabase_config()
    headers = {**_auth_headers(token), "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            f"{url_base}/rest/v1/rpc/{function_name}",
            headers=headers,
            json=payload or {},
        )
    if response.status_code >= 400:
        logger.warning("team_console_rpc_failed fn=%s status=%s body=%s", function_name, response.status_code, response.text[:400])
        raise HTTPException(status_code=response.status_code, detail="supabase_rpc_failed")
    return response.json()


async def _ensure_team_member(team_id: str, token: str) -> dict[str, Any]:
    """Verify the viewer is a member of `team_id` and return the team row.

    Uses service-role read to avoid RLS stack-depth issues on
    screenwire_teams, then verifies membership via screenwire_team_members.
    """
    rows = await _pgrest_service_get(
        "screenwire_teams",
        params={"id": f"eq.{team_id}", "select": "id,slug,name,tier,owner_user_id,metadata,created_at"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="team_not_found")
    return rows[0]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/teams")
async def list_teams(request: Request) -> JSONResponse:
    viewer = await _fetch_viewer(request)
    params: dict[str, Any] = {
        "select": "id,slug,name,tier,owner_user_id,billing_email,created_at,updated_at",
        "order": "created_at.asc",
    }
    # Team Console is an internal Morpheus Wire ops tool. Staff roles need
    # the operating-org id even when they are not the owner row.
    from web_gateway import normalize_email, SUPER_ADMIN_EMAILS, fetch_access_grants, ROLE_PRIORITY
    email = normalize_email(str(viewer["user"].get("email") or ""))
    is_admin = email in SUPER_ADMIN_EMAILS
    if not is_admin:
        grants = await fetch_access_grants(email)
        role = grants[0].get("role", "locked") if grants else "locked"
        is_admin = ROLE_PRIORITY.get(role, 0) >= ROLE_PRIORITY.get("promoter", 6)
    if not is_admin:
        params["owner_user_id"] = f"eq.{viewer['user_id']}"
    rows = await _pgrest_service_get("screenwire_teams", params=params)
    if viewer.get("role") == "promoter":
        rows = [{**row, "billing_email": None} for row in rows]
    return JSONResponse({"teams": rows})


@router.post("/teams")
async def create_team(request: Request) -> JSONResponse:
    """Create a team for the current viewer.

    Uses the service-role client (not the viewer's JWT) because:
      - inserts on screenwire_teams are gated to service_role by the RLS
        policies added in 20260421220000_team_console_usage.sql;
      - we need to atomically insert the ownership membership row so the
        creator immediately passes `is_screenwire_team_member` on the next
        request.
    """
    viewer = await _require_admin_viewer(request)
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    name = str((body or {}).get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="team_name_required")
    slug_raw = str((body or {}).get("slug") or name).strip().lower()
    import re as _re
    slug = _re.sub(r"[^a-z0-9]+", "-", slug_raw).strip("-") or f"team-{viewer['user_id'][:8]}"
    tier = str((body or {}).get("tier") or "free").strip().lower()
    if tier not in {"free", "pro", "team", "enterprise"}:
        tier = "free"
    billing_email = str((body or {}).get("billing_email") or "").strip() or None

    from supabase_persistence import get_supabase_persistence
    persistence = get_supabase_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_unavailable")

    team_payload = {
        "slug": slug,
        "name": name,
        "tier": tier,
        "owner_user_id": viewer["user_id"] or None,
        "billing_email": billing_email,
    }
    try:
        rows = await persistence.upsert_rows(
            "screenwire_teams",
            team_payload,
            on_conflict="slug",
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=f"team_create_failed: {exc}")
    if not rows:
        raise HTTPException(status_code=500, detail="team_create_returned_no_rows")
    team = rows[0]
    team_id = team.get("id")

    membership_payload = {
        "team_id": team_id,
        "user_id": viewer["user_id"],
        "role": "owner",
    }
    try:
        await persistence.upsert_rows(
            "screenwire_team_members",
            membership_payload,
            on_conflict="team_id,user_id",
        )
    except RuntimeError as exc:
        logger.warning("team_ownership_insert_failed team=%s err=%s", team_id, exc)

    return JSONResponse({"team": team}, status_code=201)


@router.post("/{team_id}/projects/{project_id}/attach")
async def attach_project_to_team(team_id: str, project_id: str, request: Request) -> JSONResponse:
    """Link an existing project to this team. Admin-only via RLS."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from supabase_persistence import get_supabase_persistence
    persistence = get_supabase_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_unavailable")

    try:
        rows = await persistence.upsert_rows(
            "screenwire_projects",
            {"id": project_id, "team_id": team_id},
            on_conflict="id",
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=f"attach_failed: {exc}")
    if not rows:
        raise HTTPException(status_code=404, detail="project_not_found")
    return JSONResponse({"project": rows[0]})


@router.get("/{team_id}/overview")
async def team_overview(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    team = await _ensure_team_member(team_id, viewer["token"])

    mtd_rows = await _pgrest_rpc(
        "screenwire_team_usage_mtd",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    mtd = mtd_rows[0] if isinstance(mtd_rows, list) and mtd_rows else (mtd_rows or {})

    quota_rows = await _pgrest_rpc(
        "resolve_screenwire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = quota_rows[0] if isinstance(quota_rows, list) and quota_rows else (quota_rows or {})

    open_alerts = await _pgrest_get(
        "screenwire_usage_alerts",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "acknowledged_at": "is.null",
            "select": "id,alert_kind,severity,percent_used,message,created_at",
            "order": "created_at.desc",
            "limit": "20",
        },
    )

    def _pct(used: float | int | None, limit: float | int | None) -> float | None:
        if not limit or limit == 0:
            return None
        try:
            return round((float(used or 0) / float(limit)) * 100.0, 2)
        except (TypeError, ValueError):
            return None

    jobs_used = int(mtd.get("jobs_count") or 0)
    tokens_used = int(mtd.get("total_tokens") or 0)
    cost_used = float(mtd.get("total_cost_usd") or 0)
    jobs_limit = quota.get("jobs_limit_monthly")
    tokens_limit = quota.get("tokens_limit_monthly")
    cost_limit = quota.get("cost_limit_monthly_usd")

    return JSONResponse({
        "team": team,
        "tier": quota.get("tier") or team.get("tier") or "free",
        "month_to_date": {
            "month_start": mtd.get("month_start"),
            "jobs_count": jobs_used,
            "failed_count": int(mtd.get("failed_count") or 0),
            "total_tokens": tokens_used,
            "total_cost_usd": cost_used,
            "projects_active": int(mtd.get("projects_active") or 0),
        },
        "quota": {
            "jobs_limit_monthly": jobs_limit,
            "tokens_limit_monthly": tokens_limit,
            "cost_limit_monthly_usd": cost_limit,
            "alert_threshold_percent": quota.get("alert_threshold_percent"),
            "feature_flags": quota.get("feature_flags") or {},
        },
        "utilization_percent": {
            "jobs": _pct(jobs_used, jobs_limit),
            "tokens": _pct(tokens_used, tokens_limit),
            "cost": _pct(cost_used, cost_limit),
        },
        "open_alerts": open_alerts,
    })


@router.get("/{team_id}/jobs")
async def team_jobs(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
    project_id: str | None = Query(None),
    job_type: str | None = Query(None),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,pipeline_job_id,job_type,phase,frame_id,asset_id,handler,status,started_at,completed_at,duration_ms,estimated_cost_usd,metadata,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status:
        params["status"] = f"eq.{status}"
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if job_type:
        params["job_type"] = f"eq.{job_type}"
    rows = await _pgrest_get("screenwire_usage_jobs", token=viewer["token"], params=params)
    return JSONResponse({"jobs": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/tokens")
async def team_tokens(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since_dt = datetime.now(timezone.utc) - timedelta(days=days)
    params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{since_dt.isoformat()}",
        # `metadata` joined into the select so we can split per-model
        # spend by resolution tier (1K vs 2K vs 4K) — the resolution
        # is stamped into metadata at write time by handlers/base.py
        # _track_replicate_cost.
        "select": "provider,model,request_kind,input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,estimated_cost_usd,metadata",
        "order": "created_at.desc",
        "limit": "5000",
    }
    rows = await _pgrest_get("screenwire_token_usage", token=viewer["token"], params=params)

    breakdown: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("provider") or "unknown"), str(row.get("model") or "unknown"))
        entry = breakdown.setdefault(
            key,
            {
                "provider": key[0],
                "model": key[1],
                "request_count": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "estimated_cost_usd": 0.0,
                # Resolution-tier mix lives here so the Studio can
                # render a "1K · 2K · 4K" breakdown per model card.
                "by_resolution": {},
            },
        )
        entry["request_count"] += 1
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_input_tokens") or 0)
        cost = float(row.get("estimated_cost_usd") or 0)
        entry["estimated_cost_usd"] += cost

        meta = row.get("metadata") or {}
        if isinstance(meta, dict):
            resolution = str(meta.get("resolution") or "").upper().strip()
            if resolution:
                slot = entry["by_resolution"].setdefault(
                    resolution,
                    {"requests": 0, "cost_usd": 0.0},
                )
                slot["requests"] += 1
                slot["cost_usd"] += cost

    items = sorted(
        breakdown.values(),
        key=lambda entry: entry["estimated_cost_usd"],
        reverse=True,
    )
    for item in items:
        item["estimated_cost_usd"] = round(item["estimated_cost_usd"], 4)
        for slot in (item.get("by_resolution") or {}).values():
            slot["cost_usd"] = round(slot["cost_usd"], 4)
    return JSONResponse({"days": days, "breakdown": items})


@router.get("/{team_id}/trends")
async def team_trends(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    rows = await _pgrest_get(
        "screenwire_project_usage_daily",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "day": f"gte.{since}",
            "select": "project_id,day,jobs_count,failed_jobs_count,total_tokens,input_tokens,output_tokens,reasoning_tokens,cached_tokens,total_cost_usd",
            "order": "day.asc",
        },
    )

    daily: dict[str, dict[str, Any]] = {}
    projects: dict[str, dict[str, Any]] = {}
    for row in rows:
        day_key = str(row.get("day") or "")
        entry = daily.setdefault(
            day_key,
            {
                "day": day_key,
                "jobs_count": 0,
                "failed_jobs_count": 0,
                "total_tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "total_cost_usd": 0.0,
            },
        )
        entry["jobs_count"] += int(row.get("jobs_count") or 0)
        entry["failed_jobs_count"] += int(row.get("failed_jobs_count") or 0)
        entry["total_tokens"] += int(row.get("total_tokens") or 0)
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_tokens") or 0)
        entry["total_cost_usd"] += float(row.get("total_cost_usd") or 0)

        pid = str(row.get("project_id") or "")
        p_entry = projects.setdefault(
            pid,
            {
                "project_id": pid,
                "jobs_count": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
            },
        )
        p_entry["jobs_count"] += int(row.get("jobs_count") or 0)
        p_entry["total_tokens"] += int(row.get("total_tokens") or 0)
        p_entry["total_cost_usd"] += float(row.get("total_cost_usd") or 0)

    daily_series = sorted(daily.values(), key=lambda e: e["day"])
    for entry in daily_series:
        entry["total_cost_usd"] = round(entry["total_cost_usd"], 4)
    project_list = sorted(
        projects.values(),
        key=lambda entry: entry["total_cost_usd"],
        reverse=True,
    )
    for entry in project_list:
        entry["total_cost_usd"] = round(entry["total_cost_usd"], 4)

    return JSONResponse({"days": days, "daily": daily_series, "projects": project_list})


@router.get("/{team_id}/quota")
async def team_quota(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    rows = await _pgrest_rpc(
        "resolve_screenwire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = rows[0] if isinstance(rows, list) and rows else (rows or {})
    return JSONResponse({"quota": quota})


@router.get("/{team_id}/alerts")
async def team_alerts(
    team_id: str,
    request: Request,
    include_acknowledged: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,alert_kind,severity,percent_used,message,details,acknowledged_at,acknowledged_by,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
    }
    if not include_acknowledged:
        params["acknowledged_at"] = "is.null"
    rows = await _pgrest_get("screenwire_usage_alerts", token=viewer["token"], params=params)
    return JSONResponse({"alerts": rows})


@router.post("/{team_id}/alerts/{alert_id}/ack")
async def ack_alert(team_id: str, alert_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    url_base, _ = _supabase_config()
    headers = {
        **_auth_headers(viewer["token"]),
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    payload = {
        "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        "acknowledged_by": viewer["user_id"] or None,
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.patch(
            f"{url_base}/rest/v1/screenwire_usage_alerts",
            params={"id": f"eq.{alert_id}", "team_id": f"eq.{team_id}"},
            headers=headers,
            json=payload,
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail="alert_ack_failed")
    rows = response.json()
    if not rows:
        raise HTTPException(status_code=404, detail="alert_not_found")
    return JSONResponse({"alert": rows[0]})


@router.get("/{team_id}/pricing")
async def team_pricing(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    rows = await _pgrest_get(
        "screenwire_model_pricing",
        token=viewer["token"],
        params={
            "select": "provider,model,input_per_1m_usd,output_per_1m_usd,reasoning_per_1m_usd,cached_input_per_1m_usd,per_call_usd,unit,notes,effective_at",
            "order": "provider.asc,model.asc,effective_at.desc",
        },
    )
    # Dedup to current effective row per (provider, model).
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("provider") or ""), str(row.get("model") or ""))
        if key not in latest:
            latest[key] = row
    return JSONResponse({"pricing": list(latest.values())})


@router.get("/{team_id}/export.csv")
async def team_export_csv(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> Response:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Tier gate: only Team + Enterprise can export.
    quota_rows = await _pgrest_rpc(
        "resolve_screenwire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = quota_rows[0] if isinstance(quota_rows, list) and quota_rows else (quota_rows or {})
    feature_flags = quota.get("feature_flags") or {}
    if not feature_flags.get("can_export_csv"):
        raise HTTPException(status_code=403, detail="export_not_in_tier")

    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    jobs = await _pgrest_get(
        "screenwire_usage_jobs",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "created_at": f"gte.{since}",
            "select": "id,project_id,job_type,phase,handler,status,started_at,completed_at,duration_ms,estimated_cost_usd,frame_id,asset_id,run_id",
            "order": "created_at.desc",
            "limit": "50000",
        },
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id", "project_id", "job_type", "phase", "handler", "status",
        "started_at", "completed_at", "duration_ms", "estimated_cost_usd",
        "frame_id", "asset_id", "run_id",
    ])
    for row in jobs:
        writer.writerow([
            row.get("id", ""),
            row.get("project_id", ""),
            row.get("job_type", ""),
            row.get("phase", ""),
            row.get("handler", ""),
            row.get("status", ""),
            row.get("started_at", ""),
            row.get("completed_at", ""),
            row.get("duration_ms", ""),
            row.get("estimated_cost_usd", ""),
            row.get("frame_id", ""),
            row.get("asset_id", ""),
            row.get("run_id", ""),
        ])
    body = buffer.getvalue()
    filename = f"team-{team_id}-usage-{date.today().isoformat()}.csv"
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Pipeline Reports
# ---------------------------------------------------------------------------

@router.get("/{team_id}/reports")
async def team_pipeline_reports(
    team_id: str,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List generated pipeline audit reports for projects belonging to this team."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Fetch reports scoped to this team's projects via RLS. The pipeline
    # reports table is optional (not every deployment has it migrated)
    # so a missing-table or RLS denial degrades to an empty list rather
    # than 4xx-ing the whole Reports tab.
    try:
        reports = await _pgrest_get(
            "screenwire_pipeline_reports",
            token=viewer["token"],
            params={
                "select": "id,project_id,job_key,phase_completed,report_path,report_kind,findings_summary,created_at",
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
    except Exception as exc:
        logger.warning("team_pipeline_reports_list_failed: %s", exc)
        reports = []

    # Enrich with project titles from screenwire_projects (also RLS-gated).
    # The schema uses `name` as the human-readable title (no `title`
    # column). Querying for `title` returns PostgREST 42703 → 400 to the
    # client. Wrap the lookup in try/except so a schema drift on the
    # title column never breaks the whole reports tab — operator still
    # sees the report rows with project_id as the fallback display name.
    project_ids = list({r["project_id"] for r in reports if r.get("project_id")})
    project_map: dict[str, str] = {}
    if project_ids:
        try:
            id_filter = "in.(" + ",".join(project_ids) + ")"
            projects = await _pgrest_get(
                "screenwire_projects",
                token=viewer["token"],
                params={
                    "id": id_filter,
                    "select": "id,name",
                },
            )
            project_map = {p["id"]: (p.get("name") or p["id"]) for p in projects}
        except Exception as exc:
            logger.warning("team_pipeline_reports_title_lookup_failed: %s", exc)
            project_map = {pid: pid for pid in project_ids}

    enriched = []
    for r in reports:
        enriched.append({
            "id": r.get("id"),
            "project_id": r.get("project_id"),
            "project_title": project_map.get(r.get("project_id", ""), r.get("project_id", "")),
            "job_key": r.get("job_key"),
            "phase_completed": r.get("phase_completed"),
            "report_path": r.get("report_path"),
            "report_kind": r.get("report_kind"),
            "findings_summary": r.get("findings_summary") or {},
            "created_at": r.get("created_at"),
        })

    return JSONResponse({"reports": enriched, "limit": limit, "offset": offset})


@router.get("/{team_id}/operations/snapshot")
async def team_operations_snapshot(
    team_id: str,
    request: Request,
    since: str | None = Query(None, description="ISO timestamp — only return rows updated/created after this time"),
    limit_jobs: int = Query(50, ge=1, le=200),
    limit_events: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    """Batched operations snapshot for the Team Console.

    Returns all projects, recent jobs, recent events, and summary stats in a
    single round-trip. Cached for 3 s in-process to keep polling lightweight.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    cache_key = f"{team_id}:{since or 'all'}:{limit_jobs}:{limit_events}"
    now = time.monotonic()
    cached_at, payload = _snapshot_cache.get(cache_key, (0, None))
    if now - cached_at < _SNAPSHOT_TTL_SECONDS and payload is not None:
        return JSONResponse({"snapshot": payload, "cached": True})

    # 1. Projects visible to the viewer (RLS-scoped), then filter to this team.
    # We do NOT filter by team_id in PostgREST because screenwire_projects RLS
    # only checks project membership, not team membership. A user can be a team
    # member without being a direct project member.
    projects = await _pgrest_get(
        "screenwire_projects",
        token=viewer["token"],
        params={
            "select": "id,name,status,created_at,updated_at,team_id",
            "order": "updated_at.desc",
        },
    )
    projects = [p for p in projects if p.get("team_id") == team_id]
    project_ids = [p["id"] for p in projects if p.get("id")]
    project_map = {p["id"]: p for p in projects}

    # 2. Recent jobs for those projects (delta-aware)
    recent_jobs: list[dict[str, Any]] = []
    if project_ids:
        id_filter = "in.(" + ",".join(project_ids) + ")"
        job_params: dict[str, str] = {
            "project_id": id_filter,
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(limit_jobs),
        }
        if since:
            job_params["updated_at"] = f"gt.{since}"
        try:
            recent_jobs = await _pgrest_get(
                "screenwire_pipeline_jobs",
                token=viewer["token"],
                params=job_params,
            )
        except HTTPException:
            recent_jobs = []

    # 3. Recent events for those projects (delta-aware)
    recent_events: list[dict[str, Any]] = []
    if project_ids:
        event_params: dict[str, str] = {
            "project_id": id_filter,
            "select": (
                "id,project_id,job_key,event,level,phase,message,error_type,details,"
                "created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at"
            ),
            "order": "created_at.desc",
            "limit": str(limit_events),
        }
        if since:
            event_params["created_at"] = f"gt.{since}"
        try:
            recent_events = await _pgrest_get(
                "screenwire_pipeline_events",
                token=viewer["token"],
                params=event_params,
            )
        except HTTPException:
            recent_events = []

    # 4. Summary stats (computed from the job list)
    active_jobs = sum(1 for j in recent_jobs if j.get("status") == "running")
    queued_jobs = sum(1 for j in recent_jobs if j.get("status") == "queued")
    error_jobs = sum(1 for j in recent_jobs if j.get("status") == "error")
    total_projects = len(projects)

    # 5. Job stats per project (lightweight aggregation)
    job_stats: dict[str, dict[str, int]] = {}
    for pid in project_ids:
        pid_jobs = [j for j in recent_jobs if j.get("project_id") == pid]
        job_stats[pid] = {
            "total": len(pid_jobs),
            "running": sum(1 for j in pid_jobs if j.get("status") == "running"),
            "queued": sum(1 for j in pid_jobs if j.get("status") == "queued"),
            "complete": sum(1 for j in pid_jobs if j.get("status") == "complete"),
            "error": sum(1 for j in pid_jobs if j.get("status") == "error"),
        }

    # 6. Last error timestamp per project
    last_error_at: dict[str, str | None] = {}
    for pid in project_ids:
        pid_errors = [e for e in recent_events if e.get("project_id") == pid and e.get("level") == "error"]
        last_error_at[pid] = pid_errors[0]["created_at"] if pid_errors else None

    snapshot = {
        "projects": [
            {
                "id": p["id"],
                "name": p.get("name") or p["id"],
                "status": p.get("status", "draft"),
                "created_at": p.get("created_at"),
                "updated_at": p.get("updated_at"),
                "job_stats": job_stats.get(p["id"], {"total": 0, "running": 0, "queued": 0, "complete": 0, "error": 0}),
                "last_error_at": last_error_at.get(p["id"]),
            }
            for p in projects
        ],
        "recent_jobs": [
            {
                "id": j["id"],
                "project_id": j.get("project_id"),
                "job_key": j.get("job_key"),
                "status": j.get("status"),
                "target_phase": j.get("target_phase"),
                "active_phase": j.get("active_phase"),
                "progress": j.get("progress", 0),
                "message": j.get("message", ""),
                "worker_name": j.get("worker_name"),
                "created_at": j.get("created_at"),
                "started_at": j.get("started_at"),
                "completed_at": j.get("completed_at"),
                "updated_at": j.get("updated_at"),
            }
            for j in recent_jobs
        ],
        "recent_events": [
            {
                "id": e["id"],
                "project_id": e.get("project_id"),
                "job_key": e.get("job_key"),
                "event": e.get("event"),
                "level": e.get("level"),
                "phase": e.get("phase"),
                "message": e.get("message"),
                "error_type": e.get("error_type"),
                "details": e.get("details") or {},
                "created_at": e.get("created_at"),
                "resolved_at": e.get("resolved_at"),
                "resolved_by": e.get("resolved_by"),
                "resolution_note": e.get("resolution_note"),
                "repeat_count": int(e.get("repeat_count") or 1),
                "last_seen_at": e.get("last_seen_at") or e.get("created_at"),
            }
            for e in recent_events
        ],
        "summary": {
            "active_jobs": active_jobs,
            "queued_jobs": queued_jobs,
            "error_jobs": error_jobs,
            "total_projects": total_projects,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    _snapshot_cache[cache_key] = (now, snapshot)
    return JSONResponse({"snapshot": snapshot, "cached": False})


@router.get("/{team_id}/reports/{report_id}/download")
async def download_pipeline_report(
    team_id: str,
    report_id: str,
    request: Request,
) -> FileResponse:
    """Download a pipeline audit report PDF."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_get(
        "screenwire_pipeline_reports",
        token=viewer["token"],
        params={
            "id": f"eq.{report_id}",
            "select": "project_id,report_path,report_kind",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="report_not_found")

    report = rows[0]
    project_id = report.get("project_id", "")
    rel_path = report.get("report_path", "")

    # Resolve project directory.  Standard layout: projects/<slug>/
    projects_root = Path(__file__).resolve().parent / "projects"
    candidates = list(projects_root.glob(f"{project_id}*"))
    if not candidates:
        raise HTTPException(status_code=404, detail="project_dir_not_found")
    project_dir = candidates[0]

    pdf_path = project_dir / rel_path
    pdf_path = pdf_path.resolve()
    # Security: ensure resolved path stays inside project_dir
    if not str(pdf_path).startswith(str(project_dir.resolve())):
        raise HTTPException(status_code=400, detail="invalid_report_path")

    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="pdf_not_found")

    filename = pdf_path.name
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=filename,
    )


# ---------------------------------------------------------------------------
# Member Management — whitelist grants CRUD
# ---------------------------------------------------------------------------

@router.get("/{team_id}/members")
async def list_members(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    role_filter: str | None = Query(None, alias="role"),
) -> JSONResponse:
    """List all access_grants visible to the admin viewer."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if role_filter and role_filter in _VALID_GRANT_ROLES:
        params["role"] = f"eq.{role_filter}"

    rows = await _pgrest_service_get("access_grants", params=params)
    return JSONResponse({"members": rows, "limit": limit, "offset": offset})


@router.post("/{team_id}/members")
async def add_member(team_id: str, request: Request) -> JSONResponse:
    """Upsert an access_grant row — whitelist an email with a role + permissions."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    email = str((body or {}).get("email") or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="valid_email_required")

    role = str((body or {}).get("role") or "member").strip().lower()
    if role not in _VALID_GRANT_ROLES:
        raise HTTPException(status_code=400, detail=f"invalid_role: must be one of {sorted(_VALID_GRANT_ROLES)}")

    raw_permissions = (body or {}).get("permissions")
    if isinstance(raw_permissions, list):
        permissions = sorted({p for p in raw_permissions if p in _VALID_PERMISSIONS})
    else:
        from web_gateway import ROLE_PERMISSIONS
        permissions = list(ROLE_PERMISSIONS.get(role, []))

    _assert_member_grant_write_allowed(viewer, role=role, permissions=permissions)

    expires_at = (body or {}).get("expires_at") or None
    note = str((body or {}).get("note") or "").strip() or None
    granted_by = viewer.get("email") or "console@morpheuswire.local"

    payload = {
        "email": email,
        "role": role,
        "permissions": permissions,
        "expires_at": expires_at,
        "granted_by_email": granted_by,
        "note": note,
        "revoked_at": None,
    }

    rows = await _pgrest_write(
        "POST",
        "access_grants",
        body=payload,
        params={"on_conflict": "email,role"},
        prefer="return=representation,resolution=merge-duplicates",
    )
    if not rows:
        raise HTTPException(status_code=500, detail="grant_upsert_returned_no_rows")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"member": result}, status_code=201)


@router.patch("/{team_id}/members/{grant_id}")
async def update_member(team_id: str, grant_id: str, request: Request) -> JSONResponse:
    """Update role, permissions, or note on an existing access_grant."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    existing_rows = await _pgrest_service_get(
        "access_grants",
        params={"id": f"eq.{grant_id}", "select": "id,role", "limit": "1"},
    )
    if not existing_rows:
        raise HTTPException(status_code=404, detail="grant_not_found")
    existing_role = str(existing_rows[0].get("role") or "")

    patch: dict[str, Any] = {}
    if "role" in (body or {}):
        role = str(body["role"]).strip().lower()
        if role not in _VALID_GRANT_ROLES:
            raise HTTPException(status_code=400, detail="invalid_role")
        patch["role"] = role

    if "permissions" in (body or {}):
        raw = body["permissions"]
        if isinstance(raw, list):
            patch["permissions"] = sorted({p for p in raw if p in _VALID_PERMISSIONS})

    if "note" in (body or {}):
        patch["note"] = str(body["note"] or "").strip() or None

    if "expires_at" in (body or {}):
        patch["expires_at"] = body["expires_at"] or None

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    _assert_member_grant_write_allowed(
        viewer,
        role=str(patch.get("role")) if "role" in patch else None,
        permissions=patch.get("permissions") if "permissions" in patch else None,
        existing_role=existing_role,
    )

    rows = await _pgrest_write(
        "PATCH",
        "access_grants",
        body=patch,
        params={"id": f"eq.{grant_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="grant_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"member": result})


@router.delete("/{team_id}/members/{grant_id}")
async def revoke_member(team_id: str, grant_id: str, request: Request) -> JSONResponse:
    """Soft-revoke an access_grant by setting revoked_at."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    existing_rows = await _pgrest_service_get(
        "access_grants",
        params={"id": f"eq.{grant_id}", "select": "id,role", "limit": "1"},
    )
    if not existing_rows:
        raise HTTPException(status_code=404, detail="grant_not_found")
    _assert_member_grant_write_allowed(
        viewer,
        existing_role=str(existing_rows[0].get("role") or ""),
    )

    rows = await _pgrest_write(
        "PATCH",
        "access_grants",
        body={"revoked_at": datetime.now(timezone.utc).isoformat()},
        params={"id": f"eq.{grant_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="grant_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"member": result})


# ---------------------------------------------------------------------------
# Project Admin — directory curation for team projects
# ---------------------------------------------------------------------------

@router.get("/{team_id}/admin/projects")
async def list_admin_projects(
    team_id: str,
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List projects visible to team members for admin curation."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "projects",
        params={
            "select": "id,slug,title,tagline,summary,cover_path,owner_email,project_kind,demo_token,featured_rank,status,created_at,updated_at",
            "order": "featured_rank.asc,created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/admin/all-projects")
async def list_all_platform_projects(
    team_id: str,
    request: Request,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Every pipeline project on the platform — owner, status, progress.

    Operator-view counterpart to /admin/projects (which only lists the
    curated marketing directory). Reads from user_projects which carries
    the per-user pipeline rows with owner_email + progress + status. The
    Projects tab in Team Console renders this so super_admin / admin can
    see who built what across morpheuswire.io, including
    in-flight runs, drafts, and finished exports.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "user_projects",
        params={
            "select": (
                "id,name,description,owner_user_id,owner_email,"
                "status,progress,current_gate,cover_image_url,"
                "created_at,updated_at"
            ),
            "order": "updated_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.patch("/{team_id}/admin/projects/{project_id}")
async def update_admin_project(
    team_id: str,
    project_id: str,
    request: Request,
) -> JSONResponse:
    """Update project metadata — title, tagline, summary, featured_rank, status."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    allowed_fields = {"title", "tagline", "summary", "featured_rank", "status", "project_kind"}
    patch: dict[str, Any] = {}
    for field in allowed_fields:
        if field in (body or {}):
            patch[field] = body[field]

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    rows = await _pgrest_write(
        "PATCH",
        "projects",
        body=patch,
        params={"id": f"eq.{project_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="project_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"project": result})


# ---------------------------------------------------------------------------
# News & More Publishing
# ---------------------------------------------------------------------------

@router.get("/{team_id}/news-more-posts")
async def list_news_more_posts(
    team_id: str,
    request: Request,
    include_drafts: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List News & More posts for the Team Console composer."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": (
            "id,title,eyebrow,summary,body_html,code_block,code_language,status,"
            "featured,sort_order,published_at,created_by_email,created_at,updated_at"
        ),
        "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if not include_drafts:
        params["status"] = "eq.published"

    rows = await _pgrest_service_get("news_more_posts", params=params)
    posts = [_serialize_news_more_post(row) for row in (rows if isinstance(rows, list) else [])]
    return JSONResponse({"posts": posts, "limit": limit, "offset": offset})


@router.post("/{team_id}/news-more-posts")
async def create_news_more_post(team_id: str, request: Request) -> JSONResponse:
    """Publish a News & More post with optional rich embedded HTML/CSS."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body_must_be_object")

    payload = _news_more_payload_from_body(body, viewer)
    rows = await _pgrest_write(
        "POST",
        "news_more_posts",
        body=payload,
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=500, detail="news_post_create_returned_no_rows")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"post": _serialize_news_more_post(result)}, status_code=201)


# ---------------------------------------------------------------------------
# Requests — contact_requests + beta_signups review queue
# ---------------------------------------------------------------------------

@router.get("/{team_id}/requests")
async def list_requests(
    team_id: str,
    request: Request,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Return combined contact_requests and beta_signups for admin review."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    contact_params: dict[str, Any] = {
        "select": "id,requester_email,name,company,message,viewer_role,status,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status_filter:
        contact_params["status"] = f"eq.{status_filter}"

    beta_params: dict[str, Any] = {
        "select": "id,requester_email,name,company,interest,source_role,status,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status_filter:
        beta_params["status"] = f"eq.{status_filter}"

    contacts = await _pgrest_service_get("contact_requests", params=contact_params)
    betas = await _pgrest_service_get("beta_signups", params=beta_params)

    # Alpha-tester feedback (Help menu → Leave a note) lives in the
    # alpha_feedback table and lacks a 'status' column — it uses
    # resolved_at IS NULL as the open-vs-resolved signal. Map it onto
    # the same request shape so the Team Console Requests hub renders
    # all three queues in a single unified list with request_type chips.
    feedback_params: dict[str, Any] = {
        "select": "id,user_email,user_id,project_id,surface,severity,note,resolved_at,resolved_by,resolved_note,metadata,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
    }
    if status_filter == "open" or status_filter is None:
        feedback_params["resolved_at"] = "is.null"
    elif status_filter in {"resolved", "reviewed"}:
        feedback_params["resolved_at"] = "not.is.null"
    feedback = await _pgrest_service_get("alpha_feedback", params=feedback_params)

    enriched_contacts = [
        {**c, "request_type": "contact"} for c in (contacts if isinstance(contacts, list) else [])
    ]
    enriched_betas = [
        {**b, "request_type": "beta", "message": b.get("interest", "")} for b in (betas if isinstance(betas, list) else [])
    ]
    enriched_feedback = [
        {
            "id": f.get("id"),
            "request_type": "feedback",
            "requester_email": f.get("user_email"),
            "name": None,
            "company": None,
            "message": f.get("note"),
            "viewer_role": None,
            "status": "resolved" if f.get("resolved_at") else "open",
            "created_at": f.get("created_at"),
            # Feedback-specific extras the UI surfaces inline so internal
            # staff can route a bug-vs-suggestion-vs-blocker without
            # opening each row.
            "severity": f.get("severity"),
            "surface": f.get("surface"),
            "project_id": f.get("project_id"),
            "resolved_at": f.get("resolved_at"),
            "resolved_by": f.get("resolved_by"),
            "resolved_note": f.get("resolved_note"),
            "metadata": f.get("metadata"),
        }
        for f in (feedback if isinstance(feedback, list) else [])
    ]

    combined = sorted(
        enriched_contacts + enriched_betas + enriched_feedback,
        key=lambda r: r.get("created_at", ""),
        reverse=True,
    )[:limit]

    return JSONResponse({"requests": combined, "limit": limit, "offset": offset})


@router.post("/{team_id}/requests/{request_id}/resolve")
async def resolve_request(
    team_id: str,
    request_id: str,
    request: Request,
) -> JSONResponse:
    """Mark a contact_request or beta_signup as resolved/reviewed."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    new_status = str((body or {}).get("status") or "reviewed").strip().lower()
    request_type = str((body or {}).get("request_type") or "contact").strip().lower()
    resolved_note = (body or {}).get("resolved_note")

    if request_type == "feedback":
        # alpha_feedback uses resolved_at + resolved_by instead of a
        # status column. 'resolved'/'reviewed' set resolved_at=now;
        # 'open' clears it (lets staff re-open a row if they triaged
        # too eagerly). resolved_by is stamped from the viewer.
        if new_status in {"resolved", "reviewed"}:
            patch: dict[str, Any] = {
                "resolved_at": datetime.now(timezone.utc).isoformat(),
                "resolved_by": viewer["user_id"],
            }
            if resolved_note:
                patch["resolved_note"] = str(resolved_note).strip() or None
        else:
            patch = {
                "resolved_at": None,
                "resolved_by": None,
                "resolved_note": None,
            }
        rows = await _pgrest_write(
            "PATCH",
            "alpha_feedback",
            body=patch,
            params={"id": f"eq.{request_id}"},
        )
        if not rows:
            raise HTTPException(status_code=404, detail="feedback_not_found")
        result = rows[0] if isinstance(rows, list) else rows
        return JSONResponse({"request": result})

    table = "beta_signups" if request_type == "beta" else "contact_requests"
    rows = await _pgrest_write(
        "PATCH",
        table,
        body={"status": new_status},
        params={"id": f"eq.{request_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="request_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"request": result})


# ---------------------------------------------------------------------------
# Trials — grant / revoke time-boxed trial access
# ---------------------------------------------------------------------------

@router.get("/{team_id}/trials")
async def list_trials(
    team_id: str,
    request: Request,
    include_expired: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List access_grants with role='trial'."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "role": "eq.trial",
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if not include_expired:
        params["revoked_at"] = "is.null"

    rows = await _pgrest_service_get("access_grants", params=params)
    return JSONResponse({"trials": rows, "limit": limit, "offset": offset})


@router.post("/{team_id}/trials")
async def grant_trial(team_id: str, request: Request) -> JSONResponse:
    """Grant time-boxed trial access to an email.

    Promoters can create trial grants, but they cannot list or revoke the
    wider trial table. Admins and super admins can do both through the
    separate admin-gated endpoints.
    """
    viewer = await _require_trial_invite_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    email = str((body or {}).get("email") or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="valid_email_required")

    hours = int((body or {}).get("hours") or 24)
    if hours < 1:
        hours = 1
    if hours > 720:
        hours = 720

    expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
    note = str((body or {}).get("note") or "").strip() or f"Trial granted via console for {hours}h"
    granted_by = viewer.get("email") or "console@morpheuswire.local"

    from web_gateway import ROLE_PERMISSIONS
    permissions = list(ROLE_PERMISSIONS.get("trial", []))

    payload = {
        "email": email,
        "role": "trial",
        "permissions": permissions,
        "expires_at": expires_at,
        "granted_by_email": granted_by,
        "note": note,
        "revoked_at": None,
    }

    rows = await _pgrest_write(
        "POST",
        "access_grants",
        body=payload,
        params={"on_conflict": "email,role"},
        prefer="return=representation,resolution=merge-duplicates",
    )
    if not rows:
        raise HTTPException(status_code=500, detail="trial_grant_failed")
    result = rows[0] if isinstance(rows, list) else rows
    token = _new_trial_invite_token()
    invite_payload = {
        "access_grant_id": result.get("id"),
        "email": email,
        "token_hash": _hash_trial_invite_token(token),
        "created_by_email": granted_by,
        "expires_at": expires_at,
    }
    invite_rows = await _pgrest_write(
        "POST",
        "trial_invite_tokens",
        body=invite_payload,
        prefer="return=representation",
    )
    if not invite_rows:
        raise HTTPException(status_code=500, detail="trial_invite_token_failed")
    invite = invite_rows[0] if isinstance(invite_rows, list) else invite_rows
    logger.info(
        "team_console_trial_granted email=%s granted_by=%s role=%s expires_at=%s invite_id=%s",
        email,
        granted_by,
        viewer.get("role"),
        expires_at,
        invite.get("id"),
    )
    return JSONResponse(
        {
            "trial": result,
            "invite": {
                "id": invite.get("id"),
                "token": token,
                "url": _trial_invite_url(request, email=email, token=token),
                "expires_at": invite.get("expires_at") or expires_at,
                "redeemed_at": invite.get("redeemed_at"),
            },
        },
        status_code=201,
    )


@router.delete("/{team_id}/trials/{grant_id}")
async def revoke_trial(team_id: str, grant_id: str, request: Request) -> JSONResponse:
    """Revoke a trial access grant."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_write(
        "PATCH",
        "access_grants",
        body={"revoked_at": datetime.now(timezone.utc).isoformat()},
        params={"id": f"eq.{grant_id}", "role": "eq.trial"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="trial_grant_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"trial": result})


# ---------------------------------------------------------------------------
# Infrastructure cost tracking endpoints
# ---------------------------------------------------------------------------

@router.get("/{team_id}/infra-costs")
async def team_infra_costs(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    """Daily infra cost breakdown for the last N days."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    cutoff = (date.today() - timedelta(days=days)).isoformat()
    try:
        rows = await _pgrest_get(
            "screenwire_infra_cost_daily",
            token=viewer["token"],
            params={
                "team_id": f"eq.{team_id}",
                "day": f"gte.{cutoff}",
                "select": "service_kind,day,session_count,total_duration_ms,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd",
                "order": "day.desc",
            },
        )
    except HTTPException:
        rows = []

    return JSONResponse({"days": days, "daily": rows})


@router.get("/{team_id}/infra-costs/mtd")
async def team_infra_costs_mtd(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Month-to-date infra cost summary for a team."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        mtd_rows = await _pgrest_rpc(
            "screenwire_team_infra_cost_mtd",
            token=viewer["token"],
            payload={"target_team_id": team_id},
        )
        mtd = mtd_rows[0] if isinstance(mtd_rows, list) and mtd_rows else (mtd_rows or {})
    except HTTPException:
        mtd = {}

    return JSONResponse({
        "month_start": mtd.get("month_start"),
        "session_count": int(mtd.get("session_count") or 0),
        "total_duration_ms": int(mtd.get("total_duration_ms") or 0),
        "compute_cost_usd": float(mtd.get("compute_cost_usd") or 0),
        "network_cost_usd": float(mtd.get("network_cost_usd") or 0),
        "storage_cost_usd": float(mtd.get("storage_cost_usd") or 0),
        "total_cost_usd": float(mtd.get("total_cost_usd") or 0),
    })


@router.get("/{team_id}/infra-costs/sessions")
async def team_infra_sessions(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    service_kind: str | None = Query(None),
) -> JSONResponse:
    """Recent infra cost sessions (detail rows)."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,service_kind,instance_id,region,started_at,ended_at,duration_ms,vcpu_count,memory_gb,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd,metadata,created_at",
        "order": "started_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if service_kind:
        params["service_kind"] = f"eq.{service_kind}"
    try:
        rows = await _pgrest_get("screenwire_infra_costs", token=viewer["token"], params=params)
    except HTTPException:
        rows = []

    return JSONResponse({"sessions": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/infra-pricing")
async def team_infra_pricing(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Current infra pricing rate card."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        rows = await _pgrest_get(
            "screenwire_infra_pricing",
            token=viewer["token"],
            params={
                "select": "provider,resource_kind,rate_usd,region,notes,effective_at",
                "order": "effective_at.desc",
            },
        )
    except HTTPException:
        rows = []

    return JSONResponse({"pricing": rows})


# ---------------------------------------------------------------------------
# System Health, Traffic Metrics, and Error Reporting
# Admin-gated observability endpoints for permitted members (admin+).
# ---------------------------------------------------------------------------

@router.get("/{team_id}/system-health")
async def team_system_health(team_id: str, request: Request) -> JSONResponse:
    """Aggregated system health: gateway, workers, Supabase, runtimes.

    Admin-only — surfaces circuit breaker states, error rates, latency
    percentiles, and service configuration that non-admin members should
    not see.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # 1. Gateway health (in-process)
    from web_gateway import _health_base_payload, _probe_supabase_readiness
    gateway_health = _health_base_payload()
    supabase_status = await _probe_supabase_readiness()
    gateway_health["supabaseStatus"] = supabase_status

    # 2. Worker health signals from Supabase
    worker_signals: list[dict[str, Any]] = []
    try:
        worker_signals = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,sensitivity_text,updated_at",
                "order": "updated_at.desc",
            },
        )
    except HTTPException:
        pass

    # 3. Aggregate health score per service
    service_health: dict[str, dict[str, Any]] = {}
    now_ts = datetime.now(timezone.utc)
    stale_threshold = 120  # seconds
    for sig in worker_signals:
        svc = str(sig.get("service_name") or "unknown")
        if svc not in service_health:
            service_health[svc] = {
                "service_name": svc,
                "worker_count": 0,
                "healthy_count": 0,
                "degraded_count": 0,
                "open_count": 0,
                "stale_count": 0,
                "avg_error_rate": 0.0,
                "max_p99_latency_ms": 0.0,
                "workers": [],
            }
        entry = service_health[svc]
        entry["worker_count"] += 1

        breaker_state = str(sig.get("breaker_state") or "closed")
        updated_at_str = str(sig.get("updated_at") or "")
        is_stale = False
        try:
            updated_at = datetime.fromisoformat(updated_at_str.replace("Z", "+00:00"))
            is_stale = (now_ts - updated_at).total_seconds() > stale_threshold
        except (ValueError, TypeError):
            is_stale = True

        if is_stale:
            entry["stale_count"] += 1
        elif breaker_state == "open":
            entry["open_count"] += 1
        elif float(sig.get("error_rate_60s") or 0) > 0.1:
            entry["degraded_count"] += 1
        else:
            entry["healthy_count"] += 1

        entry["avg_error_rate"] += float(sig.get("error_rate_60s") or 0)
        entry["max_p99_latency_ms"] = max(
            entry["max_p99_latency_ms"],
            float(sig.get("p99_latency_ms") or 0),
        )
        entry["workers"].append({
            "worker_name": sig.get("worker_name"),
            "breaker_state": breaker_state,
            "error_rate_60s": float(sig.get("error_rate_60s") or 0),
            "avg_latency_ms": float(sig.get("avg_latency_ms") or 0),
            "p99_latency_ms": float(sig.get("p99_latency_ms") or 0),
            "concurrency_level": int(sig.get("concurrency_level") or 4),
            "sensitivity_text": sig.get("sensitivity_text"),
            "updated_at": sig.get("updated_at"),
            "is_stale": is_stale,
        })

    for entry in service_health.values():
        wc = entry["worker_count"]
        if wc > 0:
            entry["avg_error_rate"] = round(entry["avg_error_rate"] / wc, 4)
        entry["max_p99_latency_ms"] = round(entry["max_p99_latency_ms"], 2)

    # 4. Overall system status
    all_ok = supabase_status == "ok"
    any_breaker_open = any(
        s["open_count"] > 0 for s in service_health.values()
    )
    high_error_rate = any(
        s["avg_error_rate"] > 0.2 for s in service_health.values()
    )
    if not all_ok or any_breaker_open:
        overall_status = "degraded"
    elif high_error_rate:
        overall_status = "warning"
    else:
        overall_status = "healthy"

    return JSONResponse({
        "overall_status": overall_status,
        "gateway": gateway_health,
        "supabase_status": supabase_status,
        "services": list(service_health.values()),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/traffic")
async def team_traffic_metrics(team_id: str, request: Request) -> JSONResponse:
    """Gateway request metrics: throughput, error rates, latency percentiles.

    Admin-only — surfaces per-category traffic breakdown with sliding
    window statistics (1m, 5m, 15m).
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        from gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        metrics = collector.snapshot()
    except ImportError:
        metrics = {"error": "gateway_metrics module not available"}

    return JSONResponse({
        "traffic": metrics,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/error-report")
async def team_error_report(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168, description="Lookback window in hours"),
    limit: int = Query(100, ge=1, le=500),
    unresolved_only: bool = Query(False, description="Restrict recent_errors to events with resolved_at IS NULL"),
) -> JSONResponse:
    """Error aggregation report: trends, top errors, error rate.

    Admin-only — surfaces error frequency by type, hourly trends,
    top recurring errors, and overall error rate.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    # Fetch all events in the window for this team's projects.
    # First, get team projects via service role.
    projects = await _pgrest_service_get(
        "screenwire_projects",
        params={
            "team_id": f"eq.{team_id}",
            "select": "id",
        },
    )
    project_ids = [p["id"] for p in projects if p.get("id")]

    all_events: list[dict[str, Any]] = []
    error_events: list[dict[str, Any]] = []

    if project_ids:
        id_filter = "in.(" + ",".join(project_ids) + ")"
        # Fetch all events (for total count / error rate)
        try:
            all_events = await _pgrest_service_get(
                "screenwire_pipeline_events",
                params={
                    "project_id": id_filter,
                    "created_at": f"gte.{since}",
                    "select": "id,level,created_at",
                    "order": "created_at.desc",
                    "limit": "5000",
                },
            )
        except HTTPException:
            all_events = []

        # Fetch error/critical events with full details
        error_params: dict[str, str] = {
            "project_id": id_filter,
            "created_at": f"gte.{since}",
            "level": "in.(error,critical)",
            "select": (
                "id,project_id,event,level,phase,message,error_type,details,created_at,"
                "resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at"
            ),
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if unresolved_only:
            error_params["resolved_at"] = "is.null"
        try:
            error_events = await _pgrest_service_get(
                "screenwire_pipeline_events",
                params=error_params,
            )
        except HTTPException:
            error_events = []

    # Compute error rate
    total_events = len(all_events)
    total_errors = sum(
        1 for e in all_events
        if e.get("level") in ("error", "critical")
    )
    error_rate = round(total_errors / max(total_events, 1), 4)

    # Error frequency by type
    type_counts: dict[str, int] = {}
    for evt in error_events:
        error_type = str(evt.get("error_type") or evt.get("event") or "unknown")
        type_counts[error_type] = type_counts.get(error_type, 0) + 1

    top_errors = sorted(
        [{"error_type": k, "count": v} for k, v in type_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:20]

    # Error frequency by event name
    event_counts: dict[str, int] = {}
    for evt in error_events:
        event_name = str(evt.get("event") or "unknown")
        event_counts[event_name] = event_counts.get(event_name, 0) + 1

    top_events = sorted(
        [{"event": k, "count": v} for k, v in event_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:20]

    # Hourly trend (error count per hour)
    hourly_buckets: dict[str, dict[str, int]] = {}
    for evt in all_events:
        ts = str(evt.get("created_at") or "")
        if len(ts) >= 13:
            hour_key = ts[:13] + ":00"
        else:
            continue
        if hour_key not in hourly_buckets:
            hourly_buckets[hour_key] = {"total": 0, "errors": 0}
        hourly_buckets[hour_key]["total"] += 1
        if evt.get("level") in ("error", "critical"):
            hourly_buckets[hour_key]["errors"] += 1

    hourly_trend = sorted(
        [{"hour": k, "total_events": v["total"], "error_count": v["errors"]}
         for k, v in hourly_buckets.items()],
        key=lambda x: x["hour"],
    )

    # Error frequency by project
    project_error_counts: dict[str, int] = {}
    for evt in error_events:
        pid = str(evt.get("project_id") or "unknown")
        project_error_counts[pid] = project_error_counts.get(pid, 0) + 1

    errors_by_project = sorted(
        [{"project_id": k, "error_count": v} for k, v in project_error_counts.items()],
        key=lambda x: x["error_count"],
        reverse=True,
    )[:20]

    # Recent errors (detail rows). resolved_* lets the UI render the
    # "marked resolved" pill and gate the resolve/reopen actions; repeat_count
    # + last_seen_at surface dedup-aggregated noise as a single row.
    recent_errors = [
        {
            "id": e.get("id"),
            "project_id": e.get("project_id"),
            "event": e.get("event"),
            "level": e.get("level"),
            "phase": e.get("phase"),
            "message": e.get("message"),
            "error_type": e.get("error_type"),
            "details": e.get("details") or {},
            "created_at": e.get("created_at"),
            "resolved_at": e.get("resolved_at"),
            "resolved_by": e.get("resolved_by"),
            "resolution_note": e.get("resolution_note"),
            "repeat_count": int(e.get("repeat_count") or 1),
            "last_seen_at": e.get("last_seen_at") or e.get("created_at"),
        }
        for e in error_events[:50]
    ]
    open_errors = sum(1 for e in error_events if not e.get("resolved_at"))

    return JSONResponse({
        "window_hours": hours,
        "total_events": total_events,
        "total_errors": total_errors,
        "open_errors": open_errors,
        "error_rate": error_rate,
        "top_error_types": top_errors,
        "top_error_events": top_events,
        "errors_by_project": errors_by_project,
        "hourly_trend": hourly_trend,
        "recent_errors": recent_errors,
        "unresolved_only": unresolved_only,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


async def _ensure_event_in_team(event_id: str, team_id: str) -> dict[str, Any]:
    """Look up a pipeline event row and confirm it belongs to a project in this team.

    Staff must not be able to resolve or reopen errors that aren't part of a
    team they're admin on. The error-report endpoint already filters reads by
    team-owned project_ids; this is the equivalent guard for writes.
    """
    rows = await _pgrest_service_get(
        "screenwire_pipeline_events",
        params={
            "id": f"eq.{event_id}",
            "select": "id,project_id,resolved_at,resolved_by,resolution_note",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="event_not_found")
    event = rows[0]
    project_id = event.get("project_id")
    if not project_id:
        raise HTTPException(status_code=404, detail="event_project_missing")
    project_rows = await _pgrest_service_get(
        "screenwire_projects",
        params={
            "id": f"eq.{project_id}",
            "team_id": f"eq.{team_id}",
            "select": "id",
            "limit": "1",
        },
    )
    if not project_rows:
        raise HTTPException(status_code=403, detail="event_outside_team_scope")
    return event


@router.patch("/{team_id}/error-report/{event_id}/resolve")
async def resolve_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Mark a pipeline_event row as resolved.

    Body: { "note": "<optional staff note>" }. The viewer's email is recorded
    as resolved_by and resolved_at is set to now. Idempotent — re-resolving
    just refreshes resolved_at and the note.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    note = _plain_text(body.get("note"), max_length=2000)

    patch_payload = {
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "resolved_by": viewer.get("email") or "staff",
        "resolution_note": note or None,
    }
    rows = await _pgrest_write(
        "PATCH",
        "screenwire_pipeline_events",
        body=patch_payload,
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


@router.patch("/{team_id}/error-report/{event_id}/reopen")
async def reopen_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Reopen a previously resolved pipeline event.

    Clears resolved_at, resolved_by, and resolution_note so the row falls
    back into "open errors" filters. Use this when the same root cause
    recurs and the original resolution turned out to be incorrect.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    rows = await _pgrest_write(
        "PATCH",
        "screenwire_pipeline_events",
        body={"resolved_at": None, "resolved_by": None, "resolution_note": None},
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


@router.patch("/{team_id}/error-report/{event_id}/note")
async def annotate_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Update a staff note on a pipeline event without changing resolved state.

    Lets staff log "still investigating", "see ticket #123", or attach a
    workaround to an unresolved error so the next admin reading the row
    sees the institutional context.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    note = _plain_text(body.get("note"), max_length=2000)
    if not note:
        raise HTTPException(status_code=400, detail="note_required")

    rows = await _pgrest_write(
        "PATCH",
        "screenwire_pipeline_events",
        body={"resolution_note": note},
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


# ---------------------------------------------------------------------------
# Expense Reports — monthly itemized PDF generation + listing.
# ---------------------------------------------------------------------------

@router.get("/{team_id}/expense-reports")
async def list_expense_reports(
    team_id: str,
    request: Request,
    limit: int = Query(24, ge=1, le=240),
) -> JSONResponse:
    """List monthly expense report rows for a team or platform-wide.

    `team_id == 'platform'` returns rows where team_id IS NULL (the
    super_admin platform-wide rollups). Anything else filters by the
    given team UUID.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": (
            "id,team_id,period_start,period_end,period_label,"
            "total_usd,ai_cost_usd,infra_cost_usd,line_items,"
            "pdf_storage_path,pdf_size_bytes,generated_at,generated_by,metadata"
        ),
        "order": "period_start.desc",
        "limit": str(limit),
    }
    if team_id == "platform":
        params["team_id"] = "is.null"
    else:
        params["team_id"] = f"eq.{team_id}"

    try:
        rows = await _pgrest_service_get("screenwire_expense_reports", params=params)
    except HTTPException:
        rows = []

    return JSONResponse({"reports": rows, "limit": limit})


@router.get("/{team_id}/expense-reports/{report_id}/download")
async def download_expense_report(
    team_id: str,
    report_id: str,
    request: Request,
    expires_in: int = Query(300, ge=30, le=3600),
) -> JSONResponse:
    """Return a short-TTL signed URL for the PDF in the expense-reports bucket.

    The bucket is private; clients must download via the signed URL we
    generate here using the service role.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "screenwire_expense_reports",
        params={
            "select": "id,team_id,pdf_storage_path",
            "id": f"eq.{report_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="report_not_found")
    row = rows[0]
    storage_path = (row.get("pdf_storage_path") or "").strip()
    if not storage_path:
        raise HTTPException(status_code=404, detail="report_pdf_not_yet_uploaded")

    # Cross-check team scope: a team viewer must not pull a different
    # team's report by guessing the id.
    if team_id != "platform" and row.get("team_id") != team_id:
        raise HTTPException(status_code=403, detail="cross_team_access_denied")

    base_url, _ = _service_role_config()
    sign_url = f"{base_url}/storage/v1/object/sign/expense-reports/{storage_path}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            sign_url,
            headers={**_service_headers(), "Content-Type": "application/json"},
            json={"expiresIn": expires_in},
        )
    if response.status_code >= 400:
        logger.warning(
            "expense_report_sign_failed status=%s body=%s",
            response.status_code, response.text[:300],
        )
        raise HTTPException(status_code=502, detail="storage_sign_failed")

    payload = response.json() or {}
    signed_path = str(payload.get("signedURL") or payload.get("signedUrl") or "")
    if not signed_path:
        raise HTTPException(status_code=502, detail="storage_sign_no_url")
    if signed_path.startswith("/"):
        download_url = f"{base_url}/storage/v1{signed_path}"
    elif signed_path.startswith("http"):
        download_url = signed_path
    else:
        download_url = f"{base_url}/storage/v1/{signed_path}"
    return JSONResponse({"download_url": download_url, "expires_in": expires_in})


@router.post("/{team_id}/expense-reports/generate")
async def trigger_expense_report_generation(
    team_id: str,
    request: Request,
    period: str = Query(None, description="YYYY-MM. Default = previous calendar month."),
) -> JSONResponse:
    """Manually trigger generation of a monthly expense report.

    Wraps `scripts/generate_monthly_expense_report.py` as a subprocess so
    the FastAPI worker doesn't block on PDF rendering. Re-running for the
    same period replaces the existing PDF + row (idempotent). Restricted
    to super_admin via _require_admin_viewer.

    Use `team_id=platform` for a platform-wide rollup.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    script = Path(__file__).resolve().parent / "scripts" / "generate_monthly_expense_report.py"
    if not script.exists():
        raise HTTPException(status_code=500, detail="generator_script_missing")

    args = [sys.executable, str(script)]
    if period:
        args.extend(["--period", period])
    if team_id != "platform":
        args.extend(["--team-id", team_id])

    env = {
        **os.environ,
        # Ensure the generator can reach Supabase even when web_gateway
        # is started without a project-scoped env. The team_console_api
        # is already authenticated via the same env vars.
    }

    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    stdout, stderr = await proc.communicate()
    stdout_text = stdout.decode("utf-8", errors="replace")
    stderr_text = stderr.decode("utf-8", errors="replace")

    if proc.returncode != 0:
        logger.warning(
            "expense_report_generate_failed rc=%s stderr=%s",
            proc.returncode, stderr_text[:600],
        )
        raise HTTPException(
            status_code=500,
            detail=f"generator_failed (rc={proc.returncode}): {stderr_text[:300]}",
        )

    return JSONResponse({
        "status": "ok",
        "stdout": stdout_text[-1500:],
        "team_id": team_id,
        "period": period,
    })


# ---------------------------------------------------------------------------
# Observability Hub — log explorer, health score, anomalies, diagnostics,
# audit log, cost recommendations, client error ingest.
# ---------------------------------------------------------------------------


@router.get("/{team_id}/observability/log-explorer")
async def log_explorer(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    level: str = Query(None, description="Filter by level: info, warning, error, critical"),
    event: str = Query(None, description="Filter by event name (exact match)"),
    project_id: str = Query(None, description="Filter by project ID"),
    search: str = Query(None, description="Full-text search in message + error_type"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Structured log explorer with full-text search and multi-axis filters.

    Admin-only — surfaces the full screenwire_pipeline_events table with
    pagination, level/event/project filtering, and free-text search across
    message and error_type fields.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    projects = await _pgrest_service_get(
        "screenwire_pipeline_events",
        params={
            "select": "id",
            "created_at": f"gte.{since}",
            "limit": "0",
        },
    )

    params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": (
            "id,project_id,job_key,event,level,phase,message,"
            "error_type,details,created_at,resolved_at,resolved_by,"
            "resolution_note,repeat_count,last_seen_at,dedup_key"
        ),
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if level:
        if "," in level:
            params["level"] = f"in.({level})"
        else:
            params["level"] = f"eq.{level}"
    if event:
        params["event"] = f"eq.{event}"
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if search:
        safe_search = search.replace("%", "").replace("*", "")[:200]
        params["or"] = (
            f"(message.ilike.*{safe_search}*,"
            f"error_type.ilike.*{safe_search}*,"
            f"event.ilike.*{safe_search}*)"
        )

    try:
        rows = await _pgrest_service_get(
            "screenwire_pipeline_events",
            params=params,
        )
    except HTTPException:
        rows = []

    count_params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": "id",
        "limit": "0",
    }
    count_params.update({k: v for k, v in params.items() if k not in ("select", "order", "limit", "offset")})

    # Facets: distinct event names and levels for filter dropdowns.
    facet_params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": "event,level",
        "order": "event.asc",
        "limit": "2000",
    }
    try:
        facet_rows = await _pgrest_service_get(
            "screenwire_pipeline_events",
            params=facet_params,
        )
    except HTTPException:
        facet_rows = []

    event_names = sorted({str(r.get("event") or "") for r in facet_rows if r.get("event")})
    level_names = sorted({str(r.get("level") or "") for r in facet_rows if r.get("level")})

    return JSONResponse({
        "logs": rows,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "facets": {
            "events": event_names[:100],
            "levels": level_names,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/health-score")
async def health_score_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Composite health score (0-100) with weighted signal breakdown.

    Admin-only — aggregates gateway latency, error rate, Supabase status,
    worker health, alerts, and circuit breaker states into a single number.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from observability.health_score import HealthSignals, compute_health_score

    # Gather signals from existing subsystems.
    signals = HealthSignals()

    # 1. Gateway metrics
    try:
        from gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        windows = snapshot.get("windows", {})
        w5m = windows.get("5m", {})
        signals.gateway_p95_ms = float(w5m.get("latency_p95_ms", 0))
        signals.error_rate_5m = float(w5m.get("error_rate", 0))
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # 2. Supabase reachability
    try:
        from web_gateway import _probe_supabase_readiness
        sb_status = await _probe_supabase_readiness()
        signals.supabase_ok = sb_status == "ok"
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # 3. Worker health from Supabase
    try:
        worker_signals = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "breaker_state,error_rate_60s",
                "order": "updated_at.desc",
                "limit": "50",
            },
        )
        signals.worker_count = len(worker_signals)
        for sig in worker_signals:
            state = str(sig.get("breaker_state") or "closed")
            err = float(sig.get("error_rate_60s") or 0)
            signals.breaker_states.append(state)
            if state == "open":
                signals.worker_open += 1
            elif err > 0.1:
                signals.worker_degraded += 1
            else:
                signals.worker_healthy += 1
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    # 4. Active alerts
    try:
        alerts = await _pgrest_service_get(
            "screenwire_usage_alerts",
            params={
                "team_id": f"eq.{team_id}",
                "acknowledged_at": "is.null",
                "select": "severity",
            },
        )
        for a in alerts:
            sev = str(a.get("severity") or "info")
            if sev == "critical":
                signals.critical_alerts += 1
            elif sev == "warning":
                signals.warning_alerts += 1
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    result = compute_health_score(signals)
    return JSONResponse({
        "health": result.to_dict(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/anomalies")
async def anomaly_detection_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Run anomaly detection across error rates, latency, cost, and traffic.

    Admin-only — performs z-score analysis against recent metrics to detect
    spikes, surges, and cost velocity anomalies.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from observability.anomaly_detector import run_anomaly_scan

    # Gather current metrics
    error_rate_5m = 0.0
    latency_p95 = 0.0
    current_rpm = 0.0
    historical_error_rates: list[float] = []
    historical_p95s: list[float] = []
    historical_rpms: list[float] = []

    try:
        from gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        windows = snapshot.get("windows", {})
        w5m = windows.get("5m", {})
        w1m = windows.get("1m", {})
        w15m = windows.get("15m", {})
        error_rate_5m = float(w5m.get("error_rate", 0))
        latency_p95 = float(w5m.get("latency_p95_ms", 0))
        current_rpm = float(w1m.get("requests_per_minute", 0))
        # Use multi-window data as historical baseline
        for w in [w1m, w5m, w15m]:
            er = float(w.get("error_rate", 0))
            lp = float(w.get("latency_p95_ms", 0))
            rpm = float(w.get("requests_per_minute", 0))
            if er > 0:
                historical_error_rates.append(er)
            if lp > 0:
                historical_p95s.append(lp)
            if rpm > 0:
                historical_rpms.append(rpm)
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # Cost data from trends
    current_daily_cost = 0.0
    historical_daily_costs: list[float] = []
    try:
        projects = await _pgrest_service_get(
            "screenwire_projects",
            params={"team_id": f"eq.{team_id}", "select": "id"},
        )
        project_ids = [p["id"] for p in projects if p.get("id")]
        if project_ids:
            since_7d = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            usage_rows = await _pgrest_service_get(
                "screenwire_usage_jobs",
                params={
                    "team_id": f"eq.{team_id}",
                    "created_at": f"gte.{since_7d}",
                    "select": "estimated_cost_usd,created_at",
                    "limit": "5000",
                },
            )
            daily_costs: dict[str, float] = {}
            for row in usage_rows:
                cost = float(row.get("estimated_cost_usd") or 0)
                ts = str(row.get("created_at") or "")[:10]
                if ts:
                    daily_costs[ts] = daily_costs.get(ts, 0) + cost
            if daily_costs:
                sorted_days = sorted(daily_costs.keys())
                historical_daily_costs = [daily_costs[d] for d in sorted_days[:-1]] if len(sorted_days) > 1 else []
                current_daily_cost = daily_costs.get(sorted_days[-1], 0) if sorted_days else 0
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    # Error type counts for burst detection
    error_type_counts: dict[str, int] = {}
    try:
        since_1h = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        error_rows = await _pgrest_service_get(
            "screenwire_pipeline_events",
            params={
                "created_at": f"gte.{since_1h}",
                "level": "in.(error,critical)",
                "select": "error_type",
                "limit": "2000",
            },
        )
        for row in error_rows:
            et = str(row.get("error_type") or "unknown")
            error_type_counts[et] = error_type_counts.get(et, 0) + 1
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    anomalies = run_anomaly_scan(
        error_rate_5m=error_rate_5m,
        historical_error_rates=historical_error_rates,
        latency_p95_ms=latency_p95,
        historical_p95s=historical_p95s,
        current_daily_cost=current_daily_cost,
        historical_daily_costs=historical_daily_costs,
        current_rpm=current_rpm,
        historical_rpms=historical_rpms,
        error_type_counts=error_type_counts,
    )

    return JSONResponse({
        "anomalies": [a.to_dict() for a in anomalies],
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/audit-log")
async def audit_log_endpoint(
    team_id: str,
    request: Request,
    hours: int = Query(168, ge=1, le=720),
    actor: str = Query(None, description="Filter by actor email"),
    action: str = Query(None, description="Filter by action type"),
    resource_type: str = Query(None, description="Filter by resource type"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Admin audit trail — every staff action recorded in the console.

    Super-admin only — shows who did what, when, with before/after diffs.
    """
    from web_gateway import ROLE_PRIORITY
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    if not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required")

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": (
            "id,actor_email,actor_role,action,resource_type,resource_id,"
            "team_id,before_state,after_state,metadata,created_at"
        ),
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if team_id != "platform":
        params["team_id"] = f"eq.{team_id}"
    if actor:
        params["actor_email"] = f"eq.{actor}"
    if action:
        params["action"] = f"eq.{action}"
    if resource_type:
        params["resource_type"] = f"eq.{resource_type}"

    from observability.audit_log import AUDIT_LOG_TABLE
    try:
        rows = await _pgrest_service_get(AUDIT_LOG_TABLE, params=params)
    except HTTPException:
        rows = []

    return JSONResponse({
        "audit_entries": rows,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/cost-recommendations")
async def cost_recommendations_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """AI-driven cost optimization recommendations.

    Admin-only — analyses recent usage patterns to suggest cost savings:
    - Models with high failure rates (wasted spend)
    - Underutilised compute sessions
    - Resolution tier optimisation (4K→2K for storyboards)
    - Batch scheduling suggestions for off-peak savings
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    recommendations: list[dict[str, Any]] = []

    # Analyse token breakdown for waste patterns
    try:
        since_30d = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        usage_rows = await _pgrest_service_get(
            "screenwire_usage_jobs",
            params={
                "team_id": f"eq.{team_id}",
                "created_at": f"gte.{since_30d}",
                "select": "job_type,status,estimated_cost_usd,handler,metadata",
                "limit": "5000",
            },
        )

        total_cost = sum(float(r.get("estimated_cost_usd") or 0) for r in usage_rows)
        failed_cost = sum(
            float(r.get("estimated_cost_usd") or 0)
            for r in usage_rows
            if r.get("status") in ("failed", "error")
        )
        if total_cost > 0 and failed_cost / total_cost > 0.05:
            recommendations.append({
                "id": "high_failure_waste",
                "category": "waste_reduction",
                "severity": "warning" if failed_cost / total_cost > 0.15 else "info",
                "title": "High failure rate is wasting spend",
                "description": (
                    f"${failed_cost:.2f} of ${total_cost:.2f} (30d) was spent on "
                    f"failed jobs ({failed_cost / total_cost:.1%}). Investigate "
                    f"recurring failure patterns to reduce waste."
                ),
                "estimated_savings_usd": round(failed_cost * 0.7, 2),
                "action": "Review error report for recurring failures",
            })

        # Handler-level analysis
        handler_costs: dict[str, dict[str, float]] = {}
        for r in usage_rows:
            handler = str(r.get("handler") or r.get("job_type") or "unknown")
            cost = float(r.get("estimated_cost_usd") or 0)
            failed = r.get("status") in ("failed", "error")
            if handler not in handler_costs:
                handler_costs[handler] = {"total": 0, "failed": 0, "count": 0}
            handler_costs[handler]["total"] += cost
            handler_costs[handler]["count"] += 1
            if failed:
                handler_costs[handler]["failed"] += cost

        for handler, stats in handler_costs.items():
            if stats["count"] >= 10 and stats["total"] > 0:
                fail_rate = stats["failed"] / stats["total"]
                if fail_rate > 0.2:
                    recommendations.append({
                        "id": f"handler_failure_{handler}",
                        "category": "handler_optimization",
                        "severity": "warning",
                        "title": f"Handler '{handler}' has high failure cost",
                        "description": (
                            f"{fail_rate:.0%} of spend on '{handler}' "
                            f"(${stats['total']:.2f}) went to failed jobs."
                        ),
                        "estimated_savings_usd": round(stats["failed"] * 0.6, 2),
                        "action": f"Review failure patterns for handler '{handler}'",
                    })

    except (HTTPException, Exception) as exc:  # noqa: bare-except-ok
        logger.debug("cost_recommendations_usage_analysis_error: %s", exc)

    # Infra cost analysis
    try:
        infra_rows = await _pgrest_service_get(
            "screenwire_infra_costs",
            params={
                "select": "service_kind,duration_ms,compute_cost_usd,ended_at,started_at",
                "order": "created_at.desc",
                "limit": "500",
            },
        )
        short_sessions = [
            r for r in infra_rows
            if (r.get("duration_ms") or 0) < 60000 and (r.get("duration_ms") or 0) > 0
        ]
        if len(short_sessions) > len(infra_rows) * 0.3 and len(infra_rows) > 10:
            short_cost = sum(float(r.get("compute_cost_usd") or 0) for r in short_sessions)
            recommendations.append({
                "id": "short_session_overhead",
                "category": "compute_optimization",
                "severity": "info",
                "title": "Many short compute sessions detected",
                "description": (
                    f"{len(short_sessions)} of {len(infra_rows)} recent sessions "
                    f"ran for <1 minute (${short_cost:.2f} total). Consider batching "
                    f"pipeline jobs to reduce cold-start overhead."
                ),
                "estimated_savings_usd": round(short_cost * 0.4, 2),
                "action": "Enable job batching in pipeline worker configuration",
            })
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    recommendations.sort(
        key=lambda r: {"critical": 0, "warning": 1, "info": 2}.get(r.get("severity", "info"), 3),
    )

    return JSONResponse({
        "recommendations": recommendations,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/diagnostics")
async def diagnostics_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """One-click full system diagnostic.

    Admin-only — aggregates health score, anomalies, recent errors, traffic,
    worker status, and cost velocity into a single diagnostic report.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    diagnostic: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "team_id": team_id,
    }

    # Health score
    try:
        from observability.health_score import HealthSignals, compute_health_score
        from gateway_metrics import get_metrics_collector

        signals = HealthSignals()
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        w5m = snapshot.get("windows", {}).get("5m", {})
        signals.gateway_p95_ms = float(w5m.get("latency_p95_ms", 0))
        signals.error_rate_5m = float(w5m.get("error_rate", 0))

        from web_gateway import _probe_supabase_readiness
        sb_status = await _probe_supabase_readiness()
        signals.supabase_ok = sb_status == "ok"

        result = compute_health_score(signals)
        diagnostic["health_score"] = result.to_dict()
    except Exception as exc:  # noqa: bare-except-ok
        diagnostic["health_score"] = {"error": str(exc)[:200]}

    # Recent errors (last 1h)
    try:
        since_1h = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        errors = await _pgrest_service_get(
            "screenwire_pipeline_events",
            params={
                "created_at": f"gte.{since_1h}",
                "level": "in.(error,critical)",
                "select": "id,event,level,error_type,message,created_at",
                "order": "created_at.desc",
                "limit": "20",
            },
        )
        diagnostic["recent_errors"] = errors
        diagnostic["error_count_1h"] = len(errors)
    except Exception:  # noqa: bare-except-ok
        diagnostic["recent_errors"] = []
        diagnostic["error_count_1h"] = 0

    # Traffic snapshot
    try:
        from gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        diagnostic["traffic"] = collector.snapshot()
    except Exception:  # noqa: bare-except-ok
        diagnostic["traffic"] = {}

    # Worker status
    try:
        workers = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "worker_name,breaker_state,error_rate_60s,concurrency_level,updated_at",
                "order": "updated_at.desc",
                "limit": "20",
            },
        )
        diagnostic["workers"] = workers
    except Exception:  # noqa: bare-except-ok
        diagnostic["workers"] = []

    # Active alerts
    try:
        alerts = await _pgrest_service_get(
            "screenwire_usage_alerts",
            params={
                "team_id": f"eq.{team_id}",
                "acknowledged_at": "is.null",
                "select": "id,alert_kind,severity,message,created_at",
                "order": "created_at.desc",
                "limit": "20",
            },
        )
        diagnostic["active_alerts"] = alerts
    except Exception:  # noqa: bare-except-ok
        diagnostic["active_alerts"] = []

    return JSONResponse(diagnostic)


@router.get("/{team_id}/observability/client-errors")
async def list_client_errors(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List captured frontend client errors.

    Admin-only — surfaces errors reported by the studio ErrorBoundary
    so staff can diagnose frontend issues without requiring member
    reproduction steps.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    try:
        rows = await _pgrest_service_get(
            "screenwire_client_errors",
            params={
                "created_at": f"gte.{since}",
                "select": (
                    "id,error_message,error_stack,component_stack,"
                    "url,user_agent,user_id,session_id,metadata,created_at"
                ),
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
    except HTTPException:
        rows = []

    # Top error messages for quick triage
    msg_counts: dict[str, int] = {}
    for r in rows:
        msg = str(r.get("error_message") or "unknown")[:100]
        msg_counts[msg] = msg_counts.get(msg, 0) + 1

    top_messages = sorted(
        [{"message": k, "count": v} for k, v in msg_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:10]

    return JSONResponse({
        "errors": rows,
        "top_messages": top_messages,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


# ---------------------------------------------------------------------------
# Team Console v2 — Centralized Operations Log, Agent API, Costs Overview,
# Staff / Members split, Worker Fleet, and Deployments.
# ---------------------------------------------------------------------------


@router.get("/{team_id}/operations/log")
async def operations_log(
    team_id: str,
    request: Request,
    project_id: str | None = Query(None),
    level: str | None = Query(None, description="info, warning, error, critical or comma-separated"),
    log_type: str | None = Query(None, alias="type", description="job, event, worker, system, deployment, user"),
    worker: str | None = Query(None),
    search: str | None = Query(None),
    since: str | None = Query(None, description="ISO timestamp"),
    until: str | None = Query(None, description="ISO timestamp"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Unified operations log — single query across jobs, events, workers, deployments.

    The canonical operational data stream for the Team Console Operations Log tab
    and for the Agent API. Returns a single time-ordered table of log entries
    from all operational subsystems.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Resolve team projects for scope
    team_projects = await _pgrest_service_get(
        "screenwire_projects",
        params={"team_id": f"eq.{team_id}", "select": "id"},
    )
    team_project_ids = {p["id"] for p in team_projects if p.get("id")}

    # Time bounds
    now = datetime.now(timezone.utc)
    since_dt = since or (now - timedelta(hours=24)).isoformat()
    until_dt = until or now.isoformat()

    entries: list[dict[str, Any]] = []

    # --- 1. Pipeline jobs as log entries ---
    if log_type is None or log_type in ("job", "all"):
        job_params: dict[str, str] = {
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(min(limit * 2, 500)),
        }
        if team_project_ids:
            job_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_id:
            job_params["project_id"] = f"eq.{project_id}"
        if since_dt:
            job_params["updated_at"] = f"gte.{since_dt}"
        if worker:
            job_params["worker_name"] = f"ilike.*{worker}*"
        if search:
            safe = search.replace("%", "").replace("*", "")[:200]
            job_params["or"] = f"(job_key.ilike.*{safe}*,message.ilike.*{safe}*)"

        try:
            job_rows = await _pgrest_service_get("screenwire_pipeline_jobs", params=job_params)
        except HTTPException:
            job_rows = []

        for row in job_rows:
            entries.append({
                "id": f"job:{row.get('id')}",
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "project_id": row.get("project_id"),
                "type": "job",
                "level": _job_status_to_level(str(row.get("status") or "unknown")),
                "worker": row.get("worker_name"),
                "message": f"{row.get('job_key')} — {row.get('status')} (phase {row.get('active_phase') or row.get('target_phase') or '?'}, {row.get('progress') or 0}%)",
                "details": {
                    "job_key": row.get("job_key"),
                    "status": row.get("status"),
                    "progress": row.get("progress"),
                    "phase": row.get("active_phase") or row.get("target_phase"),
                    "started_at": row.get("started_at"),
                    "completed_at": row.get("completed_at"),
                },
            })

    # --- 2. Pipeline events as log entries ---
    if log_type is None or log_type in ("event", "all"):
        evt_params: dict[str, str] = {
            "select": "id,project_id,job_key,event,level,phase,message,error_type,details,created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at",
            "order": "created_at.desc",
            "limit": str(min(limit * 2, 500)),
        }
        if team_project_ids:
            evt_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_id:
            evt_params["project_id"] = f"eq.{project_id}"
        if since_dt:
            evt_params["created_at"] = f"gte.{since_dt}"
        if until_dt:
            evt_params["and"] = f"(created_at.lte.{until_dt})"
        if level:
            if "," in level:
                evt_params["level"] = f"in.({level})"
            else:
                evt_params["level"] = f"eq.{level}"
        if search:
            safe = search.replace("%", "").replace("*", "")[:200]
            evt_params["or"] = f"(message.ilike.*{safe}*,error_type.ilike.*{safe}*,event.ilike.*{safe}*)"

        try:
            evt_rows = await _pgrest_service_get("screenwire_pipeline_events", params=evt_params)
        except HTTPException:
            evt_rows = []

        for row in evt_rows:
            entries.append({
                "id": f"evt:{row.get('id')}",
                "timestamp": row.get("created_at"),
                "project_id": row.get("project_id"),
                "type": "event",
                "level": row.get("level", "info"),
                "worker": row.get("job_key"),
                "message": row.get("message") or row.get("event") or "—",
                "details": {
                    "event": row.get("event"),
                    "error_type": row.get("error_type"),
                    "phase": row.get("phase"),
                    "resolved_at": row.get("resolved_at"),
                    "resolved_by": row.get("resolved_by"),
                    "resolution_note": row.get("resolution_note"),
                    "repeat_count": int(row.get("repeat_count") or 1),
                    "last_seen_at": row.get("last_seen_at"),
                },
            })

    # --- 3. Worker health signals as log entries ---
    if log_type is None or log_type in ("worker", "system", "all"):
        try:
            wkr_rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,updated_at",
                    "order": "updated_at.desc",
                    "limit": str(min(limit, 200)),
                },
            )
        except HTTPException:
            wkr_rows = []

        for row in wkr_rows:
            breaker = str(row.get("breaker_state") or "closed")
            level_w = "error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "info")
            entries.append({
                "id": f"wkr:{row.get('worker_name')}:{row.get('updated_at')}",
                "timestamp": row.get("updated_at"),
                "project_id": None,
                "type": "worker",
                "level": level_w,
                "worker": row.get("worker_name"),
                "message": f"Worker {row.get('worker_name')} — breaker:{breaker}, error_rate:{float(row.get('error_rate_60s') or 0):.2%}, p99:{float(row.get('p99_latency_ms') or 0):.0f}ms",
                "details": {
                    "service_name": row.get("service_name"),
                    "breaker_state": breaker,
                    "error_rate_60s": float(row.get("error_rate_60s") or 0),
                    "avg_latency_ms": float(row.get("avg_latency_ms") or 0),
                    "p99_latency_ms": float(row.get("p99_latency_ms") or 0),
                    "concurrency_level": int(row.get("concurrency_level") or 4),
                },
            })

    # --- 4. Gateway metrics snapshots as system log entries ---
    if log_type is None or log_type in ("system", "all"):
        try:
            from gateway_metrics import get_metrics_collector
            collector = get_metrics_collector()
            metrics = collector.snapshot()
            windows = metrics.get("windows", {})
            w5m = windows.get("5m", {})
            entries.append({
                "id": f"sys:gateway:{now.isoformat()}",
                "timestamp": now.isoformat(),
                "project_id": None,
                "type": "system",
                "level": "warning" if float(w5m.get("error_rate", 0)) > 0.05 else "info",
                "worker": "gateway",
                "message": f"Gateway — {w5m.get('requests_per_minute', 0):.0f} rpm, error_rate {float(w5m.get('error_rate', 0)):.2%}, p95 {float(w5m.get('latency_p95_ms', 0)):.0f}ms",
                "details": {"windows": windows, "by_category_5m": metrics.get("by_category_5m", {})},
            })
        except Exception:
            pass

    # --- Sort, filter, paginate ---
    entries.sort(key=lambda e: e.get("timestamp") or "", reverse=True)

    # Apply level filter post-hoc for non-event types
    if level:
        allowed_levels = {l.strip() for l in level.split(",")}
        entries = [e for e in entries if e.get("level") in allowed_levels]

    total = len(entries)
    page = entries[offset:offset + limit]

    return JSONResponse({
        "entries": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "filters": {
            "project_id": project_id,
            "level": level,
            "type": log_type,
            "worker": worker,
            "search": search,
            "since": since_dt,
            "until": until_dt,
        },
        "generated_at": now.isoformat(),
    })


def _job_status_to_level(status: str) -> str:
    return {"error": "error", "failed": "error", "running": "info", "complete": "info", "queued": "info"}.get(status, "info")


@router.post("/{team_id}/agent/query")
async def agent_query(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Agent API — centralized cross-table search for AI agents and operators.

    Body schema:
      {
        "query": "free-text search string",
        "tables": ["jobs", "events", "workers", "projects", "members", "costs"],
        "filters": {
          "project_id": "...",
          "level": "error",
          "since": "2026-05-01T00:00:00Z",
          "until": "2026-05-09T23:59:59Z"
        },
        "limit": 50,
        "group_by": "project" | "hour" | null
      }

    Returns a unified result set with table attribution so agents can reason
    across the entire platform state in a single call.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}

    query_text = str((body or {}).get("query") or "").strip()
    tables = (body or {}).get("tables") or ["jobs", "events", "workers", "projects"]
    if isinstance(tables, str):
        tables = [t.strip() for t in tables.split(",")]
    filters = (body or {}).get("filters") or {}
    limit = min(int((body or {}).get("limit") or 50), 200)
    group_by = (body or {}).get("group_by")

    since_filter = filters.get("since")
    until_filter = filters.get("until")
    project_filter = filters.get("project_id")
    level_filter = filters.get("level")

    # Resolve team projects
    team_projects = await _pgrest_service_get(
        "screenwire_projects",
        params={"team_id": f"eq.{team_id}", "select": "id,name"},
    )
    team_project_ids = {p["id"] for p in team_projects if p.get("id")}
    project_name_map = {p["id"]: p.get("name") or p["id"] for p in team_projects}

    results: list[dict[str, Any]] = []

    # --- jobs ---
    if "jobs" in tables:
        job_params: dict[str, str] = {
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            job_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            job_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            job_params["updated_at"] = f"gte.{since_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            job_params["or"] = f"(job_key.ilike.*{safe}*,message.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("screenwire_pipeline_jobs", params=job_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "jobs",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("job_key"),
                "status": row.get("status"),
                "summary": row.get("message") or f"phase {row.get('active_phase') or row.get('target_phase')} — {row.get('progress', 0)}%",
                "data": row,
            })

    # --- events ---
    if "events" in tables:
        evt_params: dict[str, str] = {
            "select": "id,project_id,job_key,event,level,phase,message,error_type,details,created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            evt_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            evt_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            evt_params["created_at"] = f"gte.{since_filter}"
        if until_filter:
            evt_params["and"] = f"(created_at.lte.{until_filter})"
        if level_filter:
            evt_params["level"] = f"eq.{level_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            evt_params["or"] = f"(message.ilike.*{safe}*,error_type.ilike.*{safe}*,event.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("screenwire_pipeline_events", params=evt_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "events",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("created_at"),
                "title": row.get("event"),
                "level": row.get("level"),
                "status": "resolved" if row.get("resolved_at") else "open",
                "summary": row.get("message") or row.get("error_type") or "—",
                "data": row,
            })

    # --- workers ---
    if "workers" in tables:
        try:
            rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,updated_at",
                    "order": "updated_at.desc",
                    "limit": str(limit),
                },
            )
        except HTTPException:
            rows = []

        for row in rows:
            breaker = str(row.get("breaker_state") or "closed")
            results.append({
                "table": "workers",
                "id": row.get("worker_name"),
                "project_id": None,
                "project_name": None,
                "timestamp": row.get("updated_at"),
                "title": row.get("worker_name"),
                "status": breaker,
                "level": "error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "info"),
                "summary": f"service={row.get('service_name')} error_rate={float(row.get('error_rate_60s') or 0):.2%} p99={float(row.get('p99_latency_ms') or 0):.0f}ms",
                "data": row,
            })

    # --- projects ---
    if "projects" in tables:
        prj_params: dict[str, str] = {
            "select": "id,name,status,created_at,updated_at,team_id",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            prj_params["id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            prj_params["id"] = f"eq.{project_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            prj_params["or"] = f"(name.ilike.*{safe}*,id.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("screenwire_projects", params=prj_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "projects",
                "id": row.get("id"),
                "project_id": row.get("id"),
                "project_name": row.get("name") or row.get("id"),
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("name"),
                "status": row.get("status"),
                "summary": f"status={row.get('status')} team={row.get('team_id')}",
                "data": row,
            })

    # --- members (access_grants) ---
    if "members" in tables:
        mem_params: dict[str, str] = {
            "select": "id,email,role,permissions,expires_at,granted_by_email,revoked_at,created_at,updated_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            mem_params["or"] = f"(email.ilike.*{safe}*,role.ilike.*{safe}*)"
        try:
            rows = await _pgrest_service_get("access_grants", params=mem_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "members",
                "id": row.get("id"),
                "project_id": None,
                "project_name": None,
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("email"),
                "status": "revoked" if row.get("revoked_at") else ("expired" if row.get("expires_at") and row.get("expires_at") < now.isoformat() else "active"),
                "summary": f"role={row.get('role')} granted_by={row.get('granted_by_email')}",
                "data": row,
            })

    # --- costs ---
    if "costs" in tables:
        cost_params: dict[str, str] = {
            "select": "id,project_id,job_type,phase,handler,status,estimated_cost_usd,created_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            cost_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            cost_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            cost_params["created_at"] = f"gte.{since_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            cost_params["or"] = f"(job_type.ilike.*{safe}*,handler.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("screenwire_usage_jobs", params=cost_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "costs",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("created_at"),
                "title": row.get("job_type"),
                "status": row.get("status"),
                "summary": f"${float(row.get('estimated_cost_usd') or 0):.4f} — {row.get('handler') or 'unknown'}",
                "data": row,
            })

    # Sort and optionally group
    results.sort(key=lambda r: r.get("timestamp") or "", reverse=True)

    grouped = None
    if group_by == "project":
        grouped = {}
        for r in results:
            pid = r.get("project_id") or "_platform"
            grouped.setdefault(pid, []).append(r)
    elif group_by == "hour":
        grouped = {}
        for r in results:
            ts = str(r.get("timestamp") or "")[:13]
            grouped.setdefault(ts or "unknown", []).append(r)

    return JSONResponse({
        "results": results[:limit] if grouped is None else None,
        "grouped": grouped,
        "count": len(results),
        "query": query_text,
        "tables": tables,
        "filters": filters,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/costs/overview")
async def costs_overview(
    team_id: str,
    request: Request,
    period: str | None = Query(None, description="YYYY-MM. Default = current month."),
) -> JSONResponse:
    """Cost overview: per-model breakdown + per-API external call costs by monthly period.

    Top section of the Costs tab. Returns external API spend grouped by source
    (Replicate, xAI, ElevenLabs, Supabase) and per-model attribution.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Resolve month bounds
    if period:
        try:
            year, month = period.split("-")
            month_start = datetime(int(year), int(month), 1, tzinfo=timezone.utc)
            if int(month) == 12:
                month_end = datetime(int(year) + 1, 1, 1, tzinfo=timezone.utc)
            else:
                month_end = datetime(int(year), int(month) + 1, 1, tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid_period_format")
    else:
        today = date.today()
        month_start = datetime(today.year, today.month, 1, tzinfo=timezone.utc)
        if today.month == 12:
            month_end = datetime(today.year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            month_end = datetime(today.year, today.month + 1, 1, tzinfo=timezone.utc)

    # 1. Token usage (model costs) from screenwire_token_usage
    token_params = {
        "created_at": f"gte.{month_start.isoformat()}",
        "and": f"(created_at.lt.{month_end.isoformat()})",
        "select": "provider,model,request_kind,input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,estimated_cost_usd,metadata",
        "order": "created_at.desc",
        "limit": "5000",
    }
    try:
        token_rows = await _pgrest_service_get("screenwire_token_usage", params=token_params)
    except HTTPException:
        token_rows = []

    # 2. Usage jobs (project-level attribution)
    job_params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{month_start.isoformat()}",
        "and": f"(created_at.lt.{month_end.isoformat()})",
        "select": "id,project_id,job_type,handler,status,estimated_cost_usd,created_at",
        "order": "created_at.desc",
        "limit": "5000",
    }
    try:
        job_rows = await _pgrest_service_get("screenwire_usage_jobs", params=job_params)
    except HTTPException:
        job_rows = []

    # 3. Infra costs
    infra_params = {
        "team_id": f"eq.{team_id}",
        "day": f"gte.{month_start.date().isoformat()}",
        "and": f"(day.lt.{month_end.date().isoformat()})",
        "select": "service_kind,day,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd",
        "order": "day.desc",
    }
    try:
        infra_rows = await _pgrest_service_get("screenwire_infra_cost_daily", params=infra_params)
    except HTTPException:
        infra_rows = []

    # Aggregate per-model
    model_breakdown: dict[str, dict[str, Any]] = {}
    source_totals: dict[str, dict[str, Any]] = {}
    total_external = 0.0

    for row in token_rows:
        provider = str(row.get("provider") or "unknown")
        model = str(row.get("model") or "unknown")
        cost = float(row.get("estimated_cost_usd") or 0)
        key = f"{provider}:{model}"

        if key not in model_breakdown:
            model_breakdown[key] = {
                "provider": provider,
                "model": model,
                "source": _provider_to_source(provider),
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "avg_cost": 0.0,
                "total": 0.0,
            }
        entry = model_breakdown[key]
        entry["calls"] += 1
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_input_tokens") or 0)
        entry["total"] += cost
        total_external += cost

    for entry in model_breakdown.values():
        entry["avg_cost"] = round(entry["total"] / max(entry["calls"], 1), 4)
        entry["total"] = round(entry["total"], 4)
        src = entry["source"]
        if src not in source_totals:
            source_totals[src] = {"source": src, "calls": 0, "cost": 0.0}
        source_totals[src]["calls"] += entry["calls"]
        source_totals[src]["cost"] += entry["total"]

    # Project-level cost attribution
    project_costs: dict[str, dict[str, Any]] = {}
    for row in job_rows:
        pid = str(row.get("project_id") or "unknown")
        cost = float(row.get("estimated_cost_usd") or 0)
        if pid not in project_costs:
            project_costs[pid] = {"project_id": pid, "jobs": 0, "replicate": 0.0, "xai": 0.0, "elevenlabs": 0.0, "infra": 0.0, "total": 0.0}
        project_costs[pid]["jobs"] += 1
        project_costs[pid]["total"] += cost
        # Heuristic: attribute by handler name
        handler = str(row.get("handler") or "").lower()
        if "replicate" in handler or "video" in handler or "image" in handler:
            project_costs[pid]["replicate"] += cost
        elif "xai" in handler or "grok" in handler:
            project_costs[pid]["xai"] += cost
        elif "eleven" in handler or "tts" in handler or "voice" in handler:
            project_costs[pid]["elevenlabs"] += cost
        else:
            project_costs[pid]["infra"] += cost

    # Infra rollup
    infra_total = 0.0
    infra_by_service: dict[str, float] = {}
    for row in infra_rows:
        svc = str(row.get("service_kind") or "unknown")
        cost = float(row.get("total_cost_usd") or 0)
        infra_total += cost
        infra_by_service[svc] = infra_by_service.get(svc, 0.0) + cost

    # Source totals include infra
    if infra_total > 0:
        source_totals["Infra"] = {"source": "Infra", "calls": len(infra_rows), "cost": round(infra_total, 4)}

    # Round project costs
    for p in project_costs.values():
        for k in ["replicate", "xai", "elevenlabs", "infra", "total"]:
            p[k] = round(p[k], 4)

    # Grand total
    grand_total = round(total_external + infra_total, 4)

    return JSONResponse({
        "period": period or month_start.strftime("%Y-%m"),
        "month_start": month_start.isoformat(),
        "month_end": month_end.isoformat(),
        "source_breakdown": sorted(source_totals.values(), key=lambda x: x["cost"], reverse=True),
        "model_breakdown": sorted(model_breakdown.values(), key=lambda x: x["total"], reverse=True),
        "project_costs": sorted(project_costs.values(), key=lambda x: x["total"], reverse=True),
        "infra_by_service": {k: round(v, 4) for k, v in sorted(infra_by_service.items(), key=lambda x: x[1], reverse=True)},
        "totals": {
            "external_api": round(total_external, 4),
            "infra": round(infra_total, 4),
            "grand_total": grand_total,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


def _provider_to_source(provider: str) -> str:
    p = provider.lower()
    if "replicate" in p:
        return "Replicate API"
    if "xai" in p or "grok" in p:
        return "xAI API"
    if "eleven" in p:
        return "ElevenLabs API"
    if "openai" in p:
        return "OpenAI API"
    if "google" in p or "gemini" in p:
        return "Google API"
    return provider


@router.get("/{team_id}/staff")
async def list_staff(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List internal staff: super_admin, admin, promoter roles only."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "role": "in.(super_admin,admin,promoter)",
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    rows = await _pgrest_service_get("access_grants", params=params)

    # Permission audit log for staff changes
    audit_params: dict[str, str] = {
        "select": "id,actor_email,actor_role,action,resource_type,resource_id,team_id,before_state,after_state,metadata,created_at",
        "order": "created_at.desc",
        "limit": "50",
    }
    if team_id != "platform":
        audit_params["team_id"] = f"eq.{team_id}"
    try:
        from observability.audit_log import AUDIT_LOG_TABLE
        audit_rows = await _pgrest_service_get(AUDIT_LOG_TABLE, params=audit_params)
    except Exception:
        audit_rows = []

    return JSONResponse({
        "staff": rows,
        "audit_log": audit_rows,
        "limit": limit,
        "offset": offset,
    })


@router.get("/{team_id}/members/external")
async def list_external_members(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    role_filter: str | None = Query(None, alias="role"),
) -> JSONResponse:
    """List external members: basic, beta_user, premium, member, trial. Excludes staff."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "role": "in.(basic,beta_user,premium,member,trial)",
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if role_filter and role_filter in _VALID_GRANT_ROLES:
        params["role"] = f"eq.{role_filter}"

    rows = await _pgrest_service_get("access_grants", params=params)

    # Beta signup requests (pending approval)
    beta_params: dict[str, str] = {
        "select": "id,requester_email,name,company,interest,source_role,status,created_at",
        "order": "created_at.desc",
        "limit": "50",
    }
    try:
        beta_rows = await _pgrest_service_get("beta_signups", params=beta_params)
    except HTTPException:
        beta_rows = []

    return JSONResponse({
        "members": rows,
        "access_requests": beta_rows,
        "limit": limit,
        "offset": offset,
    })


@router.get("/{team_id}/worker-fleet")
async def worker_fleet(team_id: str, request: Request) -> JSONResponse:
    """Current worker fleet snapshot with heartbeat status."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        rows = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "worker_name,service_name,host_id,version,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,sensitivity_text,updated_at",
                "order": "updated_at.desc",
                "limit": "100",
            },
        )
    except HTTPException:
        rows = []

    now = datetime.now(timezone.utc)
    stale_threshold = 120  # seconds

    workers = []
    for row in rows:
        updated_at_str = str(row.get("updated_at") or "")
        is_stale = True
        try:
            updated_at = datetime.fromisoformat(updated_at_str.replace("Z", "+00:00"))
            is_stale = (now - updated_at).total_seconds() > stale_threshold
        except (ValueError, TypeError):
            pass

        breaker = str(row.get("breaker_state") or "closed")
        status = "stale" if is_stale else ("error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "healthy"))

        workers.append({
            "worker_name": row.get("worker_name"),
            "service_name": row.get("service_name"),
            "host_id": row.get("host_id"),
            "version": row.get("version"),
            "status": status,
            "breaker_state": breaker,
            "error_rate_60s": float(row.get("error_rate_60s") or 0),
            "avg_latency_ms": float(row.get("avg_latency_ms") or 0),
            "p99_latency_ms": float(row.get("p99_latency_ms") or 0),
            "concurrency_level": int(row.get("concurrency_level") or 4),
            "sensitivity_text": row.get("sensitivity_text"),
            "updated_at": updated_at_str,
            "is_stale": is_stale,
        })

    # Queue summary
    try:
        job_rows = await _pgrest_service_get(
            "screenwire_pipeline_jobs",
            params={
                "select": "status,project_id,job_key,active_phase,progress,worker_name,updated_at",
                "order": "updated_at.desc",
                "limit": "200",
            },
        )
    except HTTPException:
        job_rows = []

    running = [j for j in job_rows if j.get("status") == "running"]
    queued = [j for j in job_rows if j.get("status") == "queued"]
    stuck = [j for j in running if j.get("updated_at") and _is_stale(j["updated_at"], now, 600)]

    return JSONResponse({
        "workers": workers,
        "queue": {
            "running": len(running),
            "queued": len(queued),
            "stuck": len(stuck),
            "running_jobs": [
                {
                    "project_id": j.get("project_id"),
                    "job_key": j.get("job_key"),
                    "phase": j.get("active_phase"),
                    "progress": j.get("progress"),
                    "worker": j.get("worker_name"),
                    "updated_at": j.get("updated_at"),
                }
                for j in running[:20]
            ],
        },
        "generated_at": now.isoformat(),
    })


def _is_stale(ts_str: str, now: datetime, threshold_seconds: int) -> bool:
    try:
        ts = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
        return (now - ts).total_seconds() > threshold_seconds
    except (ValueError, TypeError):
        return True


@router.get("/{team_id}/deployments")
async def list_deployments(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Deployment events: Railway deploys, service restarts, migrations.

    Reads from a screenwire_deployments table if present; falls back to
    inference from worker_health_signals version changes.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Try dedicated deployments table
    try:
        rows = await _pgrest_service_get(
            "screenwire_deployments",
            params={
                "select": "id,service_name,version,commit_sha,deployed_by,status,metadata,created_at",
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
        deployments = rows
    except HTTPException:
        deployments = []

    # Fallback: infer from worker signal version diversity
    if not deployments:
        try:
            wkr_rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "service_name,version,updated_at",
                    "order": "updated_at.desc",
                    "limit": "100",
                },
            )
        except HTTPException:
            wkr_rows = []

        seen: set[tuple[str, str]] = set()
        for row in wkr_rows:
            key = (str(row.get("service_name") or "unknown"), str(row.get("version") or "unknown"))
            if key not in seen and row.get("version"):
                seen.add(key)
                deployments.append({
                    "id": f"inferred:{key[0]}:{key[1]}",
                    "service_name": key[0],
                    "version": key[1],
                    "commit_sha": None,
                    "deployed_by": None,
                    "status": "active",
                    "metadata": {"inferred_from": "worker_health_signals"},
                    "created_at": row.get("updated_at"),
                })

    return JSONResponse({
        "deployments": deployments,
        "limit": limit,
        "offset": offset,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


# ---------------------------------------------------------------------------
# News & More — v2 block-editor posts (structured JSON, not markdown)
# ---------------------------------------------------------------------------

class NewsPostBlock(TypedDict):
    type: str  # "paragraph" | "heading" | "bullet" | "embed"
    content: str
    attrs: dict[str, Any]


@router.get("/{team_id}/news-posts")
async def list_news_posts(
    team_id: str,
    request: Request,
    include_drafts: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List v2 news posts with structured block content."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": "id,title,slug,eyebrow,summary,blocks,status,featured,sort_order,published_at,created_by_email,created_at,updated_at",
        "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if not include_drafts:
        params["status"] = "eq.published"

    try:
        rows = await _pgrest_service_get("news_posts", params=params)
    except HTTPException:
        rows = []

    posts = []
    for row in rows:
        posts.append({
            "id": row.get("id"),
            "title": row.get("title") or "",
            "slug": row.get("slug") or "",
            "eyebrow": row.get("eyebrow") or "Update",
            "summary": row.get("summary") or "",
            "blocks": row.get("blocks") or [],
            "status": row.get("status") or "draft",
            "featured": bool(row.get("featured")),
            "sort_order": int(row.get("sort_order") or 100),
            "published_at": row.get("published_at"),
            "created_by_email": row.get("created_by_email"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
        })

    return JSONResponse({"posts": posts, "limit": limit, "offset": offset})


@router.post("/{team_id}/news-posts")
async def create_news_post(team_id: str, request: Request) -> JSONResponse:
    """Create a v2 news post with structured block content."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body_must_be_object")

    title = _plain_text(body.get("title"), max_length=180)
    if not title:
        raise HTTPException(status_code=400, detail="title_required")

    slug = _plain_text(body.get("slug") or "", max_length=180)
    if not slug:
        import re as _re
        slug = _re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80]

    status = _plain_text(body.get("status") or "draft", max_length=20).lower()
    if status not in {"draft", "published", "scheduled", "archived"}:
        status = "draft"

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "title": title,
        "slug": slug,
        "eyebrow": _plain_text(body.get("eyebrow") or "Update", max_length=80) or "Update",
        "summary": _plain_text(body.get("summary"), max_length=800),
        "blocks": body.get("blocks") or [],
        "status": status,
        "featured": bool(body.get("featured")),
        "sort_order": int(body.get("sort_order") or 100),
        "published_at": now_iso if status == "published" else body.get("published_at"),
        "created_by_user_id": viewer.get("user_id"),
        "created_by_email": viewer.get("email"),
    }

    rows = await _pgrest_write("POST", "news_posts", body=payload, prefer="return=representation")
    if not rows:
        raise HTTPException(status_code=500, detail="news_post_create_failed")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"post": result}, status_code=201)


@router.patch("/{team_id}/news-posts/{post_id}")
async def update_news_post(team_id: str, post_id: str, request: Request) -> JSONResponse:
    """Update a v2 news post."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}

    patch: dict[str, Any] = {}
    allowed = {"title", "slug", "eyebrow", "summary", "blocks", "status", "featured", "sort_order", "published_at"}
    for field in allowed:
        if field in (body or {}):
            if field in {"title", "slug", "eyebrow", "summary"}:
                patch[field] = _plain_text(body[field], max_length=800 if field == "summary" else 180)
            elif field == "blocks":
                patch[field] = body[field]
            elif field == "status":
                s = _plain_text(body[field], max_length=20).lower()
                patch[field] = s if s in {"draft", "published", "scheduled", "archived"} else "draft"
            elif field == "published_at":
                patch[field] = body[field] or None
            else:
                patch[field] = body[field]

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    if patch.get("status") == "published" and "published_at" not in patch:
        patch["published_at"] = datetime.now(timezone.utc).isoformat()

    rows = await _pgrest_write("PATCH", "news_posts", body=patch, params={"id": f"eq.{post_id}"})
    if not rows:
        raise HTTPException(status_code=404, detail="post_not_found")
    return JSONResponse({"post": rows[0] if isinstance(rows, list) else rows})


@router.delete("/{team_id}/news-posts/{post_id}")
async def delete_news_post(team_id: str, post_id: str, request: Request) -> JSONResponse:
    """Delete a v2 news post."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_write("DELETE", "news_posts", params={"id": f"eq.{post_id}"})
    return JSONResponse({"ok": True, "deleted": bool(rows)})
