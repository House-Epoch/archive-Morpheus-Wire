from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_queue_jobs import (
    active_queue_jobs,
    any_paused_queue_job,
    cancel_queue_job,
    clear_queue_invalidations_covered_by_completion,
    completed_queue_job_covers_dirty_state,
    failed_queue_job,
    job_has_user_stop,
    paused_queue_job,
    queue_job_is_unclaimed,
    queue_job_is_user_paused,
    queue_job_stop_phase_and_approvals,
)


class FakePipelineJobsPersistence:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.row_by_key: dict[str, dict[str, Any] | None] = {}
        self.list_calls: list[tuple[str, bool]] = []
        self.updates: list[dict[str, Any]] = []

    async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True) -> list[dict[str, Any]]:
        self.list_calls.append((project_id, include_terminal))
        return self.rows

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        return self.row_by_key.get(f"{project_id}:{job_key}")

    async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
        self.updates.append(kwargs)
        return kwargs


class FakeAssetsPersistence:
    def __init__(self) -> None:
        self.synced: list[tuple[Path, str]] = []

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str) -> None:
        self.synced.append((project_dir, rel_path))


@pytest.mark.asyncio
async def test_active_queue_jobs_filters_current_worker_origin() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.rows = [
        {"job_key": "frame_generation", "payload": {"worker_origin": "deploy"}},
        {"job_key": "video_generation", "payload": {"worker_origin": "local"}},
    ]

    rows = await active_queue_jobs(
        "project_1",
        persistence=persistence,
        queue_job_matches_current_worker_origin=lambda row: row["payload"]["worker_origin"] == "deploy",
        log_exception=lambda *args, **kwargs: None,
    )

    assert persistence.list_calls == [("project_1", False)]
    assert rows == [persistence.rows[0]]


@pytest.mark.asyncio
async def test_failed_queue_job_returns_only_error_rows() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {"job_key": "frame_generation", "status": "complete"},
        "project_1:video_generation": {"job_key": "video_generation", "status": "error"},
    }

    assert await failed_queue_job(
        "project_1",
        "frame_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) is None
    assert await failed_queue_job(
        "project_1",
        "video_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) == {"job_key": "video_generation", "status": "error"}


@pytest.mark.asyncio
async def test_completed_queue_job_covers_dirty_state_returns_current_completion() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {
            "job_key": "frame_generation",
            "status": "complete",
            "target_phase": 5,
            "updated_at": "2026-05-14T12:00:00+00:00",
        }
    }

    row = await completed_queue_job_covers_dirty_state(
        "project_1",
        "frame_generation",
        target_phase=5,
        invalidations={"phase_5": {"dirtyAt": "2026-05-14T11:59:00+00:00"}},
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )

    assert row == persistence.row_by_key["project_1:frame_generation"]

    stale = await completed_queue_job_covers_dirty_state(
        "project_1",
        "frame_generation",
        target_phase=5,
        invalidations={"phase_5": {"dirtyAt": "2026-05-14T12:01:00+00:00"}},
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )
    assert stale is None


@pytest.mark.asyncio
async def test_clear_queue_invalidations_syncs_workspace_state(tmp_path: Path) -> None:
    assets = FakeAssetsPersistence()
    cleared: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    await clear_queue_invalidations_covered_by_completion(
        "project_1",
        {"updated_at": "2026-05-14T12:00:00+00:00"},
        target_phase=3,
        project_dir=tmp_path,
        assets_persistence=assets,
        clear_pipeline_invalidations=lambda *args, **kwargs: cleared.append((args, kwargs)),
        log_exception=lambda *args, **kwargs: None,
    )

    assert cleared == [
        (
            (tmp_path, 1, 2, 3),
            {"not_after": datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc)},
        )
    ]
    assert assets.synced == [(tmp_path, "logs/ui_workspace_state.json")]


