"""Project script subprocess helpers for sidecar preflight and finalizers."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any


async def run_project_script(
    *args: str,
    label: str,
    app_dir: Path,
    current_project_id: Callable[[], str],
    current_request_id: Callable[[], str | None],
    tail_text: Callable[[str | bytes | None], str],
    log: Callable[..., None],
    log_event: Callable[..., None],
    job: dict[str, Any] | None = None,
    executable: str = sys.executable,
    create_subprocess_exec: Callable[..., Awaitable[Any]] = asyncio.create_subprocess_exec,
) -> None:
    cmd = [executable, *args]
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH", "")
    repo_root = str(app_dir)
    env["PYTHONPATH"] = repo_root if not existing_pythonpath else f"{repo_root}{os.pathsep}{existing_pythonpath}"
    proc = await create_subprocess_exec(
        *cmd,
        cwd=str(app_dir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    project_id = current_project_id()
    log("ProjectScript", "Running project script", label=label, command=cmd, project_id=project_id)
    if job is not None:
        job["process"] = proc
    stdout_data, stderr_data = await proc.communicate()
    if job is not None and job.get("process") is proc:
        job["process"] = None
    if stdout_data:
        log(label, stdout_data.decode(errors="ignore"), project_id=current_project_id())
    if stderr_data:
        logging.getLogger(label).warning(
            stderr_data.decode(errors="ignore"),
            extra={"event": label, "project_id": current_project_id(), "request_id": current_request_id()},
        )
    if proc.returncode != 0:
        log_event(
            logging.getLogger(label),
            logging.ERROR,
            "project_script_failed",
            project_id=current_project_id(),
            request_id=current_request_id(),
            label=label,
            command=cmd,
            return_code=proc.returncode,
            stdout_tail=tail_text(stdout_data),
            stderr_tail=tail_text(stderr_data),
        )
        raise RuntimeError(f"{label} failed with exit {proc.returncode}")
