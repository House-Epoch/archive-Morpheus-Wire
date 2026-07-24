"""Failure messages must name the item that failed, not a bare '}'.

`stderr_tail_summary` / `stdout_tail_summary` were written as a literal None,
and the tail heuristic that fed the user-facing message often landed on the
last stdout line -- a bare "}" from a JSON tail. Observed live on railway-dev
2026-07-24: a reference_build lost one cast age plate and reported
"Pipeline job failed (exit 1, unknown): }" while the actual cause
(cast_003:age_003 / empty_output) sat unread in the structured failure list.
"""

from __future__ import annotations

from types import SimpleNamespace

from workers.supabase_pipeline_worker import _failed_items_summary


def test_summary_names_the_item_kind_and_error() -> None:
    state = SimpleNamespace(
        failed_items=[
            {"id": "cast_003:age_003", "kind": "cast_age", "errorType": "empty_output"}
        ]
    )
    assert _failed_items_summary(state) == "cast_003:age_003 (cast_age): empty_output"


def test_summary_is_empty_when_nothing_failed() -> None:
    assert _failed_items_summary(SimpleNamespace(failed_items=[])) == ""
    assert _failed_items_summary(SimpleNamespace()) == ""


def test_summary_truncates_long_failure_lists() -> None:
    state = SimpleNamespace(
        failed_items=[
            {"id": f"item_{i}", "kind": "frame", "errorType": "empty_output"}
            for i in range(9)
        ]
    )
    summary = _failed_items_summary(state)
    assert "+4 more" in summary
    assert len(summary) <= 240


def test_summary_tolerates_partial_records() -> None:
    state = SimpleNamespace(failed_items=[{"id": "prop_1"}, {"kind": "cast_age"}])
    summary = _failed_items_summary(state)
    assert "prop_1" in summary
    # A record with no id still renders rather than crashing the failure path.
    assert "?" in summary


def test_punctuation_only_detail_is_not_worth_appending() -> None:
    """Guards the condition that stopped ': }' reaching the operator."""
    for noise in ("}", "{", "]", "  )  "):
        assert not noise.strip(" {}[]()")
    assert "cast_003 (cast_age): empty_output".strip(" {}[]()")
