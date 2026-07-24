from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from web.routes.gateway_bridge_jobs import (
    GatewayBridgeJobDependencies,
    register_gateway_bridge_job_routes,
)


def test_cancel_project_jobs_verifies_owner_and_patches_cancellable_rows() -> None:
    app = FastAPI()
    calls: dict[str, Any] = {"resolved": [], "writes": []}

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return {"id": "user-a"}

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> None:
        calls["resolved"].append((owner_user_id, project_id))

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls["writes"].append((method, table, kwargs))
        if kwargs["params"]["status"] == "eq.running":
            return [{"job_key": "job-a"}]
        return [{"id": "job-b"}]

    deps = GatewayBridgeJobDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        supabase_rest_write=supabase_rest_write,
    )
    register_gateway_bridge_job_routes(app, lambda: deps)

    response = TestClient(app).post("/bridge/projects/project-a/cancel-jobs")

    assert response.status_code == 200
    assert response.json() == {"cancelled": ["job-b", "job-a"], "count": 2}
    assert calls["resolved"] == [("user-a", "project-a")]
    # Running rows go to the request-to-worker status so the owning worker
    # stops its subprocess; queued rows have no owner and are finalized
    # straight into the terminal cancelled shape instead of wedging.
    #
    # Queued must be patched FIRST: a row claimed between the two statements
    # lands in `running` and is still caught by the second PATCH.
    assert calls["writes"] == [
        (
            "PATCH",
            "morpheuswire_pipeline_jobs",
            {
                "params": {
                    "project_id": "eq.project-a",
                    "status": "eq.queued",
                },
                "body": {
                    "status": "error",
                    "cancel_requested": True,
                    "message": "Cancelled from bridge fallback before a worker claimed the job",
                },
            },
        ),
        (
            "PATCH",
            "morpheuswire_pipeline_jobs",
            {
                "params": {
                    "project_id": "eq.project-a",
                    "status": "eq.running",
                },
                "body": {
                    "status": "cancel_requested",
                    "cancel_requested": True,
                    "message": "Cancellation requested from bridge fallback",
                },
            },
        ),
    ]
