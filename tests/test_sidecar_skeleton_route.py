from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.skeleton import SkeletonRouteDependencies, create_skeleton_router


def test_change_request_preserves_durable_prior_approvals_on_empty_pod(tmp_path):
    synced = []
    client = _client_for(tmp_path, workspace_state={}, synced=synced,
        durable_approvals={"skeletonApprovedAt": "original-outline", "preAssetsApprovedAt": "original-cast",
                           "referencesApprovedAt": "revoked-reference", "timelineApprovedAt": "revoked-timeline"})
    response = client.post('/api/projects/project-a/request-changes',
        json={"gate": "references", "feedback": "Correct the reference"})
    assert response.status_code == 200
    assert synced[0][1] == {"skeletonApprovedAt": "original-outline", "preAssetsApprovedAt": "original-cast"}


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _client_for(
    project_dir: Path,
    *,
    workspace_state: dict[str, Any] | None = None,
    saved_states: list[dict[str, Any]] | None = None,
    spawned: list[tuple[tuple[Any, ...], dict[str, Any]]] | None = None,
    continued: list[tuple[str, str]] | None = None,
    synced: list[tuple[str, dict[str, Any], str | None]] | None = None,
    active_jobs: list[dict[str, Any]] | None = None,
    cancelled: list[tuple[str, str]] | None = None,
    events: list[tuple[str, dict[str, Any]]] | None = None,
    invalidations: list[tuple[Path, int, str, dict[str, Any]]] | None = None,
    revocations: list[tuple[str, str, tuple[str, ...], str]] | None = None,
    revocation_error: Exception | None = None,
    durable_approvals: dict[str, Any] | None = None,
) -> TestClient:
    async def refresh_checkpoint_state(project_id, state):
        if durable_approvals is not None:
            return {**state, "approvals": dict(durable_approvals)}
        return state
    async def spawn_pipeline_phase_job(*args: Any, **kwargs: Any) -> dict[str, Any]:
        if spawned is not None:
            spawned.append((args, kwargs))
        return {"id": "job-1", "status": "queued", "message": "started"}

    async def continue_workflow_gate(project_id: str, gate: str) -> dict[str, Any]:
        if continued is not None:
            continued.append((project_id, gate))
        return {"projectId": project_id, "gate": gate}

    async def workspace_snapshot_async(project_id: str) -> dict[str, Any]:
        return {"projectId": project_id, "snapshot": True}

    async def sync_checkpoint(
        project_id: str,
        approvals: dict[str, Any],
        *,
        current_gate: str | None,
    ) -> None:
        if synced is not None:
            synced.append((project_id, dict(approvals), current_gate))

    async def get_active_jobs(_project_id: str) -> list[dict[str, Any]] | None:
        return active_jobs

    async def cancel_queue_job(job: dict[str, Any], **kwargs: Any) -> None:
        if cancelled is not None:
            cancelled.append((str(job.get("job_key") or ""), str(kwargs.get("reason") or "")))

    def workspace_snapshot(project_id: str) -> dict[str, Any]:
        return {"projectId": project_id, "skeletonPlan": {"sections": ["outline"]}}

    def save_workspace_state_file(state: dict[str, Any]) -> None:
        if saved_states is not None:
            saved_states.append(json.loads(json.dumps(state)))

    def log_event(_logger: Any, _level: int, event_name: str, **fields: Any) -> None:
        if events is not None:
            events.append((event_name, fields))

    def mark_invalidation(path: Path, phase: int, reason: str, **kwargs: Any) -> None:
        if invalidations is not None:
            invalidations.append((path, phase, reason, kwargs))

    def record_revocations(
        project_id: str,
        gate: str,
        approval_keys: tuple[str, ...],
        feedback: str,
    ) -> None:
        if revocation_error is not None:
            raise revocation_error
        if revocations is not None:
            revocations.append((project_id, gate, approval_keys, feedback))

    app = FastAPI()
    app.include_router(
        create_skeleton_router(
            SkeletonRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                load_json=_load_json,
                workspace_snapshot=workspace_snapshot,
                workspace_snapshot_async=workspace_snapshot_async,
                spawn_pipeline_phase_job=spawn_pipeline_phase_job,
                continue_workflow_gate=continue_workflow_gate,
                workspace_state=lambda: json.loads(json.dumps(workspace_state or {})),
                refresh_checkpoint_state=refresh_checkpoint_state,
                save_workspace_state_file=save_workspace_state_file,
                sync_checkpoint_state_to_supabase=sync_checkpoint,
                approval_key=lambda gate: {
                    "skeleton": "skeletonApprovedAt",
                    "references": "referencesApprovedAt",
                }[str(gate).strip().lower()],
                approval_keys_to_revoke=lambda gate: {
                    "skeleton": (
                        "skeletonApprovedAt",
                        "preAssetsApprovedAt",
                        "referencesApprovedAt",
                        "timelineApprovedAt",
                        "videoApprovedAt",
                    ),
                    "references": (
                        "referencesApprovedAt",
                        "timelineApprovedAt",
                        "videoApprovedAt",
                    ),
                }[str(gate).strip().lower()],
                current_gate_for_approval_gate=lambda gate: {
                    "skeleton": "skeleton",
                    "references": "references",
                }.get(str(gate).strip().lower()),
                target_phase_threshold_for_gate_revoke=lambda gate: {
                    "skeleton": 2,
                    "references": 5,
                }.get(str(gate).strip().lower()),
                mark_pipeline_invalidation=mark_invalidation,
                record_approval_revocations=record_revocations,
                active_queue_jobs=get_active_jobs,
                cancel_queue_job=cancel_queue_job,
                log_exception=lambda *args, **kwargs: None,
                log_event=log_event,
            )
        )
    )
    return TestClient(app)


