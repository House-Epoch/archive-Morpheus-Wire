"""Versioned transactional run and approval API for Studio."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from web.checkpoint_authority import CheckpointCommand

from pipeline.kernel.workflow_ledger import (
    LEDGER_REL_PATH,
    MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS,
    LocalWorkflowLedger,
)


class TransactionalApprovalRequest(BaseModel):
    decision: str = "approved"
    graphContentHash: str = ""
    feedback: str = Field(default="", max_length=8000)
    command: CheckpointCommand | None = None


class TransactionalRestartRequest(BaseModel):
    startPhase: int = Field(default=1, ge=1, le=7)
    endPhase: int = Field(default=7, ge=1, le=7)


@dataclass(frozen=True)
class TransactionalRunRouteDependencies:
    assert_project: Callable[[str], Path]
    continue_workflow_gate: Callable[[str, str], Awaitable[dict[str, Any]]]
    spawn_pipeline_phase_job: Callable[..., Awaitable[dict[str, Any]]]
    current_actor_id: Callable[[], str] = lambda: ""
    canonical_checkpoint_authority: bool = False


_GATE_ALIASES = {
    "outline": "skeleton",
    "skeleton": "skeleton",
    "entity": "entity",
    "entities": "entity",
    "entity_review": "entity",
    "references": "references",
    "script": "script",
    "script_review": "script",
    "frames": "timeline",
    "timeline": "timeline",
    "video": "video",
}


def _ledger(project_dir: Path, project_id: str, run_id: str) -> LocalWorkflowLedger:
    if not (project_dir / LEDGER_REL_PATH).is_file():
        raise HTTPException(status_code=404, detail="Workflow ledger is not available for this project")
    return LocalWorkflowLedger(project_dir, run_id=run_id, project_id=project_id)


def _public_row(row: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in row.items():
        if key.endswith("_json"):
            continue
        parts = key.split("_")
        result[parts[0] + "".join(part.title() for part in parts[1:])] = value
    return result


def create_transactional_run_router(deps: TransactionalRunRouteDependencies) -> APIRouter:
    router = APIRouter(prefix="/api/v2", tags=["transactional-runs"])

    @router.get("/projects/{project_id}/runs/{run_id}")
    async def get_run(project_id: str, run_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        try:
            snapshot = _ledger(project_dir, project_id, run_id).transaction_snapshot()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "run": _public_row(snapshot["run"]),
            "stages": [_public_row(item) for item in snapshot["stages"]],
            "approvals": [_public_row(item) for item in snapshot["approvals"]],
            "timelineSelections": [
                _public_row(item) for item in snapshot["timelineSelections"]
            ],
        }

    @router.post("/projects/{project_id}/runs/{run_id}/approvals/{gate}")
    async def approve_gate(
        project_id: str,
        run_id: str,
        gate: str,
        req: TransactionalApprovalRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        normalized_gate = _GATE_ALIASES.get(str(gate).strip().lower())
        if normalized_gate is None:
            raise HTTPException(status_code=422, detail="Unknown Studio approval gate")
        decision = str(req.decision).strip().lower()
        if decision not in {"approved", "changes_requested"}:
            raise HTTPException(status_code=422, detail="Unsupported approval decision")
        normalized_idempotency_key = str(idempotency_key).strip()
        if not normalized_idempotency_key:
            raise HTTPException(status_code=422, detail="Idempotency-Key must not be empty")
        if len(normalized_idempotency_key) > MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Idempotency-Key must be at most "
                    f"{MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS} characters"
                ),
            )
        if deps.canonical_checkpoint_authority:
            if decision != "approved":
                raise HTTPException(422, "Use the canonical project change-request endpoint")
            from uuid import UUID, uuid5, NAMESPACE_URL
            if req.command is None:
                from web.checkpoint_authority import require_command
                require_command(None)
            expected_command_id = uuid5(NAMESPACE_URL, f"morpheus:{project_id}:{run_id}:{normalized_idempotency_key}")
            if UUID(str(req.command.commandId)) != expected_command_id:
                raise HTTPException(409, "Command identity must bind this run and Idempotency-Key")
            workspace = await deps.continue_workflow_gate(project_id, normalized_gate, command=req.command)
            return {"approval": workspace.get("checkpointCommand"), "workspace": workspace,
                    "idempotentReplay": bool(workspace.get("approvalCommandReplayed"))}
        ledger = _ledger(project_dir, project_id, run_id)
        try:
            existing = ledger.approval_by_idempotency(
                normalized_gate, normalized_idempotency_key
            )
            if existing is not None:
                # Idempotency replays describe the already committed command,
                # not the workflow's current head. A later stage may advance
                # the run pin; re-validating that newer pin first would turn a
                # byte-identical retry into a false conflict.
                expected_hash = str(req.graphContentHash or "")
                if (
                    str(existing.get("decision") or "") != decision
                    or str(existing.get("graph_content_hash") or "") != expected_hash
                    or str(existing.get("feedback") or "") != str(req.feedback or "")
                ):
                    raise ValueError(
                        "idempotency key was already used for different approval data"
                    )
                return {"approval": _public_row(existing), "idempotentReplay": True}
            pinned_hash = ledger.assert_graph_pin(
                req.graphContentHash, gate=normalized_gate
            )
            if decision == "changes_requested":
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Use the project change-request endpoint when feedback "
                        "must mutate the graph"
                    ),
                )
            ledger.assert_approval_gate_ready(normalized_gate)
            workspace = await deps.continue_workflow_gate(project_id, normalized_gate)
            approval = ledger.record_approval(
                gate=normalized_gate,
                decision=decision,
                idempotency_key=normalized_idempotency_key,
                graph_content_hash=req.graphContentHash,
                feedback=req.feedback,
                actor_id=deps.current_actor_id(),
                metadata={"apiVersion": "v2"},
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"approval": _public_row(approval), "workspace": workspace, "idempotentReplay": False}

    @router.post("/projects/{project_id}/restart")
    async def restart_pipeline(
        project_id: str, req: TransactionalRestartRequest
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        if req.endPhase < req.startPhase:
            raise HTTPException(status_code=422, detail="endPhase must not precede startPhase")
        phases = list(range(req.startPhase, req.endPhase + 1))
        job = await deps.spawn_pipeline_phase_job(
            "transactional_rebuild",
            phases,
            display_name="Transactional Studio Rebuild",
        )
        return {
            "jobId": job["id"],
            "status": job["status"],
            "message": job["message"],
            "phases": phases,
        }

    return router


__all__ = [
    "TransactionalRunRouteDependencies",
    "create_transactional_run_router",
]
