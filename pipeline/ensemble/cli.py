"""CLI for the direct Morpheus Wire v0.2.1 graph-v5 pipeline."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv


APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Morpheus Wire v0.2.1 direct graph-v5 ensemble runner"
    )
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--from-phase", type=int, choices=range(0, 6), default=0)
    parser.add_argument("--through-phase", type=int, choices=range(0, 6), default=1)
    parser.add_argument("--model", default=os.getenv("MORPHEUSWIRE_GROK_MODEL", "grok-4.3"))
    parser.add_argument("--auto-approve", action="store_true")
    parser.add_argument("--approval-actor", default="")
    parser.add_argument(
        "--single-call-quality-check",
        action="store_true",
        help="Disable all recovery calls and fail on the first contract/downstream error",
    )
    parser.add_argument(
        "--approve-gate",
        choices=("outline", "entity", "references", "script", "timeline", "video"),
        help="Approve one existing checkpoint gate without running a phase",
    )
    parser.add_argument("--no-auto-curate", action="store_true")
    parser.add_argument("--multi-frame-r2v-verified", action="store_true")
    parser.add_argument("--confirm-media-spend", action="store_true")
    parser.add_argument(
        "--sync-ui-approvals",
        action="store_true",
        help="Mirror explicit Studio approval timestamps into graph-v5 gates before running",
    )
    parser.add_argument(
        "--render",
        choices=("references", "frames", "clips", "pages", "export", "restyle"),
        help="Execute a native media render against the existing graph-v5 instead of an authoring phase",
    )
    parser.add_argument(
        "--dirty-only",
        action="store_true",
        help="Scope the --render operation to graph-v5 DirtyRecords (opt-in; full render otherwise)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the requested pipeline work, then flush queued cost rows.

    Every Grok text call in the pipeline happens inside THIS process. The
    usage tracker queues cost rows onto an asyncio.Queue that only its drain
    task consumes, and nothing installs that drain task here -- each phase runs
    its own short-lived `asyncio.run`, so a drain started inside one dies with
    that loop. The result was that enqueuing succeeded, no consumer existed,
    and every xAI row was discarded at process exit: months of Replicate rows
    (written by the long-lived sidecar) with zero xai rows beside them, and an
    admin console reporting $0 while real credits were held.

    The flush is in a `finally` so a failing phase still reports the tokens it
    burned before it failed -- that spend is real whether or not the job
    succeeded.
    """
    try:
        return _run(parse_args(argv))
    finally:
        try:
            from core.usage_tracking import flush_usage_tracker_sync

            flushed = flush_usage_tracker_sync()
            if flushed:
                print(f"[usage] flushed {flushed} pending cost row(s)", flush=True)
        except Exception:  # noqa: BLE001 - cost data must never fail the run
            pass


def _run(args: argparse.Namespace) -> int:
    # The existing client normally collapses per-call aliases.  This explicit
    # opt-in is required for a model-pinned validation run such as grok-4.3.
    os.environ["MORPHEUSWIRE_GROK_MODEL"] = str(args.model)
    os.environ["MORPHEUSWIRE_HONOR_PER_CALL_MODEL"] = "1"
    if args.single_call_quality_check:
        os.environ["MORPHEUSWIRE_SINGLE_CALL_QC"] = "1"

    from pipeline.ensemble.runner import EnsemblePipeline

    pipeline = EnsemblePipeline(args.project_dir, model=args.model)
    if args.approve_gate:
        if not args.approval_actor.strip():
            raise SystemExit("--approve-gate requires --approval-actor")
        pipeline.load_existing()
        pipeline.approve_gate(args.approve_gate, args.approval_actor.strip())
        graph = pipeline.graph
        assert graph is not None
        print(
            json.dumps(
                {
                    "projectDir": str(pipeline.project_dir),
                    "approvedGate": args.approve_gate,
                    "graphHash": graph.content_hash,
                    "currentGate": graph.project.current_gate,
                },
                indent=2,
            ),
            flush=True,
        )
        return 0

    if args.render:
        from pipeline.ensemble.media_runtime import run_render_operation

        pipeline.load_existing()
        if args.sync_ui_approvals:
            pipeline.sync_ui_approvals(args.approval_actor.strip() or "studio-user")
        report = run_render_operation(
            pipeline,
            args.render,
            multi_frame_r2v_verified=args.multi_frame_r2v_verified,
            dirty_only=args.dirty_only,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), flush=True)
        # A required item failure is an operation failure even when sibling
        # items rendered successfully.  The worker must never mark a partial
        # media plan complete from a zero process exit.
        return 0 if report.complete else 1

    result = pipeline.run(
        from_phase=args.from_phase,
        through_phase=args.through_phase,
        auto_approve=args.auto_approve,
        approval_actor=args.approval_actor,
        auto_curate_timeline=not args.no_auto_curate,
        multi_frame_r2v_verified=args.multi_frame_r2v_verified,
        confirm_media_spend=args.confirm_media_spend,
        sync_ui_approvals=args.sync_ui_approvals,
    )
    print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
