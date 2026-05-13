from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.workspace import WorkspaceRouteDependencies, create_workspace_router


def test_workspace_route_runs_catchup_before_snapshot() -> None:
    calls: list[tuple[str, str]] = []

    async def ensure_pipeline_catchup(project_id: str) -> None:
        calls.append(("catchup", project_id))

    async def workspace_snapshot(project_id: str) -> dict:
        calls.append(("snapshot", project_id))
        return {"projectId": project_id, "workspace": True}

    app = FastAPI()
    app.include_router(
        create_workspace_router(
            WorkspaceRouteDependencies(
                ensure_pipeline_catchup=ensure_pipeline_catchup,
                workspace_snapshot=workspace_snapshot,
            )
        )
    )

    response = TestClient(app).get("/api/projects/demo/workspace")

    assert response.status_code == 200
    assert response.json() == {"projectId": "demo", "workspace": True}
    assert calls == [("catchup", "demo"), ("snapshot", "demo")]
