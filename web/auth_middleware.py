from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from fastapi import HTTPException, Request, WebSocket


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

    query_token = request.query_params.get("access_token")
    return query_token.strip() or None if query_token else None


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
                payload = response.json()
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
