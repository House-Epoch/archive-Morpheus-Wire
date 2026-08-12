from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from web.workspace_output import build_workspace_output


@dataclass(frozen=True)
class OutputRouteDependencies:
    assert_project: Callable[[str], Path]
    workspace_snapshot: Callable[[str], Awaitable[dict[str, Any]]]


def create_output_router(deps: OutputRouteDependencies) -> APIRouter:
    """Stage 6 Output tab read model: available deliverables per active scope."""
    router = APIRouter()

    @router.get("/api/projects/{project_id}/output")
    async def get_project_output(project_id: str) -> Any:
        project_dir = deps.assert_project(project_id)
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom_ready = await asyncio.to_thread(
            lambda: open_story_atom_graph(project_dir).ready
        )
        # Native Output is a direct projection of Story Atom plus Morpheus
        # production state. Only a genuinely pre-Story-Atom project needs the
        # retained workspace/v5 compatibility snapshot.
        snapshot = {} if story_atom_ready else await deps.workspace_snapshot(project_id)
        return await asyncio.to_thread(
            build_workspace_output,
            project_id,
            project_dir,
            snapshot,
        )

    return router
