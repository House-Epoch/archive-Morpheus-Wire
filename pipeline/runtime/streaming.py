"""Subprocess output streaming helpers.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 3 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

Two functions live here:

- ``_stream_subprocess`` — the cross-platform entrypoint. Picks the
  POSIX (fcntl+select) or Windows (reader-thread+queue) implementation
  based on ``sys.platform``.
- ``_stream_subprocess_windows`` — Windows-only inner. Kept exported
  because the POSIX path delegates to it when ``sys.platform == "win32"``.

Both functions return a ``subprocess.CompletedProcess`` with stdout/stderr
captured *and* echoed line-by-line to the console as the child runs —
the phase drivers want both the captured text (for log files and assertions)
and the live progress (so the operator sees ``[phase_3] line ...`` as it
streams).

Shutdown awareness is routed through ``pipeline.runtime.processes`` so a
Ctrl+C in the legacy runner bubbles through the streaming loops cleanly
even though the signal handler and the streaming loop live in separate
modules.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from pipeline.runtime import processes as _proc_state
from pipeline.runtime.log import DIM, RED, RESET


def _safe_echo(text: str) -> None:
    """Echo one streamed line without ever raising.

    A Windows console with a legacy code page (cp1252) cannot encode every
    character a UTF-8 subprocess emits (e.g. U+FFFD from errors="replace"
    decoding); a plain print() then raises UnicodeEncodeError and KILLS the
    phase mid-run. The echo is progress display only — degrade the characters,
    never the pipeline.
    """
    try:
        print(text, end="", flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        degraded = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        try:
            print(degraded, end="", flush=True)
        except Exception:  # noqa: BLE001 - echo must never break the stream loop
            pass
    except Exception:  # noqa: BLE001 - echo must never break the stream loop
        pass


def _stream_subprocess_windows(
    cmd,
    cwd=None,
    env=None,
    timeout=None,
    label="process",
    echo_stdout: bool = True,
    echo_stderr: bool = True,
):
    """Windows-compatible subprocess streamer. Uses reader threads instead of
    fcntl/select (neither works on pipe HANDLEs on Windows). Behaviour is
    otherwise identical to the POSIX path in _stream_subprocess."""
    import queue
    import threading

    proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    _proc_state._register_proc(proc)

    stdout_parts: list[bytes] = []
    stderr_parts: list[bytes] = []
    q: "queue.Queue[tuple[str, bytes] | None]" = queue.Queue()

    def _drain(stream, name):
        try:
            while True:
                chunk = stream.read1(8192)
                if not chunk:
                    break
                q.put((name, chunk))
        finally:
            q.put((name, b""))

    t_out = threading.Thread(target=_drain, args=(proc.stdout, "stdout"), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, "stderr"), daemon=True)
    t_out.start()
    t_err.start()

    start = time.time()
    closed = {"stdout": False, "stderr": False}
    try:
        while not (closed["stdout"] and closed["stderr"]):
            if _proc_state.is_shutting_down():
                proc.kill()
                proc.wait()
                raise KeyboardInterrupt("Pipeline shutting down")
            if timeout and (time.time() - start) > timeout:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout)
            try:
                name, chunk = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if not chunk:
                closed[name] = True
                continue
            text = chunk.decode("utf-8", errors="replace")
            if name == "stdout":
                stdout_parts.append(chunk)
                if echo_stdout:
                    for line in text.splitlines(keepends=True):
                        _safe_echo(f"{DIM}[{label}]{RESET} {line}")
            else:
                stderr_parts.append(chunk)
                if echo_stderr:
                    for line in text.splitlines(keepends=True):
                        _safe_echo(f"{DIM}[{label}]{RESET} {RED}{line}{RESET}")
        proc.wait()
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        _proc_state._unregister_proc(proc)
        raise
    except Exception:
        proc.kill()
        proc.wait()
        _proc_state._unregister_proc(proc)
        raise

    _proc_state._unregister_proc(proc)
    return subprocess.CompletedProcess(
        cmd, returncode=proc.returncode,
        stdout=b"".join(stdout_parts).decode("utf-8", errors="replace"),
        stderr=b"".join(stderr_parts).decode("utf-8", errors="replace"),
    )


def _stream_subprocess(
    cmd,
    cwd=None,
    env=None,
    timeout=None,
    label="process",
    echo_stdout: bool = True,
    echo_stderr: bool = True,
):
    """Run a subprocess, streaming stdout/stderr in real-time while capturing them.

    POSIX path uses non-blocking os.read() via fcntl+select so output appears
    immediately even when the child doesn't emit newlines. Windows has no
    fcntl and select() doesn't work on pipe handles, so it uses blocking
    reader threads that drain each pipe into a queue consumed by the main
    loop — same UX, same CompletedProcess shape.

    Returns a subprocess.CompletedProcess with stdout/stderr populated.
    """
    if _proc_state.is_shutting_down():
        raise KeyboardInterrupt("Pipeline shutting down")

    if sys.platform == "win32":
        return _stream_subprocess_windows(
            cmd, cwd=cwd, env=env, timeout=timeout, label=label,
            echo_stdout=echo_stdout, echo_stderr=echo_stderr,
        )

    import fcntl as _fcntl
    import select as _sel

    proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    _proc_state._register_proc(proc)

    # Set pipes to non-blocking so os.read won't hang
    for pipe in (proc.stdout, proc.stderr):
        fd = pipe.fileno()
        flags = _fcntl.fcntl(fd, _fcntl.F_GETFL)
        _fcntl.fcntl(fd, _fcntl.F_SETFL, flags | os.O_NONBLOCK)

    stdout_parts: list[bytes] = []
    stderr_parts: list[bytes] = []
    start = time.time()

    try:
        while True:
            if _proc_state.is_shutting_down():
                proc.kill()
                proc.wait()
                raise KeyboardInterrupt("Pipeline shutting down")

            if timeout and (time.time() - start) > timeout:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout)

            readable, _, _ = _sel.select(
                [proc.stdout, proc.stderr], [], [], 0.5,
            )
            for stream in readable:
                try:
                    chunk = os.read(stream.fileno(), 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    continue
                text = chunk.decode("utf-8", errors="replace")
                if stream is proc.stdout:
                    stdout_parts.append(chunk)
                    if echo_stdout:
                        for line in text.splitlines(keepends=True):
                            _safe_echo(f"{DIM}[{label}]{RESET} {line}")
                else:
                    stderr_parts.append(chunk)
                    if echo_stderr:
                        for line in text.splitlines(keepends=True):
                            _safe_echo(f"{DIM}[{label}]{RESET} {RED}{line}{RESET}")

            if proc.poll() is not None:
                # Drain remaining data from pipes
                for stream, parts, color in (
                    (proc.stdout, stdout_parts, ""),
                    (proc.stderr, stderr_parts, RED),
                ):
                    while True:
                        try:
                            chunk = os.read(stream.fileno(), 8192)
                        except (OSError, ValueError):
                            break
                        if not chunk:
                            break
                        parts.append(chunk)
                        text = chunk.decode("utf-8", errors="replace")
                        should_echo = (stream is proc.stdout and echo_stdout) or (
                            stream is proc.stderr and echo_stderr
                        )
                        if should_echo:
                            for line in text.splitlines(keepends=True):
                                _safe_echo(f"{DIM}[{label}]{RESET} {color}{line}"
                                           f"{RESET if color else ''}")
                break
    except subprocess.TimeoutExpired:
        _proc_state._unregister_proc(proc)
        raise
    except KeyboardInterrupt:
        _proc_state._unregister_proc(proc)
        raise
    except Exception:
        proc.kill()
        proc.wait()
        _proc_state._unregister_proc(proc)
        raise

    _proc_state._unregister_proc(proc)
    return subprocess.CompletedProcess(
        cmd, returncode=proc.returncode,
        stdout=b"".join(stdout_parts).decode("utf-8", errors="replace"),
        stderr=b"".join(stderr_parts).decode("utf-8", errors="replace"),
    )


__all__ = [
    "_stream_subprocess",
    "_stream_subprocess_windows",
]
