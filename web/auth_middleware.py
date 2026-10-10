from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from fastapi import HTTPException, Request, WebSocket

# Local dev auth ------------------------------------------------------------
#
# `auth_enabled()` is all-or-nothing: with Supabase keys present every request
# needs a real bearer token, and without them `require_authenticated_user`
# returns 503 auth_not_configured. There is no third state, so the Studio UI
# cannot be exercised locally without signing a real account in against the
# shared Supabase — which also means local UI work runs against production
# data, and automated UI checks need someone to type a password by hand.
#
# This opens exactly one extra door, behind three independent locks:
#   1. MORPHEUSWIRE_LOCAL_DEV_AUTH must be explicitly set (default off);
#   2. the request must arrive from loopback;
#   3. no production marker may be present in the environment.
#
# Any of the three failing falls straight back to normal Supabase auth. The
# door is deliberately awkward to open by accident and impossible to open
# remotely: a deployed instance fails lock 2 for every internet request and
# lock 3 for every request at all.
_LOCAL_DEV_AUTH_FLAG = "MORPHEUSWIRE_LOCAL_DEV_AUTH"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"})
# Presence of any of these means "this is a deployed environment" — refuse
# regardless of the flag, so a stray env var in a deploy config cannot open it.
_PRODUCTION_MARKERS = (
    "RAILWAY_ENVIRONMENT",
    "RAILWAY_PROJECT_ID",
    "RAILWAY_SERVICE_ID",
    "KUBERNETES_SERVICE_HOST",
    "FLY_APP_NAME",
)
# Stable synthetic id. Must satisfy core.project_paths._AUTH_USER_ID_RE (UUID
# with version 1-8 and variant 8/9/a/b) or every project path built for this
# user is rejected downstream.
_LOCAL_DEV_USER_ID = "00000000-0000-4000-8000-000000000001"


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def local_dev_auth_enabled() -> bool:
    """Is the localhost-only dev auth door open in this process?"""
    if not _truthy(os.getenv(_LOCAL_DEV_AUTH_FLAG)):
        return False
    return not any(os.getenv(marker) for marker in _PRODUCTION_MARKERS)


def _request_is_loopback(request: Request | WebSocket) -> bool:
    client = getattr(request, "client", None)
    host = str(getattr(client, "host", "") or "").strip().lower()
    return host in _LOOPBACK_HOSTS


def local_dev_user_id() -> str:
    """The id the local dev user assumes.

    Overridable because projects live at ``projects_root/<owner_id>/<project>``
    and are listed by owner, so the default synthetic id sees an empty studio.
    Pointing it at an existing local owner is what makes the UI usable offline.

    An override that is not a valid auth-user UUID is ignored rather than
    honoured: ``core.project_paths`` rejects malformed ids when building
    project paths, and failing there produces a confusing 500 far from the
    typo that caused it.
    """
    override = str(os.getenv("MORPHEUSWIRE_LOCAL_DEV_USER_ID") or "").strip()
    if override:
        from core.project_paths import _AUTH_USER_ID_RE

        if _AUTH_USER_ID_RE.match(override):
            return override
    return _LOCAL_DEV_USER_ID


def local_dev_user(request: Request | WebSocket) -> dict[str, Any] | None:
    """A synthetic local user, or None when any lock is closed."""
    if not local_dev_auth_enabled() or not _request_is_loopback(request):
        return None
    email = str(os.getenv("MORPHEUSWIRE_LOCAL_DEV_EMAIL") or "local-dev@localhost").strip()
    return {
        "id": local_dev_user_id(),
        "email": email,
        "app_metadata": {"provider": "local-dev"},
        "user_metadata": {"local_dev": True},
    }


@dataclass(frozen=True)
class AuthMiddlewareDependencies:
    auth_enabled: Callable[[], bool]
    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    get_http_client: Callable[[], httpx.AsyncClient]
    normalize_email: Callable[[str | None], str]
    gateway_log: Callable[..., None]
    max_attempts: int = 3
    retry_delay_seconds: float = 0.2


class SupabaseAuthTransientError(RuntimeError):
    """Supabase GoTrue was unreachable or returned 5xx/429."""


