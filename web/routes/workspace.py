from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class WorkspaceRouteDependencies:
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    workspace_snapshot: Callable[[str], Awaitable[Any]]


def create_workspace_router(deps: WorkspaceRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/workspace")
    async def get_workspace(project_id: str) -> Any:
        await deps.ensure_pipeline_catchup(project_id)
        return await deps.workspace_snapshot(project_id)

    return router
