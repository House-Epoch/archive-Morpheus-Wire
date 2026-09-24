#!/usr/bin/env python3
"""Prove a deploy is usable before anyone calls it done.

Three checks, each mechanical, each with a stated budget, one exit code:

1. **Gateway latency.** ``/ready``, ``/version``, ``/auth/config`` and
   ``/auth/lookup`` answered N times each; the p95 must stay under the budget
   (default 1500 ms). These routes do no work, so a slow answer means the pod's
   event loop is blocked or starved, which is exactly what makes Studio say
   "We couldn't reach the sign-in service" and what times a workspace open out
   at 75 s (live 2026-09-02 and again 2026-09-04).
2. **Event-loop stalls.** ``railway logs --service web`` for the last N lines,
   counted by ``event_loop_stall`` and grouped by service and diagnosis; the
   ``web-gateway`` count must be zero and the top blocking frames are printed
   so the offender is named, not guessed.
3. **Live sign-in, workspace open and film executor.** The repo's own Playwright smoke
   (``apps/morpheus-studio/e2e/smoke.spec.ts``) run against the deployed URL
   with the test account from the environment (``TEST_ACCOUNT_USER`` and
   ``TEST_USER_PASSWORD`` or ``TEST_ACCOUNT_PASSWORD``, read from ``.env.local``
   when present). Credentials are handed to the Playwright process through its
   environment and never printed. This proves Supabase auth, the projects
   directory, one workspace open inside the Studio's own 75 s budget, and an
   authenticated film executor bootstrap using the operator test project.

Usage::

    python scripts/post_deploy_probe.py                      # all three
    python scripts/post_deploy_probe.py --skip-smoke         # no browser
    python scripts/post_deploy_probe.py --base https://... --lines 3000

Exit 0 only when every check passes. A JSON report is written to
``output/post_deploy_probe.json`` (secrets redacted by construction: nothing
secret is ever read into the report).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_BASE = "https://app.morpheuswire.io"
ROUTES = ("/ready", "/version", "/auth/config", "/auth/lookup?email=probe%40example.com")


def _timed_get(url: str, timeout: float = 30.0) -> tuple[int, float]:
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - our own gateway
            response.read()
            status = int(response.status)
    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        status = int(exc.code)
    except Exception:  # noqa: BLE001 - a dead gateway is a finding, not a crash
        status = 0
    return status, (time.perf_counter() - start) * 1000.0


def check_latency(base: str, samples: int, budget_ms: float) -> dict:
    rows = {}
    ok = True
    for route in ROUTES:
        timings = []
        statuses = Counter()
        for _ in range(samples):
            status, ms = _timed_get(base + route)
            statuses[status] += 1
            timings.append(ms)
        ordered = sorted(timings)
        p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
        row = {
            "statuses": dict(statuses),
            "p50_ms": round(statistics.median(timings)),
            "p95_ms": round(p95),
            "max_ms": round(max(timings)),
            "within_budget": p95 <= budget_ms and statuses.get(200, 0) == samples,
        }
        ok = ok and row["within_budget"]
        rows[route.split("?")[0]] = row
    return {"ok": ok, "budget_ms": budget_ms, "samples": samples, "routes": rows}


def check_stalls(lines: int, service: str, environment: str = "production") -> dict:
    try:
        result = subprocess.run(
            ["railway", "logs", "-n", str(lines), "--service", service, "--environment", environment],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            shell=os.name == "nt", timeout=180,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"railway logs unavailable: {type(exc).__name__}"}
    if result.returncode != 0 or not result.stdout.strip():
        return {"ok": False, "error": "railway logs failed or returned no evidence"}
    raw = result.stdout
    events = [line for line in raw.splitlines() if re.search(
        r'(?:event=|"event"\s*:\s*)"event_loop_stall"', line
    )]
    by_service = Counter()
    frames = Counter()
    for line in events:
        svc = re.search(r'"service"\s*:\s*"([^"]+)"', line)
        diag = re.search(r'"diagnosis"\s*:\s*"([^"]+)"', line)
        by_service[f"{svc.group(1) if svc else '?'}/{diag.group(1) if diag else '?'}"] += 1
        loop = re.search(r'"loop_frames":\[([^\]]*)\]', line)
        block = loop.group(1) if loop and loop.group(1) else ""
        if not block:
            thread = re.search(r'"frames":\[([^\]]*)\]', line)
            block = thread.group(1) if thread else ""
        for frame in re.findall(r'"([^"]+)"', block)[:1]:
            frames[frame] += 1
    gateway = sum(count for key, count in by_service.items() if key.startswith("web-gateway/"))
    return {
        "ok": gateway == 0 and not any(key.startswith("?/") for key in by_service),
        "environment": environment,
        "service": service,
        "lines_scanned": len(raw.splitlines()),
        "stall_events": len(events),
        "by_service_and_diagnosis": dict(by_service),
        "gateway_stalls": gateway,
        "top_blocking_frames": frames.most_common(5),
    }


def check_smoke(base: str) -> dict:
    env = dict(os.environ)
    try:
        from dotenv import dotenv_values

        values = dotenv_values(REPO / ".env.local")
    except Exception:  # noqa: BLE001 - dotenv is optional
        values = {}
    env.setdefault("TEST_ACCOUNT_USER", values.get("TEST_ACCOUNT_USER") or "")
    env.setdefault(
        "TEST_USER_PASSWORD",
        values.get("TEST_USER_PASSWORD") or values.get("TEST_ACCOUNT_PASSWORD") or "",
    )
    env["PLAYWRIGHT_BASE_URL"] = base
    env.setdefault("TEST_EXECUTOR_PROJECT_ID", values.get("TEST_EXECUTOR_PROJECT_ID") or env.get("TEST_WORKSPACE_PROJECT_ID") or values.get("TEST_WORKSPACE_PROJECT_ID") or "")
    env.pop("CI", None)
    if not env["TEST_ACCOUNT_USER"] or not env["TEST_USER_PASSWORD"]:
        return {"ok": False, "error": "no test account in the environment (TEST_ACCOUNT_USER / TEST_ACCOUNT_PASSWORD)"}
    if not env["TEST_EXECUTOR_PROJECT_ID"]:
        return {"ok": False, "error": "no owned film test project in the environment (TEST_EXECUTOR_PROJECT_ID)"}
    cmd = [
        "npx", "playwright", "test", "e2e/smoke.spec.ts",
        "--grep", "successful login|select existing project|agent chat panel|film executor is available",
        "--reporter=list", "--timeout", "120000",
    ]
    start = time.perf_counter()
    result = subprocess.run(cmd, cwd=REPO / "apps" / "morpheus-studio", env=env,
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", shell=os.name == "nt")
    output = (result.stdout or "") + (result.stderr or "")
    passed = re.search(r"(\d+) passed", output)
    failed = re.search(r"(\d+) failed", output)
    return {
        "ok": result.returncode == 0 and passed is not None and int(passed.group(1)) == 4 and failed is None,
        "seconds": round(time.perf_counter() - start, 1),
        "passed": int(passed.group(1)) if passed else 0,
        "failed": int(failed.group(1)) if failed else 0,
        "tail": [line for line in output.splitlines() if re.search(r"ok \d|✘|failed|Error|Timeout", line)][-12:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=os.environ.get("POST_DEPLOY_BASE_URL", DEFAULT_BASE))
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--budget-ms", type=float, default=1500.0)
    parser.add_argument("--lines", type=int, default=2000, help="railway log lines to scan")
    parser.add_argument("--service", default="web")
    parser.add_argument("--environment", default="production", help="Railway environment for matching deployment logs; never inherit a dev link")
    parser.add_argument("--skip-stalls", action="store_true")
    parser.add_argument("--skip-smoke", action="store_true")
    args = parser.parse_args()

    report = {"base": args.base, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    report["latency"] = check_latency(args.base, args.samples, args.budget_ms)
    print(json.dumps({"latency": report["latency"]}, indent=1), flush=True)
    if not args.skip_stalls:
        report["stalls"] = check_stalls(args.lines, args.service, args.environment)
        print(json.dumps({"stalls": report["stalls"]}, indent=1), flush=True)
    if not args.skip_smoke:
        report["smoke"] = check_smoke(args.base)
        print(json.dumps({"smoke": report["smoke"]}, indent=1), flush=True)

    checks = [section["ok"] for key, section in report.items() if isinstance(section, dict) and "ok" in section]
    report["ok"] = all(checks)
    out = REPO / "output" / "post_deploy_probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("POST-DEPLOY PROBE:", "PASS" if report["ok"] else "FAIL", "->", out)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
