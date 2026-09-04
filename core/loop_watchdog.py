"""Name what stalls the event loop, from inside the process that stalled.

Live 2026-09-02 the web gateway answered ``/healthz`` in 3 to 12 seconds
while Supabase answered the same queries in a quarter second, and Railway
returned "Application failed to respond" on the projects directory. Stdout
had no request timings, so nothing said whether the loop was blocked by a
synchronous call, starved by a GIL-holding thread, or starved of CPU by the
pod's other process.

This watchdog is that missing sentence. A daemon thread posts a heartbeat
onto the loop every ``interval`` seconds and measures how late the loop
services it. When the lag crosses ``threshold`` it samples every thread's
stack once and logs one ``event_loop_stall`` with the repo frames it found,
plus the process CPU time consumed since the last beat so a starved pod
(little CPU, idle stacks) reads differently from a blocking call (a repo
frame on the loop thread). Recovery logs ``event_loop_stall_recovered``
with the total stall length. It never touches request handling.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from core.logging import log_event

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
_MAX_THREADS_LOGGED = 6
_MAX_FRAMES_PER_THREAD = 8
_MAX_OUTER_FRAMES = 3
_DEFAULT_INTERVAL_S = 0.5
_DEFAULT_THRESHOLD_S = 1.0
_MIN_SECONDS_BETWEEN_REPORTS = 5.0


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name) or default)
    except ValueError:
        return default


def _cpu_seconds() -> float:
    times = os.times()
    return float(times.user + times.system)


def _repo_frames(frame: Any) -> list[str]:
    """One thread's repo frames: the innermost few, then the outermost few.

    The innermost frames name the blocking call; the outermost name the
    request handler or job that reached it. Live 2026-09-04 the report
    stopped at ``resolve_bindings`` eight frames deep and never showed which
    gateway route was paying for it, so the outer frames are kept too,
    separated by ``…`` when the stack was cut.
    """
    repo = [
        f"{os.path.relpath(filename, _REPO_ROOT)}:{lineno} {name}"
        for filename, lineno, name, _line in traceback.extract_stack(frame)
        if filename.startswith(_REPO_ROOT) and "site-packages" not in filename
    ]
    if len(repo) <= _MAX_FRAMES_PER_THREAD + _MAX_OUTER_FRAMES:
        return list(reversed(repo))
    inner = list(reversed(repo[-_MAX_FRAMES_PER_THREAD:]))
    outer = list(reversed(repo[:_MAX_OUTER_FRAMES]))
    return [*inner, "…", *outer]


def sample_threads(loop_thread_ident: int | None) -> list[dict[str, Any]]:
    """Every thread's repo frames; the loop thread first. Cheap and lock-free."""
    names = {thread.ident: thread.name for thread in threading.enumerate()}
    frames = sys._current_frames()  # noqa: SLF001 - the documented way to sample other threads
    rows: list[dict[str, Any]] = []
    for ident, frame in frames.items():
        if ident == threading.get_ident():
            continue  # the watchdog itself
        repo = _repo_frames(frame)
        rows.append(
            {
                "thread": names.get(ident, str(ident)),
                "loop_thread": ident == loop_thread_ident,
                "frames": repo,
                "innermost": traceback.extract_stack(frame)[-1].name if frame else "",
            }
        )
    rows.sort(key=lambda row: (not row["loop_thread"], not row["frames"]))
    return rows[:_MAX_THREADS_LOGGED]


