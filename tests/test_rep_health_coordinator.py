from __future__ import annotations

from datetime import datetime, timezone

import pytest

from circuit_breaker import CircuitBreaker
from rep_health_coordinator import (
    aggregate_health_signals,
    modulate_local_breaker,
    publish_health_signal,
)


class FakePersistence:
    enabled = True

    def __init__(self) -> None:
        self.rows: list[dict] = []

    async def upsert_rows(self, table: str, payload: dict, *, on_conflict: str):
        assert table == "worker_health_signals"
        assert on_conflict == "worker_name,service_name"
        self.rows = [
            row
            for row in self.rows
            if not (
                row["worker_name"] == payload["worker_name"]
                and row["service_name"] == payload["service_name"]
            )
        ]
        self.rows.append(dict(payload))
        return [payload]

    async def select_rows(self, table: str, *, filters: dict[str, str], columns: str = "*"):
        del columns
        assert table == "worker_health_signals"
        service = filters["service_name"].split(".", 1)[1]
        return [row for row in self.rows if row.get("service_name") == service]


@pytest.mark.asyncio
async def test_publish_health_signal_upserts_worker_row() -> None:
    persistence = FakePersistence()
    breaker = CircuitBreaker("replicate.test")

    await publish_health_signal(
        persistence,
        "worker-a",
        "replicate",
        breaker,
        {"error_rate_60s": 0.2, "avg_latency_ms": 1000, "p99_latency_ms": 3000},
    )

    assert len(persistence.rows) == 1
    row = persistence.rows[0]
    assert row["worker_name"] == "worker-a"
    assert row["service_name"] == "replicate"
    assert row["breaker_state"] == "closed"
    assert "error_rate_60s=0.20" in row["sensitivity_text"]


@pytest.mark.asyncio
async def test_aggregate_health_signals_recommends_backpressure(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_REP_HEALTH_PREEMPTIVE_OPEN_THRESHOLD", "0.5")
    persistence = FakePersistence()
    now = datetime.now(timezone.utc).isoformat()
    persistence.rows.extend(
        [
            {
                "worker_name": "a",
                "service_name": "replicate",
                "breaker_state": "open",
                "error_rate_60s": 0.5,
                "avg_latency_ms": 2000,
                "p99_latency_ms": 6000,
                "concurrency_level": 4,
                "updated_at": now,
            },
            {
                "worker_name": "b",
                "service_name": "replicate",
                "breaker_state": "closed",
                "error_rate_60s": 0.3,
                "avg_latency_ms": 1000,
                "p99_latency_ms": 3000,
                "concurrency_level": 4,
                "updated_at": now,
            },
        ]
    )

    score = await aggregate_health_signals(persistence, "replicate")

    assert score.worker_count == 2
    assert score.collective_error_rate == pytest.approx(0.4)
    assert score.should_preemptive_open is True
    assert score.recommended_concurrency == 1


def test_modulate_local_breaker_applies_preemptive_open() -> None:
    breaker = CircuitBreaker("replicate.local", failure_threshold=10)

    class Score:
        worker_count = 2
        should_preemptive_open = True
        collective_error_rate = 0.0
        collective_p99_latency_ms = 0.0

    modulate_local_breaker(breaker, Score())

    assert breaker.state == "open"
    assert breaker.failure_threshold == 1
