"""FastAPI sidecar server lifecycle helpers.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 5 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

The pipeline boots a sidecar FastAPI server (``web/sidecar_app.py``) at
the start of every run so phase drivers can talk HTTP to a process they
control. This module owns:

- ``start_server(dry_run, project_dir, logs_dir, run_id)`` — spawn the
  server subprocess, redirect its output to ``<logs>/server.log``, and
  register the process with the shared shutdown tracker.
- ``wait_for_server(dry_run, logs_dir)`` — poll ``/health`` until the
  server responds or the start-up budget elapses.
- ``stop_server()`` — terminate the server subprocess and close the log
  file handle. Called by ``_shutdown_handler`` and by ``main()`` on the
  happy-path exit.
- ``_server_already_running()`` — light health probe used by
  ``start_server`` to no-op when another process owns the port.

Env-derived configuration (``SW_SERVER_URL``, ``MORPHEUSWIRE_APP_ROOT``,
``MORPHEUSWIRE_SKIP_SERVER_BOOT``) is resolved at import time, the same
way ``legacy_runner.py`` resolved it before the move.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from core.telemetry import PHASE_ENV, with_run_context

from pipeline.runtime import processes as _proc_state
from pipeline.runtime.log import YELLOW, fail, log, log_ok
from pipeline.runtime.processes import (
    _register_proc,
    _unregister_proc,
    _with_repo_pythonpath,
)

APP_DIR = Path(
    os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])
).resolve()
SERVER_URL = os.getenv("SW_SERVER_URL", "http://localhost:8000").rstrip("/")
SERVER_SCRIPT = APP_DIR / "web" / "sidecar_app.py"
SKIP_SERVER_BOOT = str(os.getenv("MORPHEUSWIRE_SKIP_SERVER_BOOT") or "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
SERVER_START_TIMEOUT = 30  # seconds to wait for server to come up
SERVER_POLL_INTERVAL = 1   # seconds between /health polls

_PIPELINE_LOGGER = logging.getLogger("morpheuswire-pipeline")

_server_proc: subprocess.Popen | None = None
_server_log_fh = None  # file handle kept open for server lifetime


def _server_already_running() -> bool:
    try:
        import urllib.request
        urllib.request.urlopen(f"{SERVER_URL}/health", timeout=2)
        return True
    except Exception:  # noqa: bare-except-ok
        return False


def start_server(
    dry_run: bool,
    *,
    project_dir: Path | None,
    logs_dir: Path,
    run_id: str,
) -> None:
    """Start the FastAPI server as a background subprocess unless already up."""
    global _server_proc, _server_log_fh

    if SKIP_SERVER_BOOT:
        log(f"Managed backend mode detected for {SERVER_URL} -- skipping server start")
        return

    if _server_already_running():
        log_ok(f"Server already running at {SERVER_URL} -- skipping start")
        return

    if dry_run:
        log(f"[DRY-RUN] Would start server: python3 {SERVER_SCRIPT}", YELLOW)
        return

    log(f"Starting FastAPI server: python3 {SERVER_SCRIPT}")

    # Redirect server output to a log file instead of piping (avoids buffer deadlock)
    server_log_path = logs_dir / "server.log"
    server_log_path.parent.mkdir(parents=True, exist_ok=True)
    _server_log_fh = open(server_log_path, "w")

    env = with_run_context(
        _with_repo_pythonpath({**os.environ, "PROJECT_DIR": str(project_dir)}),
        run_id=run_id,
        phase=os.environ.get(PHASE_ENV, "pipeline_boot"),
    )
    _server_proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        cwd=str(APP_DIR),
        env=env,

        stdout=_server_log_fh,
        stderr=_server_log_fh,
    )
    _register_proc(_server_proc)
    log(f"Server PID: {_server_proc.pid}  (log: {server_log_path})")


def wait_for_server(dry_run: bool, *, logs_dir: Path) -> None:
    """Poll /health until the server responds or times out."""
    if SKIP_SERVER_BOOT:
        log(f"Managed backend mode detected for {SERVER_URL} -- skipping health wait")
        return

    if dry_run:
        log("[DRY-RUN] Would poll /health until ready", YELLOW)
        return

    import urllib.request
    log(f"Waiting for server at {SERVER_URL}/health ...")
    deadline = time.time() + SERVER_START_TIMEOUT
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{SERVER_URL}/health", timeout=2)
            log_ok("Server is ready")
            return
        except Exception:  # noqa: bare-except-ok
            time.sleep(SERVER_POLL_INTERVAL)

    # Dump the server log tail for diagnosis
    server_log_path = logs_dir / "server.log"
    if server_log_path.exists():
        tail = server_log_path.read_text()[-2000:]
        if tail:
            _PIPELINE_LOGGER.error(
                "server_startup_failed_log_tail tail=%s", tail,
                extra={"event": "server_startup_timeout", "fields": {"log_tail": tail[:2000]}},
            )

    fail(f"Server did not come up within {SERVER_START_TIMEOUT}s")


def stop_server() -> None:
    """Terminate the server subprocess if we started it."""
    global _server_log_fh
    if _server_proc:
        log("Stopping server ...")
        _server_proc.terminate()
        try:
            _server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _server_proc.kill()
        _unregister_proc(_server_proc)
    if _server_log_fh:
        _server_log_fh.close()
        _server_log_fh = None


__all__ = [
    "APP_DIR",
    "SERVER_URL",
    "SERVER_SCRIPT",
    "SKIP_SERVER_BOOT",
    "SERVER_START_TIMEOUT",
    "SERVER_POLL_INTERVAL",
    "_server_already_running",
    "start_server",
    "wait_for_server",
    "stop_server",
]
