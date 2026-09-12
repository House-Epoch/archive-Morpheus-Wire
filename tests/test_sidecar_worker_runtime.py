from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_pipeline_jobs import pipeline_job_status_from_row
from web.sidecar_worker_runtime import SidecarWorkerRuntime


class FakePipelineJobsPersistence:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.rows: list[dict[str, Any]] = []
        self.ensure_calls: list[Path] = []
        self.update_calls: list[dict[str, Any]] = []

    async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True) -> list[dict[str, Any]]:
        assert project_id == "project_1"
        assert include_terminal is True
        return self.rows

    async def select_rows(self, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    async def ensure_project(self, project_dir: Path) -> None:
        self.ensure_calls.append(project_dir)

    async def update_pipeline_job(self, **kwargs: Any) -> None:
        self.update_calls.append(kwargs)


def _runtime(
    tmp_path: Path,
    *,
    persistence: FakePipelineJobsPersistence | None = None,
    ui_jobs: dict[str, dict[str, Any]] | None = None,
    queue_enabled: bool = False,
    origin_matcher=lambda _job: True,
) -> SidecarWorkerRuntime:
    return SidecarWorkerRuntime(
        ui_pipeline_jobs=ui_jobs if ui_jobs is not None else {},
        scheduled_job_sync_tasks=set(),
        current_project_id=lambda: "project_1",
        queue_execution_enabled=lambda: queue_enabled,
        get_pipeline_jobs_persistence=lambda _client: persistence,
        get_http_client=lambda: object(),
        queue_job_matches_current_worker_origin=origin_matcher,
        current_worker_queue_capacity=lambda _persistence: asyncio.sleep(0, result=4),
        default_job_name=lambda job_name, _target_phase: job_name.replace("_", " ").title(),
        pipeline_job_status_from_row=pipeline_job_status_from_row,
        job_sub_progress=lambda *_args, **_kwargs: None,
        log_exception=lambda *_args, **_kwargs: None,
        pipeline_jobs_table="morpheuswire_pipeline_jobs",
        assert_project=lambda _project_id: tmp_path,
        current_request_user_ctx=lambda: {"id": "user_1", "email": "user@example.com"},
        current_correlation_id=lambda: "cid_1",
        resolve_worker_origin=lambda: "local-dev",
        service_build_revision=lambda: "rev_1",
    )


def test_worker_runtime_projects_local_jobs_for_current_project(tmp_path: Path) -> None:
    runtime = _runtime(
        tmp_path,
        ui_jobs={
            "frame_generation": {
                "id": "frame_generation",
                "name": "Frame Generation",
                "status": "running",
                "progress": 25,
                "message": "Generating",
                "projectId": "project_1",
                "targetPhase": 5,
                "activePhase": 5,
                "startedAt": "2026-07-15T01:00:00+00:00",
            }
        },
    )

    assert runtime.local_project_workers_payload()[0] == {
        "id": "frame_generation",
        "name": "Frame Generation",
        "status": "running",
        "progress": 25,
        "message": "Generating",
        "targetPhase": 5,
        "activePhase": 5,
        "cancellable": True,
        "subStage": None,
        "currentActivity": None,
        "lastCompleted": None,
        "completedCount": 0,
        "failedCount": 0,
        "artifactProgress": None,
        "phaseStartedAt": "2026-07-15T01:00:00+00:00",
        "statusAsOf": "2026-07-15T01:00:00+00:00",
    }


def test_worker_runtime_projects_supabase_queue_rows() -> None:
    payload = _runtime(Path("/tmp/project")).supabase_job_to_worker_payload(
        {
            "job_key": "frame_generation",
            "status": "queued",
            "progress": 0,
            "target_phase": 5,
            "payload": {},
        },
        queue_position=2,
    )

    assert payload["id"] == "frame_generation"
    assert payload["name"] == "Frame Generation"
    assert payload["status"] == "queued"
    assert payload["message"] == "Waiting in queue — 1 job ahead"


def test_worker_runtime_forwards_artifact_progress() -> None:
    payload = _runtime(Path("/tmp/project")).supabase_job_to_worker_payload(
        {
            "job_key": "reference_build",
            "status": "running",
            "progress": 50,
            "target_phase": 4,
            "payload": {
                "artifactProgress": {"phase": 4, "done": 3, "expected": 10},
            },
        }
    )

    assert payload["artifactProgress"] == {"phase": 4, "done": 3, "expected": 10}


def test_worker_runtime_prefers_operator_wait_reason_over_slot_copy() -> None:
    reason = (
        "Waiting for a worker on the job's build revision "
        "(required abc123, this worker def456) — requeued for ~60s. "
        "Not a free-slot delay."
    )
    payload = _runtime(Path("/tmp/project")).supabase_job_to_worker_payload(
        {
            "job_key": "skeleton_generation",
            "status": "queued",
            "progress": 0,
            "target_phase": 1,
            "message": reason,
            "payload": {"wait_reason": "stale_revision"},
        },
        queue_position=0,
    )

    assert payload["status"] == "queued"
    assert payload["message"] == "Waiting for an updated worker to become available."
    assert payload["waitReason"] == "worker_build_revision_mismatch"
    assert payload["execution"]["state"] == "blocked"
    assert payload["execution"]["reasonCode"] == "worker_build_revision_mismatch"
    assert "slot is available" not in payload["message"]


def test_worker_runtime_does_not_copy_backend_failure_prose_into_member_payload() -> None:
    payload = _runtime(Path("/tmp/project")).supabase_job_to_worker_payload(
        {
            "job_key": "video_generation",
            "status": "error",
            "progress": 80,
            "target_phase": 6,
            "message": "Traceback: provider_sdk.InternalError /private/path token=abc",
            "payload": {"failure_cause": "provider_failure"},
        }
    )

    assert payload["execution"]["state"] == "failed"
    assert payload["execution"]["reasonCode"] == "provider_failure"
    assert payload["message"] == "This step stopped before it finished."
    assert "provider_sdk" not in repr(payload)


@pytest.mark.asyncio
async def test_local_runtime_recovers_terminal_workers_after_sidecar_restart(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "preprod-row",
            "job_key": "preproduction_build",
            "status": "error",
            "progress": 100,
            "target_phase": 3,
            "active_phase": 2,
            "updated_at": "2026-07-11T05:55:02+00:00",
            "message": "Script Build failed before phase 3 completed",
            "payload": {"worker_origin": "local-dev"},
        },
        {
            "id": "stale-running-row",
            "job_key": "frame_generation",
            "status": "running",
            "progress": 42,
            "target_phase": 5,
            "active_phase": 5,
            "updated_at": "2026-07-11T05:54:00+00:00",
            "message": "No longer attached",
            "payload": {"worker_origin": "local-dev"},
        },
    ]

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=False,
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [],
    )

    assert [worker["id"] for worker in workers] == ["preproduction_build"]
    assert workers[0]["status"] == "error"
    assert workers[0]["activePhase"] == 2


