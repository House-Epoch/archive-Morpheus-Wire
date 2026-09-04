"""PostgREST access helpers for Admin Console routes."""

from __future__ import annotations

import asyncio
import hashlib
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import HTTPException

from web.admin_console.state import logger

# One pooled client per event loop instead of a new client (TCP + TLS
# handshake) per query: a console load issues about 200 of these
# (2026-09-04 audit, L-5). Keyed by loop identity; the entry keeps the loop
# object alive so its id cannot be recycled while the client is cached.
_CLIENTS: dict[int, tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = {}
_CLIENT_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_CLIENT_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=10)


def _shared_client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    entry = _CLIENTS.get(id(loop))
    if entry is None or entry[0] is not loop or entry[1].is_closed:
        client = httpx.AsyncClient(timeout=_CLIENT_TIMEOUT, limits=_CLIENT_LIMITS)
        _CLIENTS[id(loop)] = (loop, client)
        return client
    return entry[1]


@asynccontextmanager
async def _client_scope() -> AsyncIterator[httpx.AsyncClient]:
    """Drop-in for ``async with httpx.AsyncClient(...) as client`` that reuses the pool."""
    yield _shared_client()


def _error_evidence(response: httpx.Response) -> tuple[str | None, int, str | None]:
    code: str | None = None
    try:
        payload = response.json()
        if isinstance(payload, dict):
            code = str(payload.get("code") or "").strip() or None
    except ValueError:
        pass
    content = response.content or b""
    return code, len(content), hashlib.sha256(content).hexdigest() if content else None


def _supabase_config() -> tuple[str, str]:
    from web.gateway_app import SUPABASE_ANON_KEY, SUPABASE_URL

    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="supabase_not_configured")
    return SUPABASE_URL, SUPABASE_ANON_KEY


def _service_role_config() -> tuple[str, str]:
    from web.gateway_app import SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL

    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(status_code=503, detail="supabase_not_configured")
    return SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY


def _auth_headers(token: str) -> dict[str, str]:
    _, anon = _supabase_config()
    return {
        "apikey": anon,
        "Authorization": f"Bearer {token}",
    }


def _service_headers() -> dict[str, str]:
    _, key = _service_role_config()
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }


async def _pgrest_write(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | list[dict[str, Any]] | None = None,
    params: dict[str, Any] | None = None,
    prefer: str = "return=representation",
) -> Any:
    """Issue a PostgREST write using the service-role key."""
    url_base, _ = _service_role_config()
    headers = {
        **_service_headers(),
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    async with _client_scope() as client:
        response = await client.request(
            method,
            f"{url_base}/rest/v1/{path.lstrip('/')}",
            headers=headers,
            params=params or {},
            json=body,
        )
    if response.status_code >= 400:
        code, response_bytes, response_sha256 = _error_evidence(response)
        logger.warning(
            "admin_console_pgrest_write_failed method=%s path=%s status=%s code=%s response_bytes=%s response_sha256=%s",
            method,
            path,
            response.status_code,
            code,
            response_bytes,
            response_sha256,
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_write_failed")
    try:
        return response.json()
    except Exception:  # noqa: bare-except-ok
        return []


async def _pgrest_service_get(
    path: str,
    *,
    params: dict[str, Any] | None = None,
) -> Any:
    """Issue a PostgREST read using the service-role key."""
    url_base, _ = _service_role_config()
    headers = {**_service_headers(), "Accept": "application/json"}
    async with _client_scope() as client:
        response = await client.get(
            f"{url_base}/rest/v1/{path.lstrip('/')}",
            headers=headers,
            params=params or {},
        )
    if response.status_code >= 400:
        code, response_bytes, response_sha256 = _error_evidence(response)
        logger.warning(
            "admin_console_pgrest_service_get_failed path=%s status=%s code=%s response_bytes=%s response_sha256=%s",
            path,
            response.status_code,
            code,
            response_bytes,
            response_sha256,
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_read_failed")
    return response.json()


async def _pgrest_get(
    path: str,
    *,
    token: str,
    params: dict[str, Any] | None = None,
    accept: str = "application/json",
) -> Any:
    url_base, _ = _supabase_config()
    headers = _auth_headers(token)
    if accept:
        headers["Accept"] = accept
    async with _client_scope() as client:
        response = await client.get(f"{url_base}/rest/v1/{path.lstrip('/')}", headers=headers, params=params or {})
    if response.status_code >= 400:
        code, response_bytes, response_sha256 = _error_evidence(response)
        logger.warning(
            "admin_console_pgrest_failed path=%s status=%s code=%s response_bytes=%s response_sha256=%s",
            path,
            response.status_code,
            code,
            response_bytes,
            response_sha256,
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_read_failed")
    if accept.startswith("application/json"):
        return response.json()
    return response.text


async def _pgrest_rpc(
    function_name: str,
    *,
    token: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    url_base, _ = _supabase_config()
    headers = {**_auth_headers(token), "Content-Type": "application/json"}
    async with _client_scope() as client:
        response = await client.post(
            f"{url_base}/rest/v1/rpc/{function_name}",
            headers=headers,
            json=payload or {},
        )
    if response.status_code >= 400:
        code, response_bytes, response_sha256 = _error_evidence(response)
        logger.warning(
            "admin_console_rpc_failed fn=%s status=%s code=%s response_bytes=%s response_sha256=%s",
            function_name,
            response.status_code,
            code,
            response_bytes,
            response_sha256,
        )
        raise HTTPException(status_code=response.status_code, detail="supabase_rpc_failed")
    return response.json()


async def _ensure_team_member(team_id: str, token: str) -> dict[str, Any]:
    """Verify the viewer is a member of `team_id` and return the team row."""
    rows = await _pgrest_service_get(
        "morpheuswire_teams",
        params={"id": f"eq.{team_id}", "select": "id,slug,name,tier,owner_user_id,metadata,created_at"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="team_not_found")
    return rows[0]

