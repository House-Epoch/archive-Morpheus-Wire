from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import websockets
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect


PUBLIC_WEBSOCKET_PROTOCOL = "morpheuswire-v1"


def websocket_closed_send_error(exc: BaseException) -> bool:
    """Whether Starlette rejected a send because the peer already closed."""
    if not isinstance(exc, RuntimeError):
        return False
    message = str(exc).lower()
    return (
        "after sending 'websocket.close'" in message
        or "response already completed" in message
        or "websocket is not connected" in message
    )


async def relay_until_either_side_closes(*relays: Callable[[], Awaitable[None]]) -> None:
    """Run both websocket directions and cancel the survivor on disconnect."""
    tasks = {asyncio.create_task(relay()) for relay in relays}
    pending: set[asyncio.Task[None]] = set()
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exception = task.exception()
            if exception is not None:
                raise exception
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def negotiated_websocket_protocol(websocket: WebSocket) -> str | None:
    """Return the stable protocol when the browser offered it.

    The separate credential-bearing offered protocol is deliberately never
    echoed back to the client.
    """

    offered = websocket.headers.get("sec-websocket-protocol", "")
    protocols = {value.strip() for value in offered.split(",") if value.strip()}
    return PUBLIC_WEBSOCKET_PROTOCOL if PUBLIC_WEBSOCKET_PROTOCOL in protocols else None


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
    # Optional observer credential resolver (share-token → ShareAccess). Lets a
    # valid view-only link subscribe to the read-only event stream without a
    # bearer. The upstream project socket is push-only (client frames are
    # ignored by the sidecar), so no extra write gating is needed here.
    resolve_share_access: Callable[[WebSocket, str], Awaitable[Any | None]] | None = None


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
            share_access = (
                await context.resolve_share_access(websocket, project_id)
                if context.resolve_share_access is not None
                else None
            )
            if share_access is not None:
                owner_user_id = str(share_access.owner_user_id)
            else:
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
                await websocket.accept(subprotocol=negotiated_websocket_protocol(websocket))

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
                        if isinstance(message, bytes):
                            await websocket.send_bytes(message)
                        else:
                            await websocket.send_text(message)

                await relay_until_either_side_closes(client_to_upstream, upstream_to_client)
        except HTTPException as exc:
            correlation_id = context.current_correlation_id()
            base_reason = str(exc.detail) if exc.detail else "Authentication required."
            reason = f"{base_reason} cid={correlation_id}" if correlation_id else base_reason
            code = 1008 if exc.status_code in {401, 403, 404} else 1011
            await websocket.close(code=code, reason=reason[:120])
            return
        except WebSocketDisconnect:
            return
        except Exception as exc:
            correlation_id = context.current_correlation_id()
            # Client navigates away / reloads mid-proxy: ConnectionClosed* and
            # CancelledError are expected, not infra faults. Keep them off the
            # operator warning feed so real WS failures stay visible.
            exc_name = type(exc).__name__
            benign = exc_name in {
                "ConnectionClosed",
                "ConnectionClosedOK",
                "ConnectionClosedError",
                "CancelledError",
                "ClientDisconnected",
            } or "ConnectionClosed" in exc_name or websocket_closed_send_error(exc)
            context.gateway_log(
                logging.DEBUG if benign else logging.WARNING,
                "proxy_runtime_ws_unhandled",
                project_id=project_id,
                error_type=exc_name,
                error=str(exc)[:500],
                correlation_id=correlation_id,
                benign=benign,
            )
            if benign:
                return
            reason = f"internal error cid={correlation_id}" if correlation_id else "internal error"
            try:
                await websocket.close(code=1011, reason=reason[:120])
            except RuntimeError:
                return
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
