"""User profile read + update routes.

Profile data is user-owned (display name, social handle, newsletter
opt-in, data-share opt-in, avatar URL) — distinct from access_grants
which stores admin-managed role/permission state.

GET /api/profile  → returns the caller's profile, synthesizing defaults
  if no row exists yet. The row is only persisted on the first PATCH /
  avatar upload — GET is a pure read so a viewer can preview the page
  without creating side-effect rows.
PATCH /api/profile → upserts the caller's profile fields.
POST /api/profile/avatar → uploads an avatar and upserts the row.
DELETE /api/profile/avatar → removes the avatar object + clears the URL.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile

from web.admin_console.postgrest import _pgrest_service_get, _pgrest_write


PROFILE_SELECT = (
    "user_id,display_name,social_handle,avatar_url,"
    "newsletter_opt_in,data_share_opt_in,phase_complete_email_opt_in,"
    "created_at,updated_at"
)

AVATAR_BUCKET = "avatars"
AVATAR_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
AVATAR_ALLOWED_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}


@dataclass
class _StorageSettings:
    url: str
    service_role_key: str

    @classmethod
    def from_env(cls) -> "_StorageSettings | None":
        url = str(os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
        key = str(os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not url or not key:
            return None
        return cls(url=url, service_role_key=key)


@dataclass
class GatewayProfileDependencies:
    fetch_supabase_user: Callable[[str | None], Awaitable[dict[str, Any] | None]]
    bearer_token_from_request: Callable[[Request], str | None]
    gateway_log: Callable[..., None]


def _serialize_profile(row: dict[str, Any] | None, *, user_id: str) -> dict[str, Any]:
    row = row or {}
    # Column default is true, so a missing row (profile never persisted)
    # must serialize as opted-in — bool(None) would silently flip it off.
    phase_emails = row.get("phase_complete_email_opt_in")
    return {
        "user_id": row.get("user_id") or user_id,
        "display_name": row.get("display_name") or "",
        "social_handle": row.get("social_handle") or "",
        "avatar_url": row.get("avatar_url"),
        "newsletter_opt_in": bool(row.get("newsletter_opt_in")),
        "data_share_opt_in": bool(row.get("data_share_opt_in")),
        "phase_complete_email_opt_in": True if phase_emails is None else bool(phase_emails),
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


def _validated_profile_row(rows: Any, *, user_id: str, detail: str = "profile_unavailable") -> dict[str, Any] | None:
    if not isinstance(rows, list) or len(rows) > 1:
        raise HTTPException(status_code=503, detail=detail)
    if not rows:
        return None
    row = rows[0]
    if not isinstance(row, dict) or str(row.get("user_id") or "") != user_id:
        raise HTTPException(status_code=503, detail=detail)
    return row


async def _fetch_profile_row(user_id: str) -> dict[str, Any] | None:
    try:
        rows = await _pgrest_service_get(
            "user_profiles",
            params={"select": PROFILE_SELECT, "user_id": f"eq.{user_id}", "limit": "1"},
        )
    except (HTTPException, httpx.HTTPError, ValueError) as exc:
        # An unavailable read is not evidence that the user never saved a
        # profile. In particular, do not let PATCH interpret it as INSERT.
        raise HTTPException(status_code=503, detail="profile_unavailable") from exc
    return _validated_profile_row(rows, user_id=user_id)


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
        if not isinstance(body.get("newsletter_opt_in"), bool):
            raise HTTPException(status_code=422, detail="newsletter_opt_in_must_be_boolean")
        patch["newsletter_opt_in"] = body["newsletter_opt_in"]
    if "phase_complete_email_opt_in" in body:
        if not isinstance(body.get("phase_complete_email_opt_in"), bool):
            raise HTTPException(
                status_code=422, detail="phase_complete_email_opt_in_must_be_boolean"
            )
        patch["phase_complete_email_opt_in"] = body["phase_complete_email_opt_in"]
    if "data_share_opt_in" in body:
        raise HTTPException(
            status_code=409,
            detail="use_/api/account/privacy-preferences_for_improvement_submission",
        )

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

    row = _validated_profile_row(rows, user_id=user_id, detail="profile_update_unconfirmed")
    if row is None:
        deps.gateway_log(logging.WARNING, "profile_update_returned_no_rows", user_id=user_id)
        # Fall back to fetching the row so the client always sees the
        # current persisted state.
        row = await _fetch_profile_row(user_id)

    if row is None or any(row.get(field) != value for field, value in patch.items()):
        raise HTTPException(status_code=503, detail="profile_update_unconfirmed")

    return {"profile": _serialize_profile(row, user_id=user_id)}


async def _supabase_storage_put(
    settings: _StorageSettings,
    *,
    bucket: str,
    object_path: str,
    data: bytes,
    content_type: str,
) -> None:
    encoded = quote(object_path, safe="/")
    headers = {
        "apikey": settings.service_role_key,
        "Authorization": f"Bearer {settings.service_role_key}",
        "x-upsert": "true",
        "content-type": content_type,
        "cache-control": "3600",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.put(
            f"{settings.url}/storage/v1/object/{bucket}/{encoded}",
            headers=headers,
            content=data,
        )
    if response.status_code >= 400:
        raise RuntimeError(
            "Supabase avatar upload failed: "
            f"{bucket}/{object_path} -> {response.status_code} {response.text[:200]}"
        )


def _avatar_public_url(settings: _StorageSettings, object_path: str) -> str:
    encoded = quote(object_path, safe="/")
    return f"{settings.url}/storage/v1/object/public/{AVATAR_BUCKET}/{encoded}"


async def upload_avatar(
    request: Request,
    file: UploadFile,
    *,
    deps: GatewayProfileDependencies,
) -> dict[str, Any]:
    user = await _resolve_user_or_401(request, deps)
    user_id = str(user["id"])

    content_type = (file.content_type or "").lower().split(";")[0].strip()
    extension = AVATAR_ALLOWED_TYPES.get(content_type)
    if not extension:
        raise HTTPException(status_code=415, detail="unsupported_image_type")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty_file")
    if len(data) > AVATAR_MAX_BYTES:
        raise HTTPException(status_code=413, detail="file_too_large")

    settings = _StorageSettings.from_env()
    if settings is None:
        raise HTTPException(status_code=503, detail="storage_not_configured")

    # One canonical object per user so re-uploads overwrite cleanly. The
    # ?v= query string in the returned URL busts the CDN cache so the
    # avatar updates immediately in the user's UI.
    object_path = f"{user_id}/avatar.{extension}"
    try:
        await _supabase_storage_put(
            settings,
            bucket=AVATAR_BUCKET,
            object_path=object_path,
            data=data,
            content_type=content_type,
        )
    except RuntimeError as exc:
        deps.gateway_log(logging.WARNING, "avatar_upload_failed", user_id=user_id, error=str(exc)[:300])
        raise HTTPException(status_code=502, detail="avatar_upload_failed") from exc

    # Cache-buster so the browser fetches the new image even if the URL
    # would otherwise look identical to the prior one. Combines the
    # current wall-clock epoch (monotonic across uploads) with random
    # bytes (uniqueness if two uploads land in the same millisecond),
    # both kept short for URL readability.
    cache_key = f"{int(time.time())}{os.urandom(2).hex()}"
    public_url = f"{_avatar_public_url(settings, object_path)}?v={cache_key}"

    existing = await _fetch_profile_row(user_id)
    patch = {"avatar_url": public_url}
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

    row = _validated_profile_row(rows, user_id=user_id, detail="profile_update_unconfirmed")
    if row is None:
        row = await _fetch_profile_row(user_id)

    if row is None or row.get("avatar_url") != public_url:
        raise HTTPException(status_code=503, detail="profile_update_unconfirmed")

    return {"profile": _serialize_profile(row, user_id=user_id), "avatar_url": public_url}


async def delete_avatar(
    request: Request,
    *,
    deps: GatewayProfileDependencies,
) -> dict[str, Any]:
    user = await _resolve_user_or_401(request, deps)
    user_id = str(user["id"])

    settings = _StorageSettings.from_env()
    if settings is not None:
        # Best-effort delete — if the object never existed, the storage
        # 404 is fine; the row update is what matters.
        for extension in set(AVATAR_ALLOWED_TYPES.values()):
            object_path = f"{user_id}/avatar.{extension}"
            encoded = quote(object_path, safe="/")
            headers = {
                "apikey": settings.service_role_key,
                "Authorization": f"Bearer {settings.service_role_key}",
            }
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    await client.delete(
                        f"{settings.url}/storage/v1/object/{AVATAR_BUCKET}/{encoded}",
                        headers=headers,
                    )
            except Exception as exc:  # noqa: bare-except-ok — best-effort cleanup
                deps.gateway_log(
                    logging.INFO,
                    "avatar_delete_object_failed",
                    user_id=user_id,
                    error=str(exc)[:200],
                )

    rows = await _pgrest_write(
        "PATCH",
        "user_profiles",
        body={"avatar_url": None},
        params={"user_id": f"eq.{user_id}"},
    )
    row = _validated_profile_row(rows, user_id=user_id, detail="profile_update_unconfirmed")
    if row is None:
        row = await _fetch_profile_row(user_id)
    if row is not None and row.get("avatar_url") is not None:
        raise HTTPException(status_code=503, detail="profile_update_unconfirmed")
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

    @app.post("/api/profile/avatar")
    async def upload_avatar_route(
        request: Request,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        return await upload_avatar(request, file, deps=deps_factory())

    @app.delete("/api/profile/avatar")
    async def delete_avatar_route(request: Request) -> dict[str, Any]:
        return await delete_avatar(request, deps=deps_factory())
