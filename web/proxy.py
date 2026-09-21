from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx
import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect
from starlette.types import Scope, Receive, Send

from web.project_share_links import observer_method_allowed


class ExportStreamingResponse(StreamingResponse):
    """Release upstream resources even when ASGI send fails before iteration."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Starlette does not execute background tasks after a send error.
            # Shield cleanup from server/task-group cancellation on disconnect.
            with anyio.CancelScope(shield=True):
                if self.background is not None:
                    await self.background()


@dataclass(frozen=True)
class RuntimeProxyContext:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    session_id_from_request: Callable[[Request], str]
    implicit_session_id: Callable[[str], str]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    ensure_runtime_backend: Callable[..., Awaitable[int]]
    get_http_client: Callable[[], httpx.AsyncClient]
    current_correlation_id: Callable[[], str]
    runtime_workspace_request: Callable[[str, str, str], bool]
    runtime_mutation_request: Callable[[str], bool]
    upsert_write_lease: Callable[..., Any]
    writer_lease_conflict_response: Callable[[str, str, str, Any], Response]
    write_lease_headers: Callable[[str, str, str], dict[str, str]]
    gateway_log: Callable[..., None]
    hop_by_hop_headers: set[str]
    # Optional observer credential resolver (share-token → ShareAccess). When a
    # valid share token rides on the request, the proxy grants read-only access
    # to the owner's project without bearer auth. None disables observer access.
    resolve_share_access: Callable[[Request, str], Awaitable[Any | None]] | None = None
    stop_runtime_backend: Callable[[str], Awaitable[None]] | None = None
    running_runtime_port: Callable[[str], int | None] | None = None
    control_read_timeout_seconds: float = 65.0


# A timeout on one control read must not terminate the shared per-project
# runtime while another request is using it.  This matters most for final-film
# downloads: the sidecar hydrates clips and runs ffmpeg while ordinary Studio
# workspace polling continues in parallel.  Previously, a slow workspace poll
# hit its 65-second bound and recycled the process underneath the export,
# turning a healthy download into a 502.
_runtime_inflight_requests: dict[str, int] = {}


def _claim_runtime_request(project_id: str) -> int:
    count = _runtime_inflight_requests.get(project_id, 0) + 1
    _runtime_inflight_requests[project_id] = count
    return count


def _release_runtime_request(project_id: str) -> None:
    count = _runtime_inflight_requests.get(project_id, 0) - 1
    if count > 0:
        _runtime_inflight_requests[project_id] = count
    else:
        _runtime_inflight_requests.pop(project_id, None)


async def proxy_bare_project_api(
    project_id: str,
    full_path: str,
    request: Request,
    *,
    context: RuntimeProxyContext,
) -> Response:
    return await proxy_runtime_http(
        project_id,
        f"api/projects/{project_id}/{full_path}",
        request,
        context=context,
    )


async def proxy_runtime_http(
    project_id: str,
    full_path: str,
    request: Request,
    *,
    context: RuntimeProxyContext,
) -> Response:
    target_path = full_path.lstrip("/")
    share_access = (
        await context.resolve_share_access(request, project_id)
        if context.resolve_share_access is not None
        else None
    )
    is_workspace_request = context.runtime_workspace_request(project_id, target_path, request.method)
    if share_access is not None:
        # Observer path: the share token is the credential. Strictly read-only —
        # every mutating verb is rejected before it can reach the runtime.
        if not observer_method_allowed(request.method):
            raise HTTPException(status_code=403, detail="This shared view link is read-only.")
        owner_user_id = str(share_access.owner_user_id)
        owner_email = ""
        session_id = ""
    else:
        user = await context.require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        owner_email = str(user.get("email") or "")
        session_id = context.session_id_from_request(request) or context.implicit_session_id(owner_user_id)
    project_dir = await context.resolve_authorized_project_dir(owner_user_id, project_id)

    try:
        # Read the body before starting/claiming a per-project runtime or
        # renewing its writer lease. Browsers routinely cancel superseded
        # focus/workspace requests during navigation; Starlette reports that
        # as ClientDisconnect. It is an expected client outcome, not an ASGI
        # application error and not a project failure.
        body = await request.body()
    except ClientDisconnect:
        correlation_id = context.current_correlation_id()
        context.gateway_log(
            logging.INFO,
            "proxy_runtime_http_client_disconnected",
            project_id=project_id,
            target_path=target_path,
            method=request.method,
            correlation_id=correlation_id,
        )
        return Response(
            status_code=499,
            headers={"x-correlation-id": correlation_id} if correlation_id else None,
        )

    is_chat_focus = target_path.rstrip("/").endswith("chat/focus")
    if is_chat_focus and context.running_runtime_port is not None:
        # Focus is also sent with the next chat POST. Spawning a sidecar just
        # to write ui_chat_focus.json is what stalled The Table Century:
        # hydrate + spawn (5–8s) then the browser aborted (HTTP 499).
        warm_port = context.running_runtime_port(project_id)
        if warm_port is None:
            context.gateway_log(
                logging.INFO,
                "proxy_runtime_chat_focus_deferred",
                project_id=project_id,
                correlation_id=context.current_correlation_id(),
            )
            return JSONResponse({"ok": True, "deferred": True}, status_code=202)
        port = warm_port
    else:
        port = await context.ensure_runtime_backend(
            project_id, project_dir, owner_user_id=owner_user_id
        )
    target_url = f"http://127.0.0.1:{port}/{target_path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in context.hop_by_hop_headers
    }
    # Never trust an inbound observer marker — only the gateway sets it.
    headers.pop("x-morpheuswire-observer", None)
    headers.pop("X-Morpheuswire-Observer", None)
    if owner_user_id:
        headers["X-Morpheuswire-User-Id"] = owner_user_id
    if owner_email:
        headers["X-Morpheuswire-User-Email"] = owner_email
    if session_id:
        headers["X-Morpheuswire-Session-Id"] = session_id
    if share_access is not None:
        headers["X-Morpheuswire-Observer"] = "1"

    correlation_id = context.current_correlation_id()
    if correlation_id:
        headers["x-correlation-id"] = correlation_id

    if share_access is not None:
        # Observers never claim or renew write leases — a read-only viewer
        # must not steal the editing session from the owner.
        pass
    elif is_workspace_request:
        context.upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=False,
        )
    elif context.runtime_mutation_request(request.method):
        current_lease = context.upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=True,
        )
        if current_lease is not None and not current_lease.is_owned_by(owner_user_id, session_id):
            context.gateway_log(
                logging.WARNING,
                "writer_lease_conflict",
                project_id=project_id,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
                holder_user_id=current_lease.owner_user_id,
                holder_email=current_lease.owner_email,
            )
            return context.writer_lease_conflict_response(
                project_id,
                owner_user_id,
                session_id,
                current_lease,
            )

    # Transient connection-level failures mean the per-project runtime is still
    # spinning up / restarting (queue mode), NOT a genuine fault. "Server
    # disconnected without sending a response" = httpx.RemoteProtocolError. Retry
    # once for idempotent methods, then degrade to a poll-retryable 503 logged at
    # WARNING — so the admin Errors list stops accruing proxy_runtime_http_upstream
    # _failed for normal runtime-startup races. Genuine errors still hard-fail 502.
    client = context.get_http_client()
    transient = (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ConnectTimeout)
    idempotent = request.method.upper() in ("GET", "HEAD", "OPTIONS")
    max_attempts = 2 if idempotent else 1
    is_runtime_control_read = idempotent and (
        is_workspace_request
        or target_path.rstrip("/").endswith(f"api/projects/{project_id}/workers")
    )
    upstream_timeout = context.control_read_timeout_seconds if is_runtime_control_read else None
    upstream = None
    stream_export = request.method.upper() in {'GET', 'HEAD'} and target_path.endswith(('.mp4', '.pdf', '.zip'))
    last_transient: httpx.HTTPError | None = None
    _claim_runtime_request(project_id)
    try:
        for attempt in range(max_attempts):
            try:
                if stream_export:
                    upstream = await client.send(client.build_request(
                        request.method, target_url, headers=headers,
                        content=body, timeout=upstream_timeout,
                    ), stream=True)
                else:
                    upstream = await client.request(
                        request.method,
                        target_url,
                        headers=headers,
                        content=body,
                        timeout=upstream_timeout,
                    )
                break
            except transient as exc:
                last_transient = exc
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.25)
                    continue
            except httpx.TimeoutException as exc:
                correlation_id = context.current_correlation_id()
                in_flight = _runtime_inflight_requests.get(project_id, 1)
                context.gateway_log(
                    logging.WARNING,
                    "proxy_runtime_http_upstream_timeout",
                    project_id=project_id,
                    target_path=target_path,
                    timeout_seconds=upstream_timeout,
                    in_flight=in_flight,
                    correlation_id=correlation_id,
                )
                recycled = False
                if (
                    is_runtime_control_read
                    and context.stop_runtime_backend is not None
                    and in_flight <= 1
                ):
                    try:
                        await context.stop_runtime_backend(project_id)
                        recycled = True
                    except Exception as stop_exc:  # noqa: BLE001 - preserve the recoverable response
                        context.gateway_log(
                            logging.WARNING,
                            "proxy_runtime_timeout_recycle_failed",
                            project_id=project_id,
                            error_type=type(stop_exc).__name__,
                            error=str(stop_exc)[:300],
                            correlation_id=correlation_id,
                        )
                elif is_runtime_control_read and in_flight > 1:
                    context.gateway_log(
                        logging.INFO,
                        "proxy_runtime_timeout_recycle_deferred",
                        project_id=project_id,
                        in_flight=in_flight,
                        correlation_id=correlation_id,
                    )
                detail = (
                    "Project runtime stopped responding and was restarted. Try again."
                    if recycled
                    else "Project runtime is busy. Try again."
                )
                raise HTTPException(
                    status_code=504,
                    detail=detail,
                    headers={"x-correlation-id": correlation_id, "Retry-After": "1"},
                ) from exc
            except httpx.HTTPError as exc:
                correlation_id = context.current_correlation_id()
                context.gateway_log(
                    logging.ERROR,
                    "proxy_runtime_http_upstream_failed",
                    project_id=project_id,
                    target_path=target_path,
                    error_type=type(exc).__name__,
                    error=str(exc)[:500],
                    correlation_id=correlation_id,
                )
                raise HTTPException(
                    status_code=502,
                    detail="Runtime request failed.",
                    headers={"x-correlation-id": correlation_id},
                ) from exc
    finally:
        if not stream_export or upstream is None:
            _release_runtime_request(project_id)

    if upstream is None:
        correlation_id = context.current_correlation_id()
        context.gateway_log(
            logging.WARNING,
            "proxy_runtime_http_upstream_unavailable",
            project_id=project_id,
            target_path=target_path,
            error_type=type(last_transient).__name__ if last_transient else "",
            error=str(last_transient)[:300] if last_transient else "",
            correlation_id=correlation_id,
        )
        raise HTTPException(
            status_code=503,
            detail="Runtime is starting; retry shortly.",
            headers={"x-correlation-id": correlation_id, "Retry-After": "1"},
        ) from last_transient

    response_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in context.hop_by_hop_headers
    }
    if share_access is None:
        response_headers.update(context.write_lease_headers(project_id, owner_user_id, session_id))
    if stream_export:
        closed = False

        async def close_export() -> None:
            nonlocal closed
            if not closed:
                closed = True
                with anyio.CancelScope(shield=True):
                    try:
                        await upstream.aclose()
                    finally:
                        _release_runtime_request(project_id)

        async def export_chunks():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await close_export()

        # Preserve Content-Disposition, range/status and encoding. Raw streaming
        # keeps the gateway's memory bounded and the runtime protected until the
        # client finishes or disconnects. Never retry after any bytes are sent.
        return ExportStreamingResponse(export_chunks(), status_code=upstream.status_code,
                                 headers=response_headers, background=BackgroundTask(close_export))
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=response_headers,
        media_type=upstream.headers.get("content-type"),
    )


def register_runtime_proxy_routes(
    app: FastAPI,
    context_factory: Callable[[], RuntimeProxyContext],
) -> None:
    @app.api_route(
        "/api/projects/{project_id}/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_bare_project_api_route(
        project_id: str,
        full_path: str,
        request: Request,
    ) -> Response:
        return await proxy_bare_project_api(
            project_id,
            full_path,
            request,
            context=context_factory(),
        )

    @app.api_route(
        "/runtime/{project_id}/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_runtime_http_route(
        project_id: str,
        full_path: str,
        request: Request,
    ) -> Response:
        return await proxy_runtime_http(
            project_id,
            full_path,
            request,
            context=context_factory(),
        )
