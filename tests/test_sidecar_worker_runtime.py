from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_worker_runtime import SidecarWorkerRuntime


class FakePipelineJobsPersistence:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.ensure_calls: list[Path] = []
        self.update_calls: list[dict[str, Any]] = []

    async def ensure_project(self, project_dir: Path) -> None:
        self.ensure_calls.append(project_dir)

    async def update_pipeline_job(self, **kwargs: Any) -> None:
        self.update_calls.append(kwargs)


def _runtime(
    tmp_path: Path,
    *,
    persistence: FakePipelineJobsPersistence | None = None,
    ui_jobs: dict[str, dict[str, Any]] | None = None,
) -> SidecarWorkerRuntime:
    return SidecarWorkerRuntime(
        ui_pipeline_jobs=ui_jobs if ui_jobs is not None else {},
        scheduled_job_sync_tasks=set(),
        current_project_id=lambda: "project_1",
        queue_execution_enabled=lambda: False,
        get_pipeline_jobs_persistence=lambda _client: persistence,
        get_http_client=lambda: object(),
        queue_job_matches_current_worker_origin=lambda _job: True,
        current_worker_queue_capacity=lambda _persistence: asyncio.sleep(0, result=4),
        default_job_name=lambda job_name, _target_phase: job_name.replace("_", " ").title(),
        pipeline_job_status_from_row=lambda row: {"status": row["status"]} if row else None,
        job_sub_progress=lambda *_args, **_kwargs: None,
        log_exception=lambda *_args, **_kwargs: None,
        pipeline_jobs_table="screenwire_pipeline_jobs",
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
        "phaseStartedAt": None,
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
