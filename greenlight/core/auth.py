"""
Authentication middleware for Project Greenlight.

Validates Supabase JWT tokens and provides user context to API endpoints.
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
