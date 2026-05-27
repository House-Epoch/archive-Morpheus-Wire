from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from workers import supabase_pipeline_worker as worker


def test_queue_heartbeat_stats_counts_slots_backoff_and_wait() -> None:
    now = datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc)

    stats = worker._queue_heartbeat_stats(
        [
            {
                "status": "queued",
                "next_eligible_at": (now + timedelta(seconds=30)).isoformat(),
                "created_at": (now - timedelta(seconds=90)).isoformat(),
            },
            {
                "status": "queued",
                "next_eligible_at": (now - timedelta(seconds=1)).isoformat(),
                "created_at": (now - timedelta(seconds=30)).isoformat(),
            },
            {"status": "running", "created_at": now.isoformat()},
        ],
        now=now,
        slots_active=2,
    )

    assert stats["slots_active"] == 2
    assert stats["slots_free"] == max(0, worker.MAX_CONCURRENT_JOBS - 2)
    assert stats["slots_backoff"] == 1
    assert stats["queue_depth"] == 2
    assert stats["avg_wait_seconds"] == 60.0
    assert stats["heartbeat_metadata"]["runnable_queue_depth"] == 1


@pytest.mark.asyncio
async def test_quarantined_job_emits_pipeline_event() -> None:
    class FakePersistence:
        def __init__(self) -> None:
            self.updates: list[dict] = []
            self.events: list[dict] = []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()
    await worker._run_claimed_job_body(
        {
            "payload": {
                "circuit_breaker": {
                    "same_count": worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    "total_count": worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    "distinct_signatures": 1,
                    "signature": "abcdef1234567890",
                }
            }
        },
        persistence,
        "project-a",
        "job-a",
        5,
    )

    assert persistence.updates[0]["status"] == "error"
    assert persistence.events[0]["event"] == "circuit_breaker_quarantined"
    assert persistence.events[0]["project_id"] == "project-a"
    assert persistence.events[0]["job_key"] == "job-a"
    assert persistence.events[0]["details"]["same_count"] == worker.CIRCUIT_BREAKER_MAX_SAME_FAILURES
