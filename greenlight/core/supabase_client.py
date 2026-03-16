"""
Supabase client initialization for Project Greenlight.

Two client types:
- Admin client: uses service role key, bypasses RLS (for background pipeline tasks)
- User client: uses anon key + user JWT, respects RLS (for authenticated API requests)

Connection pooling:
- If SUPABASE_POOL_URL is set, it can be used for direct database connections
- Otherwise, connections go through the standard API URL
"""

import time
import logging
from functools import wraps

from supabase import create_client, Client
from greenlight.core.config import settings
from greenlight.core.constants import DB_RETRY_ATTEMPTS, DB_RETRY_DELAY_BASE

logger = logging.getLogger(__name__)


_admin_client: Client | None = None


def _validate_supabase_config():
    """Validate Supabase configuration is present."""
    if not settings.supabase_url:
        raise RuntimeError("SUPABASE_URL environment variable is required")
    if not settings.supabase_anon_key:
        raise RuntimeError("SUPABASE_ANON_KEY environment variable is required")


def with_retry(max_attempts: int = DB_RETRY_ATTEMPTS, base_delay: float = DB_RETRY_DELAY_BASE):
    """Decorator to add retry logic to Supabase operations."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt < max_attempts - 1:
                        delay = base_delay * (2 ** attempt)
                        logger.warning(
                            f"Supabase operation failed (attempt {attempt + 1}/{max_attempts}): {e}. "
                            f"Retrying in {delay:.1f}s..."
                        )
                        time.sleep(delay)
                    else:
                        logger.error(f"Supabase operation failed after {max_attempts} attempts: {e}")
            raise last_exception
        return wrapper
    return decorator


@with_retry(max_attempts=3)
def get_admin_client() -> Client:
    """Get the admin (service role) Supabase client. Bypasses RLS."""
    global _admin_client
    if _admin_client is None:
        _validate_supabase_config()
        if not settings.supabase_service_key:
            raise RuntimeError("SUPABASE_SERVICE_KEY environment variable is required for admin operations")
        try:
            _admin_client = create_client(
                settings.supabase_url,
                settings.supabase_service_key,
            )
        except Exception as e:
            logger.error(f"Failed to create admin Supabase client: {e}")
            raise
    return _admin_client


@with_retry(max_attempts=3)
def get_user_client(access_token: str) -> Client:
    """
    Create a per-request Supabase client using the user's JWT.
    This client respects Row Level Security policies.
    """
    _validate_supabase_config()
    try:
        client = create_client(
            settings.supabase_url,
            settings.supabase_anon_key,
        )
        # Set the user's access token for RLS
        client.postgrest.auth(access_token)
        return client
    except Exception as e:
        logger.error(f"Failed to create user Supabase client: {e}")
        raise


def get_pool_url() -> str | None:
    """Get the connection pooler URL if configured, otherwise None."""
    return settings.supabase_pool_url if settings.supabase_pool_url else None
