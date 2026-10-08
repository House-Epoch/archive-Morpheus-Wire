"""Idempotency-Key middleware for the web gateway.

The idempotency contract is documented in docs/README.md. Clients attach
an `Idempotency-Key` header (UUIDv4 per logical operation, re-used on
retry) to mutating requests. The middleware caches the first response
in Supabase (`idempotency_cache` table, migration
`20260421230000_idempotency_cache.sql`) for 24h; subsequent requests
with the same key return the cached response without re-executing the
handler.

## OBJ-018b — pure ASGI reimplementation

The original class inherited from Starlette's `BaseHTTPMiddleware`. That
base class wraps every response in a `StreamingResponse`-like proxy and
iterates `response.body_iterator`, which corrupts `FileResponse` /
`RedirectResponse` / `StreamingResponse` payloads even on routes the
dispatch function passes through untouched. In prod it broke `/bridge/*`
GETs (project list, cover redirects) and had to be hot-disabled (commit
7431471) - see `web_gateway.py` import guard.

This rewrite implements the middleware as a plain ASGI class with an
`async __call__(self, scope, receive, send)`. Key properties:

* Non-eligible requests (GET/HEAD/OPTIONS, or eligible methods without
  the header) go straight to `self.app(scope, receive, send)` with NO
  wrapping — the downstream response streams to the client exactly as
  if the middleware were absent.
* Eligible + keyed requests intercept `send` via a local buffering
  wrapper. The wrapper forwards every ASGI message to the real `send`
  immediately (so the client still sees a streaming response), while
  also collecting the body + status for the cache write.
* The cache write is fire-and-forget AFTER the response has fully
  streamed to the client.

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
from typing import Any, Awaitable, Callable, Iterable

import httpx

logger = logging.getLogger("core.idempotency")

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""

IDEMPOTENT_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
IDEMPOTENT_PATH_PREFIXES = ("/runtime/", "/bridge/")

PENDING_STALE_SECONDS = 90
CACHE_ELIGIBLE_STATUS_MIN = 200
CACHE_ELIGIBLE_STATUS_MAX = 499

# Cap the body we buffer for the cache write. Larger mutation responses
# (e.g. a signed download URL + metadata) shouldn't be cached via this
# mechanism anyway; 1 MiB is a reasonable upper bound for JSON API
# responses and keeps the Supabase row size healthy.
MAX_CACHED_BODY_BYTES = 1 * 1024 * 1024


def _storage_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def _is_eligible_scope(scope: dict[str, Any]) -> bool:
    if scope.get("type") != "http":
        return False
    method = (scope.get("method") or "").upper()
    if method not in IDEMPOTENT_METHODS:
        return False
    path = scope.get("path") or ""
    # Shared metadata commands own replay after verified account/project
    # authorization. The legacy HTTP cache is user-agnostic and must never
    # answer these requests before their authorization and receipt checks.
    parts = path.strip("/").split("/")
    if method == "PATCH" and len(parts) == 3 and parts[:2] == ["bridge", "projects"] and parts[2]:
        return False
    return any(path.startswith(prefix) for prefix in IDEMPOTENT_PATH_PREFIXES)


def _header_value(headers: Iterable[tuple[bytes, bytes]], name: str) -> str | None:
    lowered = name.lower().encode("latin-1")
    for key, value in headers:
        if key.lower() == lowered:
            try:
                return value.decode("latin-1")
            except UnicodeDecodeError:
                return None
    return None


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


async def _send_cached_response(
    send: Callable[[dict[str, Any]], Awaitable[None]],
    cached: dict[str, Any],
) -> None:
    status_code = int(cached.get("response_status") or 200)
    stored_headers = cached.get("response_headers") or {}
    if not isinstance(stored_headers, dict):
        stored_headers = {}
    body_b64 = cached.get("response_body") or ""
    try:
        body = base64.b64decode(body_b64) if body_b64 else b""
    except (ValueError, TypeError):
        body = b""

    # Encode headers + mark as replayed
    raw_headers: list[tuple[bytes, bytes]] = []
    seen_ctype = False
    for k, v in stored_headers.items():
        try:
            k_enc = str(k).encode("latin-1")
            v_enc = str(v).encode("latin-1")
        except UnicodeEncodeError:
            continue
        raw_headers.append((k_enc, v_enc))
        if k_enc.lower() == b"content-type":
            seen_ctype = True
    if not seen_ctype:
        raw_headers.append((b"content-type", b"application/json"))
    raw_headers.append((b"idempotency-replayed", b"true"))

    await send({
        "type": "http.response.start",
        "status": status_code,
        "headers": raw_headers,
    })
    await send({
        "type": "http.response.body",
        "body": body,
        "more_body": False,
    })


async def _await_pending_outcome(cache_key: str) -> tuple[str, dict[str, Any] | None]:
    """Give an in-flight twin a moment to publish its result.

    Returns ``("complete", row)`` to replay, ``("free", None)`` if the key was
    released and the caller should proceed, or ``("pending", None)`` if the twin
    is genuinely still working.

    The cache write is fire-and-forget *after* the response has already
    streamed to the client (see the tail of ``__call__``). So a client that
    re-sends the same key the instant it reads the response — which the rebind
    retry did on any 409 — could arrive while the row was still ``pending`` and
    be told ``idempotent_request_pending`` about a request that had, in fact,
    already answered it.

    Waiting is also the honest answer to a genuine duplicate: the caller wants
    the result of this operation and one is being produced. Only a duplicate
    still unresolved after this window gets a conflict.
    """
    for delay in (0.05, 0.15, 0.3, 0.5):
        await asyncio.sleep(delay)
        row = await _fetch_cached(cache_key)
        if row is None:
            # Finalized as non-cacheable (5xx) and deleted, so the key is free.
            return "free", None
        if row.get("state") == "complete":
            return "complete", row
    return "pending", None


async def _send_conflict(
    send: Callable[[dict[str, Any]], Awaitable[None]],
) -> None:
    payload = json.dumps({"error": "idempotent_request_pending"}).encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": 409,
        "headers": [
            (b"content-type", b"application/json"),
            (b"retry-after", b"5"),
        ],
    })
    await send({
        "type": "http.response.body",
        "body": payload,
        "more_body": False,
    })


class IdempotencyASGIMiddleware:
    """Pure ASGI middleware. Replaces the previous BaseHTTPMiddleware
    implementation which broke streaming / redirect responses in prod.

    Contract: if the incoming scope isn't an eligible mutating request,
    we call `self.app(scope, receive, send)` unchanged — zero
    observable difference from not having the middleware at all. Only
    eligible-and-keyed requests go through the cache path.
    """

    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if not _is_eligible_scope(scope):
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers") or []
        raw_key = _header_value(headers, "idempotency-key")
        if not raw_key:
            await self.app(scope, receive, send)
            return
        idem_key = raw_key.strip()
        if not idem_key or len(idem_key) > 200:
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "").upper()
        path = scope.get("path") or ""
        cache_key = _hash_cache_key(method, path, idem_key)

        cached = await _fetch_cached(cache_key)
        if cached:
            state = cached.get("state")
            if state == "complete":
                await _send_cached_response(send, cached)
                return
            if _is_pending_stale(cached):
                await _delete_key(cache_key)
            else:
                outcome, settled = await _await_pending_outcome(cache_key)
                if outcome == "complete" and settled is not None:
                    await _send_cached_response(send, settled)
                    return
                if outcome == "pending":
                    await _send_conflict(send)
                    return
                # "free": the twin finalized as non-cacheable and released the
                # key, so fall through and claim it rather than conflicting.

        claimed = await _insert_pending(cache_key, method, path)
        if not claimed:
            recheck = await _fetch_cached(cache_key)
            if recheck and recheck.get("state") == "complete":
                await _send_cached_response(send, recheck)
                return
            await _send_conflict(send)
            return

        # Intercept `send` to buffer the downstream response while still
        # streaming every chunk to the client in real time. This is the
        # crucial difference from BaseHTTPMiddleware: the client never
        # waits for us to finish buffering — we piggyback on each
        # `http.response.body` message as it flows past.
        status_holder: list[int | None] = [None]
        response_headers_holder: list[list[tuple[bytes, bytes]]] = [[]]
        body_chunks: list[bytes] = []
        body_too_large = [False]
        total_body_size = [0]

        async def buffering_send(message: dict[str, Any]) -> None:
            msg_type = message.get("type")
            if msg_type == "http.response.start":
                status_holder[0] = int(message.get("status") or 200)
                response_headers_holder[0] = list(message.get("headers") or [])
            elif msg_type == "http.response.body":
                if not body_too_large[0]:
                    chunk = message.get("body") or b""
                    total_body_size[0] += len(chunk)
                    if total_body_size[0] > MAX_CACHED_BODY_BYTES:
                        body_too_large[0] = True
                        body_chunks.clear()
                    else:
                        body_chunks.append(chunk)
            await send(message)

        try:
            await self.app(scope, receive, buffering_send)
        except Exception:
            # Downstream raised — the pending row stays. PENDING_STALE_SECONDS
            # will evict it on the next retry; we don't need to clean up
            # eagerly here because we can't safely emit a response.
            raise

        status = status_holder[0] or 500
        should_cache = (
            not body_too_large[0]
            and CACHE_ELIGIBLE_STATUS_MIN <= status <= CACHE_ELIGIBLE_STATUS_MAX
        )

        if should_cache:
            safe_headers: dict[str, str] = {}
            for k, v in response_headers_holder[0]:
                try:
                    k_str = k.decode("latin-1").lower()
                    v_str = v.decode("latin-1")
                except UnicodeDecodeError:
                    continue
                if k_str in ("content-type", "cache-control", "etag"):
                    safe_headers[k_str] = v_str
            body = b"".join(body_chunks)
            asyncio.create_task(
                _update_response(cache_key, status, safe_headers, body)
            )
        else:
            asyncio.create_task(_delete_key(cache_key))


# Back-compat alias so existing import sites keep working if they used
# the old class name.
IdempotencyMiddleware = IdempotencyASGIMiddleware


async def claim_notification_key(kind: str, reference: str) -> bool:
    """Durable one-shot claim for cross-process side-effect dedup.

    Backs product email dedup (core/email_notifications.py): the in-process
    TTL cache there cannot see a concurrent replica or survive a restart, so
    the idempotency_cache primary key is the arbiter — exactly one process
    wins a (kind, reference) pair within the cache's retention window.
    Fail-open like the middleware: unconfigured storage or a network error
    returns True and the caller proceeds.
    """
    path = f"/notify/{kind}"
    cache_key = _hash_cache_key("NOTIFY", path, reference)
    return await _insert_pending(cache_key, "NOTIFY", path)


async def release_notification_key(kind: str, reference: str) -> None:
    """Release a claim taken by claim_notification_key.

    Called when the claimed side effect (an email delivery) failed, so a
    later attempt — this process's or another's — can claim and retry
    instead of finding the row held for the full retention window.
    """
    path = f"/notify/{kind}"
    cache_key = _hash_cache_key("NOTIFY", path, reference)
    await _delete_key(cache_key)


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
