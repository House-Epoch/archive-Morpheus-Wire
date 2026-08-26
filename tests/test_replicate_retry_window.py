"""Replicate leftover retry window: stamp, cap, expire, and settlement alias."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.economy_settlement import finalize_job_billing, settle_failed_job, settle_job
from core.replicate_retry_window import (
    increment_replicate_retry_attempt,
    maybe_increment_replicate_retry_on_claim,
    replicate_retry_window_allows_requeue,
    replicate_retry_window_is_waiting,
    stamp_replicate_retry_failure,
)


def _row(*, started: datetime, attempt: int, updated: datetime, **payload: object) -> dict:
    body = {
        "failure_cause": "provider_transient",
        "replicateRetryWindowStartedAt": started.isoformat(),
        "replicateRetryAttempt": attempt,
        **payload,
    }
    return {
        "status": "error",
        "updated_at": updated.isoformat(),
        "payload": body,
    }


def test_first_leftover_stamps_window_start_once() -> None:
    now = datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc)
    payload = stamp_replicate_retry_failure(
        {},
        leftover_ids=["pkg_xtr_ernie_freeman"],
        now=now,
    )
    assert payload["replicateRetryWindowStartedAt"] == now.isoformat()
    assert payload["replicateRetryAttempt"] == 0
    assert payload["failedItemIds"] == ["pkg_xtr_ernie_freeman"]
    assert payload["retryTargets"] == ["pkg_xtr_ernie_freeman"]
    assert payload["resolutionAction"] == "wait_provider_retry"

    later = now + timedelta(seconds=12)
    again = stamp_replicate_retry_failure(
        {},
        prior=payload,
        leftover_ids=["pkg_xtr_ernie_freeman"],
        now=later,
    )
    assert again["replicateRetryWindowStartedAt"] == now.isoformat()
    assert again["replicateRetryAttempt"] == 0


def test_six_requeues_inside_window_then_stop() -> None:
    started = datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc)
    payload = {
        "replicateRetryWindowStartedAt": started.isoformat(),
        "replicateRetryAttempt": 0,
    }
    for expected in range(1, 7):
        now = started + timedelta(seconds=10 * expected)
        increment_replicate_retry_attempt(payload, now=now)
        row = _row(started=started, attempt=payload["replicateRetryAttempt"], updated=now)
        assert payload["replicateRetryAttempt"] == expected
        if expected < 6:
            assert replicate_retry_window_is_waiting(row, now=now + timedelta(seconds=10))
            assert replicate_retry_window_allows_requeue(row, now=now + timedelta(seconds=10))
    seventh = started + timedelta(seconds=10 * 7)
    row = _row(started=started, attempt=6, updated=seventh - timedelta(seconds=12))
    assert not replicate_retry_window_allows_requeue(row, now=seventh)
    assert not replicate_retry_window_is_waiting(row, now=seventh)


def test_expired_window_does_not_auto_requeue() -> None:
    started = datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc)
    now = started + timedelta(seconds=901)
    row = _row(started=started, attempt=1, updated=now - timedelta(seconds=12))
    assert not replicate_retry_window_allows_requeue(row, now=now)
    assert not replicate_retry_window_is_waiting(row, now=now)


def test_gap_blocks_auto_requeue_while_window_is_open() -> None:
    started = datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc)
    now = started + timedelta(seconds=4)
    row = _row(started=started, attempt=1, updated=now)
    assert replicate_retry_window_is_waiting(row, now=now)
    assert not replicate_retry_window_allows_requeue(row, now=now)


def test_claim_increments_only_when_window_already_stamped() -> None:
    payload = {}
    assert maybe_increment_replicate_retry_on_claim(payload) is False
    payload["replicateRetryWindowStartedAt"] = datetime.now(timezone.utc).isoformat()
    assert maybe_increment_replicate_retry_on_claim(payload) is True
    assert payload["replicateRetryAttempt"] == 1


def test_finalize_job_billing_alias_is_importable() -> None:
    assert callable(finalize_job_billing)
    assert callable(settle_job)
    assert callable(settle_failed_job)
    import core.economy_settlement as settlement

    assert settlement.finalize_job_billing is finalize_job_billing
