"""Exit a spawned sidecar when the gateway that spawned it is gone.

The gateway launches one sidecar per project with ``subprocess.Popen`` and
stops them from ``RuntimeManager`` — on explicit stop, on the idle reap, on the
backend cap, and from the shutdown hook. Every one of those paths runs *inside*
the gateway process, so none of them survive a kill the gateway cannot handle:
SIGKILL, ``Stop-Process -Force``, a container OOM, or a crash. The child is not
in a job object or process group tied to its parent, so it keeps running, holds
its port, and keeps its project tree locked.

Observed 2026-08-21 on this workstation: ten ``uvicorn web.sidecar:app``
children from two days earlier, every parent gateway dead, each still holding a
port and a hydrated project directory.

Containers hide this — the PID namespace collapses and takes the children with
it — so it reads as a local-dev annoyance right up until a gateway on a shared
host is force-restarted and the previous generation of sidecars is still
answering on its ports.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable

POLL_INTERVAL_SECONDS = max(
    1.0,
    float(os.environ.get("MORPHEUSWIRE_PARENT_WATCHDOG_INTERVAL_SECONDS", "15") or 15),
)


def parent_pid_from_env(env: dict[str, str] | None = None) -> int | None:
    """The gateway pid this sidecar was spawned under, when it stamped one."""
    raw = (env if env is not None else os.environ).get("MORPHEUSWIRE_GATEWAY_PID")
    try:
        pid = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return pid if pid > 0 else None


def process_is_alive(pid: int) -> bool:
    """Liveness for a process this one did not fork.

    Deliberately not ``os.kill(pid, 0)`` on Windows: CPython implements
    ``os.kill`` there with ``TerminateProcess``, so the POSIX idiom for "just
    probe it" would terminate the gateway with exit code 0.
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        SYNCHRONIZE = 0x00100000
        WAIT_OBJECT_0 = 0x00000000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            # No handle means no such process (or it is already reaped).
            return False
        try:
            # A process handle becomes signaled when the process exits, so a
            # zero-timeout wait that succeeds means "already gone".
            return kernel32.WaitForSingleObject(handle, 0) != WAIT_OBJECT_0
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Exists, owned by someone else.
        return True
    return True


async def watch_parent(
    pid: int,
    *,
    on_parent_lost: Callable[[int], None],
    interval_seconds: float = POLL_INTERVAL_SECONDS,
    is_alive: Callable[[int], bool] = process_is_alive,
    sleep: Callable[[float], object] = asyncio.sleep,
) -> None:
    """Poll until the spawning gateway is gone, then hand off to the caller."""
    while True:
        await sleep(interval_seconds)
        if not is_alive(pid):
            on_parent_lost(pid)
            return
