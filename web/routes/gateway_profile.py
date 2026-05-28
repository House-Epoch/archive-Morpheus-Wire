"""User profile read + update routes.

Profile data is user-owned (display name, social handle, newsletter
opt-in, data-share opt-in, avatar URL) — distinct from access_grants
which stores admin-managed role/permission state.

GET /api/profile  → returns the caller's profile (creates a default row
  if one doesn't exist yet).
PATCH /api/profile → updates the caller's profile fields.

The avatar upload itself lives in PR E; this PR ships the column.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request

from web.admin_console.postgrest import _pgrest_service_get, _pgrest_write


PROFILE_SELECT = (
    "user_id,display_name,social_handle,avatar_url,"
    "newsletter_opt_in,data_share_opt_in,created_at,updated_at"
)


@dataclass
class GatewayProfileDependencies:
    fetch_supabase_user: Callable[[str | None], Awaitable[dict[str, Any] | None]]
    bearer_token_from_request: Callable[[Request], str | None]
    gateway_log: Callable[..., None]


def _serialize_profile(row: dict[str, Any] | None, *, user_id: str) -> dict[str, Any]:
    row = row or {}
    return {
        "user_id": row.get("user_id") or user_id,
        "display_name": row.get("display_name") or "",
        "social_handle": row.get("social_handle") or "",
        "avatar_url": row.get("avatar_url"),
        "newsletter_opt_in": bool(row.get("newsletter_opt_in")),
        "data_share_opt_in": bool(row.get("data_share_opt_in")),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


async def _resolve_user_or_401(request: Request, deps: GatewayProfileDependencies) -> dict[str, Any]:
    token = deps.bearer_token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="auth_required")
    user = await deps.fetch_supabase_user(token)
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="auth_invalid")
    return user


async def _fetch_profile_row(user_id: str) -> dict[str, Any] | None:
    try:
        rows = await _pgrest_service_get(
            "user_profiles",
            params={"select": PROFILE_SELECT, "user_id": f"eq.{user_id}", "limit": "1"},
        )
    except HTTPException:
        return None
    if isinstance(rows, list) and rows:
        return rows[0]
    return None


async def fetch_profile_for_bootstrap(user_id: str) -> dict[str, Any]:
    """Public helper used by /auth/bootstrap to inline profile data."""
    row = await _fetch_profile_row(user_id)
    return _serialize_profile(row, user_id=user_id)


async def get_profile(request: Request, *, deps: GatewayProfileDependencies) -> dict[str, Any]:
    user = await _resolve_user_or_401(request, deps)
    profile = await fetch_profile_for_bootstrap(str(user["id"]))
    return {"profile": profile}


async def patch_profile(request: Request, *, deps: GatewayProfileDependencies) -> dict[str, Any]:
    user = await _resolve_user_or_401(request, deps)
    user_id = str(user["id"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body_must_be_object")

    patch: dict[str, Any] = {}
    if "display_name" in body:
        patch["display_name"] = str(body.get("display_name") or "").strip()[:120]
    if "social_handle" in body:
        patch["social_handle"] = str(body.get("social_handle") or "").strip()[:80]
    if "avatar_url" in body:
        value = body.get("avatar_url")
        patch["avatar_url"] = (str(value).strip()[:2000] or None) if value else None
    if "newsletter_opt_in" in body:
        patch["newsletter_opt_in"] = bool(body.get("newsletter_opt_in"))
    if "data_share_opt_in" in body:
        patch["data_share_opt_in"] = bool(body.get("data_share_opt_in"))

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    existing = await _fetch_profile_row(user_id)
    if existing is None:
        payload = {"user_id": user_id, **patch}
        rows = await _pgrest_write("POST", "user_profiles", body=payload, prefer="return=representation")
    else:
        rows = await _pgrest_write(
            "PATCH",
            "user_profiles",
            body=patch,
            params={"user_id": f"eq.{user_id}"},
        )

    row = rows[0] if isinstance(rows, list) and rows else None
    if row is None:
        deps.gateway_log(logging.WARNING, "profile_update_returned_no_rows", user_id=user_id)
        # Fall back to fetching the row so the client always sees the
        # current persisted state.
        row = await _fetch_profile_row(user_id)

    return {"profile": _serialize_profile(row, user_id=user_id)}


def register_gateway_profile_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayProfileDependencies],
) -> None:
    @app.get("/api/profile")
    async def get_profile_route(request: Request) -> dict[str, Any]:
        return await get_profile(request, deps=deps_factory())

    @app.patch("/api/profile")
    async def patch_profile_route(request: Request) -> dict[str, Any]:
        return await patch_profile(request, deps=deps_factory())
