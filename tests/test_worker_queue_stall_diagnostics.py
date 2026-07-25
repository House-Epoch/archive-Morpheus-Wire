"""Silent-stall diagnostics for the worker poll loop.

Both behaviours under test are pure observability: a worker that cannot claim
must say so. Neither may change what the worker is willing to claim.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import workers.supabase_pipeline_worker as worker
from core.event_registry import KNOWN_EVENT_NAMES


def _recorded_events(monkeypatch) -> list[tuple[str, dict]]:
    recorded: list[tuple[str, dict]] = []

    def fake_log_event(_logger, _level, event, **fields):
        recorded.append((event, fields))

    monkeypatch.setattr(worker, "log_event", fake_log_event)
    return recorded


class _FakePersistence:
    def __init__(self, rows):
        self.rows = rows
        self.selects: list[dict] = []

    async def select_rows(self, table, *, columns=None, filters=None):
        self.selects.append({"table": table, "columns": columns, "filters": filters})
        return list(self.rows)


def _now() -> datetime:
    return datetime(2026, 7, 24, 12, 0, 0, tzinfo=timezone.utc)


def test_dev_worker_cannot_claim_a_pinned_row_and_the_classifier_says_so(
    monkeypatch,
) -> None:
    """The classifier must mirror the CLAIM filter, not the EXECUTE filter.

    It first reused _job_matches_worker_revision(), which returns True whenever
    either side reads 'dev' -- correct for deciding whether to run a row you
    already hold, wrong for deciding whether you could ever be handed one. The
    RPC's strict_queued predicate is asymmetric: a pinned row is claimable only
    by a worker with a concrete, equal revision.

    So an unpinned worker staring at rows pinned to a dead deploy -- the exact
    silent stall this diagnostic was written for -- was classified "claimable,
    sibling must have won the race" and the warning never fired.
    """
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "dev")
    row = {
        "payload": {"worker_origin": "railway-dev", "dispatch_revision": "fed654cba321"},
    }
    # Permissive execute-side predicate: yes, run it.
    assert worker._job_matches_worker_revision(row) is True
    # Claim-side reality: this worker will never be handed that row.
    assert worker._queued_row_claimable_by_revision(row) is False
    assert (
        worker._classify_unclaimable_queued_row(row, now=_now())
        == "worker_revision_mismatch"
    )
    # An unpinned row stays claimable by anyone -- no false alarm.
    assert (
        worker._classify_unclaimable_queued_row(
            {"payload": {"worker_origin": "railway-dev"}}, now=_now()
        )
        is None
    )


def test_attempt_cap_follows_the_database_not_the_env_override(monkeypatch) -> None:
    """Claimability is the RPC's call, so its cap is the one that counts.

    claim_morpheuswire_pipeline_job hardcodes `attempt_count < 5`. The
    classifier originally compared against WORKER_MAX_ATTEMPTS, which is
    env-tunable via MORPHEUSWIRE_WORKER_MAX_ATTEMPTS. Raise that to 10 and rows
    sitting at 5..9 attempts are refused by the database but reported as
    claimable -- the diagnostic goes quiet in exactly the configuration that
    produced the stall.
    """
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "dev")
    monkeypatch.setattr(worker, "WORKER_MAX_ATTEMPTS", 10)

    row = {"payload": {"worker_origin": "railway-dev"}, "attempt_count": 6}
    assert (
        worker._classify_unclaimable_queued_row(row, now=_now())
        == "attempt_cap_exhausted"
    )
    # Below the DB cap it really is claimable, whatever the override says.
    row["attempt_count"] = 4
    assert worker._classify_unclaimable_queued_row(row, now=_now()) is None


def test_attempt_cap_reads_the_column_the_rpc_reads(monkeypatch) -> None:
    """The RPC never consults the JSONB counter, so neither may the classifier.

    A legacy payload counter left at 9 would otherwise mark a fresh row
    unclaimable while the database happily hands it out.
    """
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "dev")
    row = {
        "payload": {"worker_origin": "railway-dev", "attempt_count": 9},
        "attempt_count": 0,
    }
    assert worker._classify_unclaimable_queued_row(row, now=_now()) is None


def test_unclaimable_reason_named_for_each_blocking_condition(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "abc123def456")
    now = _now()

    def classify(row):
        return worker._classify_unclaimable_queued_row(row, now=now)

    # Untagged rows default to deploy-hermetic-v2 on both sides of the claim,
    # so a railway-dev worker can never be handed one.
    assert classify({"payload": {}}) == "worker_origin_mismatch"
    assert classify({"payload": {"worker_origin": "deploy-hermetic-v2"}}) == "worker_origin_mismatch"
    assert (
        classify({"payload": {"worker_origin": "railway-dev", "dispatch_revision": "fed654cba321"}})
        == "worker_revision_mismatch"
    )
    assert (
        classify({"payload": {"worker_origin": "railway-dev", "dead_lettered": True}})
        == "dead_lettered"
    )
    assert (
        classify({"payload": {"worker_origin": "railway-dev"}, "cancel_requested": True})
        == "cancel_requested"
    )
    assert (
        classify(
            {
                "payload": {"worker_origin": "railway-dev"},
                "attempt_count": worker.WORKER_MAX_ATTEMPTS,
            }
        )
        == "attempt_cap_exhausted"
    )
    assert (
        classify(
            {
                "payload": {"worker_origin": "railway-dev"},
                "next_eligible_at": (now + timedelta(minutes=5)).isoformat(),
            }
        )
        == "backoff_next_eligible_at"
    )
    # A plain claimable row is not a fault, even if a sibling pod wins the race.
    assert (
        classify(
            {
                "payload": {"worker_origin": "railway-dev"},
                "next_eligible_at": (now - timedelta(minutes=5)).isoformat(),
            }
        )
        is None
    )


def test_unclaimable_queue_report_names_counts_and_reasons(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "abc123def456")
    recorded = _recorded_events(monkeypatch)
    persistence = _FakePersistence(
        [
            {"job_key": "frame_generation", "payload": {}},
            {"job_key": "reference_build", "payload": {"worker_origin": "deploy-hermetic-v2"}},
            {
                "job_key": "preproduction_build",
                "payload": {"worker_origin": "railway-dev", "dispatch_revision": "fed654cba321"},
            },
            {"job_key": "script_build", "payload": {"worker_origin": "railway-dev"}},
        ]
    )

    counts = asyncio.run(
        worker.report_unclaimable_queued_jobs(persistence, idle_seconds=600.0, now=_now())
    )

    assert counts == {"worker_origin_mismatch": 2, "worker_revision_mismatch": 1}
    # One line, not one per row.
    assert [event for event, _ in recorded] == ["worker_queue_unclaimable_rows"]
    fields = recorded[0][1]
    assert fields["unclaimable_queued"] == 3
    assert fields["claimable_queued"] == 1
    assert fields["reasons"] == counts
    assert fields["example_job_keys"]["worker_origin_mismatch"] == "frame_generation"
    assert "worker_origin_mismatch" in fields["message"]
    # Diagnostic only: a bounded, indexed read of queued rows and nothing else.
    assert len(persistence.selects) == 1
    assert persistence.selects[0]["filters"]["status"] == "eq.queued"
    assert persistence.selects[0]["filters"]["limit"] == str(
        worker.UNCLAIMABLE_QUEUE_REPORT_LIMIT
    )


def test_unclaimable_queue_report_stays_quiet_while_worker_is_merely_between_jobs(
    monkeypatch,
) -> None:
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    recorded = _recorded_events(monkeypatch)
    persistence = _FakePersistence([{"job_key": "frame_generation", "payload": {}}])

    counts = asyncio.run(
        worker.report_unclaimable_queued_jobs(
            persistence,
            idle_seconds=worker.UNCLAIMABLE_QUEUE_IDLE_SECONDS - 1,
            now=_now(),
        )
    )

    assert counts == {}
    assert recorded == []
    # Below the idle threshold we do not even spend the query.
    assert persistence.selects == []


def test_unclaimable_queue_report_is_silent_when_every_queued_row_is_claimable(
    monkeypatch,
) -> None:
    monkeypatch.setattr(worker, "WORKER_ORIGIN", "railway-dev")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "abc123def456")
    recorded = _recorded_events(monkeypatch)
    persistence = _FakePersistence(
        [{"job_key": "frame_generation", "payload": {"worker_origin": "railway-dev"}}]
    )

    counts = asyncio.run(
        worker.report_unclaimable_queued_jobs(persistence, idle_seconds=600.0, now=_now())
    )

    assert counts == {}
    assert recorded == []


def test_claim_prerequisite_blockers_name_the_missing_configuration(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS", "1")
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-key")

    assert worker._claim_prerequisite_blockers() == ["replicate_api_token_missing"]

    monkeypatch.setenv("REPLICATE_API_TOKEN", "  ")
    monkeypatch.setenv("XAI_API_KEY", "")
    assert worker._claim_prerequisite_blockers() == [
        "replicate_api_token_missing",
        "xai_api_key_missing",
    ]


def test_claim_prerequisite_blockers_include_the_local_claim_guard(monkeypatch) -> None:
    for name in worker._HOSTED_WORKER_ENV_MARKERS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)
    monkeypatch.setenv("REPLICATE_API_TOKEN", "replicate-token")
    monkeypatch.setenv("XAI_API_KEY", "xai-key")

    assert worker._claim_prerequisite_blockers() == [
        "non_hosted_runtime_requires_explicit_queue_claims"
    ]


def test_fully_configured_hosted_worker_reports_no_blockers(monkeypatch) -> None:
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment_1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    monkeypatch.setenv("REPLICATE_API_TOKEN", "replicate-token")
    monkeypatch.setenv("XAI_API_KEY", "xai-key")

    assert worker._claim_prerequisite_blockers() == []


def test_claim_prerequisite_report_is_rate_limited(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS", "1")
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-key")
    recorded = _recorded_events(monkeypatch)
    interval = worker.CLAIM_PREREQUISITE_REPORT_INTERVAL_SECONDS

    # First poll after startup: say it immediately.
    stamp = worker.report_claim_prerequisites_if_due(0.0, now=10_000.0)
    assert stamp == 10_000.0
    assert [event for event, _ in recorded] == ["worker_claim_prerequisites_missing"]
    assert recorded[0][1]["blockers"] == ["replicate_api_token_missing"]

    # Every poll inside the window stays quiet and keeps the same stamp.
    assert worker.report_claim_prerequisites_if_due(stamp, now=10_000.0 + interval - 1) == stamp
    assert len(recorded) == 1

    # Once the window elapses the reason is restated for a fresh log tail.
    next_stamp = worker.report_claim_prerequisites_if_due(stamp, now=10_000.0 + interval)
    assert next_stamp == 10_000.0 + interval
    assert len(recorded) == 2


def test_configured_worker_never_emits_a_prerequisite_warning(monkeypatch) -> None:
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment_1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    monkeypatch.setenv("REPLICATE_API_TOKEN", "replicate-token")
    monkeypatch.setenv("XAI_API_KEY", "xai-key")
    recorded = _recorded_events(monkeypatch)

    assert worker.report_claim_prerequisites_if_due(0.0, now=10_000.0) == 0.0
    assert recorded == []


def test_queue_stall_diagnostic_event_names_are_registered() -> None:
    for event in (
        "worker_queue_unclaimable_rows",
        "worker_unclaimable_queue_lookup_failed",
        "worker_claim_prerequisites_missing",
    ):
        assert event in KNOWN_EVENT_NAMES
