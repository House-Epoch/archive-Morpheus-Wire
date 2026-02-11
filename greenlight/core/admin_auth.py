"""
Admin authentication dependencies for Project Greenlight.

Provides FastAPI dependencies that check if the authenticated user
is in the admin_users whitelist table.
"""

from fastapi import Depends, HTTPException, status
from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.supabase_client import get_admin_client


async def require_admin(
    user: UserContext = Depends(get_current_user),
) -> UserContext:
    """
    FastAPI dependency that validates the user is an admin.

    Usage:
        @router.get("/admin/users")
        async def list_users(admin: UserContext = Depends(require_admin)):
            ...
    """
    client = get_admin_client()

    result = (
        client.table("admin_users")
        .select("id, role")
        .eq("user_id", user.user_id)
        .maybe_single()
        .execute()
    )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    return user


async def require_super_admin(
    user: UserContext = Depends(get_current_user),
) -> UserContext:
    """Require super_admin role (for managing other admins)."""
    client = get_admin_client()

    result = (
        client.table("admin_users")
        .select("id, role")
        .eq("user_id", user.user_id)
        .maybe_single()
        .execute()
    )

    if not result.data or result.data.get("role") != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super admin access required",
        )

    return user
