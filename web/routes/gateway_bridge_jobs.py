from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, Request


@dataclass(frozen=True)
class GatewayBridgeJobDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Any]]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]


async def bridge_cancel_project_jobs(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeJobDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    rows = await deps.supabase_rest_write(
        "PATCH",
        "morpheuswire_pipeline_jobs",
        params={
            "project_id": f"eq.{project_id}",
            "status": "in.(queued,running)",
        },
        body={
            "status": "cancel_requested",
            "cancel_requested": True,
            "message": "Cancellation requested from bridge fallback",
        },
    )
    cancelled_ids = [str(row.get("job_key") or row.get("id") or "") for row in rows]
    return {"cancelled": cancelled_ids, "count": len(cancelled_ids)}


def register_gateway_bridge_job_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeJobDependencies],
) -> None:
    @app.post("/bridge/projects/{project_id}/cancel-jobs")
    async def bridge_cancel_project_jobs_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_cancel_project_jobs(project_id, request, deps=deps_factory())
