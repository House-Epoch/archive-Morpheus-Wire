"""The watchdog names a blocking call on the loop and stays silent otherwise."""

from __future__ import annotations

import asyncio
import logging
import time

from core import loop_watchdog


def _block_the_loop(seconds: float) -> None:
    time.sleep(seconds)


def test_a_synchronous_call_on_the_loop_is_reported_with_its_frame(caplog) -> None:
    caplog.set_level(logging.WARNING, logger="LoopWatchdog")

    async def scenario() -> None:
        watchdog = loop_watchdog.LoopWatchdog(
            asyncio.get_running_loop(), service="test", interval_s=0.05, threshold_s=0.2
        ).start()
        try:
            await asyncio.sleep(0.2)  # one clean beat so the loop thread is known
            _block_the_loop(0.6)
            await asyncio.sleep(0.3)
        finally:
            watchdog.stop()
        assert watchdog.stalls_reported == 1

    asyncio.run(scenario())
    stall = next(r for r in caplog.records if getattr(r, "event", "") == "event_loop_stall")
    fields = stall.fields
    assert fields["diagnosis"] == "blocking_call_on_loop"
    assert any("test_loop_watchdog.py" in frame and "_block_the_loop" in frame for frame in fields["loop_frames"])
    assert fields["lag_s"] >= 0.2
    recovered = [r for r in caplog.records if getattr(r, "event", "") == "event_loop_stall_recovered"]
    assert recovered and recovered[0].fields["stall_s"] >= 0.5


def test_a_healthy_loop_reports_nothing(caplog) -> None:
    caplog.set_level(logging.WARNING, logger="LoopWatchdog")

    async def scenario() -> None:
        watchdog = loop_watchdog.LoopWatchdog(
            asyncio.get_running_loop(), service="test", interval_s=0.05, threshold_s=0.2
        ).start()
        try:
            for _ in range(6):
                await asyncio.sleep(0.05)
        finally:
            watchdog.stop()
        assert watchdog.stalls_reported == 0

    asyncio.run(scenario())
    assert not [r for r in caplog.records if getattr(r, "event", "") == "event_loop_stall"]


def test_install_is_idempotent_and_honours_the_kill_switch(monkeypatch) -> None:
    async def scenario() -> None:
        loop_watchdog._installed.clear()
        first = loop_watchdog.install_loop_watchdog("svc")
        second = loop_watchdog.install_loop_watchdog("svc")
        assert first is second and first is not None
        first.stop()
        loop_watchdog._installed.clear()
        monkeypatch.setenv("MORPHEUSWIRE_LOOP_WATCHDOG", "0")
        assert loop_watchdog.install_loop_watchdog("svc") is None

    asyncio.run(scenario())


def test_repo_frames_keep_the_entry_point_when_the_stack_is_deep() -> None:
    """The innermost frames name the blocking call; the outermost name who paid for it."""
    import sys

    from core.loop_watchdog import _MAX_FRAMES_PER_THREAD, _MAX_OUTER_FRAMES, _repo_frames

    captured: list = []

    def _leaf() -> None:
        captured.append(sys._getframe())  # noqa: SLF001 - sampling our own stack on purpose

    def _descend(n: int) -> None:
        if n == 0:
            _leaf()
        else:
            _descend(n - 1)

    def _entry_point_route() -> None:
        _descend(_MAX_FRAMES_PER_THREAD + _MAX_OUTER_FRAMES + 4)

    _entry_point_route()
    rows = _repo_frames(captured[0])
    assert rows[0].endswith("_leaf"), rows[0]
    assert "…" in rows
    assert any(row.endswith("_entry_point_route") for row in rows), rows
    assert len(rows) == _MAX_FRAMES_PER_THREAD + _MAX_OUTER_FRAMES + 1
