"""LLM cost rows must survive the orchestrator subprocess.

Media spend billed and text spend did not. `drain_pending` was written to fix
exactly that once before -- its docstring records the symptom: "months of
Replicate rows (written by the long-lived sidecar) with zero xai rows beside
them, and an admin console reporting $0 spend against real credit holds."

The rescue was: enqueue from sync code, then `flush_usage_tracker_sync()` at
process exit. Adding `install_usage_tracker()` to the orchestrator's boot
(pipeline/orchestrator.py) silently defeated it.

`ensure_running` called `asyncio.get_event_loop()`, which does NOT raise when
no loop is running -- on 3.12 it returns a brand-new, never-started one. So
`_loop` was bound to a dead loop, `_submit_coroutine` saw a non-None `_loop`,
took the `create_task` branch onto that dead loop, and the coroutine never ran.
Nothing was ever *queued*, so the exit flush had nothing to write. Python said
it out loud and nobody was listening:

    Task was destroyed but it is pending!
    task: <Task pending coro=<UsageTracker.record_token_usage()>>

Net effect: every LLM call made inside the orchestrator subprocess -- the whole
Story Atom authoring pass -- was free. Media kept billing because it runs
through the sidecar, which has a real running loop under FastAPI. That split is
exactly the reported symptom.
"""
from __future__ import annotations

import asyncio
from typing import Any

from core import usage_tracking
from core.usage_tracking import (
    TOKEN_USAGE_TABLE,
    UsageTracker,
    activate_usage_context,
    record_token_usage_sync,
)


class _NoLookupPersistence:
    async def select_rows(self, table: str, *, filters: dict | None = None, columns: str | None = None):
        return []


def _capture_tracker(monkeypatch) -> list[tuple[str, dict[str, Any]]]:
    captured: list[tuple[str, dict[str, Any]]] = []
    tracker = UsageTracker(_NoLookupPersistence())

    async def fake_enqueue(table: str, row: dict[str, Any]) -> None:
        captured.append((table, row))

    tracker._enqueue = fake_enqueue  # type: ignore[method-assign]
    monkeypatch.setattr(usage_tracking, "_TRACKER", tracker)
    return captured


def test_a_usage_row_recorded_from_sync_boot_is_written(monkeypatch) -> None:
    """The orchestrator's exact shape: install_usage_tracker() with no loop."""
    captured = _capture_tracker(monkeypatch)

    usage_tracking.install_usage_tracker()
    record_token_usage_sync(
        provider="xai", model="grok-4.3",
        input_tokens=50_000, output_tokens=25_000, request_kind="chat",
    )

    assert captured, "the usage row was dropped before it was ever queued"
    table, row = captured[0]
    assert table == TOKEN_USAGE_TABLE
    # 50k in @ $1.25/1M + 25k out @ $2.50/1M. A row that lands priced at zero
    # bills the user nothing, which is the same outcome as dropping it.
    assert row["estimated_cost_usd"] == 0.125


def test_installing_without_a_running_loop_leaves_no_dead_loop_bound(monkeypatch) -> None:
    """The root cause: `_loop` must never point at a loop that will not run.

    `_submit_coroutine` branches on `_loop`; a non-None dead loop is worse than
    None, because it routes past the synchronous fallback that actually writes.
    """
    _capture_tracker(monkeypatch)

    usage_tracking.install_usage_tracker()

    tracker = usage_tracking.get_usage_tracker()
    assert tracker is not None
    assert tracker._loop is None or tracker._loop.is_running()


def test_a_running_loop_still_uses_the_drain_task(monkeypatch) -> None:
    """The sidecar/gateway path must keep its async drain — no regression."""
    captured = _capture_tracker(monkeypatch)

    async def main() -> None:
        usage_tracking.install_usage_tracker()
        tracker = usage_tracking.get_usage_tracker()
        assert tracker is not None and tracker._loop is asyncio.get_running_loop()
        record_token_usage_sync(
            provider="xai", model="grok-4.3",
            input_tokens=1_000, output_tokens=1_000, request_kind="chat",
        )
        await asyncio.sleep(0.05)

    asyncio.run(main())
    assert captured


def test_the_cost_tracker_sync_path_also_survives(monkeypatch) -> None:
    """Story Atom was not the only casualty.

    Every xAI / DeepSeek chat call routes through
    `core.cost_tracking._schedule_fire_and_forget`, which correctly detects "no
    running loop" and then hands off to the same `_submit_coroutine` that was
    eating the coroutine. So all pipeline LLM spend from a sync call site went
    the same way, not just the harvested Story Atom rows.
    """
    from core.cost_tracking import _schedule_fire_and_forget

    captured = _capture_tracker(monkeypatch)
    tracker = usage_tracking.get_usage_tracker()
    assert tracker is not None
    usage_tracking.install_usage_tracker()

    _schedule_fire_and_forget(
        tracker.record_token_usage(
            provider="xai", model="grok-4.3",
            input_tokens=1_000, output_tokens=500, request_kind="chat",
        )
    )

    assert captured, "the cost-tracker sync path still drops rows"


def test_the_row_carries_project_attribution_from_the_ambient_context(monkeypatch) -> None:
    """Billable via usage_job_id is not enough — cost views join on project.

    The orchestrator publishes project/user/team at boot through
    set_current_context. Nothing read them, so harvested Story Atom rows landed
    with all three NULL and no per-project or per-team view could see them.
    """
    captured = _capture_tracker(monkeypatch)
    usage_tracking.install_usage_tracker()

    with activate_usage_context(
        project_id="phycho_cheer_123", user_id="user-1", team_id="team-1"
    ):
        record_token_usage_sync(
            provider="xai", model="grok-4.3",
            input_tokens=10, output_tokens=10, request_kind="chat",
        )

    assert captured
    _table, row = captured[0]
    assert row["project_id"] == "phycho_cheer_123"
    assert row["user_id"] == "user-1"
    assert row["team_id"] == "team-1"


def test_an_explicit_project_still_wins_over_the_context(monkeypatch) -> None:
    """The fallback fills gaps; it must never override an explicit caller."""
    captured = _capture_tracker(monkeypatch)
    usage_tracking.install_usage_tracker()

    with activate_usage_context(project_id="ambient", user_id="u", team_id="t"):
        record_token_usage_sync(
            provider="xai", model="grok-4.3",
            input_tokens=10, output_tokens=10, request_kind="chat",
            project_id="explicit",
        )

    assert captured
    assert captured[0][1]["project_id"] == "explicit"