@pytest.mark.asyncio
async def test_local_runtime_displays_remote_terminal_error_but_not_remote_active_job(
    tmp_path: Path,
) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "remote-error",
            "job_key": "atom_outline",
            "status": "error",
            "progress": 100,
            "target_phase": 1,
            "updated_at": "2026-08-29T19:22:32+00:00",
            "payload": {"worker_origin": "railway-prod", "failure_cause": "storyatom_timeout"},
        },
        {
            "id": "remote-running",
            "job_key": "frame_generation",
            "status": "running",
            "progress": 40,
            "target_phase": 5,
            "updated_at": "2026-08-29T19:23:00+00:00",
            "payload": {"worker_origin": "railway-prod"},
        },
    ]

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=True,
        origin_matcher=lambda row: row.get("payload", {}).get("worker_origin") == "local-dev",
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [],
    )

    assert [worker["id"] for worker in workers] == ["atom_outline"]
    assert workers[0]["execution"]["state"] == "failed"


@pytest.mark.asyncio
async def test_local_runtime_prefers_attached_in_memory_worker(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "old-row",
            "job_key": "preproduction_build",
            "status": "error",
            "target_phase": 3,
            "payload": {"worker_origin": "local-dev"},
        }
    ]
    attached = {
        "id": "preproduction_build",
        "name": "Script Build",
        "status": "running",
        "progress": 29,
        "message": "Running Stage 2 frame contracts",
        "targetPhase": 3,
        "activePhase": 2,
        "cancellable": False,
        "subStage": None,
        "currentActivity": None,
        "lastCompleted": None,
        "completedCount": 0,
        "failedCount": 0,
        "phaseStartedAt": None,
    }

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=False,
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [attached],
    )

    assert workers == [attached]


