from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


class UIGraphNodePatchRequest(BaseModel):
    updates: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class GraphRouteDependencies:
    assert_project: Callable[[str], Path]
    graph_collection_name: Callable[[str], str]
    get_graph_node: Callable[[Path, str, str], dict[str, Any] | None]
    build_frame_context: Callable[[Path, str], dict[str, Any] | None]
    patch_graph_node: Callable[..., Any]
    sync_story_atom_graph_edit: Callable[[Path], Awaitable[None]]
    sync_context_review_if_needed: Callable[[], Awaitable[None]]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    workspace_snapshot: Callable[[str], Awaitable[dict[str, Any]]]


def create_graph_router(deps: GraphRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/graph/{node_type}/{node_id}")
    async def get_project_graph_node(
        project_id: str,
        node_type: str,
        node_id: str,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        try:
            deps.graph_collection_name(node_type)
            node = deps.get_graph_node(project_dir, node_type, node_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if node is None:
            raise HTTPException(status_code=404, detail=f"{node_type}:{node_id} not found")
        return node

    @router.get("/api/projects/{project_id}/graph/frame/{frame_id}/context")
    async def get_project_frame_context(project_id: str, frame_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        context = deps.build_frame_context(project_dir, frame_id)
        if context is None:
            raise HTTPException(status_code=404, detail=f"frame:{frame_id} not found")
        return context

    @router.patch("/api/projects/{project_id}/graph/{node_type}/{node_id}")
    async def patch_project_graph_node(
        project_id: str,
        node_type: str,
        node_id: str,
        req: UIGraphNodePatchRequest,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        try:
            deps.patch_graph_node(project_dir, node_type, node_id, req.updates, modified_by="ui")
            await deps.sync_story_atom_graph_edit(project_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"{node_type}:{node_id} not found") from exc
        if str(node_type or "").strip().lower().rstrip("s") in {"cast", "location", "prop"}:
            await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return await deps.workspace_snapshot(project_id)

    return router
