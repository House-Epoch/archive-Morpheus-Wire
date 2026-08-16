"""A user Stop must kill the job and stay parked until an explicit resume.

Workers used to force-resume paused work in three ways:

1. ``update_pipeline_job(status='queued')`` defaulted ``cancel_requested=False``
2. The stuck-progress / SIGTERM / shutdown paths wrote that queued row
3. Catch-up spawned a different job key on the same project

These tests pin the worker-side hold so a Stop is terminal until /retry.
"""
from __future__ import annotations

from typing import Any

import pytest

from workers.supabase_pipeline_worker import _hold_if_user_stopped
from web.sidecar_queue_jobs import job_has_user_stop


class _FakePersistence:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self.row = row
        self.updates: list[dict[str, Any]] = []

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        return self.row

    async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
        self.updates.append(kwargs)
        return kwargs


@pytest.mark.asyncio
async def test_hold_if_user_stopped_finalizes_a_running_cancel() -> None:
    row = {
        "status": "cancel_requested",
        "cancel_requested": True,
        "progress": 41,
        "payload": {"correlation_id": "cid-1"},
        "result": {"partial": True},
        "owner_user_id": "user_1",
        "owner_email": "user@example.com",
    }
    persistence = _FakePersistence(row)

    held = await _hold_if_user_stopped(
        persistence,
        {"status": "running", "cancel_requested": True},
        project_id="project_1",
        job_key="video_generation",
        target_phase=6,
        progress=41,
        payload={"subStage": "clip 1"},
        message="Stopped by user",
    )

    assert held is True
    assert len(persistence.updates) == 1
    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["payload"]["cancelRequested"] is True
    assert update["job_key"] == "video_generation"


@pytest.mark.asyncio
async def test_hold_if_user_stopped_rereads_when_snapshot_is_stale() -> None:
    persistence = _FakePersistence(
        {"status": "error", "cancel_requested": True, "payload": {}}
    )

    held = await _hold_if_user_stopped(
        persistence,
        {"status": "running"},
        project_id="project_1",
        job_key="video_generation",
        target_phase=6,
    )

    assert held is True
    assert persistence.updates[0]["cancel_requested"] is True


@pytest.mark.asyncio
async def test_hold_if_user_stopped_leaves_a_healthy_row_alone() -> None:
    persistence = _FakePersistence({"status": "running", "cancel_requested": False})

    held = await _hold_if_user_stopped(
        persistence,
        {"status": "running"},
        project_id="project_1",
        job_key="video_generation",
        target_phase=6,
    )

    assert held is False
    assert persistence.updates == []


def test_sigterm_snapshot_with_cancel_flag_is_a_user_stop() -> None:
    """The -15 requeue path used to treat a user-killed subprocess as deploy SIGTERM."""
    assert job_has_user_stop(
        {"status": "cancel_requested", "cancel_requested": True}
    ) is True
    assert job_has_user_stop(
        {"status": "running", "payload": {"cancel_requested": True}}
    ) is True
