"""
Supabase Client Configuration

Provides database and storage access for the ICB system.
"""

import os
from supabase import create_client, Client
from functools import lru_cache


# Default values from .env
DEFAULT_URL = "https://lhliiwgmksdygnwhrjft.supabase.co"


@lru_cache()
def get_supabase_client() -> Client:
    """Get cached Supabase client instance."""
    url = os.getenv("SUPABASE_URL") or os.getenv("supabase_lucidlines_project_URL") or DEFAULT_URL
    # Try multiple key names for flexibility
    key = (
        os.getenv("SUPABASE_KEY") or
        os.getenv("SUPABASE_ANON_KEY") or
        os.getenv("supabase_publishable_api") or
        ""
    )

    # Clean up URL if needed
    url = url.rstrip('/')

    if not key:
        raise ValueError("Supabase API key required (SUPABASE_KEY or supabase_publishable_api)")

    return create_client(url, key)


def get_supabase() -> Client:
    """Dependency for FastAPI routes."""
    return get_supabase_client()

