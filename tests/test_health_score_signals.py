"""Health-score signal wiring: worker fleet vs. circuit breakers.

The composite health score weighs the worker fleet at 0.20 and circuit
breakers at 0.10. Both used to be filled from the same
worker_health_signals rows, double-counting one input as 30% of the
composite. These tests pin the split: service_name='worker' heartbeat
rows feed the fleet signal only; per-downstream rows (replicate, xai)
plus the scoring process's local breakers feed the breaker signal only.
"""
from __future__ import annotations

from observability.health_score import HealthSignals, compute_health_score
from web import admin_console_api


def test_apply_worker_health_rows_splits_worker_and_service_rows() -> None:
    signals = HealthSignals()
    rows = [
        {"worker_name": "w-a", "service_name": "worker", "breaker_state": "open", "error_rate_60s": 0.0},
        {"worker_name": "w-a", "service_name": "replicate", "breaker_state": "closed", "error_rate_60s": 0.0},
        {"worker_name": "w-a", "service_name": "xai", "breaker_state": "half_open", "error_rate_60s": 0.2},
    ]

    admin_console_api._apply_worker_health_rows(signals, rows)

    # Fleet signal sees exactly the one worker heartbeat row.
    assert signals.worker_count == 1
    assert signals.worker_open == 1
    assert signals.worker_healthy == 0
    # Breaker signal sees only the downstream rows — the open 'worker'
    # row must not leak in and zero the breaker score a second time.
    assert sorted(signals.breaker_states) == ["closed", "half_open"]


def test_apply_worker_health_rows_appends_local_process_breakers() -> None:
    signals = HealthSignals()
    rows = [
        {"worker_name": "w-a", "service_name": "worker", "breaker_state": "closed", "error_rate_60s": 0.0},
    ]

    admin_console_api._apply_worker_health_rows(
        signals, rows, {"xai.chat": "open", "replicate.predictions": "closed"}
    )

    assert signals.worker_count == 1
    assert signals.worker_healthy == 1
    assert sorted(signals.breaker_states) == ["closed", "open"]


def test_apply_worker_health_rows_falls_back_for_pre_heartbeat_fleets() -> None:
    """Workers older than the heartbeat row publish only per-service rows;
    the fleet signal must still see one entry per worker (worst state wins).
    """
    signals = HealthSignals()
    rows = [
        {"worker_name": "w-a", "service_name": "replicate", "breaker_state": "closed", "error_rate_60s": 0.0},
        {"worker_name": "w-a", "service_name": "xai", "breaker_state": "open", "error_rate_60s": 0.0},
        {"worker_name": "w-b", "service_name": "replicate", "breaker_state": "closed", "error_rate_60s": 0.0},
    ]

    admin_console_api._apply_worker_health_rows(signals, rows)

    assert signals.worker_count == 2
    assert signals.worker_open == 1
    assert signals.worker_healthy == 1
    assert sorted(signals.breaker_states) == ["closed", "closed", "open"]


def test_apply_worker_health_rows_handles_empty_rows() -> None:
    signals = HealthSignals()

    admin_console_api._apply_worker_health_rows(signals, [], {})

    assert signals.worker_count == 0
    assert signals.breaker_states == []


def test_wedged_worker_no_longer_zeroes_the_breaker_signal_too() -> None:
    """One wedged worker with healthy downstreams: the fleet signal goes to
    0 but the breaker signal stays at 100 — under the old shared-rows
    wiring both went to 0, costing 30 weighted points instead of 20.
    """
    signals = HealthSignals()
    rows = [
        {"worker_name": "w-a", "service_name": "worker", "breaker_state": "open", "error_rate_60s": 0.0},
        {"worker_name": "w-a", "service_name": "replicate", "breaker_state": "closed", "error_rate_60s": 0.0},
        {"worker_name": "w-a", "service_name": "xai", "breaker_state": "closed", "error_rate_60s": 0.0},
    ]

    admin_console_api._apply_worker_health_rows(signals, rows)
    result = compute_health_score(signals)

    assert result.breakdown["workers"]["score"] == 0.0
    assert result.breakdown["circuit_breakers"]["score"] == 100.0


def test_local_breaker_states_reflects_process_registry() -> None:
    from core.circuit_breaker import get_breaker

    breaker = get_breaker("test.health-score-signals")
    states = admin_console_api._local_breaker_states()

    assert states.get("test.health-score-signals") == breaker.state == "closed"
