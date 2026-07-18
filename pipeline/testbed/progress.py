"""Event-driven terminal progress display for the pipeline testbed."""

from __future__ import annotations

import itertools
import sys
import threading
from typing import Any


class TerminalProgress:
    """Render lifecycle events and a local spinner; never polls pipeline state."""

    def __init__(self, *, enabled: bool = True, stream: Any = None) -> None:
        self.enabled = bool(enabled)
        self.stream = stream or sys.stdout
        self.interactive = bool(getattr(self.stream, "isatty", lambda: False)())
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._label = ""

    def _write(self, text: str, *, end: str = "\n") -> None:
        if not self.enabled:
            return
        with self._lock:
            self.stream.write(text + end)
            self.stream.flush()

    def _spin(self) -> None:
        for frame in itertools.cycle(("|", "/", "-", "\\")):
            if self._stop.wait(0.12):
                return
            with self._lock:
                self.stream.write(f"\r[testbed] {frame} {self._label} ...")
                self.stream.flush()

    def _start_spinner(self, label: str) -> None:
        if not self.interactive:
            return
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._stop.clear()
        self._label = label
        self._thread = threading.Thread(target=self._spin, name="testbed-spinner", daemon=True)
        self._thread.start()

    def _stop_spinner(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
        if self.enabled and self.interactive:
            with self._lock:
                self.stream.write("\r" + (" " * 100) + "\r")
                self.stream.flush()

    def event(self, payload: dict[str, Any]) -> None:
        if not self.enabled:
            return
        event = str(payload.get("event") or "")
        if event == "run_started":
            self._write(f"[testbed] run started: {payload.get('mode')} / {payload.get('runId')}")
        elif event == "stage_started":
            label = f"Phase {payload.get('phase')}: {payload.get('label')}"
            self._write(f"[testbed] START {label} (inputs={payload.get('inputCount', 0)})")
            self._start_spinner(label)
        elif event == "stage_finished":
            self._stop_spinner()
            self._write(
                f"[testbed] {str(payload.get('status') or 'unknown').upper()} phase "
                f"{payload.get('phase')} ({payload.get('durationSeconds', 0)}s, "
                f"outputs={payload.get('outputCount', 0)}, "
                f"failed_checks={payload.get('failedChecks', 0)})"
            )
        elif event == "media_operation_started":
            label = f"media operation: {payload.get('operation')}"
            self._write(f"[testbed] START {label} (inputs={payload.get('inputCount', 0)})")
            self._start_spinner(label)
        elif event == "media_operation_finished":
            self._stop_spinner()
            self._write(
                f"[testbed] {str(payload.get('status') or 'unknown').upper()} "
                f"{payload.get('operation')} (outputs={payload.get('outputCount', 0)})"
            )
        elif event == "run_failed":
            self._stop_spinner()
            self._write(f"[testbed] FAILED {payload.get('errorType')} ({payload.get('errorSha256')})")
        elif event == "run_finished":
            self._stop_spinner()
            self._write(f"[testbed] run finished: {payload.get('status')}")

    def close(self) -> None:
        self._stop_spinner()


__all__ = ["TerminalProgress"]
