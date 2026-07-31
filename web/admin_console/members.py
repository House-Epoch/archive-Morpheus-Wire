"""Admin Console member grant management routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _assert_member_grant_write_allowed, _require_admin_viewer
from web.admin_console.postgrest import (
    _ensure_team_member,
    _pgrest_service_get,
    _pgrest_write,
    _service_headers,
    _service_role_config,
)
from web.admin_console.state import _VALID_GRANT_ROLES, _VALID_PERMISSIONS, logger


def _normalize_email(value: Any) -> str:
    return str(value or "").strip().lower()


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _float_value(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _parse_timestamp(value: Any) -> datetime | None:
    text = _normalize_text(value)
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _timestamp_iso(value: Any) -> str | None:
    parsed = _parse_timestamp(value)
    if parsed is None:
        return None
    return parsed.isoformat().replace("+00:00", "Z")


def _latest_timestamp(current: str | None, candidate: Any) -> str | None:
    candidate_dt = _parse_timestamp(candidate)
    if candidate_dt is None:
        return current
    current_dt = _parse_timestamp(current)
    if current_dt is None or candidate_dt > current_dt:
        return candidate_dt.isoformat().replace("+00:00", "Z")
    return current


async def _safe_pgrest_service_get(path: str, *, params: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        rows = await _pgrest_service_get(path, params=params)
    except HTTPException as exc:
        logger.warning(
            "admin_console_member_metrics_source_failed table=%s detail=%s",
            path,
            getattr(exc, "detail", "unknown"),
        )
        return []
    return rows if isinstance(rows, list) else []


async def _fetch_auth_users_by_email(emails: set[str]) -> dict[str, dict[str, Any]]:
    """Return Supabase Auth user metadata keyed by normalized email.

    Access grants are email based, so this lookup bridges grant rows to Auth
    fields such as user id and last_sign_in_at. It is best-effort: unavailable
    Auth Admin metadata should not break member management.
    """
    wanted = {_normalize_email(email) for email in emails if _normalize_email(email)}
    if not wanted:
        return {}

    try:
        url_base, _ = _service_role_config()
        headers = _service_headers()
    except HTTPException as exc:
        logger.warning("admin_console_member_auth_config_missing detail=%s", getattr(exc, "detail", "unknown"))
        return {}

    found: dict[str, dict[str, Any]] = {}
    page = 1
    per_page = 1000
    max_pages = 20
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            while page <= max_pages and len(found) < len(wanted):
                response = await client.get(
                    f"{url_base}/auth/v1/admin/users",
                    headers=headers,
                    params={"page": str(page), "per_page": str(per_page)},
                )
                if response.status_code >= 400:
                    logger.warning(
                        "admin_console_member_auth_lookup_failed status=%s body=%s",
                        response.status_code,
                        response.text[:200],
                    )
                    return found
                try:
                    payload = response.json()
                except ValueError:
                    return found
                users = payload.get("users") if isinstance(payload, dict) else None
                if not isinstance(users, list):
                    return found
                for row in users:
                    if not isinstance(row, dict):
                        continue
                    email = _normalize_email(row.get("email"))
                    if email in wanted:
                        found[email] = row
                if len(users) < per_page:
                    break
                page += 1
    except httpx.HTTPError as exc:
        logger.warning("admin_console_member_auth_lookup_transport error=%s", str(exc)[:200])
    return found


async def _member_operational_metrics(team_id: str, member_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    emails = {_normalize_email(row.get("email")) for row in member_rows if _normalize_email(row.get("email"))}
    metrics: dict[str, dict[str, Any]] = {
        email: {
            "last_activity_at": None,
            "last_sign_in_at": None,
            "total_spent_usd": 0.0,
            "total_cost_usd": 0.0,
        }
        for email in emails
    }
    if not metrics:
        return {}

    auth_users = await _fetch_auth_users_by_email(emails)
    user_id_to_email: dict[str, str] = {}
    for email, auth_user in auth_users.items():
        user_id = _normalize_text(auth_user.get("id"))
        if user_id:
            user_id_to_email[user_id] = email
        metrics[email]["last_sign_in_at"] = _timestamp_iso(auth_user.get("last_sign_in_at"))

    # Admin Console is an internal full-site control panel. The team id on
    # the route is an authorization context, not a tenant filter for member
    # metrics. Older `user_projects` rows also have NULL team_id, so filtering
    # here makes active members look like they have never used the product.
    project_rows = await _safe_pgrest_service_get(
        "user_projects",
        params={
            "select": "id,owner_user_id,owner_email,created_at,updated_at,last_opened_at",
            "order": "updated_at.desc",
            "limit": "5000",
        },
    )
    project_id_to_email: dict[str, str] = {}
    for row in project_rows:
        owner_user_id = _normalize_text(row.get("owner_user_id"))
        owner_email = _normalize_email(row.get("owner_email"))
        email = user_id_to_email.get(owner_user_id) or (owner_email if owner_email in metrics else "")
        project_id = _normalize_text(row.get("id"))
        if not email or not project_id:
            continue
        project_id_to_email[project_id] = email
        for timestamp_key in ("last_opened_at", "updated_at", "created_at"):
            metrics[email]["last_activity_at"] = _latest_timestamp(
                metrics[email]["last_activity_at"],
                row.get(timestamp_key),
            )

    token_rows = await _safe_pgrest_service_get(
        "morpheuswire_token_usage",
        params={
            "select": (
                "id,project_id,team_id,user_id,canonical_cost_usd,"
                "canonical_cost_source,estimated_cost_usd,created_at"
            ),
            "order": "created_at.desc",
            "limit": "50000",
        },
    )
    for row in token_rows:
        email = (
            user_id_to_email.get(_normalize_text(row.get("user_id")))
            or project_id_to_email.get(_normalize_text(row.get("project_id")))
        )
        if not email:
            continue
        canonical = row.get("canonical_cost_usd")
        cost = _float_value(canonical if canonical is not None else row.get("estimated_cost_usd"))
        metrics[email]["total_spent_usd"] += cost
        metrics[email]["total_cost_usd"] += cost
        metrics[email]["last_activity_at"] = _latest_timestamp(metrics[email]["last_activity_at"], row.get("created_at"))

    usage_job_rows = await _safe_pgrest_service_get(
        "morpheuswire_usage_jobs",
        params={
            "select": "id,project_id,team_id,user_id,created_at,started_at,completed_at,updated_at",
            "order": "created_at.desc",
            "limit": "50000",
        },
    )
    for row in usage_job_rows:
        email = (
            user_id_to_email.get(_normalize_text(row.get("user_id")))
            or project_id_to_email.get(_normalize_text(row.get("project_id")))
        )
        if not email:
            continue
        for timestamp_key in ("completed_at", "started_at", "updated_at", "created_at"):
            metrics[email]["last_activity_at"] = _latest_timestamp(
                metrics[email]["last_activity_at"],
                row.get(timestamp_key),
            )

    infra_rows = await _safe_pgrest_service_get(
        "morpheuswire_infra_costs",
        params={
            "select": "id,project_id,team_id,user_id,total_cost_usd,started_at,ended_at,created_at",
            "order": "started_at.desc",
            "limit": "50000",
        },
    )
    for row in infra_rows:
        email = (
            user_id_to_email.get(_normalize_text(row.get("user_id")))
            or project_id_to_email.get(_normalize_text(row.get("project_id")))
        )
        if not email:
            continue
        metrics[email]["total_cost_usd"] += _float_value(row.get("total_cost_usd"))
        for timestamp_key in ("ended_at", "started_at", "created_at"):
            metrics[email]["last_activity_at"] = _latest_timestamp(
                metrics[email]["last_activity_at"],
                row.get(timestamp_key),
            )

    for metric in metrics.values():
        metric["total_spent_usd"] = round(float(metric["total_spent_usd"]), 4)
        metric["total_cost_usd"] = round(float(metric["total_cost_usd"]), 4)
    return metrics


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
    metrics = await _member_operational_metrics(team_id, rows if isinstance(rows, list) else [])
    for row in rows:
        email = _normalize_email(row.get("email"))
        row.update(metrics.get(email, {
            "last_activity_at": None,
            "last_sign_in_at": None,
            "total_spent_usd": 0.0,
            "total_cost_usd": 0.0,
        }))
    return JSONResponse({"members": rows, "limit": limit, "offset": offset})


@router.post("/{team_id}/members")
async def add_member(team_id: str, request: Request) -> JSONResponse:
    """Upsert an access_grant row with an email, role, and permissions."""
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
        permissions = sorted({permission for permission in raw_permissions if permission in _VALID_PERMISSIONS})
    else:
        from web.gateway_app import ROLE_PERMISSIONS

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
            patch["permissions"] = sorted({permission for permission in raw if permission in _VALID_PERMISSIONS})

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
