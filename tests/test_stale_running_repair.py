from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import workers.supabase_pipeline_worker as worker


def test_repair_stale_running_jobs_requeues_missing_worker_heartbeat(monkeypatch) -> None:
    monkeypatch.setattr(worker, "STALE_RUNNING_REQUEUE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "STALE_RUNNING_REPAIR_LIMIT", 3)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    stale_updated = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []
            self.events = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return []
            assert table == worker.MORPHEUSWIRE_PIPELINE_JOBS_TABLE
            return [
                {
                    "project_id": "project_1",
                    "job_key": "frame_generation",
                    "status": "running",
                    "progress": 41,
                    "active_phase": 5,
                    "target_phase": 5,
                    "payload": {"worker_origin": "deploy-hermetic-v2"},
                    "updated_at": stale_updated,
                    "worker_name": "old-worker:1",
                    "claimed_by": "old-worker:1",
                    "owner_user_id": "user_1",
                    "owner_email": "tester@example.com",
                }
            ]

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()

    repaired = asyncio.run(worker.repair_stale_running_jobs(persistence))

    assert repaired == 1
    assert persistence.updates[0]["status"] == "queued"
    assert persistence.updates[0]["progress"] == 41
    assert persistence.updates[0]["worker_name"] is None
    assert persistence.updates[0]["payload"]["stale_requeue_reason"] == "running_without_worker_heartbeat"
    assert "rehydrate" in persistence.updates[0]["payload"]["rehydrate_hint"].lower()
    assert persistence.events[0]["event"] == "worker_job_stale_requeued"


def test_repair_stale_running_jobs_requeues_when_job_lease_stale_even_if_worker_fresh(
    monkeypatch,
) -> None:
    monkeypatch.setattr(worker, "STALE_RUNNING_REQUEUE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "STALE_RUNNING_REPAIR_LIMIT", 3)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    stale_updated = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return [
                    {
                        "worker_name": "active-worker:1",
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                ]
            if filters.get("job_key"):
                return [
                    {
                        "status": "running",
                        "updated_at": stale_updated,
                        "worker_name": "active-worker:1",
                        "claimed_by": "active-worker:1",
                    }
                ]
            return [
                {
                    "project_id": "project_1",
                    "job_key": "frame_generation",
                    "status": "running",
                    "progress": 41,
                    "active_phase": 5,
                    "target_phase": 5,
                    "payload": {"worker_origin": "deploy-hermetic-v2"},
                    "updated_at": stale_updated,
                    "worker_name": "active-worker:1",
                    "claimed_by": "active-worker:1",
                }
            ]

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            return None

        async def recover_stale_pipeline_claim(self, **kwargs):
            self.updates.append({"status": "queued", **kwargs})
            return True

    persistence = FakePersistence()

    repaired = asyncio.run(worker.repair_stale_running_jobs(persistence))

    assert repaired == 1
    assert persistence.updates
    assert persistence.updates[0]["status"] == "queued"
    reason = (persistence.updates[0].get("payload") or {}).get("stale_requeue_reason")
    assert reason == "running_without_job_heartbeat"

def _wedged_cancel_row(updated_at: str, *, worker_name: str, result: dict | None = None) -> dict:
    return {
        "project_id": "project_1",
        "job_key": "video_generation",
        "status": "cancel_requested",
        "progress": 12,
        "message": "Stopped by user",
        "active_phase": 6,
        "target_phase": 6,
        "payload": {"worker_origin": "deploy-hermetic-v2", "dispatch_revision": "abc123def456"},
        "result": {} if result is None else result,
        "updated_at": updated_at,
        "worker_name": worker_name,
        "claimed_by": worker_name,
        "cancel_requested": True,
        "owner_user_id": "user_1",
        "owner_email": "tester@example.com",
    }


def test_repair_wedged_cancel_requested_jobs_finalizes_row_without_live_worker(monkeypatch) -> None:
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_FINALIZE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_REPAIR_LIMIT", 5)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    wedged_updated = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []
            self.events = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return []
            assert table == worker.MORPHEUSWIRE_PIPELINE_JOBS_TABLE
            return [_wedged_cancel_row(wedged_updated, worker_name="dead-worker:1")]

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()

    repaired = asyncio.run(worker.repair_wedged_cancel_requested_jobs(persistence))

    assert repaired == 1
    update = persistence.updates[0]
    # Terminal shape the workspace renders as "Paused by user" with a retry
    # CTA, and the only status /retry and /clear-failure accept.
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["message"] == "Stopped by user"
    assert update["worker_name"] is None
    assert update["payload"]["cancel_finalized_reason"] == "cancel_requested_without_worker_heartbeat"
    assert update["payload"]["cancel_prior_worker_name"] == "dead-worker:1"
    assert update["payload"]["dispatch_revision"] == "abc123def456"
    assert update["payload"]["dispatch_revision_pin_released"] is True
    assert persistence.events[0]["event"] == "worker_job_cancel_finalized"


def test_repair_wedged_cancel_requested_jobs_preserves_the_existing_result(monkeypatch) -> None:
    # `update_pipeline_job` always writes `result`, so a finalize that does not
    # forward it wipes whatever partial output the cancelled run recorded.
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_FINALIZE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_REPAIR_LIMIT", 5)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    wedged_updated = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return []
            return [
                _wedged_cancel_row(
                    wedged_updated,
                    worker_name="dead-worker:1",
                    result={"clip_count": 2, "last_clip": "clip_002.mp4"},
                )
            ]

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            return None

    persistence = FakePersistence()

    assert asyncio.run(worker.repair_wedged_cancel_requested_jobs(persistence)) == 1
    assert persistence.updates[0]["result"] == {"clip_count": 2, "last_clip": "clip_002.mp4"}


def test_repair_wedged_cancel_requested_jobs_finalizes_stale_row_even_if_worker_heartbeating(monkeypatch) -> None:
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_FINALIZE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "CANCEL_REQUESTED_REPAIR_LIMIT", 5)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    wedged_updated = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return [
                    {
                        "worker_name": "active-worker:1",
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                ]
            return [_wedged_cancel_row(wedged_updated, worker_name="active-worker:1")]

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

    persistence = FakePersistence()

    repaired = asyncio.run(worker.repair_wedged_cancel_requested_jobs(persistence))

    assert repaired == 1
    assert len(persistence.updates) == 1
    assert persistence.updates[0]["status"] == "error"
    assert persistence.updates[0]["cancel_requested"] is True
