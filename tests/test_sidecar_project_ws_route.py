from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.project_ws import ProjectWebSocketDependencies, create_project_ws_router


def test_project_websocket_sends_initial_workspace_snapshot(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    token = object()

    async def ensure_project_dir(project_id: str) -> Path:
        calls.append(("ensure", project_id))
        return tmp_path / project_id

    def set_project_context(project_dir: Path) -> object:
        calls.append(("set_context", project_dir.name))
        return token

    def reset_project_context(received_token: object) -> None:
        calls.append(("reset_context", received_token is token))

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        calls.append(("workspace_snapshot", project_id))
        return {
            "project": {"id": project_id, "title": "Project A"},
            "workers": [{"id": "worker-1", "status": "running"}],
            "frames": [],
        }

    async def project_workers_payload(project_id: str) -> list[dict[str, Any]]:
        calls.append(("worker_payload", project_id))
        return [{"id": "worker-1", "status": "running"}]

    app = FastAPI()
    app.include_router(
        create_project_ws_router(
            ProjectWebSocketDependencies(
                ensure_project_dir=ensure_project_dir,
                set_project_context=set_project_context,
                reset_project_context=reset_project_context,
                log=lambda *_args, **_kwargs: None,
                workspace_snapshot=workspace_snapshot,
                project_workers_payload=project_workers_payload,
                get_project_asset_revision=lambda: 1,
                get_project_asset_event=lambda: None,
            )
        )
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/projects/project-a") as websocket:
            assert websocket.receive_json() == {"type": "connected", "data": {"projectId": "project-a"}}
            assert websocket.receive_json() == {
                "type": "workspace_update",
                "data": {
                    "project": {"id": "project-a", "title": "Project A"},
                    "workers": [{"id": "worker-1", "status": "running"}],
                    "frames": [],
                },
                "seq": 1,
            }
            assert websocket.receive_json() == {
                "type": "worker_snapshot",
                "data": [{"id": "worker-1", "status": "running"}],
            }
            assert websocket.receive_json() == {
                "type": "project_update",
                "data": {"id": "project-a", "title": "Project A"},
            }

    assert calls[:3] == [
        ("ensure", "project-a"),
        ("set_context", "project-a"),
        ("workspace_snapshot", "project-a"),
    ]
    assert ("reset_context", True) in calls
