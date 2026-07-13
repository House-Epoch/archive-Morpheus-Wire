from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.kernel.workflow_ledger import LocalWorkflowLedger
from web.routes.transactional_runs import (
    TransactionalRunRouteDependencies,
    create_transactional_run_router,
)


def _project(tmp_path: Path) -> tuple[Path, str]:
    project = tmp_path / "project-a"
    graph = project / "graph" / "narrative_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text(
        json.dumps({"schema_version": 5, "revision": 2, "content_hash": "a" * 64}),
        encoding="utf-8",
    )
    run_id = "run-transactional"
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    ledger.start_run(start_phase=1, end_phase=7)
    return project, run_id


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


def test_transactional_approval_is_hash_pinned_and_idempotent(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    calls: list[Any] = []
    client = _client(project, calls)
    url = f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline"
    headers = {"Idempotency-Key": "approve-outline-1"}

    first = client.post(url, headers=headers, json={"graphContentHash": "a" * 64})
    replay = client.post(url, headers=headers, json={"graphContentHash": "a" * 64})

    assert first.status_code == 200
    assert first.json()["approval"]["gate"] == "skeleton"
    assert first.json()["idempotentReplay"] is False
    assert replay.status_code == 200
    assert replay.json()["idempotentReplay"] is True
    assert calls == [("approve", "project-a", "skeleton")]

    snapshot = client.get(f"/api/v2/projects/project-a/runs/{run_id}")
    assert snapshot.status_code == 200
    assert snapshot.json()["approvals"][0]["graphContentHash"] == "a" * 64


def test_transactional_approval_rejects_stale_graph_before_gate_mutation(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline",
        headers={"Idempotency-Key": "stale"},
        json={"graphContentHash": "b" * 64},
    )
    assert response.status_code == 409
    assert calls == []


def test_transactional_restart_dispatches_requested_phase_range(tmp_path: Path) -> None:
    project, _run_id = _project(tmp_path)
    calls: list[Any] = []
    response = _client(project, calls).post(
        "/api/v2/projects/project-a/restart", json={"startPhase": 3, "endPhase": 5}
    )
    assert response.status_code == 200
    assert response.json()["phases"] == [3, 4, 5]
    assert calls[0][0:3] == ("spawn", "transactional_rebuild", [3, 4, 5])

