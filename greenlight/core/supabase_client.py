"""
Supabase client initialization for Project Greenlight.

Two client types:
- Admin client: uses service role key, bypasses RLS (for background pipeline tasks)
- User client: uses anon key + user JWT, respects RLS (for authenticated API requests)
"""

from supabase import create_client, Client
from greenlight.core.config import settings


_admin_client: Client | None = None


def get_admin_client() -> Client:
    """Get the admin (service role) Supabase client. Bypasses RLS."""
    global _admin_client
    if _admin_client is None:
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
    client = create_client(
        settings.supabase_url,
        settings.supabase_anon_key,
    )
    # Set the user's access token for RLS
    client.postgrest.auth(access_token)
    return client
