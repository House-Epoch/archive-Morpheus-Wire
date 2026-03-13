"""
Supabase client initialization for Project Greenlight.

Two client types:
- Admin client: uses service role key, bypasses RLS (for background pipeline tasks)
- User client: uses anon key + user JWT, respects RLS (for authenticated API requests)

Connection pooling:
- If SUPABASE_POOL_URL is set, it can be used for direct database connections
- Otherwise, connections go through the standard API URL
"""

from supabase import create_client, Client
from greenlight.core.config import settings


_admin_client: Client | None = None


def _validate_supabase_config():
    """Validate Supabase configuration is present."""
    if not settings.supabase_url:
        raise RuntimeError("SUPABASE_URL environment variable is required")
    if not settings.supabase_anon_key:
        raise RuntimeError("SUPABASE_ANON_KEY environment variable is required")


def get_admin_client() -> Client:
    """Get the admin (service role) Supabase client. Bypasses RLS."""
    global _admin_client
    if _admin_client is None:
        _validate_supabase_config()
        if not settings.supabase_service_key:
            raise RuntimeError("SUPABASE_SERVICE_KEY environment variable is required for admin operations")
        _admin_client = create_client(
            settings.supabase_url,
            settings.supabase_service_key,
        )
    return _admin_client


def get_user_client(access_token: str) -> Client:
    """
    Create a per-request Supabase client using the user's JWT.
    This client respects Row Level Security policies.
    """
    _validate_supabase_config()
    client = create_client(
        settings.supabase_url,
        settings.supabase_anon_key,
    )
    # Set the user's access token for RLS
    client.postgrest.auth(access_token)
    return client


def get_pool_url() -> str | None:
    """Get the connection pooler URL if configured, otherwise None."""
    return settings.supabase_pool_url if settings.supabase_pool_url else None