def bearer_token_from_request(request: Request | WebSocket) -> str | None:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip() or None

    # Browser WebSockets cannot attach an Authorization header. Accept the
    # credential as a non-negotiated offered subprotocol so it stays out of
    # the URL (and therefore out of connection-error messages). The gateway
    # negotiates only ``morpheuswire-v1``; this value is used for auth only.
    offered_protocols = request.headers.get("sec-websocket-protocol", "")
    protocol_prefix = "morpheuswire-bearer."
    for offered in offered_protocols.split(","):
        candidate = offered.strip()
        if candidate.startswith(protocol_prefix):
            token = candidate[len(protocol_prefix) :].strip()
            if token:
                return token

    if not _query_token_allowed(request):
        return None
    query_token = request.query_params.get("access_token")
    return query_token.strip() or None if query_token else None


# `<img>`/`<video>`/download URLs cannot carry an Authorization header, so
# the Studio stamps `?access_token=` onto exactly these paths
# (`shouldAttachAccessToken` in apps/morpheus-studio/src/services/api.ts).
# Accepting the query credential anywhere else meant a JWT in any pasted
# or logged URL authenticated every route (2026-09-04 Production Audit,
# A-2). Mutations never read it.
_QUERY_TOKEN_PATH_RE = re.compile(
    r"^(?:/bridge/projects/"
    r"|/share/"
    r"|/api/projects/[^/]+/(?:file|thumbnail|archive)"
    r"|/runtime/[^/]+/api/projects/[^/]+/(?:file|thumbnail|archive))"
)


def _query_token_allowed(request: Request | WebSocket) -> bool:
    method = str(getattr(request, "method", "GET") or "GET").upper()
    if method not in {"GET", "HEAD"}:
        return False
    path = str(getattr(getattr(request, "url", None), "path", "") or "")
    return bool(_QUERY_TOKEN_PATH_RE.match(path))


access_token_from_request = bearer_token_from_request


async def fetch_supabase_user(
    access_token: str | None,
    *,
    deps: AuthMiddlewareDependencies,
) -> dict[str, Any] | None:
    """Resolve the Supabase user for an access token.

    Returns None for anonymous/invalid sessions and raises
    SupabaseAuthTransientError for retryable Supabase failures.
    """
    if not deps.auth_enabled() or not access_token:
        return None

    headers = {
        "apikey": deps.supabase_anon_key,
        "Authorization": f"Bearer {access_token}",
    }
    url = f"{deps.supabase_url}/auth/v1/user"

    last_transient: Exception | None = None
    for attempt in range(1, max(1, deps.max_attempts) + 1):
        try:
            client = deps.get_http_client()
            response = await client.get(url, headers=headers, timeout=10.0)
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_transient = exc
            if attempt < deps.max_attempts:
                await asyncio.sleep(deps.retry_delay_seconds * (2 ** (attempt - 1)))
                continue
            raise SupabaseAuthTransientError(f"transport: {exc}") from exc

        status = response.status_code
        if 200 <= status < 300:
            try:
                payload = response.json()
            except ValueError as exc:
                last_transient = exc
                if attempt < deps.max_attempts:
                    await asyncio.sleep(deps.retry_delay_seconds * (2 ** (attempt - 1)))
                    continue
                raise SupabaseAuthTransientError(
                    f"non-JSON 2xx body from /auth/v1/user: {exc}"
                ) from exc
            if isinstance(payload, dict):
                return payload
            return None
        if status in (401, 403):
            return None
        if status == 429 or 500 <= status < 600:
            last_transient = RuntimeError(f"auth endpoint {status}")
            if attempt < deps.max_attempts:
                await asyncio.sleep(deps.retry_delay_seconds * (2 ** (attempt - 1)))
                continue
            raise SupabaseAuthTransientError(f"status={status}")
        return None

    if last_transient is not None:
        raise SupabaseAuthTransientError(str(last_transient)) from last_transient
    return None


