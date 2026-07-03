"""Backfill missing Replicate prediction rows into morpheuswire_token_usage.

Why this exists
---------------
Cost tracking is fire-and-forget at generation time (handlers/base.py:
_track_replicate_cost). Whenever the worker crashed, the loop closed
mid-flight, the network blipped, or Phase 0/Phase 5 partially failed
mid-bake, a Replicate prediction succeeded on Replicate's side but
no row landed in morpheuswire_token_usage. The Admin Console Usage hub
under-reports spend, and operators have no audit trail for
mysteriously-completed predictions.

This script paginates GET /v1/predictions, pulls every succeeded
prediction since `--since`, looks for an existing row in
morpheuswire_token_usage where metadata->>'prediction_id' matches, and
upserts the missing ones with a `metadata.backfill_source =
'replicate_history'` marker so operators can distinguish backfilled
rows from live ones.

Usage
-----
    REPLICATE_API_TOKEN=<token> \
    MORPHEUSWIRE_SUPABASE_URL=<url> \
    MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY=<key> \
    python3 scripts/backfill_replicate_history.py --since 2026-04-01T00:00:00Z

The script prints a per-page progress line and a final summary
(scanned, inserted, already_recorded). Safe to re-run — duplicates
land on the same prediction_id and the existing-row check skips them.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from typing import Any
from urllib.parse import quote

import httpx

# Allow importing the module's pricing without dragging the whole
# Supabase tracker (which would try to spin up its async writer).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.usage_tracking import estimate_per_call_cost  # noqa: E402

LOGGER = logging.getLogger("backfill_replicate_history")

REPLICATE_BASE = "https://api.replicate.com/v1"
USAGE_TABLE = "morpheuswire_token_usage"


def _model_key_from_prediction(pred: dict[str, Any]) -> str:
    """Replicate hands us either `model: "owner/name"` or a `version:
    "<sha>"` only. Prefer the human-readable model slug; fall back to
    the version's `model` field embedded in `urls.cancel` as a last
    resort. Returns the slug used for FALLBACK_PRICING lookup.
    """
    direct = str(pred.get("model") or "").strip()
    if direct:
        return direct
    # version-only predictions have a `version` SHA but no model slug
    # in the response. We can't price these without an extra
    # `/v1/models/{owner}/{name}/versions/{sha}` lookup, so leave the
    # slug empty and let the cost fall through to 0.0.
    return ""


def _request_kind_for_model(model: str) -> str:
    """Mirror handlers/base.py default — image unless the model name
    contains `video`. Backfill rows only need this to keep the metric
    rollup buckets right; the precise value is best-effort."""
    if "video" in model.lower():
        return "video"
    return "image"


def _fetch_succeeded_predictions(
    *,
    api_token: str,
    since: str | None,
    page_limit: int,
) -> list[dict[str, Any]]:
    """Yield succeeded predictions from /v1/predictions, paginating
    via the cursor in `next`. Stops when we cross `since` or run out
    of pages or hit page_limit, whichever comes first."""
    headers = {"Authorization": f"Token {api_token}"}
    url = f"{REPLICATE_BASE}/predictions"
    seen: list[dict[str, Any]] = []
    pages = 0
    with httpx.Client(timeout=30.0) as client:
        while url and pages < page_limit:
            response = client.get(url, headers=headers)
            if response.status_code == 401:
                raise SystemExit("Replicate API rejected the token (401)")
            response.raise_for_status()
            data = response.json()
            results = data.get("results") or []
            if not results:
                break
            for pred in results:
                if str(pred.get("status") or "") != "succeeded":
                    continue
                if since and str(pred.get("created_at") or "") < since:
                    # Replicate returns newest-first; once we hit a
                    # row older than --since we're done.
                    return seen
                seen.append(pred)
            url = data.get("next") or None
            pages += 1
            LOGGER.info(
                "fetched_page page=%d running_count=%d cursor=%s",
                pages,
                len(seen),
                "set" if url else "exhausted",
            )
            time.sleep(0.2)  # polite to Replicate's edge
    return seen


def _existing_prediction_ids(
    *,
    supabase_url: str,
    service_role_key: str,
    candidates: list[str],
) -> set[str]:
    """Look up which prediction_ids already have a row in morpheuswire_
    token_usage. Returns the subset of `candidates` that exist. Does
    one round-trip per ~50 ids using the PostgREST `in.()` filter so
    we don't fan out to N requests for huge backfills."""
    if not candidates:
        return set()
    found: set[str] = set()
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
    }
    with httpx.Client(timeout=15.0) as client:
        # Page through candidates 50 at a time.
        for i in range(0, len(candidates), 50):
            batch = candidates[i : i + 50]
            # PostgREST jsonb filter: metadata->>prediction_id=in.(a,b,c)
            quoted = ",".join(quote(pid) for pid in batch)
            url = (
                f"{supabase_url}/rest/v1/{USAGE_TABLE}"
                f"?select=metadata"
                f"&metadata->>prediction_id=in.({quoted})"
            )
            response = client.get(url, headers=headers)
            response.raise_for_status()
            for row in response.json() or []:
                pid = (row.get("metadata") or {}).get("prediction_id")
                if pid:
                    found.add(str(pid))
    return found


