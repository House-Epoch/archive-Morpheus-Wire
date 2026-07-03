from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import websockets
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect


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

                await asyncio.gather(client_to_upstream(), upstream_to_client())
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
            context.gateway_log(
                logging.WARNING,
                "proxy_runtime_ws_unhandled",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:500],
                correlation_id=correlation_id,
            )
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
