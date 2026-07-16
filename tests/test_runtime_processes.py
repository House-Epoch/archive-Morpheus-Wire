from __future__ import annotations

import signal
from types import SimpleNamespace

import pytest

from pipeline.runtime import processes


class FakeProcess:
    def __init__(self, pid: int = 42) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.signals: list[int] = []
        self.terminated = False
        self.killed = False

    async def wait(self) -> int:
        self.returncode = 0
        return 0

    def send_signal(self, value: int) -> None:
        self.signals.append(value)

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True


def test_isolated_process_kwargs_uses_platform_process_group() -> None:
    original_os = processes.os
    try:
        processes.os = SimpleNamespace(name="nt")  # type: ignore[assignment]
        assert processes.isolated_process_kwargs() == {
            "creationflags": processes.subprocess.CREATE_NEW_PROCESS_GROUP
        }
        processes.os = SimpleNamespace(name="posix")  # type: ignore[assignment]
        assert processes.isolated_process_kwargs() == {"start_new_session": True}
    finally:
        processes.os = original_os


@pytest.mark.asyncio
async def test_posix_termination_escalates_when_descendant_group_survives() -> None:
    calls: list[tuple[int, int]] = []
    original_os = processes.os
    processes.os = SimpleNamespace(  # type: ignore[assignment]
        name="posix",
        killpg=lambda pid, sig: calls.append((pid, sig)),
    )
    try:
        process = FakeProcess()
        await processes.terminate_process_tree(process, grace_seconds=0)
    finally:
        processes.os = original_os

    assert calls == [
        (42, signal.SIGTERM),
        (42, 0),
        (42, getattr(signal, "SIGKILL", 9)),
    ]
    assert process.returncode == 0
    assert not process.killed


@pytest.mark.asyncio
async def test_posix_termination_stops_after_process_group_exits() -> None:
    calls: list[tuple[int, int]] = []

    def killpg(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if sig == 0:
            raise ProcessLookupError

    original_os = processes.os
    processes.os = SimpleNamespace(name="posix", killpg=killpg)  # type: ignore[assignment]
    try:
        process = FakeProcess()
        await processes.terminate_process_tree(process, grace_seconds=1)
    finally:
        processes.os = original_os

    assert calls == [(42, signal.SIGTERM), (42, 0), (42, 0)]
    assert process.returncode == 0
