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


def test_repair_stale_running_jobs_skips_fresh_claiming_worker(monkeypatch) -> None:
    monkeypatch.setattr(worker, "STALE_RUNNING_REQUEUE_SECONDS", 300.0)
    monkeypatch.setattr(worker, "STALE_RUNNING_REPAIR_LIMIT", 3)
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "deploy-hermetic-v2")
    stale_updated = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []

        async def select_rows(self, table, *, filters, columns="*"):
            if table == worker.WORKER_HEALTH_TABLE:
                return [{"worker_name": "active-worker:1", "updated_at": datetime.now(timezone.utc).isoformat()}]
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

    persistence = FakePersistence()

    repaired = asyncio.run(worker.repair_stale_running_jobs(persistence))

    assert repaired == 0
    assert persistence.updates == []