def _insert_backfill_row(
    *,
    supabase_url: str,
    service_role_key: str,
    prediction: dict[str, Any],
) -> bool:
    """Insert a single backfilled row. Returns True on insert, False
    on a conflict / duplicate / unknown failure (logged)."""
    model = _model_key_from_prediction(prediction)
    request_kind = _request_kind_for_model(model)
    cost = estimate_per_call_cost(provider="replicate", model=model)

    metadata: dict[str, Any] = {
        "prediction_id": str(prediction.get("id") or ""),
        "status": str(prediction.get("status") or ""),
        "handler": "backfill",
        "backfill_source": "replicate_history",
        "replicate_created_at": str(prediction.get("created_at") or ""),
        "replicate_completed_at": str(prediction.get("completed_at") or ""),
    }

    payload: dict[str, Any] = {
        "provider": "replicate",
        "model": model,
        "request_kind": request_kind,
        "per_call_cost_usd": cost,
        "estimated_cost_usd": cost,
        "metadata": metadata,
        # Project / team / user are unknown without context — leave NULL.
        # The Admin Console rollups exclude unattributed rows from
        # per-team totals but include them in provider-wide totals,
        # which is the right behavior for a "the spend happened, we
        # just can't attribute it" backfill.
    }

    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    with httpx.Client(timeout=15.0) as client:
        response = client.post(
            f"{supabase_url}/rest/v1/{USAGE_TABLE}",
            headers=headers,
            content=json.dumps(payload),
        )
    if response.status_code in (200, 201):
        return True
    LOGGER.warning(
        "insert_failed status=%s body=%s prediction_id=%s",
        response.status_code,
        (response.text or "")[:200],
        metadata["prediction_id"],
    )
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--since",
        default=None,
        help="ISO-8601 timestamp; only backfill predictions newer than this.",
    )
    parser.add_argument(
        "--page-limit",
        type=int,
        default=20,
        help="Max Replicate API pages to fetch (each page = 100 rows).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and report counts, but do not write to Supabase.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    api_token = os.getenv("REPLICATE_API_TOKEN") or ""
    supabase_url = os.getenv("MORPHEUSWIRE_SUPABASE_URL") or os.getenv("SUPABASE_URL") or ""
    service_role_key = (
        os.getenv("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    )
    missing = [
        name
        for name, value in (
            ("REPLICATE_API_TOKEN", api_token),
            ("MORPHEUSWIRE_SUPABASE_URL", supabase_url),
            ("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY", service_role_key),
        )
        if not value
    ]
    if missing:
        raise SystemExit(f"Missing env: {', '.join(missing)}")

    LOGGER.info("scan_started since=%s page_limit=%s", args.since, args.page_limit)
    succeeded = _fetch_succeeded_predictions(
        api_token=api_token,
        since=args.since,
        page_limit=args.page_limit,
    )
    LOGGER.info("scan_complete succeeded_count=%d", len(succeeded))

    candidate_ids = [str(p.get("id")) for p in succeeded if p.get("id")]
    existing = _existing_prediction_ids(
        supabase_url=supabase_url,
        service_role_key=service_role_key,
        candidates=candidate_ids,
    )
    missing_predictions = [p for p in succeeded if str(p.get("id")) not in existing]
    LOGGER.info(
        "diff_complete already_recorded=%d missing=%d",
        len(existing),
        len(missing_predictions),
    )

    if args.dry_run:
        LOGGER.info("dry_run; skipping writes")
        return

    inserted = 0
    failed = 0
    for pred in missing_predictions:
        if _insert_backfill_row(
            supabase_url=supabase_url,
            service_role_key=service_role_key,
            prediction=pred,
        ):
            inserted += 1
        else:
            failed += 1

    LOGGER.info(
        "backfill_done scanned=%d already_recorded=%d inserted=%d failed=%d",
        len(succeeded),
        len(existing),
        inserted,
        failed,
    )


if __name__ == "__main__":
    main()
