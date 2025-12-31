"""Supabase client initialization and management."""

from typing import Optional
from supabase import create_client, Client
from supabase.lib.client_options import ClientOptions

from app.config import settings


# Global client instance
_supabase_client: Optional[Client] = None
_supabase_admin: Optional[Client] = None


async def init_supabase():
    """Initialize Supabase clients on startup."""
    global _supabase_client, _supabase_admin
    
    # Regular client (uses anon key, respects RLS)
    _supabase_client = create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_KEY
    )
    
    # Admin client (uses service key, bypasses RLS)
    _supabase_admin = create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_SERVICE_KEY
    )


async def close_supabase():
    """Close Supabase clients on shutdown."""
    global _supabase_client, _supabase_admin
    _supabase_client = None
    _supabase_admin = None


def get_supabase_client() -> Client:
    """Get the regular Supabase client."""
    if _supabase_client is None:
        raise RuntimeError("Supabase client not initialized")
    return _supabase_client


def get_supabase_admin() -> Client:
    """Get the admin Supabase client (bypasses RLS)."""
    if _supabase_admin is None:
        raise RuntimeError("Supabase admin client not initialized")
    return _supabase_admin


# Type alias for dependency injection
SupabaseClient = Client

