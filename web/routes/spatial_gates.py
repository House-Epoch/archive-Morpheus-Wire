"""G-H1 routes — Gate A scene approve (auto S0) + Gate B full graph."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


class GateAApproveBody(BaseModel):
    """Optional overrides (tests / force draft). Product path leaves empty."""

    forceS0Status: str | None = Field(default=None, description="draft|skipped — test only")


class GateBApproveBody(BaseModel):
    forceSpatialMode: str | None = Field(
        default=None,
        description="skipped|mapcog — test/override only",
    )


class SpatialDirtyResolveBody(BaseModel):
    """D6: resolve place|camera dirty without world export; world only with confirm."""

    kind: str = Field(
        ...,
        description="place | camera | world",
    )
    frameIds: list[str] | None = Field(
        default=None,
        description="Optional subset; default = all frames marked dirty for kind",
    )
    confirmWorld: bool = Field(
        default=False,
        description="Required true for kind=world rebuild",
    )


@dataclass(frozen=True)
class SpatialGatesRouteDependencies:
    assert_project: Callable[[str], Path]
    workspace_snapshot: Callable[[str], dict[str, Any]]
    workspace_snapshot_async: Callable[[str], Awaitable[dict[str, Any]]] | None = None
    load_workspace_graph: Callable[[Path], dict[str, Any]] | None = None
    log_exception: Callable[..., None] | None = None


def create_spatial_gates_router(deps: SpatialGatesRouteDependencies) -> APIRouter:
    router = APIRouter()

    def _graph(project_dir: Path) -> Any:
        if deps.load_workspace_graph is not None:
            raw = deps.load_workspace_graph(project_dir)
            if raw:
                return raw
        try:
            from web.workspace_graph_data import load_workspace_graph_data

            return load_workspace_graph_data(project_dir)
        except Exception:  # noqa: BLE001
            return {}

    @router.get("/api/projects/{project_id}/mapcog/health")
    async def mapcog_health(project_id: str) -> dict[str, Any]:
        """D1: MapCog /health probe (soft-fail; never blocks)."""
        deps.assert_project(project_id)
        try:
            from pipeline.spatial.mapcog_client import probe_health

            return {"ok": True, "health": probe_health().to_dict()}
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "health": {
                    "ok": False,
                    "status": "error",
                    "error": str(exc)[:200],
                },
            }

    @router.get("/api/projects/{project_id}/spatial/dirty")
    async def spatial_dirty_banners(project_id: str) -> dict[str, Any]:
        """G-M6 / D6: spatial dirty banners for Studio (place vs camera vs world)."""
        project_dir = deps.assert_project(project_id)
        try:
            from pipeline.spatial.dirty import banners_for_ui, load_spatial_dirty

            state = load_spatial_dirty(project_dir)
            return {
                "ok": True,
                "state": {
                    "worldStale": bool(state.get("world_stale")),
                    "pendingRebuild": bool(state.get("pending_rebuild")),
                    "worldVersion": state.get("world_version") or "",
                    "staleScopes": state.get("stale_scopes") or {},
                    "placeDirtyFrames": list(state.get("place_dirty_frames") or []),
                    "cameraDirtyFrames": list(state.get("camera_dirty_frames") or []),
                },
                "banners": banners_for_ui(project_dir),
            }
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)[:300]) from exc

    @router.post("/api/projects/{project_id}/spatial/dirty/resolve")
    async def spatial_dirty_resolve(
        project_id: str,
        body: SpatialDirtyResolveBody,
    ) -> dict[str, Any]:
        """D6: re-run place and/or camera for dirty frames — never world unless kind=world."""
        project_dir = deps.assert_project(project_id)
        try:
            from pipeline.spatial.dirty import resolve_spatial_dirty

            graph = _graph(project_dir)
            if not graph:
                raise HTTPException(status_code=400, detail="graph not loadable")
            result = resolve_spatial_dirty(
                project_dir,
                graph,
                kind=body.kind,
                frame_ids=body.frameIds,
                confirm_world=bool(body.confirmWorld),
            )
            if not result.get("ok"):
                raise HTTPException(
                    status_code=400,
                    detail=str(result.get("error") or "resolve failed")[:300],
                )
            return {
                "ok": True,
                "result": result,
                "worldExported": bool(result.get("worldExported")),
            }
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception(
                    "SpatialGates", "dirty_resolve_failed", exc, project_id=project_id
                )
            raise HTTPException(status_code=500, detail=str(exc)[:300]) from exc

    @router.get("/api/projects/{project_id}/outline-tree")
    async def get_outline_tree(project_id: str) -> dict[str, Any]:
        """Read model: Scenes → Beats → Cameras + Gate A/B status."""
        project_dir = deps.assert_project(project_id)
        try:
            from pipeline.graph.outline_tree import build_outline_tree

            graph = _graph(project_dir)
            if not graph:
                # Fall back to skeleton plan tree if present
                snap = deps.workspace_snapshot(project_id)
                plan = snap.get("skeletonPlan") if isinstance(snap, dict) else None
                if isinstance(plan, dict) and isinstance(plan.get("outlineTree"), dict):
                    return plan["outlineTree"]
                return {
                    "graphSchemaVersion": 1,
                    "levels": ["scene", "beat", "camera"],
                    "scenes": [],
                    "sceneCount": 0,
                    "beatCount": 0,
                    "cameraCount": 0,
                    "gateB": {"status": "pending", "label": "Gate B — full graph"},
                    "hasThreeLevels": True,
                }
            return build_outline_tree(graph, project_dir=project_dir)
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception("SpatialGates", "outline_tree_failed", exc, project_id=project_id)
            raise HTTPException(status_code=500, detail=f"outline tree failed: {exc}") from exc

    @router.post("/api/projects/{project_id}/gates/scenes/{scene_id}/approve")
    async def approve_scene_gate_a(
        project_id: str,
        scene_id: str,
        body: GateAApproveBody | None = None,
    ) -> dict[str, Any]:
        """Gate A: approve scene + auto S0 (Q-F). Soft-fail never blocks."""
        project_dir = deps.assert_project(project_id)
        body = body or GateAApproveBody()
        try:
            from pipeline.spatial.gates import approve_scene_gate_a as _approve_a

            graph = _graph(project_dir)
            result = _approve_a(
                project_dir,
                scene_id,
                graph=graph if graph else None,
                force_s0_status=body.forceS0Status,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception(
                    "SpatialGates",
                    "gate_a_failed",
                    exc,
                    project_id=project_id,
                    scene_id=scene_id,
                )
            raise HTTPException(status_code=500, detail=f"Gate A failed: {exc}") from exc

        tree = None
        try:
            from pipeline.graph.outline_tree import build_outline_tree

            tree = build_outline_tree(
                graph if graph else {},
                project_dir=project_dir,
                gate_state=result.get("gateState"),
            )
        except Exception:  # noqa: BLE001
            tree = None

        snapshot = None
        if deps.workspace_snapshot_async is not None:
            try:
                snapshot = await deps.workspace_snapshot_async(project_id)
            except Exception:  # noqa: BLE001
                snapshot = None

        return {
            "ok": True,
            "gate": "A",
            "sceneId": scene_id,
            "result": {
                k: v for k, v in result.items() if k != "gateState"
            },
            "outlineTree": tree,
            "snapshot": snapshot,
        }

    @router.post("/api/projects/{project_id}/gates/graph/approve")
    async def approve_graph_gate_b(
        project_id: str,
        body: GateBApproveBody | None = None,
    ) -> dict[str, Any]:
        """Gate B: full graph approve; skip spatial when MapCog down (Q-A)."""
        project_dir = deps.assert_project(project_id)
        body = body or GateBApproveBody()
        try:
            from pipeline.spatial.gates import approve_graph_gate_b as _approve_b

            graph = _graph(project_dir)
            result = _approve_b(
                project_dir,
                force_spatial_mode=body.forceSpatialMode,
                graph=graph if graph else None,
                run_acts=True,
            )
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception("SpatialGates", "gate_b_failed", exc, project_id=project_id)
            raise HTTPException(status_code=500, detail=f"Gate B failed: {exc}") from exc

        tree = None
        try:
            from pipeline.graph.outline_tree import build_outline_tree

            graph = _graph(project_dir)
            tree = build_outline_tree(
                graph if graph else {},
                project_dir=project_dir,
                gate_state=result.get("gateState"),
            )
        except Exception:  # noqa: BLE001
            tree = None

        snapshot = None
        if deps.workspace_snapshot_async is not None:
            try:
                snapshot = await deps.workspace_snapshot_async(project_id)
            except Exception:  # noqa: BLE001
                snapshot = None

        return {
            "ok": True,
            "gate": "B",
            "result": {k: v for k, v in result.items() if k != "gateState"},
            "outlineTree": tree,
            "snapshot": snapshot,
        }

    return router
