from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pipeline.runtime import processes
from web.sidecar_ui_jobs import (
    cancel_ui_pipeline_job,
    clear_invalid_video_generation_state,
    running_cancellable_jobs,
    terminate_job_process,
)


@pytest.fixture
def force_nt_termination(monkeypatch: pytest.MonkeyPatch) -> None:
    # FakeProcess models the "nt" branch of terminate_process_tree (no pid,
    # no process group); the POSIX branch calls os.killpg(process.pid, ...)
    # and would AttributeError on Linux hosts.
    monkeypatch.setattr(processes, "os", SimpleNamespace(name="nt"))


class FakeProcess:
    def __init__(self, *, timeout_once: bool = False) -> None:
        self.returncode: int | None = None
        self.terminated = False
        self.killed = False
        self.timeout_once = timeout_once

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> None:
        if self.timeout_once:
            self.timeout_once = False
            raise asyncio.TimeoutError
        self.returncode = 0


@pytest.mark.asyncio
async def test_terminate_job_process_terminates_running_process(
    force_nt_termination: None,
) -> None:
    proc = FakeProcess()
    job: dict[str, Any] = {"process": proc}

    await terminate_job_process(job)

    assert proc.terminated
    assert job["process"] is None


@pytest.mark.asyncio
async def test_terminate_job_process_kills_after_timeout(
    force_nt_termination: None,
) -> None:
    proc = FakeProcess(timeout_once=True)
    job: dict[str, Any] = {"process": proc}

    await terminate_job_process(job)

    assert proc.terminated
    assert proc.killed
    assert job["process"] is None


@pytest.mark.asyncio
async def test_cancel_ui_pipeline_job_marks_error_and_invalidates(tmp_path: Path) -> None:
    invalidations: list[tuple[Any, ...]] = []
    synced: list[dict[str, Any]] = []
    logs: list[tuple[Any, ...]] = []
    jobs = {"video_generation": {"id": "video_generation", "targetPhase": 6, "status": "running", "process": None}}
    job = jobs["video_generation"]

    await cancel_ui_pipeline_job(
        job,
        project_dir=tmp_path,
        ui_pipeline_jobs=jobs,
        schedule_job_sync=lambda item: synced.append(dict(item)),
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        job_stop_phase_and_approvals=lambda _job: (6, ("timelineApprovedAt", "videoApprovedAt")),
        log=lambda *args, **kwargs: logs.append((args, kwargs)),
        reason="Stopped",
    )

    assert job["cancelRequested"] is True
    assert job["status"] == "error"
    assert job["message"] == "Stopped"
    assert "video_generation" not in jobs
    assert synced and synced[0]["id"] == "video_generation"
    assert invalidations[0][0][:3] == (tmp_path, 6, "stopped_by_user")


def test_running_cancellable_jobs_filters_running_stoppable_jobs() -> None:
    jobs = {
        "a": {"id": "a", "status": "running", "targetPhase": 6},
        "b": {"id": "b", "status": "running", "targetPhase": 4},
        "c": {"id": "c", "status": "complete", "targetPhase": 6},
    }

    # An arbitrary predicate: what is asserted here is that the selector applies
    # the one it is given AND the running check. Which phases are actually
    # stoppable is `sidecar_pipeline_jobs.target_phase_is_user_stoppable`, and
    # it is pinned against the routes in test_sidecar_workers_route.
    result = running_cancellable_jobs(
        jobs,
        job_is_user_stoppable=lambda job: job.get("targetPhase") == 6,
    )

    assert [job["id"] for job in result] == ["a"]


@pytest.mark.asyncio
async def test_clear_invalid_video_generation_state_preserves_or_clears_approval(tmp_path: Path) -> None:
    invalidations: list[tuple[Any, ...]] = []
    dirty_calls: list[tuple[Any, ...]] = []
    logs: list[tuple[Any, ...]] = []
    jobs = {"video_generation": {"id": "video_generation", "status": "running", "process": None}}

    async def mark_dirty(*args: Any, **kwargs: Any) -> None:
        dirty_calls.append((args, kwargs))

    await clear_invalid_video_generation_state(
        "",
        project_dir=tmp_path,
        ui_pipeline_jobs=jobs,
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        mark_timeline_video_dirty=mark_dirty,
        log=lambda *args, **kwargs: logs.append((args, kwargs)),
        source="repair",
        preserve_approval=True,
    )

    assert invalidations[0][0][:3] == (tmp_path, 6, "video_generation_preflight_failed")
    assert dirty_calls == []
    assert jobs["video_generation"]["status"] == "error"
    assert jobs["video_generation"]["message"].startswith("Video Generation blocked:")
