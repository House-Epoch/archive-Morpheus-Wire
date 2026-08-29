#!/usr/bin/env python3
"""Requeue failed jobs on thrivingnik@gmail.com projects only.

Usage:
    python scripts/retry_proof_jobs.py --dry-run
    python scripts/retry_proof_jobs.py --project-id tester_... --job-key frame_generation
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.inventory_story_sources import _credentials, _headers, _load_dotenv  # noqa: E402

PROOF_OWNER_EMAIL = "thrivingnik@gmail.com"
DROP_PAYLOAD_KEYS = (
    "dead_lettered",
    "dead_lettered_at",
    "dead_lettered_by",
    "failure_cause",
    "circuit_breaker",
    "dispatch_revision",
    "dispatchRevision",
    "required_worker_revision",
    "stale_worker_revision",
    "cancelRequested",
    "cancelled_at",
    "stuckRecoveryCount",
    "stuckRecoveryLimit",
    "stuck_recovery_count",
    "stuck_recovery_limit",
    "stuck_recovery_exhausted",
    "stuck_requeued_at",
    "stuck_requeued_by",
    "stuck_requeue_reason",
    "stuck_idle_seconds",
    "stuck_threshold_seconds",
    "stuck_signature",
    "rehydrate_hint",
    "semanticWatchdog",
)


def _job(client: httpx.Client, url: str, headers: dict[str, str], project_id: str, job_key: str) -> dict[str, Any] | None:
    response = client.get(
        f"{url}/rest/v1/morpheuswire_pipeline_jobs",
        headers=headers,
        params={
            "select": "*",
            "project_id": f"eq.{project_id}",
            "job_key": f"eq.{job_key}",
            "limit": "1",
        },
        timeout=30.0,
    )
    response.raise_for_status()
    rows = response.json() or []
    return rows[0] if rows else None


def _owner_ok(client: httpx.Client, url: str, headers: dict[str, str], project_id: str) -> str:
    response = client.get(
        f"{url}/rest/v1/user_projects",
        headers=headers,
        params={"select": "id,name,owner_email", "id": f"eq.{project_id}", "limit": "1"},
        timeout=30.0,
    )
    response.raise_for_status()
    rows = response.json() or []
    if not rows:
        raise SystemExit(f"project {project_id} not found")
    email = str(rows[0].get("owner_email") or "").strip().lower()
    if email != PROOF_OWNER_EMAIL:
        raise SystemExit(f"refusing {project_id}: owner is {email or 'unknown'}, not {PROOF_OWNER_EMAIL}")
    return str(rows[0].get("name") or project_id)


def retry_job(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    *,
    project_id: str,
    job_key: str,
    dry_run: bool,
) -> dict[str, Any]:
    name = _owner_ok(client, url, headers, project_id)
    row = _job(client, url, headers, project_id, job_key)
    if row is None:
        return {"id": project_id, "job": job_key, "action": "missing"}
    payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
    for key in DROP_PAYLOAD_KEYS:
        payload.pop(key, None)
    payload["retried_by"] = "retry_proof_jobs"
    body = {
        "status": "queued",
        "progress": 0,
        "message": "Requeued from proof-bed retry",
        "cancel_requested": False,
        "attempt_count": 0,
        "next_eligible_at": None,
        "started_at": None,
        "completed_at": None,
        "claimed_by": None,
        "payload": payload,
    }
    result = {
        "id": project_id,
        "name": name,
        "job": job_key,
        "was": row.get("status"),
        "message": str(row.get("message") or "")[:160],
        "action": "queued",
    }
    if dry_run:
        result["action"] = "dry-run"
        return result
    patch_headers = dict(headers)
    patch_headers["Prefer"] = "return=representation"
    response = client.patch(
        f"{url}/rest/v1/morpheuswire_pipeline_jobs?project_id=eq.{quote(project_id, safe='')}&job_key=eq.{quote(job_key, safe='')}",
        headers=patch_headers,
        json=body,
        timeout=30.0,
    )
    response.raise_for_status()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", action="append", dest="project_ids", default=[])
    parser.add_argument("--job-key", action="append", dest="job_keys", default=[])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    targets = list(zip(args.project_ids, args.job_keys)) if args.project_ids and args.job_keys else [
        ("tester_1786406147605_01kzq1n5gngkqtb8jfhmnvpfbq", "frame_generation"),
        ("short_story_test_1786387488397_01kzpfvqmdk8vndfnmr5ypxa2r", "script_generation"),
        ("short_story_test_1786387488397_01kzpfvqmdk8vndfnmr5ypxa2r", "reference_build"),
    ]
    _load_dotenv()
    url, key = _credentials()
    headers = _headers(key)
    with httpx.Client() as client:
        for project_id, job_key in targets:
            print(json.dumps(retry_job(client, url, headers, project_id=project_id, job_key=job_key, dry_run=args.dry_run)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
