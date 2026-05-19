from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_job_sync import (
    JobSyncDependencies,
    schedule_job_sync,
    sync_job_state_to_supabase,
)


class FakePipelineJobsPersistence:
    def __init__(self) -> None:
        self.ensured: list[Path] = []
        self.updates: list[dict[str, Any]] = []

    async def ensure_project(self, project_dir: Path) -> None:
        self.ensured.append(project_dir)

    async def update_pipeline_job(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)


def _deps(
    persistence: Any,
    *,
    user_ctx: dict[str, str] | None = None,
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] | None = None,
    project_dir: Path | None = None,
) -> JobSyncDependencies:
    target_dir = project_dir or Path("/tmp/project_1")

    def log_exception(*args: Any, **kwargs: Any) -> None:
        if logs is not None:
            logs.append((args, kwargs))

    return JobSyncDependencies(
        persistence=persistence,
        current_project_id=lambda: "project_1",
        assert_project=lambda project_id: target_dir / project_id,
        current_request_user_ctx=lambda: user_ctx or {},
        current_correlation_id=lambda: "trace-fallback",
        resolve_worker_origin=lambda: "deploy-hermetic-v2",
        service_build_revision=lambda: "rev123",
        log_exception=log_exception,
    )


@pytest.mark.asyncio
async def test_sync_job_state_to_supabase_persists_job_state_and_owner_fields() -> None:
    persistence = FakePipelineJobsPersistence()

    await sync_job_state_to_supabase(
        {
            "id": "job_1",
            "projectId": "project_2",
            "status": "running",
            "progress": 37,
            "message": "Rendering",
            "activePhase": 5,
            "targetPhase": 6,
            "phaseNumbers": [5, 6],
            "cancelRequested": True,
            "correlationId": "trace-job",
            "workerName": "sidecar-worker",
            "ownerUserId": "job-user",
            "ownerEmail": "job@example.com",
        },
        deps=_deps(persistence, user_ctx={"id": "ctx-user", "email": "ctx@example.com"}),
    )

    assert persistence.ensured == [Path("/tmp/project_1/project_2")]
    assert persistence.updates == [
        {
            "project_id": "project_2",
            "job_key": "job_1",
            "status": "running",
            "progress": 37,
            "message": "Rendering",
            "active_phase": 5,
            "target_phase": 6,
            "cancel_requested": True,
            "payload": {
                "phaseNumbers": [5, 6],
                "cancelRequested": True,
                "correlation_id": "trace-job",
                "worker_origin": "deploy-hermetic-v2",
                "dispatch_revision": "rev123",
            },
            "worker_name": "sidecar-worker",
            "owner_user_id": "job-user",
            "owner_email": "job@example.com",
        }
    ]


@pytest.mark.asyncio
async def test_sync_job_state_to_supabase_falls_back_to_context_owner_and_trace() -> None:
    persistence = FakePipelineJobsPersistence()

    await sync_job_state_to_supabase(
        {
            "id": "job_1",
            "status": "queued",
            "progress": 0,
            "message": "",
            "targetPhase": 4,
        },
        deps=_deps(persistence, user_ctx={"id": "ctx-user", "email": "ctx@example.com"}),
    )

    update = persistence.updates[0]
    assert update["project_id"] == "project_1"
    assert update["active_phase"] is None
    assert update["target_phase"] == 4
    assert update["payload"]["correlation_id"] == "trace-fallback"
    assert update["owner_user_id"] == "ctx-user"
    assert update["owner_email"] == "ctx@example.com"


@pytest.mark.asyncio
async def test_sync_job_state_to_supabase_noops_without_persistence() -> None:
    await sync_job_state_to_supabase({"id": "job_1"}, deps=_deps(None))


@pytest.mark.asyncio
async def test_sync_job_state_to_supabase_logs_failures() -> None:
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class FailingPersistence:
        async def ensure_project(self, _project_dir: Path) -> None:
            raise RuntimeError("boom")

    await sync_job_state_to_supabase(
        {"id": "job_1", "projectId": "project_2", "status": "running", "targetPhase": 6},
        deps=_deps(FailingPersistence(), logs=logs),
    )

    assert logs[0][0][0:2] == ("SupabasePersistence", "job_sync_failed")
    assert logs[0][1]["project_id"] == "project_2"
    assert logs[0][1]["job_key"] == "job_1"
    assert logs[0][1]["job_status"] == "running"
    assert logs[0][1]["target_phase"] == 6


@pytest.mark.asyncio
async def test_schedule_job_sync_tracks_and_discards_task() -> None:
    synced: list[dict[str, Any]] = []
    task_set: set[Any] = set()

    async def sync(job: dict[str, Any]) -> None:
        synced.append(job)

    task = schedule_job_sync({"id": "job_1"}, task_set=task_set, sync_job_state_to_supabase=sync)

    assert task is not None
    assert task in task_set
    await task
    await asyncio.sleep(0)
    assert synced == [{"id": "job_1"}]
    assert task_set == set()
