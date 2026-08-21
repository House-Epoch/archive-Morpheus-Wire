"""The spawned sidecar's parent-liveness exit.

Every teardown path for a per-project sidecar lives in the gateway process, so
a kill the gateway cannot handle used to leak the child permanently. Observed
2026-08-21: ten `uvicorn web.sidecar:app` children from two days earlier, all
parents dead, each still holding a port and a hydrated project tree.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from web import sidecar_parent_watchdog as watchdog


def test_parent_pid_is_read_only_from_a_usable_stamp() -> None:
    assert watchdog.parent_pid_from_env({"MORPHEUSWIRE_GATEWAY_PID": "4321"}) == 4321
    # No stamp means the sidecar was not spawned by a gateway (a developer ran
    # it directly), and it must not arm a watchdog against pid 0.
    assert watchdog.parent_pid_from_env({}) is None
    assert watchdog.parent_pid_from_env({"MORPHEUSWIRE_GATEWAY_PID": ""}) is None
    assert watchdog.parent_pid_from_env({"MORPHEUSWIRE_GATEWAY_PID": "abc"}) is None
    assert watchdog.parent_pid_from_env({"MORPHEUSWIRE_GATEWAY_PID": "0"}) is None
    assert watchdog.parent_pid_from_env({"MORPHEUSWIRE_GATEWAY_PID": "-1"}) is None


def test_liveness_reports_a_running_process_and_a_reaped_one() -> None:
    assert watchdog.process_is_alive(os.getpid()) is True

    probe = subprocess.Popen([sys.executable, "-c", "pass"])
    probe.wait(timeout=30)
    # A pid can be recycled, but not this fast, and never by this test.
    assert watchdog.process_is_alive(probe.pid) is False
    assert watchdog.process_is_alive(0) is False
    assert watchdog.process_is_alive(-5) is False


@pytest.mark.asyncio
async def test_liveness_probe_never_terminates_the_parent() -> None:
    """`os.kill(pid, 0)` is the POSIX idiom for a liveness probe, but CPython
    implements os.kill on Windows with TerminateProcess — so the portable-looking
    version of this check would kill the gateway it was asked to watch."""
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        for _ in range(5):
            assert watchdog.process_is_alive(parent.pid) is True
        assert parent.poll() is None
    finally:
        parent.kill()
        parent.wait(timeout=30)


@pytest.mark.asyncio
async def test_watch_exits_only_once_the_parent_is_actually_gone() -> None:
    alive = [True, True, True, False]
    slept: list[float] = []
    lost: list[int] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    await watchdog.watch_parent(
        777,
        on_parent_lost=lost.append,
        interval_seconds=3.5,
        is_alive=lambda _pid: alive.pop(0),
        sleep=fake_sleep,
    )

    assert lost == [777]
    assert slept == [3.5, 3.5, 3.5, 3.5]


@pytest.mark.asyncio
async def test_watch_sleeps_before_the_first_probe() -> None:
    """Arming happens during startup while the gateway is still mid-spawn;
    probing before the first sleep would race that."""
    order: list[str] = []

    async def fake_sleep(_seconds: float) -> None:
        order.append("sleep")

    def is_alive(_pid: int) -> bool:
        order.append("probe")
        return False

    await watchdog.watch_parent(
        42, on_parent_lost=lambda _pid: order.append("lost"), is_alive=is_alive, sleep=fake_sleep
    )

    assert order == ["sleep", "probe", "lost"]
