from __future__ import annotations

from scripts.retry_proof_jobs import DROP_PAYLOAD_KEYS


def test_manual_retry_clears_all_semantic_watchdog_recovery_markers() -> None:
    keys = set(DROP_PAYLOAD_KEYS)

    assert {
        "stuckRecoveryCount",
        "stuckRecoveryLimit",
        "stuck_recovery_count",
        "stuck_recovery_limit",
        "stuck_recovery_exhausted",
        "stuck_requeued_at",
        "stuck_requeued_by",
        "stuck_requeue_reason",
        "stuck_idle_seconds",
        "stuck_threshold_seconds",
        "stuck_signature",
        "rehydrate_hint",
        "semanticWatchdog",
    } <= keys
