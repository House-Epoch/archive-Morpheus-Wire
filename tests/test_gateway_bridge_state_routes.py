from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from web.routes.gateway_bridge_state import (
    GatewayBridgeStateDependencies,
    register_gateway_bridge_state_routes,
)


def _client_for(
    *,
    rows: list[dict[str, Any]] | None = None,
    running_ids: set[str] | None = None,
    fetch_error: HTTPException | None = None,
    calls: dict[str, Any] | None = None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {"fetches": [], "stopped": [], "logs": []}
    running_ids = running_ids or set()

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return {"id": "user-a", "email": "user@example.com"}

    async def fetch_user_projects_rows(owner_user_id: str) -> list[dict[str, Any]]:
        calls["fetches"].append(owner_user_id)
        if fetch_error is not None:
            raise fetch_error
        return rows or []

    async def runtime_stop_project(project_id: str) -> None:
        calls["stopped"].append(project_id)

    deps = GatewayBridgeStateDependencies(
        require_authenticated_user=require_authenticated_user,
        fetch_user_projects_rows=fetch_user_projects_rows,
        runtime_is_running=lambda project_id: project_id in running_ids,
        runtime_stop_project=runtime_stop_project,
        gateway_log=lambda *args, **kwargs: calls["logs"].append((args, kwargs)),
    )
    register_gateway_bridge_state_routes(app, lambda: deps)
    return TestClient(app)


def test_backend_state_prefers_running_recent_project() -> None:
    client = _client_for(
        rows=[
            {"id": "project-old", "last_opened_at": "2026-05-12T00:00:00Z"},
            {"id": "project-new", "last_opened_at": "2026-05-13T00:00:00Z"},
        ],
        running_ids={"project-old"},
    )

    response = client.get("/bridge/backend-state")

    assert response.status_code == 200
    assert response.json() == {
        "currentProjectId": "project-old",
        "apiBaseUrl": "/runtime/project-old",
        "running": True,
        "runtimeAvailable": True,
    }


def test_backend_state_falls_back_to_most_recent_project_when_none_running() -> None:
    client = _client_for(
        rows=[
            {"id": "project-old", "last_opened_at": "2026-05-12T00:00:00Z"},
            {"id": "project-new", "last_opened_at": "2026-05-13T00:00:00Z"},
        ],
    )

    response = client.get("/bridge/backend-state")

    assert response.status_code == 200
    assert response.json() == {
        "currentProjectId": None,
        "apiBaseUrl": "/runtime/project-new",
        "running": False,
        "runtimeAvailable": True,
    }


def test_return_to_projects_stops_first_running_recent_project() -> None:
    calls: dict[str, Any] = {"fetches": [], "stopped": [], "logs": []}
    client = _client_for(
        rows=[
            {"id": "project-old", "last_opened_at": "2026-05-12T00:00:00Z"},
            {"id": "project-new", "last_opened_at": "2026-05-13T00:00:00Z"},
        ],
        running_ids={"project-new", "project-old"},
        calls=calls,
    )

    response = client.post("/bridge/return-to-projects")

    assert response.status_code == 200
    assert response.json() == {"currentProjectId": None, "apiBaseUrl": "", "running": False}
    assert calls["stopped"] == ["project-new"]


def test_backend_state_logs_cloud_lookup_failure() -> None:
    calls: dict[str, Any] = {"fetches": [], "stopped": [], "logs": []}
    client = _client_for(fetch_error=HTTPException(status_code=503, detail="supabase down"), calls=calls)

    response = client.get("/bridge/backend-state")

    assert response.status_code == 503
    assert calls["logs"][0][0][1] == "bridge_backend_state_cloud_lookup_failed"
