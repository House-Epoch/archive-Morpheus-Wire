from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from web.workspace_output import build_workspace_output


@dataclass(frozen=True)
class OutputRouteDependencies:
    assert_project: Callable[[str], Path]
    workspace_snapshot: Callable[[str], dict[str, Any]]


def create_output_router(deps: OutputRouteDependencies) -> APIRouter:
    """Stage 6 Output tab read model: available deliverables per active scope."""
    router = APIRouter()

    @router.get("/api/projects/{project_id}/output")
    async def get_project_output(project_id: str) -> Any:
        project_dir = deps.assert_project(project_id)
        return build_workspace_output(
            project_id, project_dir, deps.workspace_snapshot(project_id)
        )

    return router