class LoopWatchdog:
    """Heartbeat the loop from a thread; report stalls with stacks and CPU use."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        *,
        service: str,
        interval_s: float | None = None,
        threshold_s: float | None = None,
        logger: logging.Logger | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._loop = loop
        self._service = service
        self._interval = interval_s if interval_s is not None else _env_float(
            "MORPHEUSWIRE_LOOP_WATCHDOG_INTERVAL_S", _DEFAULT_INTERVAL_S
        )
        self._threshold = threshold_s if threshold_s is not None else _env_float(
            "MORPHEUSWIRE_LOOP_WATCHDOG_THRESHOLD_S", _DEFAULT_THRESHOLD_S
        )
        self._logger = logger or logging.getLogger("LoopWatchdog")
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop_thread_ident: int | None = None
        self._last_beat_serviced = self._clock()
        self._pending_since: float | None = None
        self._stall_reported_at: float | None = None
        self._last_report_at = 0.0
        self._cpu_at_last_beat = _cpu_seconds()
        self.stalls_reported = 0

    # -- loop side --------------------------------------------------------
    def _serviced(self, sent_at: float) -> None:
        self._loop_thread_ident = threading.get_ident()
        self._last_beat_serviced = self._clock()
        self._pending_since = None
        # CPU is measured from the last serviced beat, so a report says what
        # the process burned during the lag itself, not since the last report.
        self._cpu_at_last_beat = _cpu_seconds()
        if self._stall_reported_at is not None:
            log_event(
                self._logger,
                logging.WARNING,
                "event_loop_stall_recovered",
                service=self._service,
                stall_s=round(self._last_beat_serviced - sent_at, 3),
            )
            self._stall_reported_at = None

    # -- watchdog thread --------------------------------------------------
    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            now = self._clock()
            if self._pending_since is None:
                self._pending_since = now
                try:
                    self._loop.call_soon_threadsafe(self._serviced, now)
                except RuntimeError:
                    return  # loop closed
                continue
            lag = now - self._pending_since
            if lag < self._threshold or self._stall_reported_at is not None:
                continue
            if now - self._last_report_at < _MIN_SECONDS_BETWEEN_REPORTS:
                continue
            self.report(lag)

    def report(self, lag_s: float) -> None:
        now = self._clock()
        cpu_now = _cpu_seconds()
        cpu_used = cpu_now - self._cpu_at_last_beat
        self._cpu_at_last_beat = cpu_now
        wall = max(lag_s, 1e-6)
        threads = sample_threads(self._loop_thread_ident)
        loop_rows = [row for row in threads if row["loop_thread"]]
        loop_frames = loop_rows[0]["frames"] if loop_rows else []
        # A loop thread with no repo frame and a process that barely used CPU
        # during the lag is starved (another process or the host), not blocked.
        diagnosis = (
            "blocking_call_on_loop"
            if loop_frames
            else "gil_held_by_thread"
            if any(row["frames"] for row in threads)
            else "cpu_starved"
            if cpu_used / wall < 0.5
            else "unknown"
        )
        log_event(
            self._logger,
            logging.WARNING,
            "event_loop_stall",
            service=self._service,
            lag_s=round(lag_s, 3),
            cpu_s_during_lag=round(cpu_used, 3),
            cpu_share=round(cpu_used / wall, 2),
            diagnosis=diagnosis,
            loop_frames=loop_frames,
            threads=[
                {"thread": row["thread"], "innermost": row["innermost"], "frames": row["frames"]}
                for row in threads
                if row["frames"] and not row["loop_thread"]
            ][:4],
        )
        self.stalls_reported += 1
        self._stall_reported_at = now
        self._last_report_at = now
        # A stall is the one signal that predicts "the site is unusable", and
        # until 2026-09-04 it went to stdout only: not on /metrics, not to
        # the alert sink, found after the fact by grepping Railway (Production
        # Audit, S-4). Both calls run on this watchdog thread, synchronously,
        # because the loop that would carry an async alert is the thing that
        # stalled.
        try:
            from core.gateway_metrics import get_metrics_collector

            get_metrics_collector().record_loop_stall(lag_s)
        except Exception:  # noqa: BLE001 - a metrics hiccup must not break the watchdog
            pass
        try:
            from core.alerts import dispatch_alert_sync

            dispatch_alert_sync(
                "ERROR",
                "event_loop_stall",
                source=self._service,
                lag_s=round(lag_s, 3),
                diagnosis=diagnosis,
                loop_frames=loop_frames[:3],
            )
        except Exception:  # noqa: BLE001
            pass

    # -- lifecycle --------------------------------------------------------
    def start(self) -> "LoopWatchdog":
        if self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._run, name="loop-watchdog", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()


_installed: dict[str, LoopWatchdog] = {}


def install_loop_watchdog(service: str) -> LoopWatchdog | None:
    """Start one watchdog for the running loop; ``MORPHEUSWIRE_LOOP_WATCHDOG=0`` disables it."""
    if str(os.getenv("MORPHEUSWIRE_LOOP_WATCHDOG") or "1").strip().lower() in {"0", "false", "no", "off"}:
        return None
    if service in _installed:
        return _installed[service]
    loop = asyncio.get_running_loop()
    watchdog = LoopWatchdog(loop, service=service).start()
    _installed[service] = watchdog
    return watchdog


__all__ = ["LoopWatchdog", "install_loop_watchdog", "sample_threads"]
