"""Pipeline child-process tracking + graceful-shutdown state.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 1 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

What is **here**:

- ``_active_procs`` — the module-level list of child ``subprocess.Popen``
  handles every long-running phase registers so a SIGINT/SIGTERM handler
  can find and kill them.
- ``_shutting_down`` — module-level flag the streaming/phase loops poll.
  Because callers live in multiple modules now, mutation goes through
  ``set_shutting_down()`` instead of a cross-module ``global`` (Python's
  ``global`` only resolves the *current* module's namespace).
- ``_register_proc`` / ``_unregister_proc`` — the leaf primitives every
  subprocess wrapper calls.
- ``_with_repo_pythonpath`` — env-dict prep so child Python processes
  resolve in-repo imports off ``MORPHEUSWIRE_APP_ROOT``.

What is **not** here:

- ``_shutdown_handler`` and the ``signal.signal(...)`` registrations stay
  in ``legacy_runner.py``. The handler calls ``stop_server()`` (slice 5)
  and prints with the color constants — relocating it requires the
  server slice and a small print-helper refactor. Once those land it can
  follow.
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

_active_procs: list[subprocess.Popen] = []
_shutting_down = False


def _register_proc(proc: subprocess.Popen) -> None:
    """Track a child process for cleanup on interrupt."""
    _active_procs.append(proc)


def _unregister_proc(proc: subprocess.Popen) -> None:
    """Remove a finished process from tracking."""
    try:
        _active_procs.remove(proc)
    except ValueError:
        pass


def is_shutting_down() -> bool:
    """Whether a SIGINT/SIGTERM has been observed.

    Streaming loops and phase drivers poll this so they can bail out of
    long blocking reads cleanly instead of leaving zombies on the way
    out.
    """
    return _shutting_down


def set_shutting_down(value: bool = True) -> None:
    """Flip the shutdown flag. Called by ``_shutdown_handler``.

    Lives here because ``_shutting_down`` is consumed across the
    streaming module and the legacy runner; cross-module mutation via
    ``global`` does not work, so we route through this setter.
    """
    global _shutting_down
    _shutting_down = value


def _with_repo_pythonpath(env: dict[str, str]) -> dict[str, str]:
    """Prepend the repo root to ``PYTHONPATH`` so child Python procs see
    ``pipeline.*`` / ``core.*`` / ``web.*`` packages.

    The repo root resolves the same way ``legacy_runner.APP_DIR`` does
    — from ``MORPHEUSWIRE_APP_ROOT`` with a parents[1] fallback — so this
    helper is safe to call from any module on the import tree.
    """
    repo_root = str(
        Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])).resolve()
    )
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = repo_root if not existing else f"{repo_root}{os.pathsep}{existing}"
    return env


# Windows-only constant (0x200); resolved via getattr so the "nt" branch stays
# evaluable when tests force os.name="nt" on a POSIX host.
_CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x0200)


def isolated_process_kwargs() -> dict[str, Any]:
    """Return platform-specific flags that make a child tree controllable."""
    if os.name == "nt":
        return {"creationflags": _CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


async def _taskkill_tree(pid: int, *, force: bool) -> None:
    command = ["taskkill", "/PID", str(pid), "/T"]
    if force:
        command.append("/F")
    helper = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await helper.wait()


def _posix_group_exists(process_group_id: int) -> bool:
    try:
        os.killpg(process_group_id, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def terminate_process_tree(
    process: asyncio.subprocess.Process,
    *,
    grace_seconds: float = 8.0,
) -> None:
    """Stop an isolated subprocess and all descendants, then reap the parent."""
    if process.returncode is not None:
        await process.wait()
        return

    if os.name == "nt":
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        except (AttributeError, OSError, ProcessLookupError, ValueError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=grace_seconds)
            return
        except asyncio.TimeoutError:
            pid = getattr(process, "pid", None)
            if isinstance(pid, int) and pid > 0:
                await _taskkill_tree(pid, force=True)
            else:
                process.kill()
            await process.wait()
            return

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        process.terminate()

    wait_task = asyncio.create_task(process.wait())
    deadline = asyncio.get_running_loop().time() + max(0.0, grace_seconds)
    while asyncio.get_running_loop().time() < deadline and _posix_group_exists(process.pid):
        await asyncio.sleep(0.1)
    if _posix_group_exists(process.pid):
        try:
            os.killpg(process.pid, getattr(signal, "SIGKILL", 9))
        except (OSError, ProcessLookupError):
            if process.returncode is None:
                process.kill()
    await wait_task


__all__ = [
    "_active_procs",
    "_register_proc",
    "_unregister_proc",
    "_with_repo_pythonpath",
    "isolated_process_kwargs",
    "is_shutting_down",
    "set_shutting_down",
    "terminate_process_tree",
]
