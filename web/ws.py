from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import websockets
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from websockets.exceptions import ConnectionClosed


@dataclass(frozen=True)
class RuntimeWebSocketContext:
    require_authenticated_user: Callable[[WebSocket], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    ensure_runtime_backend: Callable[..., Awaitable[int]]
    bind_correlation_id: Callable[[str, str], Any]
    current_correlation_id: Callable[[], str]
    new_correlation_id: Callable[[], str]
    reset_correlation_id: Callable[[Any], None]
    gateway_log: Callable[..., None]
    runtime_ws_max_size_bytes: int


async def _close_client_quietly(websocket: WebSocket, *, code: int, reason: str) -> None:
    """Close the browser-facing socket, tolerating an already-gone client.

    Once the client has disconnected, Starlette/uvicorn raise ``RuntimeError``
    ("Unexpected ASGI message 'websocket.send'/'websocket.close', after sending
    'websocket.close' or response already completed.") for any further send or
    close. That is a no-op teardown, not a fault, so swallow it.
    """
    try:
        await websocket.close(code=code, reason=reason[:120])
    except RuntimeError:
        return


async def _relay_until_one_side_closes(websocket: WebSocket, upstream: Any) -> None:
    """Pump frames both ways until either peer closes, then stop both legs.

    The browser->gateway and gateway->runtime directions run as two tasks. As
    soon as one finishes — the client disconnecting, or the runtime closing its
    socket — the other is cancelled, so the surviving pump can never call
    ``websocket.send_*`` after the socket is gone. That race is the origin of the
    "Unexpected ASGI message 'websocket.send', after sending 'websocket.close'"
    ``RuntimeError`` (the previous ``asyncio.gather`` left the sibling running).

    A genuine failure from the finishing leg (e.g. an abnormal upstream
    ``ConnectionClosed``) is re-raised for the caller to classify; the
    ``CancelledError`` we inject into the losing leg is swallowed.
    """

    async def client_to_upstream() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("text") is not None:
                await upstream.send(message["text"])
            elif message.get("bytes") is not None:
                await upstream.send(message["bytes"])

    async def upstream_to_client() -> None:
        async for message in upstream:
            try:
                if isinstance(message, bytes):
                    await websocket.send_bytes(message)
                else:
                    await websocket.send_text(message)
            except RuntimeError:
                # Client vanished between the runtime delivering this frame and
                # us forwarding it; stop pumping rather than surface a
                # send-after-close error.
                return

    tasks = [
        asyncio.create_task(client_to_upstream()),
        asyncio.create_task(upstream_to_client()),
    ]
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        # Drain the cancellation(s) so neither pump outlives this call.
        await asyncio.gather(*tasks, return_exceptions=True)
    for task in done:
        exc = task.exception()
        if exc is not None:
            raise exc


async def proxy_runtime_ws(
    project_id: str,
    websocket: WebSocket,
    *,
    context: RuntimeWebSocketContext,
    socket_project_id: str | None = None,
) -> None:
    inbound_cid = (
        websocket.headers.get("x-correlation-id")
        or websocket.headers.get("x-morpheuswire-correlation-id")
        or context.new_correlation_id()
    )
    correlation_tokens = context.bind_correlation_id(inbound_cid, "gateway")
    try:
        try:
            user = await context.require_authenticated_user(websocket)
            owner_user_id = str(user.get("id") or "")
            project_dir = await context.resolve_authorized_project_dir(owner_user_id, project_id)
            port = await context.ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id)
            upstream_project_id = socket_project_id or project_id
            upstream_url = f"ws://127.0.0.1:{port}/ws/projects/{upstream_project_id}"

            async with websockets.connect(
                upstream_url,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=5,
                open_timeout=10,
                max_size=context.runtime_ws_max_size_bytes,
                additional_headers={"x-correlation-id": context.current_correlation_id()},
            ) as upstream:
                await websocket.accept()
                await _relay_until_one_side_closes(websocket, upstream)
            # Relay ended cleanly: the client disconnected, or the runtime closed
            # its socket normally. Close the client side if it is still attached
            # (a no-op when the client is the side that went away).
            await _close_client_quietly(websocket, code=1000, reason="session ended")
        except HTTPException as exc:
            correlation_id = context.current_correlation_id()
            base_reason = str(exc.detail) if exc.detail else "Authentication required."
            reason = f"{base_reason} cid={correlation_id}" if correlation_id else base_reason
            code = 1008 if exc.status_code in {401, 403, 404} else 1011
            await _close_client_quietly(websocket, code=code, reason=reason)
            return
        except ConnectionClosed as exc:
            # The per-project runtime backend dropped its socket: a restart, idle
            # reap, or reset (code 1006 = "no close frame received or sent").
            # That is an expected lifecycle event, not a gateway fault, so emit a
            # DEBUG breadcrumb — which stays out of the WARNING write-through sink
            # / admin Errors view — and close the client cleanly so it reconnects.
            # Mirrors the transient-upstream handling in proxy_runtime_http.
            correlation_id = context.current_correlation_id()
            context.gateway_log(
                logging.DEBUG,
                "proxy_runtime_ws_upstream_closed",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:500],
                correlation_id=correlation_id,
            )
            reason = (
                f"runtime backend disconnected cid={correlation_id}"
                if correlation_id
                else "runtime backend disconnected"
            )
            await _close_client_quietly(websocket, code=1012, reason=reason)
            return
        except WebSocketDisconnect:
            return
        except Exception as exc:
            correlation_id = context.current_correlation_id()
            context.gateway_log(
                logging.WARNING,
                "proxy_runtime_ws_unhandled",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:500],
                correlation_id=correlation_id,
            )
            reason = f"internal error cid={correlation_id}" if correlation_id else "internal error"
            await _close_client_quietly(websocket, code=1011, reason=reason)
    finally:
        context.reset_correlation_id(correlation_tokens)


def register_runtime_ws_routes(
    app: FastAPI,
    context_factory: Callable[[], RuntimeWebSocketContext],
) -> None:
    @app.websocket("/runtime/{project_id}/ws")
    @app.websocket("/runtime/{project_id}/ws/projects/{socket_project_id}")
    async def proxy_runtime_ws_route(
        project_id: str,
        websocket: WebSocket,
        socket_project_id: str | None = None,
    ) -> None:
        await proxy_runtime_ws(
            project_id,
            websocket,
            context=context_factory(),
            socket_project_id=socket_project_id,
        )
