#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
STUDIO_DIR = REPO_ROOT / "apps" / "morpheus-studio"
ARTIFACT_ROOT = REPO_ROOT / ".test-artifacts" / "latest"


@dataclass
class StepResult:
    name: str
    command: list[str]
    cwd: str
    status: str
    returncode: int | None
    duration_seconds: float
    stdout_tail: str = ""
    stderr_tail: str = ""
    skipped_reason: str | None = None


@dataclass
class HarnessReport:
    lane: str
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
    allow_failure: bool = False,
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
        cwd=str(cwd),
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
    if completed.returncode != 0 and not allow_failure:
        write_report(report)
        raise SystemExit(completed.returncode)
    return result


def skip_step(report: HarnessReport, name: str, reason: str) -> None:
    print(f"[test-harness] {name}: skipped — {reason}", flush=True)
    report.add(
        StepResult(
            name=name,
            command=[],
            cwd=str(REPO_ROOT),
            status="skipped",
            returncode=None,
            duration_seconds=0.0,
            skipped_reason=reason,
        )
    )


def pass_step(report: HarnessReport, name: str, reason: str) -> None:
    print(f"[test-harness] {name}: {reason}", flush=True)
    report.add(
        StepResult(
            name=name,
            command=[],
            cwd=str(REPO_ROOT),
            status="passed",
            returncode=0,
            duration_seconds=0.0,
            stdout_tail=reason,
        )
    )


def write_report(report: HarnessReport) -> Path:
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    path = ARTIFACT_ROOT / f"{report.lane}.json"
    payload = {
        "lane": report.lane,
        "started_at": report.started_at,
        "finished_at": utc_now(),
        "status": report.status,
        "steps": [
            {
                "name": step.name,
                "command": step.command,
                "cwd": step.cwd,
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


def architecture_report_command() -> list[str]:
    if os.name == "nt":
        return ["cmd", "/c", r"docs\Architecture\run_architecture_reports.bat"]
    return ["bash", "docs/Architecture/run_architecture_reports.sh"]


def unit_lane(report: HarnessReport) -> None:
    run_step(
        report,
        "python unit suite",
        [python_executable(), "-m", "pytest", "tests/", "-q"],
        env=local_runtime_env(),
    )


def frontend_lane(report: HarnessReport) -> None:
    run_step(report, "studio lint", ["npx", "eslint", "."], cwd=STUDIO_DIR)
    run_step(report, "studio typecheck", ["npx", "tsc", "-b"], cwd=STUDIO_DIR)
    run_step(report, "studio build", ["npm", "run", "build:web"], cwd=STUDIO_DIR)
    run_step(report, "studio deterministic playwright", ["npx", "playwright", "test", "e2e/harness"], cwd=STUDIO_DIR)


def architecture_lane(report: HarnessReport) -> None:
    run_step(report, "architecture report refresh", architecture_report_command())
    run_step(
        report,
        "architecture report tests",
        [python_executable(), "-m", "pytest", "tests/test_architecture_reports.py", "-q"],
    )


def deploy_parity_lane(report: HarnessReport, *, allow_live: bool) -> None:
    run_step(report, "studio production build", ["npm", "run", "build:web"], cwd=STUDIO_DIR)
    if shutil.which("bash"):
        run_step(report, "local-dev sidecar dry check", ["bash", "-n", "bin/local-dev.sh"])
    else:
        skip_step(report, "local-dev sidecar dry check", "bash executable not found")

    missing = [name for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY") if not os.getenv(name)]
    if missing:
        skip_step(report, "supabase env validation", f"missing {', '.join(missing)}")
    else:
        pass_step(report, "supabase env validation", "environment variables present")

    if allow_live:
        run_step(
            report,
            "live pipeline smoke",
            [python_executable(), "-m", "pytest", "tests/test_pipeline_smoke_e2e.py", "-q"],
            env={"SCREENWIRE_LIVE_SMOKE": "1"},
        )
    else:
        skip_step(report, "live pipeline smoke", "pass --allow-live to spend external API calls")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Morpheus Wire test harness lanes.")
    parser.add_argument(
        "--lane",
        choices=("unit", "frontend", "architecture", "deploy-parity", "all"),
        default="all",
    )
    parser.add_argument(
        "--allow-live",
        action="store_true",
        help="Allow live deploy-parity smoke checks that may call external services.",
    )
    parser.add_argument(
        "--install-pre-commit",
        action="store_true",
        help="Install repo pre-commit hooks before running lanes.",
    )
    return parser.parse_args()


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
    args = parse_args()
    report = HarnessReport(lane=args.lane, started_at=utc_now())

    if args.install_pre_commit:
        if shutil.which("pre-commit"):
            run_step(report, "pre-commit install", ["pre-commit", "install"])
        else:
            skip_step(report, "pre-commit install", "pre-commit executable not found")

    if args.lane in {"unit", "all"}:
        unit_lane(report)
    if args.lane in {"frontend", "all"}:
        frontend_lane(report)
    if args.lane in {"architecture", "all"}:
        architecture_lane(report)
    if args.lane == "deploy-parity":
        deploy_parity_lane(report, allow_live=args.allow_live)

    write_report(report)
    return 0 if report.status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
