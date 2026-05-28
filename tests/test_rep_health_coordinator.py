import asyncio

from pipeline.rep_health_coordinator import WORKER_HEALTH_TABLE, publish_health_signal


class _Breaker:
    state = "closed"


def test_publish_health_signal_includes_host_and_version(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")
    monkeypatch.setenv("RAILWAY_REPLICA_ID", "replica-1")
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS", "7")

    class FakePersistence:
        enabled = True

        def __init__(self) -> None:
            self.upserts = []

        async def upsert_rows(self, table, row, on_conflict=None):
            self.upserts.append((table, row, on_conflict))
            return [row]

    persistence = FakePersistence()

    asyncio.run(
        publish_health_signal(
            persistence,
            "worker-1",
            "worker",
            _Breaker(),
            {
                "error_rate_60s": 0.0,
                "avg_latency_ms": 12,
                "p99_latency_ms": 34,
                "slots_active": 2,
                "slots_free": 5,
                "slots_backoff": 1,
                "queue_depth": 8,
                "avg_wait_seconds": 12.5,
                "eta_seconds": 24.0,
                "heartbeat_metadata": {"origin": "deploy"},
            },
        )
    )

    table, row, on_conflict = persistence.upserts[0]
    assert table == WORKER_HEALTH_TABLE
    assert on_conflict == "worker_name,service_name"
    assert row["host_id"] == "replica-1"
    assert row["version"] == "abcdef123456"
    assert row["concurrency_level"] == 7
    assert row["slots_active"] == 2
    assert row["slots_free"] == 5
    assert row["slots_backoff"] == 1
    assert row["queue_depth"] == 8
    assert row["avg_wait_seconds"] == 12.5
    assert row["eta_seconds"] == 24.0
    assert row["heartbeat_metadata"] == {"origin": "deploy"}


def test_publish_health_signal_retries_without_ops_fields(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")

    class FakePersistence:
        enabled = True

        def __init__(self) -> None:
            self.upserts = []

        async def upsert_rows(self, table, row, on_conflict=None):
            self.upserts.append((table, row, on_conflict))
            if len(self.upserts) == 1:
                raise RuntimeError("column slots_active does not exist")
            return [row]

    persistence = FakePersistence()

    asyncio.run(
        publish_health_signal(
            persistence,
            "worker-1",
            "worker",
            _Breaker(),
            {"slots_active": 2, "queue_depth": 8},
        )
    )

    assert "slots_active" in persistence.upserts[0][1]
    assert "queue_depth" in persistence.upserts[0][1]
    assert "slots_active" not in persistence.upserts[1][1]
    assert "queue_depth" not in persistence.upserts[1][1]
