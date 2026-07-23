"""Explicitly opted-in, hard-capped live provider + Supabase canary.

This script never loads dotenv files. Provision exactly one project env block
in the parent process, then pass an already-authored graph-v5 project.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the capped Morpheus Wire live media canary")
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--actor-id", default=os.getenv("MORPHEUSWIRE_CANARY_ACTOR_ID", ""))
    parser.add_argument("--max-usd", type=float, default=10.0)
    parser.add_argument(
        "--stages",
        nargs="+",
        choices=("references", "frames", "clips", "pages", "export"),
        default=("frames", "clips", "export"),
    )
    parser.add_argument("--log-path", type=Path)
    return parser.parse_args()


def _require_keys(keys: list[str]) -> None:
    missing = [key for key in keys if not str(os.getenv(key) or "").strip()]
    if missing:
        raise RuntimeError("live canary is missing required environment keys: " + ", ".join(missing))


async def _persist_authorization(client: Any, record: dict[str, Any]) -> None:
    from pipeline.ensemble.spend import authorization_database_row

    await client.upsert_rows(
        "morpheuswire_media_spend_authorizations",
        authorization_database_row(record),
        on_conflict="project_id,stage,plan_hash",
    )


async def _emit_canary_event(client: Any, project_id: str, summary: dict[str, Any]) -> None:
    await client.append_pipeline_event(
        project_id=project_id,
        event="live_media_canary_completed",
        level="info",
        details={
            "reserved_usd": summary["reservedUsd"],
            "cap_usd": summary["capUsd"],
            "stages": summary["stages"],
            "completed_at": summary["completedAt"],
        },
    )
    await client._flush_event_buffer()


def main() -> int:
    args = _args()
    if not 0 < args.max_usd <= 10:
        raise SystemExit("--max-usd must be greater than zero and no more than the $10 hard ceiling")
    try:
        uuid.UUID(str(args.actor_id))
    except (ValueError, AttributeError):
        raise SystemExit("--actor-id must be the UUID of the authenticated canary approver") from None

    paid = [stage for stage in args.stages if stage != "export"]
    required = ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"]
    if any(stage in {"references", "frames", "pages"} for stage in paid):
        required.append("XAI_API_KEY")
    if "clips" in paid:
        required.append("REPLICATE_API_TOKEN")
    _require_keys(required)

    os.environ["MORPHEUSWIRE_CANARY_RUN"] = "1"
    os.environ["MORPHEUSWIRE_CANARY_MAX_USD"] = str(args.max_usd)
    os.environ["MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION"] = "1"
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

    from persistence.client import SupabaseSettings
    from persistence.runtime import SupabasePersistence
    from pipeline.ensemble.media_runtime import run_render_operation
    from pipeline.ensemble.runner import EnsemblePipeline
    from pipeline.ensemble.spend import authorize_spend_plan, build_spend_plan

    settings = SupabaseSettings.from_env()
    if settings is None:
        raise SystemExit("shared Supabase service credentials are required")
    persistence = SupabasePersistence(settings)
    pipeline = EnsemblePipeline(args.project_dir)
    graph = pipeline.load_existing()
    plans = {
        stage: build_spend_plan(graph, stage, project_dir=pipeline.project_dir)
        for stage in paid
    }
    reserved = round(sum(plan.estimated_max_usd for plan in plans.values()), 6)
    if reserved > args.max_usd:
        raise SystemExit(
            f"canary would reserve ${reserved:.2f}, exceeding the ${args.max_usd:.2f} hard ceiling"
        )

    run_key = f"live-canary-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    for stage, plan in plans.items():
        record = authorize_spend_plan(
            pipeline.project_dir,
            plan,
            actor_id=args.actor_id,
            max_usd=plan.estimated_max_usd,
            idempotency_key=f"{run_key}:{stage}",
        )
        asyncio.run(_persist_authorization(persistence, record))

    reports: list[dict[str, Any]] = []
    for stage in args.stages:
        report = run_render_operation(pipeline, stage)
        reports.append(report.to_dict())
        if not report.complete:
            raise RuntimeError(f"live canary stage {stage} was incomplete: {report.item_errors}")

    summary = {
        "schemaVersion": 1,
        "projectId": graph.project.project_id,
        "reservedUsd": reserved,
        "capUsd": args.max_usd,
        "stages": list(args.stages),
        "reports": reports,
        "completedAt": datetime.now(timezone.utc).isoformat(),
    }
    asyncio.run(_emit_canary_event(persistence, graph.project.project_id, summary))
    output = json.dumps(summary, indent=2) + "\n"
    if args.log_path:
        args.log_path.parent.mkdir(parents=True, exist_ok=True)
        args.log_path.write_text(output, encoding="utf-8")
    print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
