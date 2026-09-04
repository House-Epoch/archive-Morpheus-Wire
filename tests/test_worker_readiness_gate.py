"""The worker's /ready follows the claim loop, not the presence of env vars."""
from __future__ import annotations

import time

import pytest

import workers.supabase_pipeline_worker as worker


@pytest.fixture(autouse=True)
def _configured_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "get_persistence_client", lambda *a, **k: object())
    monkeypatch.setattr(
        worker,
        "_WORKER_RUNTIME_STATUS",
        {
            "started_monotonic": time.monotonic(),
            "last_loop_tick": time.monotonic(),
            "last_successful_claim": None,
            "active_jobs": 0,
            "claims_blocked": False,
            "claim_block_reason": None,
            "consecutive_supabase_failures": 0,
        },
    )


def test_ready_when_the_loop_ticks_and_supabase_answers() -> None:
    payload = worker._worker_health_payload()
    assert payload["ready"] is True
    assert payload["breakerState"] == "closed"
    assert payload["status"] == "ok"


def test_not_ready_after_consecutive_supabase_failures() -> None:
    for _ in range(worker._WORKER_RUNTIME_OPEN_AFTER_FAILURES):
        worker._note_worker_supabase_failure()

    payload = worker._worker_health_payload()

    assert payload["breakerState"] == "open"
    assert payload["ready"] is False
    assert payload["status"] == "degraded"
    assert payload["consecutiveSupabaseFailures"] == worker._WORKER_RUNTIME_OPEN_AFTER_FAILURES


def test_not_ready_when_the_claim_loop_stopped_ticking() -> None:
    worker._WORKER_RUNTIME_STATUS["last_loop_tick"] = (
        time.monotonic() - worker._WORKER_RUNTIME_STALL_SECONDS - 1.0
    )

    payload = worker._worker_health_payload()

    assert payload["breakerState"] == "open"
    assert payload["ready"] is False


def test_not_ready_without_supabase_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "get_persistence_client", lambda *a, **k: None)
    payload = worker._worker_health_payload()
    assert payload["ready"] is False
    assert payload["supabaseConfigured"] is False
