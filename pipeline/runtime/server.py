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

import json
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


def _local_project_identity(project_dir: Path | None) -> tuple[str, str]:
    """Return (projectId, projectName) from the local project manifest."""
    if project_dir is None:
        return "", ""
    manifest_path = Path(project_dir) / "project_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return "", ""
    if not isinstance(manifest, dict):
        return "", ""
    return str(manifest.get("projectId") or ""), str(manifest.get("projectName") or "")


def _running_server_project_identity() -> tuple[str, str] | None:
    """Probe the running sidecar's project identity.

    Returns ``(projectId, projectName)`` when the sidecar exposes its current
    project manifest, or ``None`` when identity cannot be determined (older
    sidecar, endpoint failure) — callers treat ``None`` as "unknown".
    """
    try:
        import urllib.request
        with urllib.request.urlopen(f"{SERVER_URL}/api/project/current", timeout=2) as response:
            manifest = json.loads(response.read().decode("utf-8", errors="replace"))
    except Exception:  # noqa: bare-except-ok
        return None
    if not isinstance(manifest, dict):
        return None
    return str(manifest.get("projectId") or ""), str(manifest.get("projectName") or "")


def _server_health_responds() -> bool:
    try:
        import urllib.request
        urllib.request.urlopen(f"{SERVER_URL}/health", timeout=2)
        return True
    except Exception:  # noqa: bare-except-ok
        return False


def _server_already_running(project_dir: Path | None = None) -> bool:
    """True when a sidecar answers /health AND serves this project.

    A bare /health probe could adopt an orphaned sidecar that was booted for a
    DIFFERENT project (its PROJECT_DIR env is baked in at spawn time), so when
    the local project identity is known we also verify the running sidecar's
    current-project manifest matches before reusing it.
    """
    if not _server_health_responds():
        return False

    local_id, local_name = _local_project_identity(project_dir)
    if not local_id and not local_name:
        # No local identity to compare against — preserve the legacy probe.
        return True

    remote = _running_server_project_identity()
    if remote is None:
        _PIPELINE_LOGGER.warning(
            "server_identity_unverified url=%s", SERVER_URL,
            extra={
                "event": "server_identity_unverified",
                "fields": {"server_url": SERVER_URL},
            },
        )
        return True

    remote_id, remote_name = remote
    if local_id and remote_id:
        return local_id == remote_id
    if local_name and remote_name:
        return local_name == remote_name
    # The running sidecar reports no usable identity (e.g. fresh project dir
    # with an empty manifest) — treat as not ours rather than silently adopting
    # a sidecar bound to an unknown project.
    return False


def _claim_default_project_slot(project_dir: Path | None) -> None:
    """Mark this run's project as the container's most-recently-active one.

    A shared per-container sidecar resolves its default project as the
    newest-mtime directory under the projects root, so a finished or
    cancelled run for another project can leave its directory "newest" and
    permanently poison every later boot on the container. The run that is
    about to execute is by definition the most recently active project, so
    bump the directory mtime before probing sidecar identity.
    """
    if project_dir is None:
        return
    try:
        os.utime(project_dir, None)
    except OSError as exc:
        _PIPELINE_LOGGER.warning(
            "project_dir_mtime_claim_failed dir=%s err=%s", project_dir, exc,
            extra={
                "event": "project_dir_mtime_claim_failed",
                "fields": {"project_dir": str(project_dir), "error": str(exc)},
            },
        )


# How long to keep re-probing a shared sidecar whose default project has not
# yet flipped to this run's project after the mtime claim above.
SIDECAR_IDENTITY_RETRIES = 5
SIDECAR_IDENTITY_RETRY_INTERVAL = 2  # seconds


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

    _claim_default_project_slot(project_dir)
    if _server_already_running(project_dir):
        log_ok(f"Server already running at {SERVER_URL} -- skipping start")
        return

    if _server_health_responds():
        # A sidecar answers on this port but currently reports a DIFFERENT
        # project. Its default-project resolution follows the newest-mtime
        # project dir, so after the mtime claim above it should flip to this
        # run's project — give it a few probes before declaring a genuine
        # conflict (another project actively running on this container).
        for _ in range(SIDECAR_IDENTITY_RETRIES):
            time.sleep(SIDECAR_IDENTITY_RETRY_INTERVAL)
            _claim_default_project_slot(project_dir)
            if _server_already_running(project_dir):
                log_ok(
                    f"Server already running at {SERVER_URL} -- adopted after "
                    "default-project flip"
                )
                return
        # Reusing a sidecar bound to another project would route phase HTTP
        # calls to the wrong project, and spawning a second server would lose
        # the port-bind race against it. Halt explicitly instead.
        fail(
            f"A sidecar at {SERVER_URL} is already running for a different "
            f"project (this run: {project_dir}). Stop the orphaned sidecar "
            "or point SW_SERVER_URL at a free port."
        )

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
    global _server_proc, _server_log_fh
    if _server_proc:
        log("Stopping server ...")
        _server_proc.terminate()
        try:
            _server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _server_proc.kill()
        _unregister_proc(_server_proc)
        _server_proc = None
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
