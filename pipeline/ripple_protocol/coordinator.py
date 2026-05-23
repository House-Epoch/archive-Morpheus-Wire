"""Coordinator CLI for the Ripple Protocol — 5-round DAG.

Round schedule (Part D of the plan):
  R1: entity_rep
  R2: frame_position_rep, state_variant_rep, shot_composition (parallel)
  R3: cast_continuity
  R4: entity_rep (revision pass)
  R5: rational_logic (read-only judge)

Between rounds the aggregator synthesizes sensitivities into the next θ.

Usage:
    python -m pipeline.ripple_protocol.coordinator \\
        --rounds 5 \\
        --workers entity,frame_position,state_variant,shot_composition,cast_continuity,rational_logic \\
        --seed experimenting/fixtures/seed_project \\
        --out experimenting/runs/dryrun-$(date +%s)/ \\
        --dry-run-llm
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.ripple_protocol.aggregator import aggregate
from pipeline.ripple_protocol.coordination_state import CoordinationState
from pipeline.ripple_protocol.token_budget import BudgetExceededError, TokenBudget
from pipeline.ripple_protocol.trace import Tracer
from pipeline.ripple_protocol.workers import WorkerContext, WorkerResult, run_worker

logger = logging.getLogger("ripple_protocol.coordinator")


ROUND_SCHEDULE: list[tuple[int, list[str]]] = [
    # R1: entity scaffold + anatomical detail + location + prop descriptions
    # all run in parallel (independent reads on the seed graph).
    (1, ["entity_rep", "physical_detail_rep", "location_description_rep", "prop_description_rep"]),
    # R2: frame-level workers (use Entity-REP + Location-REP outputs from R1)
    (2, ["frame_position_rep", "state_variant_rep", "shot_composition", "frame_atmosphere_rep"]),
    (3, ["cast_continuity"]),
    # R4 = REP §7 second-stage vote: blocking_consensus visible in θ
    (4, ["entity_rep", "frame_position_rep"]),
    (5, ["rational_logic", "socratic_probe"]),
]


def _load_seed(seed_dir: Path) -> tuple[dict, dict]:
    graph_path = seed_dir / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        raise FileNotFoundError(f"seed graph not found: {graph_path}")
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    world_lock = graph.get("world", {})
    # Deterministic world-lock propagation: era + cultural_grounding are NOT
    # agent decisions. Lift world.era + world.culture (or world_description)
    # into every cast.identity / location / prop where the field is empty.
    _propagate_world_lock(graph, world_lock)
    return graph, world_lock


def _propagate_world_lock(graph: dict, world_lock: dict) -> None:
    """In-place lift of world.era + world.culture onto cast/location/prop."""
    era = (world_lock.get("era") or "").strip()
    culture = (world_lock.get("culture") or world_lock.get("cultural_grounding") or "").strip()
    for cid, cnode in (graph.get("cast") or {}).items():
        identity = cnode.setdefault("identity", {}) or {}
        if era and not (identity.get("era") or "").strip():
            identity["era"] = era
        if culture and not (identity.get("cultural_grounding") or "").strip():
            identity["cultural_grounding"] = culture
    for _lid, lnode in (graph.get("locations") or {}).items():
        if era and not (lnode.get("era") or "").strip():
            lnode["era"] = era
        if culture and not (lnode.get("cultural_grounding") or "").strip():
            lnode["cultural_grounding"] = culture
    for _pid, pnode in (graph.get("props") or {}).items():
        if era and not (pnode.get("era") or "").strip():
            pnode["era"] = era
        if culture and not (pnode.get("cultural_grounding") or "").strip():
            pnode["cultural_grounding"] = culture


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")


async def _run_round(
    *,
    round_index: int,
    worker_names: list[str],
    graph: dict,
    world_lock: dict,
    theta: CoordinationState,
    prior_sensitivities: dict[str, list[dict]],
    dry_run: bool,
    budget: TokenBudget,
    tracer: Tracer,
    out_dir: Path,
) -> tuple[dict[str, list[dict]], dict[str, list[dict]], list[WorkerResult]]:
    """Dispatch one round in parallel. Returns (decisions, sensitivities, results)."""
    contexts = [
        WorkerContext(
            name=w,
            round_index=round_index,
            graph=graph,
            world_lock=world_lock,
            theta=theta,
            prior_sensitivities=prior_sensitivities,
            dry_run=dry_run,
            budget=budget,
            tracer=tracer,
        )
        for w in worker_names
    ]
    results = await asyncio.gather(*(run_worker(ctx) for ctx in contexts), return_exceptions=True)

    decisions: dict[str, list[dict]] = {}
    sensitivities: dict[str, list[dict]] = {}
    clean_results: list[WorkerResult] = []
    import traceback as _tb
    for w, result in zip(worker_names, results):
        if isinstance(result, Exception):
            tb_str = "".join(_tb.format_exception(type(result), result, result.__traceback__))
            logger.error("worker %s raised: %s\n%s", w, result, tb_str)
            err = {"worker": w, "error": f"{type(result).__name__}: {result}", "traceback": tb_str}
            _write_json(out_dir / f"errors/round_{round_index:02d}_{w}.json", err)
            continue
        clean_results.append(result)
        decisions[w] = result.decisions
        sensitivities[w] = result.sensitivities

    return decisions, sensitivities, clean_results


async def run_coordinator(
    *,
    seed_dir: Path,
    out_dir: Path,
    workers_selected: set[str],
    dry_run: bool,
    max_rounds: int,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sensitivities").mkdir(exist_ok=True)
    (out_dir / "decisions").mkdir(exist_ok=True)
    (out_dir / "errors").mkdir(exist_ok=True)

    graph, world_lock = _load_seed(seed_dir)
    # frame_id -> scene_id mapping for the blocking-consensus aggregator
    scene_id_by_frame: dict[str, str] = {}
    for fid, fobj in (graph.get("frames") or {}).items():
        scene_id_by_frame[fid] = (fobj or {}).get("scene_id") or (fobj or {}).get("parent_beat_id") or ""
    budget = TokenBudget()
    tracer = Tracer(out_dir, capture_raw=True)
    theta = CoordinationState(round_index=0)
    theta_history: list[dict] = [theta.to_dict()]
    all_results: list[WorkerResult] = []

    start_ts = datetime.now(timezone.utc).isoformat()
    logger.info("REP-overlay coordinator starting: dry_run=%s rounds=%d budget=%d", dry_run, max_rounds, budget.cap)

    for round_idx, scheduled in ROUND_SCHEDULE:
        if round_idx > max_rounds:
            logger.info("max_rounds=%d reached, stopping before R%d", max_rounds, round_idx)
            break
        active = [w for w in scheduled if w in workers_selected]
        if not active:
            logger.info("R%d: all scheduled workers (%s) skipped by --workers filter", round_idx, scheduled)
            continue

        logger.info("R%d: dispatching %s", round_idx, active)
        try:
            decisions, sensitivities, results = await _run_round(
                round_index=round_idx,
                worker_names=active,
                graph=graph,
                world_lock=world_lock,
                theta=theta,
                prior_sensitivities={r.name: r.sensitivities for r in all_results},
                dry_run=dry_run,
                budget=budget,
                tracer=tracer,
                out_dir=out_dir,
            )
        except BudgetExceededError as exc:
            logger.error("BUDGET EXCEEDED at R%d: %s", round_idx, exc)
            _write_json(out_dir / "budget_breach.json", {"round": round_idx, "error": str(exc), "budget": budget.to_dict()})
            break

        all_results.extend(results)
        _write_json(out_dir / "sensitivities" / f"round_{round_idx:02d}.json", sensitivities)
        _write_json(out_dir / "decisions" / f"round_{round_idx:02d}.json", decisions)

        # Run aggregator between rounds (skip after the final round)
        if round_idx < max_rounds and round_idx < ROUND_SCHEDULE[-1][0]:
            try:
                theta = await aggregate(
                    prior_theta=theta,
                    world_lock=world_lock,
                    decisions_by_worker=decisions,
                    sensitivities_by_worker=sensitivities,
                    scene_id_by_frame=scene_id_by_frame,
                    dry_run=dry_run,
                    budget=budget,
                    tracer=tracer,
                )
            except BudgetExceededError as exc:
                logger.error("BUDGET EXCEEDED in aggregator after R%d: %s", round_idx, exc)
                _write_json(out_dir / "budget_breach.json", {"round": round_idx, "stage": "aggregator", "error": str(exc), "budget": budget.to_dict()})
                break
            theta_history.append(theta.to_dict())

    end_ts = datetime.now(timezone.utc).isoformat()

    # Final artifacts
    _write_json(out_dir / "theta_history.json", theta_history)
    _write_json(out_dir / "narrative_graph.json", graph)
    _write_json(out_dir / "budget.json", budget.to_dict())
    trace_summary = tracer.summarize()
    # Surface per-worker notes (post-validation gaps, etc.) into the summary
    worker_notes = []
    for r in all_results:
        if r.notes:
            worker_notes.append(f"R{r.round_index} {r.name}: {r.notes}")
    summary = {
        "start_ts": start_ts,
        "end_ts": end_ts,
        "dry_run": dry_run,
        "rounds_completed": theta.round_index,
        "workers_run": [r.name for r in all_results],
        "total_decisions": sum(len(r.decisions) for r in all_results),
        "total_sensitivities": sum(len(r.sensitivities) for r in all_results),
        "total_findings": sum(len(r.findings) for r in all_results),
        "worker_notes": worker_notes,
        "budget": budget.to_dict(),
        "trace": trace_summary,
    }
    _write_json(out_dir / "run_summary.json", summary)
    logger.info("coordinator finished: %s", summary)

    # Render PDF report (best-effort — never fails the run)
    try:
        from pipeline.ripple_protocol.frame_report import render_report

        render_report(out_dir, seed_dir=seed_dir)
    except Exception as exc:  # noqa: BLE001
        logger.warning("frame_report render failed: %s: %s", type(exc).__name__, exc)

    return summary


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="REP-overlay coordinator (5-round DAG)")
    p.add_argument("--rounds", type=int, default=5, help="max rounds to run (1-5)")
    p.add_argument(
        "--workers",
        default="entity_rep,physical_detail_rep,location_description_rep,prop_description_rep,frame_position_rep,state_variant_rep,shot_composition,frame_atmosphere_rep,cast_continuity,rational_logic,socratic_probe",
        help="comma-separated worker subset (default: all 11)",
    )
    p.add_argument("--seed", type=Path, required=True, help="path to seed project directory")
    p.add_argument("--out", type=Path, required=True, help="path to output run directory")
    p.add_argument("--dry-run-llm", action="store_true", help="skip live LLM calls; use deterministic stubs")
    p.add_argument("--verbose", "-v", action="store_true")
    return p.parse_args(argv)


_WORKER_ALIASES = {
    "entity": "entity_rep",
    "physical_detail": "physical_detail_rep",
    "frame_position": "frame_position_rep",
    "state_variant": "state_variant_rep",
    "frame_atmosphere": "frame_atmosphere_rep",
    "location": "location_description_rep",
    "location_description": "location_description_rep",
    "prop": "prop_description_rep",
    "prop_description": "prop_description_rep",
}


def _normalize_workers(spec: str) -> set[str]:
    out: set[str] = set()
    for raw in spec.split(","):
        name = raw.strip()
        if not name:
            continue
        out.add(_WORKER_ALIASES.get(name, name))
    return out


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s :: %(message)s",
    )

    # Live-run safety gate: refuse to run live unless explicit env flag is set
    if not args.dry_run_llm:
        live_flag = os.environ.get("MORPHEUSWIRE_REP_OVERLAY_LIVE", "").strip().lower()
        if live_flag not in {"1", "true", "yes", "on"}:
            print(
                "Refusing live run: set MORPHEUSWIRE_REP_OVERLAY_LIVE=1 to enable, "
                "or pass --dry-run-llm.",
                file=sys.stderr,
            )
            return 2

    workers_selected = _normalize_workers(args.workers)
    summary = asyncio.run(
        run_coordinator(
            seed_dir=args.seed,
            out_dir=args.out,
            workers_selected=workers_selected,
            dry_run=args.dry_run_llm,
            max_rounds=args.rounds,
        )
    )
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
