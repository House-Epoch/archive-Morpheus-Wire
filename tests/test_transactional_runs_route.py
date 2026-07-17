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
    stage = ledger.begin_stage(1)
    ledger.finish_stage(stage, status="completed")
    return project, run_id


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


def test_transactional_approval_is_hash_pinned_and_idempotent(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    pin = _run_pin(project, run_id)
    calls: list[Any] = []
    client = _client(project, calls)
    url = f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline"
    headers = {"Idempotency-Key": "approve-outline-1"}

    first = client.post(url, headers=headers, json={"graphContentHash": pin})
    replay = client.post(url, headers=headers, json={"graphContentHash": pin})

    assert first.status_code == 200
    assert first.json()["approval"]["gate"] == "skeleton"
    assert first.json()["idempotentReplay"] is False
    assert replay.status_code == 200
    assert replay.json()["idempotentReplay"] is True
    assert calls == [("approve", "project-a", "skeleton")]

    snapshot = client.get(f"/api/v2/projects/project-a/runs/{run_id}")
    assert snapshot.status_code == 200
    assert snapshot.json()["approvals"][0]["graphContentHash"] == pin


def test_transactional_approval_replay_survives_later_run_pin_advance(
    tmp_path: Path,
) -> None:
    project, run_id = _project(tmp_path)
    original_pin = _run_pin(project, run_id)
    calls: list[Any] = []
    client = _client(project, calls)
    url = f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline"
    headers = {"Idempotency-Key": "approve-outline-before-phase-3"}

    first = client.post(url, headers=headers, json={"graphContentHash": original_pin})
    assert first.status_code == 200

    graph = project / "graph" / "narrative_graph.json"
    graph.write_text(
        json.dumps({"schema_version": 5, "revision": 3, "changed": True}),
        encoding="utf-8",
    )
    _complete_stage(project, run_id, 3)
    assert _run_pin(project, run_id) != original_pin

    replay = client.post(url, headers=headers, json={"graphContentHash": original_pin})

    assert replay.status_code == 200
    assert replay.json()["idempotentReplay"] is True
    assert replay.json()["approval"]["graphContentHash"] == original_pin
    assert calls == [("approve", "project-a", "skeleton")]


def test_transactional_video_approval_is_supported(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    _complete_stage(project, run_id, 6)
    pin = _run_pin(project, run_id)
    _seed_prior_approvals(
        project, run_id, "skeleton", "entity", "references", "script", "timeline"
    )
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/video",
        headers={"Idempotency-Key": "approve-video-1"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 200
    assert response.json()["approval"]["gate"] == "video"
    assert calls == [("approve", "project-a", "video")]


def test_transactional_video_approval_rejects_incomplete_ladder(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    pin = _run_pin(project, run_id)
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/video",
        headers={"Idempotency-Key": "approve-video-too-early"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 409
    assert "phase 6 is not completed" in response.json()["detail"]
    assert calls == []


def test_transactional_script_approval_is_supported(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    _complete_stage(project, run_id, 5)
    pin = _run_pin(project, run_id)
    _seed_prior_approvals(project, run_id, "skeleton", "entity", "references")
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/script",
        headers={"Idempotency-Key": "approve-script-1"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 200
    assert response.json()["approval"]["gate"] == "script"
    assert calls == [("approve", "project-a", "script")]


def test_transactional_timeline_approval_requires_script(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    _complete_stage(project, run_id, 5)
    pin = _run_pin(project, run_id)
    _seed_prior_approvals(project, run_id, "skeleton", "entity", "references")
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/timeline",
        headers={"Idempotency-Key": "approve-timeline-before-script"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 409
    assert "script" in response.json()["detail"]
    assert calls == []


def test_transactional_replay_rejects_different_approval_data(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    pin = _run_pin(project, run_id)
    calls: list[Any] = []
    client = _client(project, calls)
    url = f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline"
    headers = {"Idempotency-Key": "approve-outline-1"}

    first = client.post(
        url,
        headers=headers,
        json={"graphContentHash": pin, "feedback": "first"},
    )
    replay = client.post(
        url,
        headers=headers,
        json={"graphContentHash": pin, "feedback": "different"},
    )

    assert first.status_code == 200
    assert replay.status_code == 409
    assert "different approval data" in replay.json()["detail"]
    assert calls == [("approve", "project-a", "skeleton")]


def test_transactional_approval_rejects_overlong_idempotency_key_before_mutation(
    tmp_path: Path,
) -> None:
    project, run_id = _project(tmp_path)
    pin = _run_pin(project, run_id)
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline",
        headers={"Idempotency-Key": "x" * 201},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 422
    assert calls == []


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


def test_transactional_approval_requires_authoritative_client_pin(tmp_path: Path) -> None:
    project, run_id = _project(tmp_path)
    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{run_id}/approvals/outline",
        headers={"Idempotency-Key": "missing-pin"},
        json={},
    )

    assert response.status_code == 409
    assert "committed lowercase 64-character" in response.json()["detail"]
    assert calls == []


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


def test_graph_stage_pins_committed_bytes_and_rejects_later_mutation(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project-a"
    graph = project / "graph" / "narrative_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text(
        json.dumps({"schema_version": 3, "revision": 1, "content_hash": "a" * 64}),
        encoding="utf-8",
    )
    initial_pin = hashlib.sha256(graph.read_bytes()).hexdigest()
    run_id = "run-graph-commit"
    ledger = LocalWorkflowLedger(project, run_id=run_id, project_id="project-a")
    ledger.start_run(start_phase=3, end_phase=3)
    stage = ledger.begin_stage(3)
    graph.write_text(
        json.dumps({"schema_version": 3, "revision": 2, "content_hash": "a" * 64}),
        encoding="utf-8",
    )
    committed_pin = hashlib.sha256(graph.read_bytes()).hexdigest()
    ledger.finish_stage(stage, status="completed")

    assert committed_pin != initial_pin
    assert ledger.assert_graph_pin(committed_pin, gate="entity") == committed_pin
    with pytest.raises(ValueError, match="no longer matches"):
        ledger.assert_graph_pin(initial_pin, gate="entity")

    graph.write_text(
        json.dumps({"schema_version": 3, "revision": 3, "content_hash": "a" * 64}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="committed stage output"):
        ledger.assert_graph_pin(committed_pin, gate="entity")


def test_prior_approval_is_resolved_across_pipeline_runs(tmp_path: Path) -> None:
    project, first_run_id = _project(tmp_path)
    _seed_prior_approvals(project, first_run_id, "skeleton")
    second_run_id = "run-transactional-2"
    second = LocalWorkflowLedger(
        project, run_id=second_run_id, project_id="project-a"
    )
    second.start_run(start_phase=3, end_phase=7)
    stage = second.begin_stage(3)
    second.finish_stage(stage, status="completed")
    pin = _run_pin(project, second_run_id)

    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{second_run_id}/approvals/entity",
        headers={"Idempotency-Key": "approve-cross-run-entity"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 200
    assert calls == [("approve", "project-a", "entity")]


def test_latest_revocation_blocks_historical_cross_run_approval(tmp_path: Path) -> None:
    project, first_run_id = _project(tmp_path)
    _seed_prior_approvals(project, first_run_id, "skeleton")
    second_run_id = "run-revocation"
    second = LocalWorkflowLedger(
        project, run_id=second_run_id, project_id="project-a"
    )
    second.start_run(start_phase=3, end_phase=7)
    stage = second.begin_stage(3)
    second.finish_stage(stage, status="completed")
    pin = _run_pin(project, second_run_id)

    assert record_latest_approval_revocations(
        project,
        project_id="project-a",
        gates=("skeleton", "entity", "references", "timeline", "video"),
        feedback="Rebuild from the outline.",
        source_gate="skeleton",
    )
    snapshot = second.transaction_snapshot()
    assert {
        row["gate"]: row["decision"] for row in snapshot["approvals"]
    } == {
        "skeleton": "revoked",
        "entity": "revoked",
        "references": "revoked",
        "timeline": "revoked",
        "video": "revoked",
    }

    calls: list[Any] = []
    response = _client(project, calls).post(
        f"/api/v2/projects/project-a/runs/{second_run_id}/approvals/entity",
        headers={"Idempotency-Key": "blocked-cross-run-entity"},
        json={"graphContentHash": pin},
    )

    assert response.status_code == 409
    assert "skeleton" in response.json()["detail"]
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

