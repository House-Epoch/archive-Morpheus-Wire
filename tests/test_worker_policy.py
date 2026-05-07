from __future__ import annotations

from datetime import datetime, timezone

from pipeline.failure import (
    PHASE_4_REFERENCES_BLOCKED_EXIT_CODE,
    PHASE_6_VIDEO_BLOCKED_EXIT_CODE,
    classify_failure_cause,
    compute_stderr_signature,
)
from pipeline.job_policy import (
    compute_reclaim_delay,
    is_backoff_elapsed,
    parse_iso_utc,
    read_attempt_count,
)


def test_failure_classifier_prefers_blocked_exit_codes() -> None:
    assert classify_failure_cause(
        ["pydantic.ValidationError: bad"],
        PHASE_4_REFERENCES_BLOCKED_EXIT_CODE,
    ) == "phase_4_references_blocked"
    assert classify_failure_cause(
        ["replicate.exceptions.ReplicateError: bad"],
        PHASE_6_VIDEO_BLOCKED_EXIT_CODE,
    ) == "phase_6_video_generation_blocked"


def test_failure_classifier_covers_closed_vocabulary() -> None:
    cases = [
        (["pydantic_core._pydantic_core.ValidationError"], 1, None, "pydantic_validation"),
        (["replicate.exceptions.ReplicateError"], 1, None, "replicate_api"),
        (["OpenAI.APIError from xAI"], 1, None, "xai_api"),
        (["MemoryError"], 1, None, "oom"),
        (["Killed"], -9, None, "oom"),
        (["OSError: [Errno 28] No space left on device"], 1, None, "disk_full"),
        (["httpx.ReadTimeout requesting https://abc.supabase.co/rest/v1"], 1, None, "supabase_timeout"),
        (["Phase 3 dialogue validation failed: bad line"], 1, None, "graph_validation"),
        ([], 1, ["FAIL: no story source"], "pipeline_fail"),
        (["Traceback with no known marker"], 1, None, "unknown"),
    ]

    for stderr_tail, return_code, stdout_tail, expected in cases:
        assert classify_failure_cause(stderr_tail, return_code, stdout_tail) == expected


def test_stderr_signature_normalizes_variable_parts() -> None:
    first = compute_stderr_signature([
        "2026-01-01T00:00:00Z PID=123 /tmp/a/project/run_pipeline.py:99 failed 0xabc123"
    ])
    second = compute_stderr_signature([
        "2026-02-03T04:05:06Z PID=456 /var/b/project/run_pipeline.py:99 failed 0xdef456"
    ])

    assert first
    assert first == second


def test_read_attempt_count_prefers_column_value() -> None:
    assert read_attempt_count({"attempt_count": 2}, column_value="4") == 4
    assert read_attempt_count({"attempt_count": 2}, column_value="-1") == 2
    assert read_attempt_count({"attempt_count": "bad"}, column_value=None) == 0
    assert read_attempt_count(None, column_value=None) == 0


def test_reclaim_delay_caps_exponential_backoff() -> None:
    assert compute_reclaim_delay(0) == 0.0
    assert compute_reclaim_delay(1, base_delay=30.0, max_delay=300.0) == 30.0
    assert compute_reclaim_delay(4, base_delay=30.0, max_delay=300.0) == 240.0
    assert compute_reclaim_delay(5, base_delay=30.0, max_delay=300.0) == 300.0
    assert compute_reclaim_delay(10**6, base_delay=30.0, max_delay=300.0) == 300.0


def test_backoff_elapsed_handles_utc_shapes() -> None:
    now = datetime(2026, 1, 1, 0, 5, 0, tzinfo=timezone.utc)

    assert parse_iso_utc("2026-01-01T00:00:00Z") == datetime(
        2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc
    )
    assert is_backoff_elapsed(
        2,
        "2026-01-01T00:04:00+00:00",
        now=now,
        base_delay=30.0,
        max_delay=300.0,
    )
    assert not is_backoff_elapsed(
        2,
        "2026-01-01T00:04:31+00:00",
        now=now,
        base_delay=30.0,
        max_delay=300.0,
    )
    assert is_backoff_elapsed(2, "not-a-date", now=now)
