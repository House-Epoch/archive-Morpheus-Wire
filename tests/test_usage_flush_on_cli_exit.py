"""Queued cost rows must be written before a short-lived process exits.

Every Grok text call in the pipeline happens inside `pipeline.ensemble.cli`.
UsageTracker.record_token_usage only *queues* a row; the row is written by the
`_drain()` task that `ensure_running()` starts. Nothing installed that drain
task in the CLI, and each phase runs its own `asyncio.run`, so a drain started
inside one phase dies with that loop.

The live symptom: months of Replicate cost rows (written by the long-lived
sidecar, which does install the tracker) with ZERO xai rows beside them. The
admin console reported $0 spend while real credits sat held, because
`sum_job_cost` had nothing to sum.
"""
from __future__ import annotations

import asyncio

import pytest

from core import usage_tracking


class _RecordingPersistence:
    """Stands in for persistence.Usage; captures what _write would POST."""

    def __init__(self) -> None:
        self.written: list[tuple[str, dict]] = []

    def _headers(self, extra=None):  # noqa: D401 - mirrors the real signature
        return dict(extra or {})

    async def _request(self, method, path, *, headers=None, json=None, **kwargs):
        self.written.append((path, dict(json or {})))
        return {}


def _tracker() -> tuple[usage_tracking.UsageTracker, _RecordingPersistence]:
    persistence = _RecordingPersistence()
    return usage_tracking.UsageTracker(persistence), persistence


def test_queued_rows_are_lost_without_a_drain():
    """Establishes the failure mode the flush exists to fix."""
    tracker, persistence = _tracker()
    tracker._queue.put_nowait(("morpheuswire_token_usage", {"provider": "xai"}))

    # No ensure_running(), no drain task -> nothing is ever written.
    assert persistence.written == []
    assert tracker._queue.qsize() == 1


def test_drain_pending_writes_every_queued_row():
    tracker, persistence = _tracker()
    for index in range(3):
        tracker._queue.put_nowait(
            ("morpheuswire_token_usage", {"provider": "xai", "n": index})
        )

    written = asyncio.run(tracker.drain_pending())

    assert written == 3
    assert tracker._queue.qsize() == 0
    assert [row["n"] for _path, row in persistence.written] == [0, 1, 2]
    assert all("morpheuswire_token_usage" in path for path, _row in persistence.written)


def test_drain_pending_is_safe_on_an_empty_queue():
    tracker, persistence = _tracker()
    assert asyncio.run(tracker.drain_pending()) == 0
    assert persistence.written == []


def test_drain_pending_keeps_going_past_a_failing_row():
    """One bad row must not strand the rest of the run's cost data."""
    tracker, persistence = _tracker()

    calls = {"n": 0}

    async def flaky(method, path, *, headers=None, json=None, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient write failure")
        persistence.written.append((path, dict(json or {})))
        return {}

    tracker._persistence._request = flaky  # type: ignore[method-assign]
    tracker._queue.put_nowait(("morpheuswire_token_usage", {"n": 0}))
    tracker._queue.put_nowait(("morpheuswire_token_usage", {"n": 1}))

    asyncio.run(tracker.drain_pending())

    # _write absorbs transport errors itself, so the count is rows attempted.
    # What matters is that the failure didn't strand row 1 behind row 0.
    assert [row["n"] for _path, row in persistence.written] == [1]
    assert tracker._queue.qsize() == 0


def test_flush_sync_returns_zero_when_tracking_is_unconfigured(monkeypatch):
    monkeypatch.setattr(usage_tracking, "get_usage_tracker", lambda: None)
    assert usage_tracking.flush_usage_tracker_sync() == 0


def test_flush_sync_drains_the_installed_tracker(monkeypatch):
    tracker, persistence = _tracker()
    tracker._queue.put_nowait(("morpheuswire_token_usage", {"provider": "xai"}))
    monkeypatch.setattr(usage_tracking, "get_usage_tracker", lambda: tracker)

    assert usage_tracking.flush_usage_tracker_sync() == 1
    assert len(persistence.written) == 1


def test_sync_submission_is_written_before_throwaway_loop_closes(monkeypatch):
    """Story Atom's sync harvest must outlive its short-lived event loop."""
    tracker, persistence = _tracker()
    monkeypatch.setattr(usage_tracking, "_TRACKER", tracker)

    usage_tracking.record_token_usage_sync(
        provider="xai",
        model="grok-4.3",
        project_id="project-a",
        user_id="user-a",
        team_id="team-a",
        input_tokens=1_000,
        output_tokens=500,
    )

    assert tracker._queue.qsize() == 0
    assert len(persistence.written) == 1
    path, row = persistence.written[0]
    assert path.endswith("/morpheuswire_token_usage")
    assert row["project_id"] == "project-a"
    assert row["estimated_cost_usd"] > 0


def test_sync_submission_failure_still_drains_rows_already_queued(monkeypatch):
    tracker, persistence = _tracker()
    tracker._queue.put_nowait(
        ("morpheuswire_token_usage", {"provider": "xai", "request_id": "prior"})
    )
    monkeypatch.setattr(usage_tracking, "_TRACKER", tracker)

    async def failing_submission():
        raise RuntimeError("submission exploded")

    usage_tracking._submit_coroutine(failing_submission())

    assert tracker._queue.qsize() == 0
    assert [row["request_id"] for _path, row in persistence.written] == ["prior"]


def test_sync_drain_does_not_swallow_process_termination(monkeypatch):
    tracker, _persistence = _tracker()
    monkeypatch.setattr(usage_tracking, "_TRACKER", tracker)

    async def failing_submission():
        raise RuntimeError("submission exploded")

    async def terminating_drain(*, max_rows=10_000):
        raise SystemExit(17)

    monkeypatch.setattr(tracker, "drain_pending", terminating_drain)

    with pytest.raises(SystemExit) as caught:
        usage_tracking._submit_coroutine(failing_submission())

    assert caught.value.code == 17


def test_cli_main_flushes_even_when_the_run_fails(monkeypatch):
    """The tokens a failed phase burned are real spend and must still land."""
    from pipeline.ensemble import cli

    flushed: list[str] = []
    monkeypatch.setattr(cli, "parse_args", lambda argv: object())

    def boom(_args):
        raise RuntimeError("phase exploded")

    monkeypatch.setattr(cli, "_run", boom)
    monkeypatch.setattr(
        usage_tracking, "flush_usage_tracker_sync", lambda: flushed.append("flushed") or 0
    )

    with pytest.raises(RuntimeError, match="phase exploded"):
        cli.main([])

    assert flushed == ["flushed"]
