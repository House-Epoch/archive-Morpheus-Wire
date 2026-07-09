"""S5 gate typed ops API — structural edit + dirty re-enrich for claim graphs."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


class GateOpBody(BaseModel):
    """Apply one typed gate op (redesign §6.2)."""

    op: str = Field(..., description="edit_beat_field | add_beat | edit_entity | …")
    # Free-form kwargs for the op (beat_id, field, value, seed, …)
    args: dict[str, Any] = Field(default_factory=dict)
    reenrich: bool = Field(
        default=False,
        description="If true, run dirty re-enrich after the op (Gate B step 2 style)",
    )
    # G-M7 resource lease (optional headers mirrored in body for tests)
    leaseKind: str | None = Field(
        default=None,
        description="scene | beat | frame — acquires resource write lease",
    )
    leaseResourceId: str | None = None
    sessionId: str | None = None
    userId: str | None = None
    userEmail: str | None = None


class GateReenrichBody(BaseModel):
    onlyDirty: bool = True


@dataclass(frozen=True)
class GateOpsRouteDependencies:
    assert_project: Callable[[str], Path]
    load_workspace_graph: Callable[[Path], Any] | None = None
    save_workspace_graph: Callable[[Path, Any], None] | None = None
    log_exception: Callable[..., None] | None = None


def create_gate_ops_router(deps: GateOpsRouteDependencies) -> APIRouter:
    router = APIRouter()

    def _load_graph(project_dir: Path) -> Any:
        if deps.load_workspace_graph is not None:
            raw = deps.load_workspace_graph(project_dir)
            if raw is not None:
                return raw
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(project_dir)
            if store.exists():
                return store.load()
        except Exception:  # noqa: BLE001
            pass
        return None

    def _save_graph(project_dir: Path, graph: Any) -> None:
        if deps.save_workspace_graph is not None:
            deps.save_workspace_graph(project_dir, graph)
            return
        from pipeline.graph.store import GraphStore
        from pipeline.graph.schema import NarrativeGraph

        if not isinstance(graph, NarrativeGraph):
            graph = NarrativeGraph.model_validate(
                graph if isinstance(graph, dict) else graph.model_dump(mode="json")
            )
        store = GraphStore(project_dir)
        store.ensure_dirs()
        store.save(graph)

    @router.get("/api/projects/{project_id}/gate-ops")
    async def list_gate_ops(project_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)
        from pipeline.graph.gate_ops import list_ops

        return {"ops": list_ops()}

    @router.post("/api/projects/{project_id}/gate-ops/apply")
    async def apply_op(project_id: str, body: GateOpBody) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        graph = _load_graph(project_dir)
        if graph is None:
            raise HTTPException(status_code=404, detail="narrative graph not found")

        # G-M7: optional resource lease — second writer gets 409
        lease_info = None
        if body.leaseKind and body.leaseResourceId:
            from web.gateway_write_leases import (
                resource_lease_conflict_response,
                resource_lease_key,
                upsert_resource_lease,
            )

            try:
                lkey = resource_lease_key(body.leaseKind, body.leaseResourceId)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            uid = str(body.userId or "anonymous").strip() or "anonymous"
            sess = str(body.sessionId or f"sess:{uid}").strip()
            email = str(body.userEmail or "").strip()
            held = upsert_resource_lease(
                lkey, uid, email, sess, claim_if_missing=True
            )
            if held is not None and not held.is_owned_by(uid, sess):
                return resource_lease_conflict_response(lkey, uid, sess, held)
            lease_info = {
                "leaseKey": lkey,
                "mine": True,
                "expiresAt": getattr(held, "expires_at", "") if held else "",
            }

        try:
            from pipeline.graph.gate_ops import apply_gate_op, execute_dirty_reenrich
            from pipeline.graph.field_enrichment import mock_field_completer
            from pipeline.graph.schema import NarrativeGraph

            if isinstance(graph, dict):
                graph = NarrativeGraph.model_validate(graph)

            args = dict(body.args or {})
            args.setdefault("project_dir", project_dir)
            result = apply_gate_op(graph, body.op, **args)
            reenrich_metrics = None
            if body.reenrich and result.ok and result.dirty_ledger_keys:
                reenrich_metrics = execute_dirty_reenrich(
                    graph,
                    completer=mock_field_completer,
                    only_dirty=True,
                )
            if result.ok:
                _save_graph(project_dir, graph)
        except TypeError as exc:
            raise HTTPException(status_code=400, detail=f"bad op args: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception("GateOps", "apply_failed", exc, project_id=project_id)
            raise HTTPException(status_code=500, detail=str(exc)[:400]) from exc

        return {
            "ok": result.ok,
            "result": result.to_dict(),
            "reenrich": reenrich_metrics,
            "lease": lease_info,
        }

    @router.post("/api/projects/{project_id}/gate-ops/reenrich")
    async def reenrich(project_id: str, body: GateReenrichBody | None = None) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        body = body or GateReenrichBody()
        graph = _load_graph(project_dir)
        if graph is None:
            raise HTTPException(status_code=404, detail="narrative graph not found")
        try:
            from pipeline.graph.gate_ops import execute_dirty_reenrich
            from pipeline.graph.field_enrichment import mock_field_completer
            from pipeline.graph.schema import NarrativeGraph

            if isinstance(graph, dict):
                graph = NarrativeGraph.model_validate(graph)
            metrics = execute_dirty_reenrich(
                graph,
                completer=mock_field_completer,
                only_dirty=body.onlyDirty,
            )
            _save_graph(project_dir, graph)
        except Exception as exc:  # noqa: BLE001
            if deps.log_exception:
                deps.log_exception("GateOps", "reenrich_failed", exc, project_id=project_id)
            raise HTTPException(status_code=500, detail=str(exc)[:400]) from exc
        return {"ok": True, "reenrich": metrics}

    return router
