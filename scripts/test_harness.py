#!/usr/bin/env python3
"""Single live-operation test harness for Morpheus Wire.

Requires a running gateway/sidecar stack, real Supabase credentials, and a real
Supabase Auth test account. This harness intentionally has no mock-auth,
hermetic, fixture-reuse, local-only, or no-Supabase mode.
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
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = REPO_ROOT / ".test-artifacts" / "latest"
GATEWAY_URL = (os.getenv("MORPHEUS_TEST_GATEWAY_URL") or "http://127.0.0.1:3000").rstrip("/")
SIDECAR_URL = (os.getenv("MORPHEUS_TEST_SIDECAR_URL") or "http://127.0.0.1:8000").rstrip("/")
PROBE_OUT_DIR = REPO_ROOT / ".test-artifacts" / "live_pipeline_probe"

REQUIRED_ENV = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "TEST_ACCOUNT_USER",
    "TEST_USER_PASSWORD",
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


def load_env_files() -> None:
    load_dotenv(REPO_ROOT / ".env")
    load_dotenv(REPO_ROOT / ".env.local", override=True)
    aliases = {
        "SUPABASE_URL": ("MORPHEUSWIRE_SUPABASE_URL", "VITE_SUPABASE_URL"),
        "SUPABASE_ANON_KEY": ("MORPHEUSWIRE_SUPABASE_ANON_KEY", "VITE_SUPABASE_ANON_KEY"),
        "SUPABASE_SERVICE_ROLE_KEY": ("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY",),
        "TEST_ACCOUNT_USER": ("MORPHEUSWIRE_DEV_USER_EMAIL", "TEST_USER_EMAIL"),
        "TEST_USER_PASSWORD": ("MORPHEUSWIRE_DEV_USER_PASSWORD", "TEST_ACCOUNT_PASSWORD"),
    }
    for canonical, fallbacks in aliases.items():
        if os.getenv(canonical):
            continue
        for fallback in fallbacks:
            if os.getenv(fallback):
                os.environ[canonical] = str(os.environ[fallback])
                break


def check_env(report: HarnessReport) -> None:
    missing = [name for name in REQUIRED_ENV if not os.getenv(name)]
    if missing:
        fail_step(report, "env validation", f"missing required variables: {', '.join(missing)}")
    run_step(report, "env validation", ["echo", "all required environment variables present"])


def check_gateway_auth(report: HarnessReport) -> None:
    try:
        ready = httpx.get(f"{GATEWAY_URL}/readyz", timeout=10)
        if ready.status_code != 200:
            fail_step(report, "gateway readiness", f"{GATEWAY_URL}/readyz returned {ready.status_code}: {ready.text[:500]}")
        ready_payload = ready.json()
        if ready_payload.get("supabaseStatus") != "ok":
            fail_step(report, "gateway readiness", f"Supabase readiness is {ready_payload.get('supabaseStatus')!r}")

        config = httpx.get(f"{GATEWAY_URL}/auth/config", timeout=10)
        if config.status_code != 200:
            fail_step(report, "gateway auth config", f"{GATEWAY_URL}/auth/config returned {config.status_code}: {config.text[:500]}")
        config_payload = config.json()
        if not config_payload.get("authEnabled"):
            fail_step(report, "gateway auth config", "authEnabled is false")
        if not config_payload.get("supabaseUrl") or not config_payload.get("supabaseAnonKey"):
            fail_step(report, "gateway auth config", "Supabase URL or anon key missing from gateway auth config")

        auth = httpx.post(
            f"{os.environ['SUPABASE_URL'].rstrip('/')}/auth/v1/token?grant_type=password",
            headers={"apikey": os.environ["SUPABASE_ANON_KEY"], "Content-Type": "application/json"},
            json={"email": os.environ["TEST_ACCOUNT_USER"], "password": os.environ["TEST_USER_PASSWORD"]},
            timeout=30,
        )
        if auth.status_code >= 400:
            fail_step(report, "supabase auth sign-in", f"Supabase sign-in returned {auth.status_code}: {auth.text[:500]}")
        access_token = str(auth.json().get("access_token") or "")
        if not access_token:
            fail_step(report, "supabase auth sign-in", "Supabase sign-in returned no access token")

        bootstrap = httpx.get(
            f"{GATEWAY_URL}/auth/bootstrap",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        if bootstrap.status_code != 200:
            fail_step(report, "gateway auth bootstrap", f"{GATEWAY_URL}/auth/bootstrap returned {bootstrap.status_code}: {bootstrap.text[:500]}")
        bootstrap_payload = bootstrap.json()
        if not bootstrap_payload.get("authenticated"):
            fail_step(report, "gateway auth bootstrap", "gateway did not authenticate the Supabase session")
        if not (bootstrap_payload.get("viewer") or {}).get("allowed"):
            fail_step(report, "gateway auth bootstrap", "authenticated test user is not allowed by access grants")
    except Exception as exc:
        fail_step(report, "gateway/Supabase auth", f"live auth preflight failed: {exc}")
    run_step(report, "gateway/Supabase auth", ["echo", f"gateway auth and Supabase ready at {GATEWAY_URL}"])


def run_live_probe(report: HarnessReport) -> None:
    run_step(
        report,
        "Supabase-fed live pipeline probe",
        [
            python_executable(),
            "scripts/live_pipeline_probe.py",
            "--gateway-url",
            GATEWAY_URL,
            "--sidecar-url",
            SIDECAR_URL,
            "--out-dir",
            str(PROBE_OUT_DIR),
            "--redis-absent-degradation",
        ],
    )


def main() -> int:
    load_env_files()
    report = HarnessReport(started_at=utc_now())
    check_env(report)
    check_gateway_auth(report)
    run_live_probe(report)
    write_report(report)
    return 0 if report.status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