async def supabase_admin_has_user(
    email: str,
    *,
    deps: AuthMiddlewareDependencies,
) -> bool:
    """Check whether a Supabase auth.users row exists for an email."""
    if not deps.auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    normalized = deps.normalize_email(email)
    if not normalized:
        return False
    headers = {
        "apikey": deps.supabase_service_role_key,
        "Authorization": f"Bearer {deps.supabase_service_role_key}",
    }
    page = 1
    per_page = 1000
    try:
        client = deps.get_http_client()
        # GoTrue's admin list accepts `filter` (an ILIKE over email and
        # phone). One filtered page answers the common case; the unfiltered
        # walk below runs only when that page is full without an exact
        # match, which is what a server that ignores `filter` returns. The
        # walk used to page the whole user list, 1,000 rows at a time, for
        # every sign-in form keystroke (2026-09-04 Production Audit, A-3).
        filtered = await client.get(
            f"{deps.supabase_url}/auth/v1/admin/users",
            headers=headers,
            params={"page": "1", "per_page": str(per_page), "filter": normalized},
            timeout=10.0,
        )
        if filtered.status_code < 400:
            try:
                filtered_payload = await asyncio.to_thread(filtered.json)
            except ValueError:
                filtered_payload = None
            filtered_users = (
                filtered_payload.get("users") if isinstance(filtered_payload, dict) else None
            )
            if isinstance(filtered_users, list):
                for row in filtered_users:
                    if str((row or {}).get("email") or "").lower() == normalized:
                        return True
                if len(filtered_users) < per_page:
                    return False
        while True:
            response = await client.get(
                f"{deps.supabase_url}/auth/v1/admin/users",
                headers=headers,
                params={"page": str(page), "per_page": str(per_page)},
                timeout=10.0,
            )
            if response.status_code >= 400:
                deps.gateway_log(
                    logging.WARNING,
                    "supabase_admin_user_lookup_failed",
                    email=normalized,
                    status_code=response.status_code,
                    body=response.text[:200],
                )
                return False
            try:
                payload = await asyncio.to_thread(response.json)
            except ValueError:
                return False
            users = payload.get("users") if isinstance(payload, dict) else None
            if not isinstance(users, list):
                return False
            for row in users:
                row_email = str((row or {}).get("email") or "").lower()
                if row_email == normalized:
                    return True
            if len(users) < per_page:
                return False
            page += 1
    except httpx.HTTPError as exc:
        deps.gateway_log(
            logging.WARNING,
            "supabase_admin_user_lookup_transport",
            email=normalized,
            error=str(exc),
        )
        return False


async def require_authenticated_user(
    request: Request | WebSocket,
    *,
    deps: AuthMiddlewareDependencies,
) -> dict[str, Any]:
    """FastAPI dependency that resolves and caches the authenticated user."""
    cached = getattr(getattr(request, "state", None), "auth_user", None)
    if isinstance(cached, dict) and cached.get("id"):
        return cached

    # In local/offline mode (auth not enabled), there is no authentication.
    # Return immediately without requiring tokens or synthetic authorization doors.
    if not deps.auth_enabled():
        unauthed = {"id": "local", "email": "local@localhost", "role": "admin", "app_metadata": {}, "user_metadata": {}}
        state = getattr(request, "state", None)
        if state is not None:
            try:
                state.auth_user = unauthed
            except AttributeError:
                pass
        return unauthed

    # Checked before the Supabase round trip: when the local door is open there
    # is no token to exchange, and calling GoTrue anyway would just add latency
    # and log noise to every local request.
    dev_user = local_dev_user(request)
    if dev_user is not None:
        deps.gateway_log(
            logging.WARNING,
            "local_dev_auth_user_granted",
            user_id=dev_user["id"],
            email=dev_user["email"],
            detail=(
                "Request authenticated by MORPHEUSWIRE_LOCAL_DEV_AUTH, not Supabase. "
                "Loopback only; never enabled in a deployed environment."
            ),
        )
        state = getattr(request, "state", None)
        if state is not None:
            try:
                state.auth_user = dev_user
            except AttributeError:  # pragma: no cover - defensive; WebSocket state etc.
                pass
        return dev_user

    token = bearer_token_from_request(request)
    try:
        user = await fetch_supabase_user(token, deps=deps)
    except SupabaseAuthTransientError as exc:
        deps.gateway_log(
            logging.WARNING,
            "supabase_auth_transient",
            error=str(exc),
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication backend temporarily unavailable. Please retry.",
            headers={"Retry-After": "2"},
        ) from exc
    if not deps.auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Authentication required.")

    state = getattr(request, "state", None)
    if state is not None:
        try:
            state.auth_user = user
        except AttributeError:  # pragma: no cover - defensive; WebSocket state etc.
            pass
    return user
