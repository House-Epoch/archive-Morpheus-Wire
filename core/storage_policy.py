"""Storage authority policy for Morpheus Wire web vs local/testbed paths.

Web deployments (gateway + per-project sidecars with SERVICE_ROLE=web) must
treat Supabase Storage as the only durable media/scaffold authority. Local
disk is a cache, never the serving authority for project assets.
"""

from __future__ import annotations

import os


def service_role() -> str:
    return str(
        os.getenv("MORPHEUSWIRE_SERVICE_ROLE")
        or os.getenv("SCREENWIRE_SERVICE_ROLE")
        or "local"
    ).strip().lower()


def is_web_service_role() -> bool:
    """True for the public web gateway / hosted web containers."""
    if os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1":
        return False
    role = service_role()
    # Worker also pushes to cloud, but may read local project_dir while rendering.
    # "web" and empty/default are cloud-first for serving.
    return role in {"web", ""} or role not in {"worker", "testbed", "cli", "local"}


def env_truthy(name: str, *, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def require_cloud_project_storage() -> bool:
    """When True, project files must be served via cloud signed URLs (no FS).

    Forced for web service role. Can also be forced with
    MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE=1. Explicit 0 disables only when not web
    (workers/tests may opt out).
    """
    if os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1":
        return False
    raw = os.getenv("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE")
    if raw is not None and raw.strip() != "":
        forced = env_truthy("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE", default=True)
        if is_web_service_role() and not forced:
            # Web role cannot opt out — product contract.
            return True
        return forced
    return is_web_service_role()


def should_force_cloud_scaffold() -> bool:
    """Rehydrate project scaffold from Supabase before local reads.

    Default True. Web role always True. Explicit 0 only honored for non-web.
    """
    if os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1":
        return False
    if is_web_service_role():
        return True
    raw = os.getenv("MORPHEUSWIRE_CLOUD_FIRST_SCAFFOLD")
    if raw is None:
        return True
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def supabase_configured() -> bool:
    """True when the Supabase env contract (URL + service role key) is set.

    Same readiness predicate as ``persistence.client.SupabaseSettings.from_env``
    and ``core.idempotency``, kept here as a plain env check so core stays
    layer-neutral instead of importing the persistence layer.
    """
    # Mirror from_env exactly: it rstrips "/" before the emptiness check, so
    # SUPABASE_URL="/" must read as unconfigured here too.
    url = str(os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    service_role_key = str(os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    return bool(url and service_role_key)


__all__ = [
    "env_truthy",
    "is_web_service_role",
    "require_cloud_project_storage",
    "service_role",
    "should_force_cloud_scaffold",
    "supabase_configured",
]
