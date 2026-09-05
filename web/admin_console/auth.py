"""Authentication and authorization dependencies for Admin Console routes."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from web.admin_console.state import (
    _INTERNAL_GRANT_ROLES,
    _MEMBER_TIER_PERMISSIONS,
    logger,
)

# Allow-list of roles that may access ANY Admin Console endpoint.
#
# Per the 2026-05-01 architectural clarification: there is ONE owning
# team (the internal Morpheus Wire organization), and Admin Console is an
# internal staff tool. External tiers (premium/basic/member/beta_user/
# trial/locked) get news + updates + build visibility only; they MUST
# NOT see costs, jobs, requests, infra spend, or any other internal-ops
# data. The role gate enforces that hard line at the auth boundary.
# The owner restricts the console to admins. Promoter permissions do not
# authorize console navigation or direct calls to its endpoints.
_CONSOLE_ACCESS_ROLES = {"super_admin", "admin"}


def _require_bearer(request: Request) -> str:
    # Lazy import avoids a circular dependency at module load time.
    from web.gateway_app import auth_enabled, bearer_token_from_request

    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    token = bearer_token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="missing_bearer_token")
    return token


async def _fetch_viewer(request: Request) -> dict[str, Any]:
    from web.gateway_app import (
        SUPER_ADMIN_EMAILS,
        SupabaseAuthTransientError,
        fetch_access_grants,
        fetch_supabase_user,
        normalize_email,
    )

    token = _require_bearer(request)
    try:
        user = await fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        logger.warning("admin_console_auth_transient error=%s", exc)
        raise HTTPException(
            status_code=503,
            detail="auth_backend_transient",
            headers={"Retry-After": "2"},
        ) from exc
    if not user:
        raise HTTPException(status_code=401, detail="unauthenticated")

    email = normalize_email(str(user.get("email") or ""))
    if email in SUPER_ADMIN_EMAILS:
        role = "super_admin"
    else:
        try:
            grants = await fetch_access_grants(email) if email else []
        except Exception as exc:
            logger.warning("admin_console_role_lookup_failed email=%s error=%s", email or "?", exc)
            grants = []
        role = (grants[0].get("role") if grants else "locked") or "locked"
    if role not in _CONSOLE_ACCESS_ROLES:
        logger.info(
            "admin_console_access_denied email=%s role=%s path=%s",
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
    from web.gateway_app import (
        ROLE_PRIORITY,
        SUPER_ADMIN_EMAILS,
        fetch_access_grants,
        normalize_email,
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


async def _require_console_viewer(request: Request) -> dict[str, Any]:
    """Fetch viewer and verify they hold an elevated console role."""
    viewer = await _fetch_viewer(request)
    from web.gateway_app import SUPER_ADMIN_EMAILS, fetch_access_grants, normalize_email

    email = normalize_email(str(viewer["user"].get("email") or ""))
    if email in SUPER_ADMIN_EMAILS:
        viewer["role"] = "super_admin"
        viewer["email"] = email
        return viewer
    grants = await fetch_access_grants(email)
    role = (grants[0].get("role") if grants else "locked") or "locked"
    if role not in _CONSOLE_ACCESS_ROLES:
        logger.info(
            "admin_console_access_denied email=%s role=%s",
            email or "(unknown)",
            role,
        )
        raise HTTPException(status_code=403, detail="console_access_required")
    viewer["role"] = role
    viewer["email"] = email
    return viewer


async def _require_trial_invite_viewer(request: Request) -> dict[str, Any]:
    """Trial invites through the console require an administrator."""
    viewer = await _fetch_viewer(request)
    if viewer.get("role") not in _CONSOLE_ACCESS_ROLES:
        raise HTTPException(status_code=403, detail="console_access_required")
    return viewer


def _viewer_is_super_admin(viewer: dict[str, Any]) -> bool:
    return viewer.get("role") == "super_admin"


async def _require_super_admin_viewer(request: Request) -> dict[str, Any]:
    """Charge rates and other money-write surfaces. Super-admin only."""
    viewer = await _require_console_viewer(request)
    if not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required")
    return viewer


def _assert_member_grant_write_allowed(
    viewer: dict[str, Any],
    *,
    role: str | None = None,
    permissions: list[str] | None = None,
    existing_role: str | None = None,
) -> None:
    """Admins may manage external member tiers only."""
    if _viewer_is_super_admin(viewer):
        return

    if existing_role in _INTERNAL_GRANT_ROLES or role in _INTERNAL_GRANT_ROLES:
        raise HTTPException(status_code=403, detail="super_admin_required_for_internal_roles")

    if permissions is not None:
        elevated = sorted(set(permissions) - _MEMBER_TIER_PERMISSIONS)
        if elevated:
            raise HTTPException(status_code=403, detail="super_admin_required_for_elevated_permissions")