@pytest.mark.asyncio
async def test_cancel_queue_job_marks_cancel_requested_and_invalidates(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence()
    invalidations: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    job = {
        "project_id": "project_1",
        "job_key": "video_generation",
        "status": "running",
        "progress": 42,
        "active_phase": 6,
        "target_phase": 6,
        "payload": {"worker_origin": "deploy"},
        "result": {"clip_count": 2},
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        log=lambda *args, **kwargs: logs.append((args, kwargs)),
        reason="Stopped in test",
    )

    assert invalidations[0] == (
        (tmp_path, 6, "stopped_by_user"),
        {
            "source": "video_generation",
            "subject_type": "workflow",
            "subject_id": "video_generation",
            "clear_approvals": ("videoApprovedAt",),
        },
    )
    assert persistence.updates == [
        {
            "project_id": "project_1",
            "job_key": "video_generation",
            "status": "cancel_requested",
            "progress": 42,
            "message": "Stopped in test",
            "active_phase": 6,
            "target_phase": 6,
            "cancel_requested": True,
            "payload": {"worker_origin": "deploy"},
            "result": {"clip_count": 2},
            "worker_name": "worker-1",
            "owner_user_id": "user_1",
            "owner_email": "user@example.com",
        }
    ]
    assert logs[0][0][:2] == ("Queue", "Cancellation requested for pipeline job")


@pytest.mark.asyncio
async def test_cancel_queue_job_finalizes_unclaimed_queued_row(tmp_path: Path) -> None:
    # An unclaimed queued row has no worker that will ever observe the cancel
    # flag, so parking it in `cancel_requested` wedges the job key forever.
    persistence = FakePipelineJobsPersistence()
    job = {
        "project_id": "project_1",
        "job_key": "video_generation",
        "status": "queued",
        "progress": 0,
        "active_phase": 0,
        "target_phase": 6,
        "payload": {"worker_origin": "deploy"},
        "result": {},
        "worker_name": None,
        "claimed_by": None,
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["message"] == "Stopped by user"
    assert update["payload"]["cancel_finalized_reason"] == "unclaimed_queued_cancel"
    assert update["payload"]["cancelled_by"] == "user@example.com"
    assert update["payload"]["worker_origin"] == "deploy"


@pytest.mark.asyncio
async def test_cancel_queue_job_finalizes_queued_row_with_stale_worker_name(tmp_path: Path) -> None:
    # A requeue can leave the prior claimant stamped on a `queued` row. There
    # is still no live subprocess, so it must finalize rather than park in
    # `cancel_requested` with nobody to drain it.
    persistence = FakePipelineJobsPersistence()
    job = {
        "project_id": "project_1",
        "job_key": "frame_generation",
        "status": "queued",
        "progress": 0,
        "target_phase": 5,
        "payload": {"worker_origin": "deploy"},
        "result": {},
        "worker_name": "worker-1",
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["payload"]["cancel_finalized_reason"] == "unclaimed_queued_cancel"


def test_queue_job_is_unclaimed_for_every_queued_row() -> None:
    assert queue_job_is_unclaimed({"status": "queued"}) is True
    assert queue_job_is_unclaimed({"status": "queued", "worker_name": ""}) is True
    # A stale worker_name left behind by a requeue does not mean a live
    # subprocess: `queued` is only reachable with the claim released.
    assert queue_job_is_unclaimed({"status": "queued", "worker_name": "worker-1"}) is True
    assert queue_job_is_unclaimed({"status": "queued", "claimed_by": "worker-1"}) is True
    assert queue_job_is_unclaimed({"status": "running"}) is False
    assert queue_job_is_unclaimed({"status": "cancel_requested"}) is False


def test_queue_job_is_user_paused_recognises_both_cancel_shapes() -> None:
    """The in-flight shape is the one every scheduler guard used to miss.

    `status='cancel_requested'` is what `cancel_queue_job` writes for a claimed
    row, and it is neither `queued`/`running` (so `active_queue_jobs` cannot see
    it) nor `error` (so `failed_queue_job` returns None). Catch-up therefore
    read the project as idle-and-behind and re-queued the phase being cancelled.
    """
    # Shape 1: in flight, worker has not drained it yet.
    assert queue_job_is_user_paused({"status": "cancel_requested"}) is True
    # Shape 2: finalized, in each of the flavours the writers produce.
    assert queue_job_is_user_paused({"status": "error", "cancel_requested": True}) is True
    assert queue_job_is_user_paused(
        {"status": "error", "payload": {"cancelRequested": True}}
    ) is True
    assert queue_job_is_user_paused(
        {"status": "error", "payload": {"cancel_requested": True}}
    ) is True

    # A plain failure is not a pause — it keeps the red Retry treatment.
    assert queue_job_is_user_paused({"status": "error"}) is False
    assert queue_job_is_user_paused({"status": "error", "payload": {}}) is False
    assert queue_job_is_user_paused({"status": "running"}) is False
    assert queue_job_is_user_paused({"status": "queued"}) is False
    assert queue_job_is_user_paused({"status": "complete"}) is False
    assert queue_job_is_user_paused(None) is False


def test_job_has_user_stop_covers_in_flight_running_rows() -> None:
    """Recovery writers must hold a running row the user has already stopped."""
    assert job_has_user_stop({"status": "running", "cancel_requested": True}) is True
    assert job_has_user_stop(
        {"status": "queued", "payload": {"cancelRequested": True}}
    ) is True
    assert job_has_user_stop({"status": "running"}) is False
    assert job_has_user_stop({"status": "queued"}) is False
    assert job_has_user_stop(None) is False


@pytest.mark.asyncio
async def test_paused_queue_job_returns_the_row_catchup_must_not_requeue() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {
            "job_key": "frame_generation",
            "status": "cancel_requested",
        },
        "project_1:video_generation": {"job_key": "video_generation", "status": "running"},
    }

    assert await paused_queue_job(
        "project_1",
        "frame_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) == {"job_key": "frame_generation", "status": "cancel_requested"}
    assert await paused_queue_job(
        "project_1",
        "video_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) is None


@pytest.mark.asyncio
async def test_paused_queue_job_fails_open_when_the_lookup_errors() -> None:
    """A Supabase blip must not freeze catch-up for the project forever."""

    class Boom(FakePipelineJobsPersistence):
        async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
            raise RuntimeError("supabase unavailable")

    logged: list[tuple[Any, ...]] = []
    assert await paused_queue_job(
        "project_1",
        "frame_generation",
        persistence=Boom(),
        log_exception=lambda *args, **kwargs: logged.append(args),
    ) is None
    assert logged and logged[0][1] == "paused_queue_job_lookup_failed"


@pytest.mark.asyncio
async def test_any_paused_queue_job_finds_a_stop_on_another_key() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.rows = [
        {"job_key": "frame_generation", "status": "complete"},
        {
            "job_key": "video_generation",
            "status": "error",
            "cancel_requested": True,
            "message": "Stopped by user",
        },
    ]

    paused = await any_paused_queue_job(
        "project_1",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )
    assert paused is not None
    assert paused["job_key"] == "video_generation"


@pytest.mark.asyncio
async def test_any_paused_queue_job_fails_open_when_the_lookup_errors() -> None:
    class Boom(FakePipelineJobsPersistence):
        async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True):
            raise RuntimeError("supabase unavailable")

    logged: list[tuple[Any, ...]] = []
    assert await any_paused_queue_job(
        "project_1",
        persistence=Boom(),
        log_exception=lambda *args, **kwargs: logged.append(args),
    ) is None
    assert logged and logged[0][1] == "paused_queue_job_lookup_failed"


@pytest.mark.asyncio
async def test_a_cancelled_running_job_is_paused_the_moment_the_stop_lands(tmp_path: Path) -> None:
    """End-to-end on the two helpers that used to disagree.

    `cancel_queue_job` writes the row, and the guard catch-up consults has to
    recognise that exact write. Asserting the predicate against a hand-built
    dict would not catch a drift in what the writer produces.
    """
    persistence = FakePipelineJobsPersistence()
    job = {
        "job_key": "frame_generation",
        "status": "running",
        "progress": 30,
        "target_phase": 5,
        "payload": {},
        "result": {},
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    written = persistence.updates[0]
    assert queue_job_is_user_paused(written) is True
    # ...and the guard that predates this fix still cannot see it, which is
    # precisely why a second guard was needed rather than a wider `error` test.
    assert str(written["status"]) != "error"


def test_queue_job_stop_phase_and_approvals_preserves_phase_mapping() -> None:
    assert queue_job_stop_phase_and_approvals({"target_phase": 5}) == (
        5,
        ("timelineApprovedAt", "videoApprovedAt"),
    )
    assert queue_job_stop_phase_and_approvals(
        {"target_phase": 5, "job_key": "script_generation"}
    ) == (
        5,
        ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    assert queue_job_stop_phase_and_approvals({"target_phase": 4}) is None
