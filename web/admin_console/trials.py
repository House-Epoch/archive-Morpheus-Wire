"""Admin Console trial grant and invite routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer, _require_trial_invite_viewer
from web.admin_console.content import _hash_trial_invite_token, _new_trial_invite_token, _trial_invite_url
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write
from web.admin_console.state import logger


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
    """Grant time-boxed trial access to an email."""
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

    from web.gateway_app import ROLE_PERMISSIONS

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
        "admin_console_trial_granted email=%s granted_by=%s role=%s expires_at=%s invite_id=%s",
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

