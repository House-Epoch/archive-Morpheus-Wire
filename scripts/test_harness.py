#!/usr/bin/env python3
"""Single live-operation test harness for Morpheus Wire.

Requires a running local stack (sidecar + gateway) and real Supabase credentials.
This is the only supported test path; there is no mock-auth or hermetic unit mode.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = REPO_ROOT / ".test-artifacts" / "latest"
SERVER_URL = "http://localhost:8000"

REQUIRED_ENV = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "REPLICATE_API_TOKEN",
    "XAI_API_KEY",
)


@dataclass
class StepResult:
    name: str
    command: list[str]
    status: str
    returncode: int | None
    duration_seconds: float
    stdout_tail: str = ""
    stderr_tail: str = ""
    skipped_reason: str | None = None


@dataclass
class HarnessReport:
    started_at: str
    status: str = "passed"
    steps: list[StepResult] = field(default_factory=list)

    def add(self, result: StepResult) -> None:
        self.steps.append(result)
        if result.status == "failed":
            self.status = "failed"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tail(text: str, *, max_chars: int = 6000) -> str:
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


def run_step(
    report: HarnessReport,
    name: str,
    command: Sequence[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
) -> StepResult:
    started = time.monotonic()
    print(f"[test-harness] {name}: {' '.join(command)}", flush=True)
    completed = subprocess.run(
        list(command),
        cwd=cwd,
        env={**os.environ, **(env or {})},
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    duration = time.monotonic() - started
    status = "passed" if completed.returncode == 0 else "failed"
    result = StepResult(
        name=name,
        command=list(command),
        status=status,
        returncode=completed.returncode,
        duration_seconds=round(duration, 3),
        stdout_tail=tail(completed.stdout),
        stderr_tail=tail(completed.stderr),
    )
    report.add(result)
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        write_report(report)
        raise SystemExit(completed.returncode)
    return result


def fail_step(report: HarnessReport, name: str, message: str) -> None:
    print(f"[test-harness] {name}: FAILED — {message}", flush=True)
    result = StepResult(
        name=name,
        command=[],
        status="failed",
        returncode=1,
        duration_seconds=0.0,
        stderr_tail=message,
    )
    report.add(result)
    write_report(report)
    raise SystemExit(1)


def write_report(report: HarnessReport) -> Path:
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    path = ARTIFACT_ROOT / "live.json"
    payload = {
        "lane": "live",
        "started_at": report.started_at,
        "finished_at": utc_now(),
        "status": report.status,
        "steps": [
            {
                "name": step.name,
                "command": step.command,
                "status": step.status,
                "returncode": step.returncode,
                "duration_seconds": step.duration_seconds,
                "stdout_tail": step.stdout_tail,
                "stderr_tail": step.stderr_tail,
                "skipped_reason": step.skipped_reason,
            }
            for step in report.steps
        ],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[test-harness] wrote {path.relative_to(REPO_ROOT)}", flush=True)
    return path


def python_executable() -> str:
    candidates = (
        REPO_ROOT / "venv" / "bin" / "python",
        REPO_ROOT / "venv" / "Scripts" / "python.exe",
        REPO_ROOT / ".venv" / "bin" / "python",
        REPO_ROOT / ".venv" / "Scripts" / "python.exe",
    )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return sys.executable


def check_env(report: HarnessReport) -> None:
    missing = [name for name in REQUIRED_ENV if not os.getenv(name)]
    if missing:
        fail_step(report, "env validation", f"missing required variables: {', '.join(missing)}")
    run_step(report, "env validation", ["echo", "all required environment variables present"])


def check_server(report: HarnessReport) -> None:
    try:
        response = httpx.get(f"{SERVER_URL}/docs", timeout=5)
        if response.status_code != 200:
            fail_step(report, "server health", f"{SERVER_URL}/docs returned {response.status_code}")
    except Exception as exc:
        fail_step(report, "server health", f"cannot reach {SERVER_URL}: {exc}")
    run_step(report, "server health", ["echo", f"server reachable at {SERVER_URL}"])


def run_live_smoke(report: HarnessReport) -> None:
    run_step(
        report,
        "live pipeline smoke",
        [python_executable(), "-m", "pytest", "tests/test_pipeline_smoke_e2e.py", "-q"],
        env=local_runtime_env(),
    )


def local_runtime_env() -> dict[str, str]:
    data_dir = REPO_ROOT / ".test-artifacts" / "runtime"
    for child in ("projects", "logs", "tmp"):
        (data_dir / child).mkdir(parents=True, exist_ok=True)
    return {
        "SCREENWIRE_PROJECTS_ROOT": str(data_dir / "projects"),
        "SCREENWIRE_LOG_DIR": str(data_dir / "logs"),
        "TMPDIR": str(data_dir / "tmp"),
        "TMP": str(data_dir / "tmp"),
        "TEMP": str(data_dir / "tmp"),
    }


def main() -> int:
    report = HarnessReport(started_at=utc_now())
    check_env(report)
    check_server(report)
    run_live_smoke(report)
    write_report(report)
    return 0 if report.status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
