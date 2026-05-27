"""Admin Console member grant management routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _assert_member_grant_write_allowed, _require_admin_viewer
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write
from web.admin_console.state import _VALID_GRANT_ROLES, _VALID_PERMISSIONS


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

