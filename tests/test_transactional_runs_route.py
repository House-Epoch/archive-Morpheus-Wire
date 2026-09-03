from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.kernel.workflow_ledger import (
    LocalWorkflowLedger,
    record_latest_approval_revocations,
)
from web.routes.transactional_runs import (
    TransactionalRunRouteDependencies,
    create_transactional_run_router,
)


def _complete_stage(project: Path, run_id: str, phase_number: int) -> None:
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    stage = ledger.begin_stage(phase_number)
    ledger.finish_stage(stage, status="completed")


def _run_pin(project: Path, run_id: str) -> str:
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    return str(ledger.transaction_snapshot()["run"]["graph_content_hash"] or "")


def _seed_prior_approvals(project: Path, run_id: str, *gates: str) -> None:
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    for gate in gates:
        ledger.record_approval(
            gate=gate,
            decision="approved",
            idempotency_key=f"seed-{gate}",
        )


def _client(project: Path, calls: list[Any]) -> TestClient:
    async def approve(project_id: str, gate: str) -> dict[str, Any]:
        calls.append(("approve", project_id, gate))
        return {"currentGate": gate}

    async def spawn(name: str, phases: list[int], **kwargs: Any) -> dict[str, Any]:
        calls.append(("spawn", name, phases, kwargs))
        return {"id": "job-1", "status": "queued", "message": "Queued"}

    app = FastAPI()
    app.include_router(
        create_transactional_run_router(
            TransactionalRunRouteDependencies(
                assert_project=lambda _project_id: project,
                continue_workflow_gate=approve,
                spawn_pipeline_phase_job=spawn,
                current_actor_id=lambda: "actor-1",
            )
        )
    )
    return TestClient(app)


def test_outline_without_graph_uses_committed_stage_output_pin(tmp_path: Path) -> None:
    project = tmp_path / "project-a"
    run_id = "run-no-graph"
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    ledger.start_run(start_phase=1, end_phase=1)
    stage = ledger.begin_stage(1)
    outline = project / "creative_output" / "outline_skeleton.md"
    outline.parent.mkdir(parents=True, exist_ok=True)
    outline.write_text("# Committed outline\n", encoding="utf-8")
    ledger.finish_stage(stage, status="completed")
    pin = _run_pin(project, run_id)

    assert len(pin) == 64
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline",
        headers={"Idempotency-Key": "approve-no-graph-outline"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 200
    assert calls == [("approve", "project-a", "skeleton")]


