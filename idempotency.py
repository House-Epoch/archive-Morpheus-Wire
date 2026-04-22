"""Idempotency-Key middleware for the web gateway.

OBJ-018 in AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md. Clients attach
an `Idempotency-Key` header (UUIDv4 per logical operation, re-used on
retry) to mutating requests. The middleware caches the first response
in Supabase (`idempotency_cache` table, migration
`20260421230000_idempotency_cache.sql`) for 24h; subsequent requests
with the same key return the cached response without re-executing the
handler.

Design notes:

* Only `POST`/`PUT`/`PATCH`/`DELETE` under `/runtime/*` or `/bridge/*`
  are eligible. GETs are never deduplicated; WebSockets and SSE routes
  use `GET` so they pass through cleanly.
* Cache key is `sha256(method + ':' + path + ':' + idempotency_key)`.
  Idempotency keys are UUIDv4 (122 bits entropy) — cross-user collision
  is astronomically unlikely without salting by user id, and keeping
  the hash user-agnostic avoids a JWT decode on every request.
* The backing row is inserted in `state='pending'` before the handler
  runs. A concurrent duplicate that sees `pending` returns `409` with
  `Retry-After`. If a pending row is older than `PENDING_STALE_SECONDS`
  the prior attempt is assumed crashed and the request proceeds fresh.
* Responses are cached only for status codes `200-499`. `5xx` failures
  are intentionally NOT cached so a transient downstream blip doesn't
  poison every replay with the same failure.
* If `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` are unset, the
  middleware is a no-op — local dev works without the table present.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

logger = logging.getLogger("gateway.idempotency")

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""

IDEMPOTENT_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
IDEMPOTENT_PATH_PREFIXES = ("/runtime/", "/bridge/")

PENDING_STALE_SECONDS = 90
CACHE_ELIGIBLE_STATUS_MIN = 200
CACHE_ELIGIBLE_STATUS_MAX = 499


def _storage_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def _is_eligible(request: Request) -> bool:
    if request.method.upper() not in IDEMPOTENT_METHODS:
        return False
    path = request.url.path or ""
    return any(path.startswith(prefix) for prefix in IDEMPOTENT_PATH_PREFIXES)


def _hash_cache_key(method: str, path: str, idempotency_key: str) -> str:
    h = hashlib.sha256()
    h.update(method.upper().encode("utf-8"))
    h.update(b":")
    h.update(path.encode("utf-8"))
    h.update(b":")
    h.update(idempotency_key.encode("utf-8"))
    return h.hexdigest()


def _supabase_headers() -> dict[str, str]:
    return {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }


async def _fetch_cached(cache_key: str) -> dict[str, Any] | None:
    if not _storage_configured():
        return None
    url = (
        f"{SUPABASE_URL}/rest/v1/idempotency_cache"
        f"?cache_key=eq.{cache_key}&select=*"
    )
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(url, headers=_supabase_headers())
    except httpx.RequestError as exc:
        logger.warning("idempotency fetch network error: %s", exc)
        return None
    if r.status_code != 200:
        return None
    rows = r.json()
    if not isinstance(rows, list) or not rows:
        return None
    return rows[0]


async def _insert_pending(cache_key: str, method: str, path: str) -> bool:
    """Claim the cache key with a `state='pending'` row.

    Returns True on success (we own the request), False on primary-key
    conflict (a concurrent duplicate beat us to it).
    """
    if not _storage_configured():
        return True
    url = f"{SUPABASE_URL}/rest/v1/idempotency_cache"
    headers = {
        **_supabase_headers(),
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    body = [{
        "cache_key": cache_key,
        "method": method,
        "path": path,
        "state": "pending",
    }]
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(url, headers=headers, json=body)
    except httpx.RequestError as exc:
        logger.warning("idempotency insert network error (allowing request): %s", exc)
        return True
    if r.status_code in (200, 201):
        return True
    if r.status_code == 409:
        return False
    logger.warning(
        "idempotency insert unexpected status %s: %s",
        r.status_code,
        r.text[:200],
    )
    # Fail-open: if the cache layer is broken, don't block the request.
    return True


async def _update_response(
    cache_key: str,
    status_code: int,
    headers: dict[str, str],
    body: bytes,
) -> None:
    if not _storage_configured():
        return
    url = (
        f"{SUPABASE_URL}/rest/v1/idempotency_cache"
        f"?cache_key=eq.{cache_key}"
    )
    hdrs = {
        **_supabase_headers(),
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    body_b64 = base64.b64encode(body).decode("ascii") if body else ""
    patch = {
        "state": "complete",
        "response_status": status_code,
        "response_headers": headers,
        "response_body": body_b64,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.patch(url, headers=hdrs, json=patch)
    except httpx.RequestError as exc:
        logger.warning("idempotency update network error: %s", exc)


async def _delete_key(cache_key: str) -> None:
    if not _storage_configured():
        return
    url = (
        f"{SUPABASE_URL}/rest/v1/idempotency_cache"
        f"?cache_key=eq.{cache_key}"
    )
    headers = {**_supabase_headers(), "Prefer": "return=minimal"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.delete(url, headers=headers)
    except httpx.RequestError:
        pass


def _is_pending_stale(cached: dict[str, Any]) -> bool:
    created = cached.get("created_at")
    if not isinstance(created, str):
        return False
    try:
        created_dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return False
    age = (datetime.now(timezone.utc) - created_dt).total_seconds()
    return age > PENDING_STALE_SECONDS


def _restore_response(cached: dict[str, Any]) -> Response:
    status_code = int(cached.get("response_status") or 200)
    stored_headers = cached.get("response_headers") or {}
    if not isinstance(stored_headers, dict):
        stored_headers = {}
    body_b64 = cached.get("response_body") or ""
    try:
        body = base64.b64decode(body_b64) if body_b64 else b""
    except (ValueError, TypeError):
        body = b""
    safe_headers = {str(k): str(v) for k, v in stored_headers.items()}
    safe_headers["Idempotency-Replayed"] = "true"
    return Response(
        content=body,
        status_code=status_code,
        headers=safe_headers,
    )


def _conflict_response() -> Response:
    return Response(
        content=json.dumps({"error": "idempotent_request_pending"}).encode("utf-8"),
        status_code=409,
        headers={
            "Content-Type": "application/json",
            "Retry-After": "5",
        },
    )


class IdempotencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not _is_eligible(request):
            return await call_next(request)
        idem_key = request.headers.get("idempotency-key") or request.headers.get(
            "Idempotency-Key"
        )
        if not idem_key:
            return await call_next(request)
        idem_key = idem_key.strip()
        if not idem_key or len(idem_key) > 200:
            return await call_next(request)

        cache_key = _hash_cache_key(request.method, request.url.path, idem_key)

        cached = await _fetch_cached(cache_key)
        if cached:
            state = cached.get("state")
            if state == "complete":
                return _restore_response(cached)
            # state == 'pending'
            if _is_pending_stale(cached):
                # Previous attempt appears crashed — evict and proceed
                # fresh. We don't wait for the delete; if it fails, the
                # insert_pending below will 409 and we'll fall through
                # to _conflict_response.
                await _delete_key(cache_key)
            else:
                return _conflict_response()

        claimed = await _insert_pending(cache_key, request.method, request.url.path)
        if not claimed:
            # Race: duplicate slipped in between our fetch and insert.
            recheck = await _fetch_cached(cache_key)
            if recheck and recheck.get("state") == "complete":
                return _restore_response(recheck)
            return _conflict_response()

        response = await call_next(request)

        body_bytes = b""
        async for chunk in response.body_iterator:
            body_bytes += chunk

        should_cache = (
            CACHE_ELIGIBLE_STATUS_MIN
            <= response.status_code
            <= CACHE_ELIGIBLE_STATUS_MAX
        )
        if should_cache:
            safe_headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() in ("content-type", "cache-control", "etag")
            }
            # Fire-and-forget: don't delay the response waiting on the
            # cache write.
            asyncio.create_task(
                _update_response(
                    cache_key,
                    response.status_code,
                    safe_headers,
                    body_bytes,
                )
            )
        else:
            # 5xx or other non-cacheable — remove the pending sentinel
            # so the next retry can proceed.
            asyncio.create_task(_delete_key(cache_key))

        return Response(
            content=body_bytes,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )


async def prune_expired_idempotency_cache() -> int:
    """Call the `prune_idempotency_cache()` RPC. Returns number deleted.

    Safe to call on startup + periodically. No-op if Supabase creds are
    not configured (local dev).
    """
    if not _storage_configured():
        return 0
    url = f"{SUPABASE_URL}/rest/v1/rpc/prune_idempotency_cache"
    headers = {
        **_supabase_headers(),
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(url, headers=headers, json={})
    except httpx.RequestError as exc:
        logger.warning("idempotency prune network error: %s", exc)
        return 0
    if r.status_code != 200:
        logger.warning(
            "idempotency prune unexpected status %s: %s",
            r.status_code,
            r.text[:200],
        )
        return 0
    try:
        return int(r.json() or 0)
    except (ValueError, TypeError):
        return 0
