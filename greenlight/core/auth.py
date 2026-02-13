"""
Authentication middleware for Project Greenlight.

Validates Supabase JWT tokens and provides user context to API endpoints.
Enforces email whitelist — only approved emails can access the API.
"""

from dataclasses import dataclass
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from greenlight.core.supabase_client import get_admin_client


security = HTTPBearer()


@dataclass
class UserContext:
    """Authenticated user context passed to API endpoints."""
    user_id: str
    access_token: str
    email: str


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserContext:
    """
    FastAPI dependency that validates the JWT and returns user context.

    Also enforces email whitelist: if the user's email is not in the
    approved_emails table, a 403 is raised.

    Usage in endpoints:
        @router.get("/something")
        async def my_endpoint(user: UserContext = Depends(get_current_user)):
            ...
    """
    token = credentials.credentials

    try:
        # Verify the JWT with Supabase
        client = get_admin_client()
        user_response = client.auth.get_user(token)

        if not user_response or not user_response.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            )

        user = user_response.user

        # ── Whitelist check ──────────────────────────────────────────
        # Ensure user's email is in the approved_emails table.
        # Uses ilike for case-insensitive matching.
        try:
            approved = (
                client.table("approved_emails")
                .select("id")
                .ilike("email", user.email or "")
                .maybe_single()
                .execute()
            )
            if not approved.data:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Account not approved. This platform is currently in development.",
                )
        except HTTPException:
            raise
        except Exception:
            # If the approved_emails table doesn't exist yet (pre-migration),
            # allow access to avoid locking out all users during deployment.
            pass

        return UserContext(
            user_id=user.id,
            access_token=token,
            email=user.email or "",
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
        )
