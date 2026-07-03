#!/usr/bin/env python3
"""Drive a REMOTE (Railway) pipeline run's approval gates by polling Supabase.

The live probe polls the LOCAL project manifest for phase status, which does
not exist when the deployed workers execute the run — so it times out after
phase 1 even though the remote job completed. This driver reuses the probe's
auth + HTTP plumbing but reads job status from morpheuswire_pipeline_jobs
(authoritative for remote runs) and approves gates in order.

Usage: python scripts/_railway_gate_driver.py --project-id <id> [--gateway-url <url>]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.live_pipeline_probe import (  # noqa: E402
    ContactLog,
    ProbeHTTP,
    approve_gate,
    auth_headers,
    load_probe_env,
    require_env,
    sign_in,
    supabase_get,
)

# (job_key that must complete, gate to approve next, phase label)
SEQUENCE = [
    ("skeleton_generation", "skeleton", "phase_1"),
    ("preproduction_build", "pre_assets", "phase_3"),
    ("reference_build", "references", "phase_4"),
    ("frame_generation", None, "phase_5"),
]


def job_status(http, env, project_id: str, job_key: str) -> tuple[str, str]:
    rows = supabase_get(
        http,
        base_url=env["SUPABASE_URL"],
        service_key=env["SUPABASE_SERVICE_ROLE_KEY"],
        table="morpheuswire_pipeline_jobs",
        params={
            "select": "job_key,status,message,worker_name,updated_at",
            "project_id": f"eq.{project_id}",
            "job_key": f"eq.{job_key}",
            "order": "created_at.desc",
            "limit": "1",
        },
        label=f"poll.{job_key}",
    )
    if not rows:
        return "absent", ""
    return str(rows[0].get("status") or "unknown"), str(rows[0].get("worker_name") or "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-id", required=True)
    ap.add_argument("--gateway-url", default="https://web-production-8fa2c.up.railway.app")
    ap.add_argument("--per-phase-timeout", type=int, default=1500)
    ap.add_argument("--poll-interval", type=float, default=20.0)
    args = ap.parse_args()

    load_probe_env(None)
    env = require_env(
        ["SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY",
         "TEST_ACCOUNT_USER", "TEST_USER_PASSWORD"]
    )
    contacts = ContactLog()
    http = ProbeHTTP(contacts)
    session = sign_in(http, env)
    token = str(session["access_token"])
    print(f"signed in; driving {args.project_id} on {args.gateway_url}", flush=True)

    results: dict[str, str] = {}
    for job_key, gate, phase in SEQUENCE:
        deadline = time.monotonic() + args.per_phase_timeout
        status, worker = "absent", ""
        while time.monotonic() < deadline:
            status, worker = job_status(http, env, args.project_id, job_key)
            print(f"[{phase}] {job_key}: {status} ({worker})", flush=True)
            if status in {"complete", "error", "dead_letter"}:
                break
            time.sleep(args.poll_interval)
        results[phase] = status
        if status != "complete":
            print(f"STOP: {job_key} ended as {status}", flush=True)
            break
        if gate:
            print(f"approving gate: {gate}", flush=True)
            approve_gate(
                http, gateway_url=args.gateway_url, project_id=args.project_id,
                token=token, gate=gate,
            )

    print("RESULTS: " + json.dumps(results), flush=True)
    return 0 if all(v == "complete" for v in results.values()) and len(results) == len(SEQUENCE) else 1


if __name__ == "__main__":
    raise SystemExit(main())
