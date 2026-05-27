"""Backfill Railway infrastructure usage into morpheuswire_infra_costs.

Why this exists
---------------
Migration 20260430000000_infra_cost_tracking.sql created the
morpheuswire_infra_costs table + a re-pricing trigger seeded with
2026-04-01 Railway rates, but no caller writes to it. The Team
Console Usage hub reports zero infrastructure spend even though
Railway's billing dashboard shows real $-per-day burn.

This script reads Railway's `usage(...)` GraphQL query for a
project + date range, groups results by SERVICE_ID + DEPLOYMENT_ID,
and upserts one row per (service, deployment, day) into
morpheuswire_infra_costs. The DB trigger `trg_morpheuswire_infra_costs_
compute` re-prices each row on insert against the time-versioned
rate card, so we only need to provide the raw measurements.

Token requirement
-----------------
Railway's `usage(...)` endpoint requires a *personal* API token
(account-level Bearer eyJ... key from
https://railway.app/account/tokens), NOT the project-scoped
deployment token used by Railway CLI. We've verified this:
project tokens get `Not Authorized` on `usage`, `me`, and most
other queries — only `deploymentLogs` works under that token.

Set RAILWAY_PERSONAL_API_TOKEN in env before running. The script
also accepts MORPHEUSWIRE_RAILWAY_TOKEN as a fallback for local
dev convenience, but expects the personal-key shape.

Usage
-----
    RAILWAY_PERSONAL_API_TOKEN=<token> \
    MORPHEUSWIRE_SUPABASE_URL=<url> \
    MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY=<key> \
    python3 scripts/backfill_railway_infra_costs.py \
        --project-id 20c05602-a62b-42ce-88a0-dddac63a07a2 \
        --since 2026-04-01T00:00:00Z \
        --until 2026-05-01T23:59:59Z

The DB trigger handles cost computation; this script only writes
the raw measurements + start/end timestamps.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections import defaultdict
from typing import Any

import httpx

LOGGER = logging.getLogger("backfill_railway_infra_costs")

RAILWAY_GRAPHQL = "https://backboard.railway.com/graphql/v2"
INFRA_COSTS_TABLE = "morpheuswire_infra_costs"

# Measurements requested in the `usage(...)` query. Maps to the
# columns of morpheuswire_infra_costs:
#   CPU_USAGE       -> vcpu_minutes (after × 60 conversion)
#   MEMORY_USAGE_GB -> memory_gb_minutes
#   NETWORK_TX_GB   -> network_egress_gb
# Disk and ephemeral disk are intentionally omitted (the Railway
# billing dashboard ignores them for $ rollup; only used for alerts).
USAGE_QUERY = """
query Usage($projectId: String!, $startDate: DateTime!, $endDate: DateTime!) {
  usage(
    measurements: [CPU_USAGE, MEMORY_USAGE_GB, NETWORK_TX_GB]
    projectId: $projectId
    startDate: $startDate
    endDate: $endDate
    groupBy: [SERVICE_ID, DEPLOYMENT_ID]
  ) {
    measurement
    value
    tags {
      projectId
      environmentId
      serviceId
      deploymentId
    }
  }
}
""".strip()


def _railway_query(*, token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = {"query": query, "variables": variables}
    with httpx.Client(timeout=30.0) as client:
        response = client.post(RAILWAY_GRAPHQL, headers=headers, content=json.dumps(body))
    if response.status_code != 200:
        raise SystemExit(
            f"Railway GraphQL HTTP {response.status_code}: {response.text[:500]}"
        )
    payload = response.json()
    if "errors" in payload and payload["errors"]:
        message = "; ".join(err.get("message", "?") for err in payload["errors"])
        raise SystemExit(f"Railway GraphQL error: {message}")
    return payload.get("data") or {}


def _aggregate(usage_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group raw rows by (service_id, deployment_id) and pivot
    measurements into a per-row payload.

    The Railway endpoint returns one row per (measurement, tag-tuple)
    so we have N rows per deployment. We collapse them into one
    payload per deployment with keys vcpu_minutes / memory_gb_minutes /
    network_egress_gb, ready for upsert.
    """
    grouped: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "vcpu_minutes": 0.0,
            "memory_gb_minutes": 0.0,
            "network_egress_gb": 0.0,
        }
    )
    for row in usage_rows:
        tags = row.get("tags") or {}
        key = (
            str(tags.get("projectId") or ""),
            str(tags.get("serviceId") or ""),
            str(tags.get("deploymentId") or ""),
        )
        m = str(row.get("measurement") or "")
        v = float(row.get("value") or 0.0)
        bucket = grouped[key]
        bucket["project_id"] = tags.get("projectId")
        bucket["service_id"] = tags.get("serviceId")
        bucket["deployment_id"] = tags.get("deploymentId")
        bucket["environment_id"] = tags.get("environmentId")
        if m == "CPU_USAGE":
            # Railway reports CPU as fractional cores × seconds; the
            # rate card is per vCPU-minute, so /60 to convert.
            bucket["vcpu_minutes"] += v / 60.0
        elif m == "MEMORY_USAGE_GB":
            # GB-seconds → GB-minutes
            bucket["memory_gb_minutes"] += v / 60.0
        elif m == "NETWORK_TX_GB":
            bucket["network_egress_gb"] += v
    return [b for b in grouped.values() if b.get("deployment_id")]


