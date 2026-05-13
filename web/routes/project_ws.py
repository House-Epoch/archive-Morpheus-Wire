from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


@dataclass(frozen=True)
class ProjectWebSocketDependencies:
    ensure_project_dir: Callable[[str], Awaitable[Path]]
    set_project_context: Callable[[Path], Any]
    reset_project_context: Callable[[Any], None]
    log: Callable[..., None]
    workspace_snapshot: Callable[[str], Awaitable[dict[str, Any]]]
    project_workers_payload: Callable[[str], Awaitable[list[dict[str, Any]]]]
    get_project_asset_revision: Callable[[], int]
    get_project_asset_event: Callable[[], dict[str, Any] | None]


def create_project_ws_router(deps: ProjectWebSocketDependencies) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/projects/{project_id}")
    async def project_events_socket(websocket: WebSocket, project_id: str) -> None:
        project_dir = await deps.ensure_project_dir(project_id)
        token = deps.set_project_context(project_dir)
        await websocket.accept()
        try:
            deps.log("WebSocket", "Accepted project websocket", project_id=project_id)
            await websocket.send_json({"type": "connected", "data": {"projectId": project_id}})
            ws_seq_counter = 0
            snapshot = await deps.workspace_snapshot(project_id)
            worker_snapshot = snapshot["workers"]
            ws_seq_counter += 1
            await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
            await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
            await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
            last_asset_revision = deps.get_project_asset_revision()
            last_full_push = time.monotonic()
            last_worker_push = last_full_push
            last_worker_snapshot = worker_snapshot
            while True:
                try:
                    await asyncio.wait_for(websocket.receive_text(), timeout=1.0)
                except asyncio.TimeoutError:
                    if deps.get_project_asset_revision() != last_asset_revision:
                        last_asset_revision = deps.get_project_asset_revision()
                        snapshot = await deps.workspace_snapshot(project_id)
                        worker_snapshot = snapshot["workers"]
                        ws_seq_counter += 1
                        await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
                        await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                        await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
                        project_asset_event = deps.get_project_asset_event()
                        if project_asset_event is not None:
                            await websocket.send_json(project_asset_event)
                        last_full_push = time.monotonic()
                        last_worker_push = last_full_push
                        last_worker_snapshot = worker_snapshot
                        continue
                    if time.monotonic() - last_worker_push >= 1.0:
                        worker_snapshot = await deps.project_workers_payload(project_id)
                        if worker_snapshot != last_worker_snapshot:
                            await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                            for worker in worker_snapshot:
                                await websocket.send_json({"type": "worker_update", "data": worker})
                            last_worker_snapshot = worker_snapshot
                        last_worker_push = time.monotonic()
                    if time.monotonic() - last_full_push < 5.0:
                        continue
                    snapshot = await deps.workspace_snapshot(project_id)
                    worker_snapshot = snapshot["workers"]
                    ws_seq_counter += 1
                    await websocket.send_json({"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter})
                    await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
                    await websocket.send_json({"type": "project_update", "data": snapshot["project"]})
                    for worker in worker_snapshot:
                        await websocket.send_json({"type": "worker_update", "data": worker})
                    last_full_push = time.monotonic()
                    last_worker_push = last_full_push
                    last_worker_snapshot = worker_snapshot
        except WebSocketDisconnect:
            deps.log("WebSocket", "Project websocket disconnected", project_id=project_id)
            return
        except Exception:
            logging.getLogger("WebSocket").exception(
                "Project websocket failed",
                extra={"event": "websocket_failed", "project_id": project_id},
            )
            return
        finally:
            deps.reset_project_context(token)

    return router
