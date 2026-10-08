from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from core.cloud_errors import SupabaseRequestError
from core.logging import configure_logging, log_event, log_exception

LOGGER = configure_logging("morpheuswire-runtime")


def _pos_int_env(name: str, default: int) -> int:
    raw = str(os.getenv(name) or "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return default


def _pos_float_env(name: str, default: float) -> float:
    raw = str(os.getenv(name) or "").strip()
    if raw:
        try:
            value = float(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return default


# HTTP connection-pool sizing for the owned Supabase client. Defaults mirror
# httpx's own (100 / 20) but are env-tunable. The pool-acquire timeout is the
# important one: kept short so a saturated pool fails fast into the retry/
# fallback path instead of hanging up to the 120s request timeout.
_MAX_CONNECTIONS = _pos_int_env("SUPABASE_HTTP_MAX_CONNECTIONS", 100)
_MAX_KEEPALIVE_CONNECTIONS = _pos_int_env("SUPABASE_HTTP_MAX_KEEPALIVE", 20)
_POOL_ACQUIRE_TIMEOUT_SECONDS = _pos_float_env("SUPABASE_HTTP_POOL_TIMEOUT", 15.0)


@dataclass(slots=True)
class SupabaseSettings:
    url: str
    service_role_key: str
    asset_bucket: str
    export_bucket: str
    signed_url_ttl_seconds: int

    @classmethod
    def from_env(cls) -> "SupabaseSettings | None":
        url = str(os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
        service_role_key = str(os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not url or not service_role_key:
            return None
        from core.supabase_config import validate_supabase_environment

        validate_supabase_environment()
        return cls(
            url=url,
            service_role_key=service_role_key,
            asset_bucket=str(os.getenv("SUPABASE_PROJECT_ASSET_BUCKET") or "project-assets").strip()
            or "project-assets",
            export_bucket=str(os.getenv("SUPABASE_PROJECT_EXPORT_BUCKET") or "project-exports").strip()
            or "project-exports",
            signed_url_ttl_seconds=max(
                60, int(os.getenv("SUPABASE_SIGNED_URL_TTL_SECONDS") or "3600")
            ),
        )



def _database_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    value = body.get('code') if isinstance(body, dict) else None
    return (value if isinstance(value, str) and len(value) == 5 and value.isascii() and value.isalnum() else None)


def _postgrest_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    value = body.get('code') if isinstance(body, dict) else None
    return (value if isinstance(value, str) and len(value) == 8 and value.startswith('PGRST')
            and value[5:].isascii() and value[5:].isdigit() else None)


def _preview_text(value: Any, *, limit: int = 800) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit]}...<truncated {len(text) - limit} chars>"


def _request_debug_fields(kwargs: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    params = kwargs.get("params")
    json_payload = kwargs.get("json")
    content = kwargs.get("content")
    if params is not None:
        fields["params"] = params
    if isinstance(json_payload, dict):
        fields["json_keys"] = sorted(str(key) for key in json_payload.keys())
        project_id = json_payload.get("project_id")
        if project_id:
            fields["project_id"] = str(project_id)
    elif isinstance(json_payload, list):
        fields["json_item_count"] = len(json_payload)
        if json_payload and isinstance(json_payload[0], dict):
            fields["json_keys"] = sorted(str(key) for key in json_payload[0].keys())
            project_id = json_payload[0].get("project_id")
            if project_id:
                fields["project_id"] = str(project_id)
    elif json_payload is not None:
        fields["json_type"] = type(json_payload).__name__
    if content is not None:
        fields["content_length"] = len(content) if hasattr(content, "__len__") else None
    return fields


class SupabaseClient:
    def __init__(self, settings: SupabaseSettings, *, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._http_client = http_client
        self._owns_client = http_client is None
        # The event loop the client was created on (None until first use).
        # httpx pools connections on that loop; see the `client` property.
        self._client_loop: asyncio.AbstractEventLoop | None = None
        # Per-loop clients for loops other than the injected client's home
        # loop, keyed by id(loop). See `client`.
        self._foreign_clients: dict[int, tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.settings.url and self.settings.service_role_key)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        key = self.settings.service_role_key
        headers = {"apikey": key}
        # Modern Supabase secret keys are gateway API keys, not JWT bearers.
        # Legacy service-role JWTs still require both headers.
        if not key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {key}"
        if extra:
            headers.update(extra)
        return headers

    #: Messages httpx/anyio raise when a pooled connection belongs to a loop
    #: that is gone. None of them is an httpx.HTTPError, so the transport
    #: retry never saw them.
    _DEAD_TRANSPORT_MARKERS = (
        "handler is closed",
        "tcptransport closed",
        "event loop is closed",
        "different event loop",
        "attached to a different loop",
    )

    @classmethod
    def _is_dead_transport(cls, exc: BaseException) -> bool:
        text = str(exc).lower()
        return any(marker in text for marker in cls._DEAD_TRANSPORT_MARKERS)

    def _new_owned_client(self) -> httpx.AsyncClient:
        # Explicit pool config. Previously this was `AsyncClient(timeout=
        # 120.0)`, which sets the *pool-acquire* timeout to 120s too — so
        # when the connection pool was exhausted (e.g. a project-list
        # hydration storm), even unrelated calls hung up to 120s waiting
        # for a free connection instead of failing fast. A short pool
        # timeout lets a starved request surface quickly and hit the retry/
        # fallback path rather than stalling the whole request (which the
        # UI saw as the 75s "could not open workspace" timeout). Request
        # duration (connect/read/write) stays at 120s.
        return httpx.AsyncClient(
            timeout=httpx.Timeout(120.0, pool=_POOL_ACQUIRE_TIMEOUT_SECONDS),
            limits=httpx.Limits(
                max_connections=_MAX_CONNECTIONS,
                max_keepalive_connections=_MAX_KEEPALIVE_CONNECTIONS,
            ),
        )

    def _foreign_client(self, loop: asyncio.AbstractEventLoop) -> httpx.AsyncClient:
        """One owned client per live loop that is not the injected client's home.

        The runtime injects its lifespan client into the process-wide
        persistence singleton. Tool threads, the API-call logger and CLI
        phases then used that same client under their own ``asyncio.run``
        loops; when those loops closed, the pooled connections they opened
        died inside the injected pool and the MAIN loop started failing with
        "TCPTransport closed ... the handler is closed" (live 2026-09-04:
        the swap authorization, then the sidecar's own scaffold refresh).
        A foreign loop never touches the injected pool.
        """
        for key, (known, client) in list(self._foreign_clients.items()):
            if known.is_closed():
                self._foreign_clients.pop(key, None)
        entry = self._foreign_clients.get(id(loop))
        if entry is not None and entry[0] is loop:
            return entry[1]
        client = self._new_owned_client()
        self._foreign_clients[id(loop)] = (loop, client)
        return client

    def _discard_current_client(self) -> None:
        """Forget the client this loop has been using; the next access rebuilds it."""
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if not self._owns_client and self._http_client is not None:
            if loop is not None and self._client_loop is not None and loop is not self._client_loop:
                self._foreign_clients.pop(id(loop), None)
                return
            # The injected pool itself is dead: abandon it for an owned one.
            self._http_client = None
            self._owns_client = True
            self._client_loop = None
            return
        self._http_client = None
        self._client_loop = None

    @property
    def client(self) -> httpx.AsyncClient:
        try:
            current: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            current = None
        # Injected clients are caller-managed on their HOME loop (the first
        # loop that used them). Any other live loop gets its own pool.
        if not self._owns_client and self._http_client is not None:
            if current is None:
                return self._http_client
            if self._client_loop is None or self._client_loop.is_closed():
                self._client_loop = current
            if current is self._client_loop:
                return self._http_client
            return self._foreign_client(current)
        # OWNED clients are bound to the event loop that first used them —
        # httpx pools connections on that loop. CLI pipeline phases each run in
        # their own asyncio.run() loop, so a client reused across phases later
        # touches connections bound to a CLOSED loop and every sync dies with
        # "RuntimeError: Event loop is closed" (graph_snapshot_sync_failed /
        # manifest_sync_failed spam). Keep one owned client PER LIVE LOOP:
        # when the running loop differs from (or outlives) the client's loop,
        # drop the stale client and start fresh — its dead-loop connections
        # cannot be closed cleanly anyway and are reclaimed by GC.
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        stale = (
            self._http_client is not None
            and self._client_loop is not None
            and (self._client_loop.is_closed() or (loop is not None and loop is not self._client_loop))
        )
        if self._http_client is None or stale:
            self._http_client = self._new_owned_client()
            self._owns_client = True
            self._client_loop = loop
        elif self._client_loop is None and loop is not None:
            self._client_loop = loop
        return self._http_client

    async def aclose(self) -> None:
        if self._owns_client and self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None
            self._client_loop = None

    # Retry config for transient Supabase failures. PostgREST and Storage can
    # surface brief edge/pooler failures as any 5xx (500 included — Postgres
    # statement timeouts arrive as HTTP 500 with SQLSTATE 57014 in the body,
    # observed live 2026-07-02 on the graph-snapshot upsert, which previously
    # failed on attempt 1 because only 502/503/504 were retryable) or as
    # wrapped 400/429 responses with a transient signature in the body.
    # 408 (request timeout) and 429 (rate limit) are the only retryable 4xx;
    # every other 4xx is a caller bug and is never retried.
    _RETRY_STATUS = (408, 429)
    _RETRY_MAX_ATTEMPTS = 5
    _RETRY_BASE_DELAY_SECONDS = 0.5
    _BODY_RETRY_MARKERS = (
        "DatabaseConnectionLimit",
        '"statusCode":"503"',
        '"statusCode": "503"',
        "PoolTimeout",
        "too many connections",
        "too_many_connections",
        "remaining connection slots are reserved",
        # Postgres statement timeout (SQLSTATE 57014). Covers 400-wrapped
        # bodies here; plain HTTP 500 carriers are already retried by the
        # 5xx status rule in _is_retryable_status.
        '"57014"',
        "statement timeout",
        "canceling statement",
    )
    _BODY_RETRY_STATUS = (400, 429)

    @classmethod
    def _is_retryable_status(cls, status_code: int) -> bool:
        return status_code in cls._RETRY_STATUS or 500 <= status_code <= 599

    async def _request(
        self,
        method: str,
        path: str,
        *,
        suppress_error_log: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        debug_fields = _request_debug_fields(dict(kwargs))
        log_event(
            LOGGER,
            logging.DEBUG,
            "supabase_request",
            method=method,
            path=path,
            **debug_fields,
        )

        last_transport_exc: Exception | None = None
        last_response: httpx.Response | None = None

        for attempt in range(1, self._RETRY_MAX_ATTEMPTS + 1):
            try:
                response = await self.client.request(
                    method, f"{self.settings.url}{path}", **kwargs
                )
            except RuntimeError as exc:
                # A pooled connection whose loop is gone. Not an httpx error,
                # so the transport retry below never caught it; live it took
                # the runtime's whole persistence layer down until a redeploy.
                # Rebuild the pool for this loop and try once more.
                if not self._is_dead_transport(exc) or attempt >= self._RETRY_MAX_ATTEMPTS:
                    raise
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "supabase_client_pool_rebuilt",
                    method=method,
                    path=path,
                    attempt=attempt,
                    error=str(exc)[:200],
                    **debug_fields,
                )
                self._discard_current_client()
                continue
            except httpx.HTTPError as exc:
                last_transport_exc = exc
                # Pool-acquire exhaustion is NOT retryable. A PoolTimeout means
                # this request already waited the full pool timeout for a free
                # connection; retrying re-enters the same queue behind the same
                # saturated pool, so N retries turn one logical read into N
                # sequential waiters and multiply the offered load by exactly
                # the factor that caused the exhaustion. Observed live on
                # railway-dev 2026-07-24: 5 attempts x 15s pool timeout is the
                # "Workspace fetch timed out after 75s" the UI reported, while
                # /healthz on the same pod also timed out. Fail fast instead so
                # the caller degrades (cache/fallback) and the pool drains.
                if isinstance(exc, httpx.PoolTimeout):
                    log_exception(
                        LOGGER,
                        "supabase_request_pool_exhausted",
                        exc,
                        method=method,
                        path=path,
                        attempts=attempt,
                        **debug_fields,
                    )
                    raise RuntimeError(
                        f"Supabase connection pool exhausted: {method} {path}: {exc}"
                    ) from exc
                if attempt >= self._RETRY_MAX_ATTEMPTS:
                    log_exception(
                        LOGGER,
                        "supabase_request_transport_failed",
                        exc,
                        method=method,
                        path=path,
                        attempts=attempt,
                        **debug_fields,
                    )
                    raise RuntimeError(
                        f"Supabase request transport failed: {method} {path}: {exc}"
                    ) from exc
                await self._sleep_with_backoff(attempt)
                continue

            last_response = response
            wrapped_transient = False
            if (
                response.status_code in self._BODY_RETRY_STATUS
                and attempt < self._RETRY_MAX_ATTEMPTS
            ):
                try:
                    body_preview = response.text[:1024]
                except Exception:  # noqa: bare-except-ok
                    body_preview = ""
                body_preview_lc = body_preview.lower()
                matched_body_marker = next(
                    (
                        marker
                        for marker in self._BODY_RETRY_MARKERS
                        if marker.lower() in body_preview_lc
                    ),
                    "",
                )
                if matched_body_marker:
                    wrapped_transient = True
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "supabase_request_retry_wrapped",
                        method=method,
                        path=path,
                        outer_status_code=response.status_code,
                        inner_signature=matched_body_marker,
                        attempt=attempt,
                        next_attempt_in_seconds=round(
                            self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1)),
                            2,
                        ),
                        **debug_fields,
                    )
            if (
                self._is_retryable_status(response.status_code)
                and attempt < self._RETRY_MAX_ATTEMPTS
            ) or wrapped_transient:
                if not wrapped_transient:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "supabase_request_retry",
                        method=method,
                        path=path,
                        status_code=response.status_code,
                        attempt=attempt,
                        next_attempt_in_seconds=round(
                            self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1)), 2
                        ),
                        **debug_fields,
                    )
                await self._sleep_with_backoff(attempt)
                continue

            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                details = response.text.strip()
                if not suppress_error_log:
                    log_exception(
                        LOGGER,
                        "supabase_request_failed",
                        exc,
                        method=method,
                        path=path,
                        status_code=response.status_code,
                        attempts=attempt,
                        response_preview=_preview_text(details),
                        **debug_fields,
                    )
                raise SupabaseRequestError(
                    f"Supabase request failed: {method} {path} -> {response.status_code} {details}",
                    status_code=response.status_code,
                    database_code=_database_code(response),
                    postgrest_code=_postgrest_code(response),
                ) from exc
            return response

        if last_response is not None:
            details = last_response.text.strip()
            log_exception(
                LOGGER,
                "supabase_request_failed",
                RuntimeError(f"{last_response.status_code}"),
                method=method,
                path=path,
                status_code=last_response.status_code,
                attempts=self._RETRY_MAX_ATTEMPTS,
                response_preview=_preview_text(details),
                **debug_fields,
            )
            raise SupabaseRequestError(
                f"Supabase request failed after {self._RETRY_MAX_ATTEMPTS} attempts: "
                f"{method} {path} -> {last_response.status_code} {details}",
                status_code=last_response.status_code,
                database_code=_database_code(last_response),
                postgrest_code=_postgrest_code(last_response),
            )
        if last_transport_exc is not None:
            raise RuntimeError(
                f"Supabase request transport failed after {self._RETRY_MAX_ATTEMPTS} attempts: "
                f"{method} {path}: {last_transport_exc}"
            ) from last_transport_exc
        raise RuntimeError(f"Supabase request failed: {method} {path}")

    async def _sleep_with_backoff(self, attempt: int) -> None:
        import random

        base = self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
        jitter = random.uniform(0, base / 2)
        await asyncio.sleep(base + jitter)

    async def upsert_rows(
        self,
        table: str,
        payload: dict[str, Any] | list[dict[str, Any]],
        *,
        on_conflict: str,
        return_representation: bool = True,
    ) -> list[dict[str, Any]]:
        # `return=representation` makes PostgREST SELECT the upserted row(s)
        # back and serialize them into the same response. For small rows
        # that's free; for the graph-snapshot row (a multi-MB `graph` JSONB)
        # it doubles the work and holds the row lock for the extra
        # serialization, which is what tips the write past Postgres'
        # `statement_timeout` (error 57014). Callers that don't consume the
        # returned row pass `return_representation=False` to skip the
        # read-back and return an empty list.
        prefer = "resolution=merge-duplicates," + (
            "return=representation" if return_representation else "return=minimal"
        )
        headers = self._headers({"Prefer": prefer})
        response = await self._request(
            "POST",
            f"/rest/v1/{table}",
            params={"on_conflict": on_conflict},
            headers=headers,
            json=payload,
        )
        if not return_representation:
            # `return=minimal` responds with an empty body (HTTP 201/204);
            # the row(s) were still upserted, there's just nothing to parse.
            return []
        data = response.json()
        return data if isinstance(data, list) else [data]

    async def update_rows(
        self,
        table: str,
        *args: Any,
        payload: dict[str, Any] | None = None,
        filters: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Filtered PATCH. Returns the updated rows (empty when no row matched).

        Unlike ``upsert_rows`` this never inserts: the PostgREST filters act as
        an optimistic-concurrency condition, so callers can detect "0 rows
        matched" (e.g. a job row no longer owned by this worker) from the
        empty representation.

        Calling conventions accepted (legacy + current):
          - update_rows(table, payload, filters=filters)
          - update_rows(table, filters=filters, payload=payload)
          - update_rows(table, filters_dict, payload_dict)  # old positional
        Keyword-only is preferred. Mixed dual binding of ``filters`` is what
        produced live ``got multiple values for argument 'filters'`` when a
        rolling deploy mixed old/new call shapes.
        """
        # Resolve legacy positional shapes without colliding with keywords.
        if args:
            if len(args) == 1:
                only = args[0]
                if payload is None and filters is not None:
                    # update_rows(table, payload, filters=...)
                    payload = only  # type: ignore[assignment]
                elif filters is None and payload is not None:
                    # update_rows(table, filters, payload=...)
                    filters = only  # type: ignore[assignment]
                elif payload is None and filters is None:
                    # Ambiguous single positional — treat as payload (current).
                    payload = only  # type: ignore[assignment]
                else:
                    raise TypeError(
                        "update_rows() got unexpected positional argument "
                        "with both payload= and filters= already set"
                    )
            elif len(args) == 2:
                if payload is not None or filters is not None:
                    raise TypeError(
                        "update_rows() got multiple values for payload/filters"
                    )
                # Old: update_rows(table, filters, payload)
                filters, payload = args[0], args[1]  # type: ignore[assignment]
            else:
                raise TypeError(
                    f"update_rows() takes 1..2 positional args after table, got {len(args)}"
                )
        if payload is None or filters is None:
            raise TypeError("update_rows() requires both payload and filters")

        headers = self._headers({"Prefer": "return=representation"})
        response = await self._request(
            "PATCH",
            f"/rest/v1/{table}",
            params=filters,
            headers=headers,
            json=payload,
        )
        data = response.json()
        return data if isinstance(data, list) else [data]

    async def select_rows(
        self,
        table: str,
        *,
        filters: dict[str, str],
        columns: str = "*",
    ) -> list[dict[str, Any]]:
        params = {"select": columns}
        params.update(filters)
        response = await self._request(
            "GET",
            f"/rest/v1/{table}",
            params=params,
            headers=self._headers(),
        )
        data = await self._decode_json(response)
        return data if isinstance(data, list) else []

    #: Responses at least this large are decoded in a worker thread. A page of
    #: 1 000 project-asset rows is several hundred KB; decoding it on the event
    #: loop was sampled as the blocking frame under the signed-URL route
    #: (``list_project_assets`` → ``select_rows``) on the live gateway, 2026-09-04.
    _DECODE_OFF_LOOP_BYTES = 128 * 1024

    async def _decode_json(self, response: httpx.Response) -> Any:
        if len(response.content) >= self._DECODE_OFF_LOOP_BYTES:
            return await asyncio.to_thread(response.json)
        return response.json()

    async def rpc(self, function_name: str, payload: dict[str, Any] | None = None) -> Any:
        response = await self._request(
            "POST",
            f"/rest/v1/rpc/{function_name}",
            headers=self._headers({"content-type": "application/json"}),
            json=payload or {},
        )
        # PostgREST returns HTTP 204 for successful PostgreSQL void functions.
        # An empty successful validation has no JSON value to decode.
        if response.status_code == 204:
            return None
        return await self._decode_json(response)


__all__ = ["SupabaseClient", "SupabaseRequestError", "SupabaseSettings"]