def _upsert_rows(
    *,
    supabase_url: str,
    service_role_key: str,
    rows: list[dict[str, Any]],
    started_at: str,
    ended_at: str,
) -> tuple[int, int]:
    """Upsert rows into morpheuswire_infra_costs. Returns (inserted, failed)."""
    if not rows:
        return 0, 0
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    payload = []
    for r in rows:
        payload.append(
            {
                "provider": "railway",
                "project_id": r.get("project_id"),
                "service_id": r.get("service_id"),
                "deployment_id": r.get("deployment_id"),
                "environment_id": r.get("environment_id"),
                "started_at": started_at,
                "ended_at": ended_at,
                "vcpu_minutes": round(r.get("vcpu_minutes") or 0.0, 4),
                "memory_gb_minutes": round(r.get("memory_gb_minutes") or 0.0, 4),
                "network_egress_gb": round(r.get("network_egress_gb") or 0.0, 4),
            }
        )
    inserted = 0
    failed = 0
    # Chunk to avoid one huge request.
    with httpx.Client(timeout=30.0) as client:
        for i in range(0, len(payload), 100):
            batch = payload[i : i + 100]
            response = client.post(
                f"{supabase_url}/rest/v1/{INFRA_COSTS_TABLE}",
                headers={
                    **headers,
                    # Conflict key matches the natural identity for a
                    # billing window: same deployment + same window
                    # boundaries. The migration must define a unique
                    # index on (provider, deployment_id, started_at,
                    # ended_at) for upsert to dedup correctly.
                    "Prefer": (
                        "resolution=merge-duplicates,return=minimal"
                    ),
                },
                content=json.dumps(batch),
            )
            if response.status_code in (200, 201, 204):
                inserted += len(batch)
            else:
                failed += len(batch)
                LOGGER.warning(
                    "upsert_failed status=%s body=%s",
                    response.status_code,
                    (response.text or "")[:200],
                )
    return inserted, failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-id",
        required=True,
        help="Railway project UUID (from `railway status --json`).",
    )
    parser.add_argument(
        "--since",
        required=True,
        help="ISO-8601 startDate, e.g. 2026-04-01T00:00:00Z",
    )
    parser.add_argument(
        "--until",
        required=True,
        help="ISO-8601 endDate, e.g. 2026-05-01T23:59:59Z",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch + aggregate, but do not write to Supabase.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    railway_token = (
        os.getenv("RAILWAY_PERSONAL_API_TOKEN")
        or os.getenv("MORPHEUSWIRE_RAILWAY_TOKEN")
        or ""
    )
    supabase_url = (
        os.getenv("MORPHEUSWIRE_SUPABASE_URL") or os.getenv("SUPABASE_URL") or ""
    )
    service_role_key = (
        os.getenv("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    )
    missing = [
        name
        for name, value in (
            ("RAILWAY_PERSONAL_API_TOKEN (or MORPHEUSWIRE_RAILWAY_TOKEN)", railway_token),
            ("MORPHEUSWIRE_SUPABASE_URL", supabase_url),
            ("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY", service_role_key),
        )
        if not value
    ]
    if missing:
        raise SystemExit(f"Missing env: {', '.join(missing)}")

    LOGGER.info(
        "fetch_started project=%s since=%s until=%s",
        args.project_id,
        args.since,
        args.until,
    )
    data = _railway_query(
        token=railway_token,
        query=USAGE_QUERY,
        variables={
            "projectId": args.project_id,
            "startDate": args.since,
            "endDate": args.until,
        },
    )
    raw_rows = data.get("usage") or []
    LOGGER.info("fetch_complete raw_rows=%d", len(raw_rows))

    aggregated = _aggregate(raw_rows)
    LOGGER.info(
        "aggregated grouped_rows=%d sample=%s",
        len(aggregated),
        json.dumps(aggregated[:1], indent=None) if aggregated else "<empty>",
    )

    if args.dry_run:
        LOGGER.info("dry_run; skipping writes")
        return

    inserted, failed = _upsert_rows(
        supabase_url=supabase_url,
        service_role_key=service_role_key,
        rows=aggregated,
        started_at=args.since,
        ended_at=args.until,
    )
    LOGGER.info("backfill_done inserted=%d failed=%d", inserted, failed)


if __name__ == "__main__":
    sys.exit(main() or 0)