def test_skeleton_generate_requires_source_and_spawns_skeleton_job(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    source_path = project_dir / "source_files" / "script.txt"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("source", encoding="utf-8")
    spawned: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    response = _client_for(project_dir, spawned=spawned).post(
        "/api/projects/project-a/skeleton/generate"
    )

    assert response.status_code == 200
    assert response.json() == {
        "jobId": "job-1",
        "status": "queued",
        "message": "started",
    }
    assert spawned == [
        (
            ("atom_outline", 1),
            {"display_name": "Atom Outline", "skeleton_only": True},
        )
    ]


def test_skeleton_generate_rejects_project_without_source(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "source_files").mkdir(parents=True)

    response = _client_for(project_dir).post("/api/projects/project-a/skeleton/generate")

    assert response.status_code == 400
    assert "No story source found" in response.json()["detail"]


def test_skeleton_approval_routes_delegate_to_workflow_gate(tmp_path: Path) -> None:
    continued: list[tuple[str, str]] = []
    client = _client_for(tmp_path / "project-a", continued=continued)

    skeleton_response = client.post("/api/projects/project-a/skeleton/approve")
    gate_response = client.post(
        "/api/projects/project-a/approve",
        json={"gate": "  REFERENCES  "},
    )

    assert skeleton_response.status_code == 200
    assert gate_response.status_code == 200
    assert continued == [("project-a", "skeleton"), ("project-a", "references")]


def test_request_changes_revokes_approval_cancels_invalidated_jobs_and_returns_workspace(
    tmp_path: Path,
) -> None:
    state = {
        "approvals": {"skeletonApprovedAt": "old", "referencesApprovedAt": "stale"},
        "changeRequests": [],
    }
    saved: list[dict[str, Any]] = []
    synced: list[tuple[str, dict[str, Any], str | None]] = []
    cancelled: list[tuple[str, str]] = []
    events: list[tuple[str, dict[str, Any]]] = []
    invalidations: list[tuple[Path, int, str, dict[str, Any]]] = []
    revocations: list[tuple[str, str, tuple[str, ...], str]] = []

    response = _client_for(
        tmp_path / "project-a",
        workspace_state=state,
        saved_states=saved,
        synced=synced,
        active_jobs=[
            {"job_key": "keep", "target_phase": 1},
            {"job_key": "cancel", "target_phase": 3},
        ],
        cancelled=cancelled,
        events=events,
        invalidations=invalidations,
        revocations=revocations,
    ).post(
        "/api/projects/project-a/request-changes",
        json={"gate": "skeleton", "feedback": "Tighten the outline."},
    )

    assert response.status_code == 200
    assert response.json() == {"projectId": "project-a", "snapshot": True}
    assert saved[0]["approvals"] == {}
    assert saved[0]["changeRequests"][0]["gate"] == "skeleton"
    assert saved[0]["changeRequests"][0]["feedback"] == "Tighten the outline."
    assert "timestamp" in saved[0]["changeRequests"][0]
    assert synced == [("project-a", {}, "skeleton")]
    assert cancelled == [("cancel", "Approval revoked: skeleton")]
    assert invalidations == [
        (
            tmp_path / "project-a",
            2,
            "Approval revoked: skeleton",
            {
                "source": "checkpoint_change_request",
                "subject_type": "approval_gate",
                "subject_id": "skeleton",
                "clear_approvals": (
                    "skeletonApprovedAt",
                    "preAssetsApprovedAt",
                    "referencesApprovedAt",
                    "timelineApprovedAt",
                    "videoApprovedAt",
                ),
            },
        )
    ]
    assert revocations == [
        (
            "project-a",
            "skeleton",
            (
                "skeletonApprovedAt",
                "preAssetsApprovedAt",
                "referencesApprovedAt",
                "timelineApprovedAt",
                "videoApprovedAt",
            ),
            "Tighten the outline.",
        )
    ]
    assert events == [
        (
            "approval_ladder_revoked",
            {
                "project_id": "project-a",
                "gate": "skeleton",
                "dirty_from_phase": 2,
                "cleared_approval_keys": [
                    "skeletonApprovedAt",
                    "preAssetsApprovedAt",
                    "referencesApprovedAt",
                    "timelineApprovedAt",
                    "videoApprovedAt",
                ],
            },
        ),
        (
            "request_changes_jobs_cancelled",
            {
                "project_id": "project-a",
                "gate": "skeleton",
                "threshold_target_phase": 2,
                "cancelled_job_keys": ["cancel"],
            },
        )
    ]


def test_skeleton_edit_request_appends_feedback_and_returns_plan(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    requests_path = project_dir / "logs" / "ui_skeleton_feedback.json"
    requests_path.parent.mkdir(parents=True)
    requests_path.write_text(json.dumps([{"feedback": "old"}]), encoding="utf-8")

    response = _client_for(project_dir).post(
        "/api/projects/project-a/skeleton/edit-request",
        json={"feedback": "  Add a midpoint turn.  "},
    )

    assert response.status_code == 200
    assert response.json() == {"sections": ["outline"]}
    logged = json.loads(requests_path.read_text(encoding="utf-8"))
    assert [item["feedback"] for item in logged] == ["old", "Add a midpoint turn."]
    assert "timestamp" in logged[1]


def test_request_changes_aborts_before_workspace_mutation_when_revocation_fails(
    tmp_path: Path,
) -> None:
    saved: list[dict[str, Any]] = []
    synced: list[tuple[str, dict[str, Any], str | None]] = []
    client = _client_for(
        tmp_path / "project-a",
        workspace_state={"approvals": {"skeletonApprovedAt": "old"}},
        saved_states=saved,
        synced=synced,
        revocation_error=RuntimeError("ledger unavailable"),
    )

    with pytest.raises(RuntimeError, match="ledger unavailable"):
        client.post(
            "/api/projects/project-a/request-changes",
            json={"gate": "skeleton", "feedback": "Rebuild it."},
        )

    assert saved == []
    assert synced == []