@pytest.mark.asyncio
async def test_worker_runtime_hides_error_superseded_by_later_higher_phase_completion(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "preprod-row",
            "job_key": "preproduction_build",
            "status": "error",
            "progress": 100,
            "target_phase": 3,
            "active_phase": 3,
            "updated_at": "2026-05-24T10:06:07+00:00",
            "message": "Phase 3 prompt consistency validation failed.",
            "payload": {"worker_origin": "deploy-hermetic-v2"},
        },
        {
            "id": "reference-row",
            "job_key": "reference_build",
            "status": "complete",
            "progress": 100,
            "target_phase": 4,
            "active_phase": 4,
            "completed_at": "2026-05-24T10:29:40+00:00",
            "updated_at": "2026-05-24T10:29:40+00:00",
            "message": "Pipeline job completed",
            "payload": {"worker_origin": "deploy-hermetic-v2"},
        },
    ]

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=True,
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [],
    )

    assert [worker["id"] for worker in workers] == ["reference_build"]
    assert workers[0]["status"] == "complete"


@pytest.mark.asyncio
async def test_worker_runtime_keeps_error_without_later_covering_completion(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "preprod-row",
            "job_key": "preproduction_build",
            "status": "error",
            "progress": 100,
            "target_phase": 3,
            "active_phase": 3,
            "updated_at": "2026-05-24T10:30:00+00:00",
            "message": "Current phase 3 failure",
            "payload": {"worker_origin": "deploy-hermetic-v2"},
        },
        {
            "id": "skeleton-row",
            "job_key": "skeleton_generation",
            "status": "complete",
            "progress": 100,
            "target_phase": 2,
            "active_phase": 2,
            "completed_at": "2026-05-24T10:31:00+00:00",
            "message": "Older phase completed",
            "payload": {"worker_origin": "deploy-hermetic-v2"},
        },
    ]

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=True,
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [],
    )

    assert [worker["id"] for worker in workers] == [
        "preproduction_build",
        "skeleton_generation",
    ]
    assert workers[0]["status"] == "error"


@pytest.mark.asyncio
async def test_worker_runtime_preserves_canonical_revision_resolution_action(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.storyatom import consumption

    monkeypatch.setattr(
        consumption,
        "resolve_presentation_revision",
        lambda _project_dir: ("rev-b", "test", True),
    )
    persistence = FakePipelineJobsPersistence(tmp_path)
    persistence.rows = [
        {
            "id": "video-row",
            "job_key": "video_generation",
            "status": "error",
            "progress": 80,
            "target_phase": 6,
            "expected_authoring_revision": "rev-a",
            "payload": {
                "failure_cause": "authoring_revision_mismatch",
                "revisionState": "stale",
                "replanRequired": True,
                "resolutionAction": "retry_current_revision",
            },
        }
    ]

    workers = await _runtime(
        tmp_path,
        persistence=persistence,
        queue_enabled=True,
    ).project_workers_payload_async(
        "project_1",
        local_project_workers_payload=lambda: [],
    )

    assert workers[0]["currentAuthoringRevision"] == "rev-b"
    assert workers[0]["revisionState"] == "stale"
    assert workers[0]["resolutionAction"] == "retry_current_revision"
    assert workers[0]["execution"]["action"] == "retry"
    assert workers[0]["execution"]["resolutionAction"] == "retry_current_revision"


@pytest.mark.asyncio
async def test_worker_runtime_syncs_job_state_to_supabase(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence(tmp_path)

    await _runtime(tmp_path, persistence=persistence).sync_job_state_to_supabase(
        {
            "id": "frame_generation",
            "projectId": "project_1",
            "status": "running",
            "progress": 40,
            "message": "Working",
            "activePhase": 5,
            "targetPhase": 5,
            "phaseNumbers": [5],
        }
    )

    assert persistence.ensure_calls == [tmp_path]
    assert persistence.update_calls[0]["job_key"] == "frame_generation"
    assert persistence.update_calls[0]["payload"]["worker_origin"] == "local-dev"
    assert persistence.update_calls[0]["owner_user_id"] == "user_1"
