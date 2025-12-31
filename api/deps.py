"""
CineProAgent - API Dependencies
Dependency injection for FastAPI routes.
"""

from typing import Optional
from fastapi import Depends, HTTPException, Header

from cinepro.db import SupabaseClient
from cinepro.engine import CineProEngine

# Singleton instances
_db_client: Optional[SupabaseClient] = None
_engine: Optional[CineProEngine] = None


def get_db() -> SupabaseClient:
    """Get or create the Supabase client."""
    global _db_client
    if _db_client is None:
        _db_client = SupabaseClient()
    return _db_client


def get_engine() -> CineProEngine:
    """Get or create the CineProEngine."""
    global _engine
    if _engine is None:
        _engine = CineProEngine(get_db())
    return _engine


async def get_current_user_id(
    authorization: Optional[str] = Header(None)
) -> str:
    """
    Extract user ID from authorization header.
    
    In production, this would validate the JWT token from Supabase Auth.
    For development, accepts a simple user ID or generates a test one.
    """
    if not authorization:
        # Development mode: use a test user ID
        return "00000000-0000-0000-0000-000000000000"
    
    # Remove "Bearer " prefix if present
    token = authorization.replace("Bearer ", "")
    
    if len(token) == 36 and token.count("-") == 4:
        # Looks like a UUID, use it directly (dev mode)
        return token
    
    # In production, validate JWT and extract user_id
    # For now, return a placeholder
    try:
        # TODO: Implement proper JWT validation with Supabase
        # from supabase import create_client
        # client = create_client(url, key)
        # user = client.auth.get_user(token)
        # return user.id
        return "00000000-0000-0000-0000-000000000000"
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization token"
        )

