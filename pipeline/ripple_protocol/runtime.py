"""Production entry point for the Ripple Protocol.

Replaces `pipeline.phase2_rep_layer.run_phase2_rep_layer`. Same signature
so `pipeline.legacy_runner` can swap by changing one import.

Workflow:
  1. Load the project graph via `pipeline.graph.store.GraphStore`.
  2. Run the 5-round coordinator (11 specialists) collecting per-round
     decisions, sensitivities, and findings.
  3. Apply decisions back into the graph with `field_provenance` stamps
     via `graph_writer.apply_decisions`.
  4. Persist the enriched graph and emit per-round log lines.

Toggle via env: `MORPHEUSWIRE_RIPPLE_PROTOCOL_MAX_ROUNDS=N` (default 5),
`MORPHEUSWIRE_REP_OVERLAY_TOKEN_BUDGET=N` (token cap), etc — all the
existing env vars carry over.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("ripple_protocol.runtime")

LogFn = Callable[[str], None]


async def run_ripple_protocol(
    project_dir: "Path",
    *,
    api_key: str,
    world_lock: dict[str, Any],
    log: LogFn,
    log_ok: LogFn,
    log_warn: LogFn,
    max_rounds: int | None = None,
) -> None:
    """Run the full Ripple Protocol (5-round DAG, 11 specialists) over the
    project's narrative graph, applying decisions back with provenance stamps.

    Signature-compatible with `pipeline.phase2_rep_layer.run_phase2_rep_layer`.
    """
    from pipeline.graph.store import GraphStore
    from pipeline.ripple_protocol.coordinator import run_coordinator

    if max_rounds is None:
        env_rounds = os.environ.get("MORPHEUSWIRE_RIPPLE_PROTOCOL_MAX_ROUNDS")
        max_rounds = int(env_rounds) if env_rounds and env_rounds.isdigit() else 5

    # Make the api_key visible to the coordinator (which reads it from env)
    if api_key:
        os.environ.setdefault("MORPHEUSWIRE_XAI_API_KEY", api_key)

    store = GraphStore(project_dir)
    if not store.graph_path.exists():
        log_warn(
            "Ripple Protocol skipped — narrative_graph.json not found at "
            f"{store.graph_path}. Phase 3 must run first."
        )
        return

    # Write per-run artifacts under the project's logs dir
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifacts_dir = project_dir / "logs" / "ripple_protocol" / run_id
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    log(f"Ripple Protocol starting — artifacts: {artifacts_dir}")

    # Set of all specialists; the coordinator picks the schedule
    workers_selected = {
        "entity_rep",
        "physical_detail_rep",
        "location_description_rep",
        "prop_description_rep",
        "frame_position_rep",
        "state_variant_rep",
        "shot_composition",
        "frame_atmosphere_rep",
        "cast_continuity",
        "rational_logic",
        "socratic_probe",
    }

    try:
        summary = await run_coordinator(
            seed_dir=project_dir,
            out_dir=artifacts_dir,
            workers_selected=workers_selected,
            dry_run=False,
            max_rounds=max_rounds,
        )
    except Exception as exc:  # noqa: BLE001
        log_warn(
            f"Ripple Protocol coordinator failed: {type(exc).__name__}: {exc}. "
            "Graph not enriched this run."
        )
        return

    rounds_completed = int(summary.get("rounds_completed", 0))
    total_decisions = int(summary.get("total_decisions", 0))
    total_sensitivities = int(summary.get("total_sensitivities", 0))
    total_findings = int(summary.get("total_findings", 0))
    budget = summary.get("budget") or {}
    cache_hit_rate_pct = round(
        100 * (budget.get("cached_tokens", 0) / (budget.get("prompt_tokens") or 1)),
        1,
    )

    log_ok(
        f"Ripple Protocol coordinator complete — "
        f"rounds={rounds_completed} decisions={total_decisions} "
        f"sensitivities={total_sensitivities} findings={total_findings} "
        f"tokens={budget.get('total', 0):,} cache_hit={cache_hit_rate_pct}%"
    )

    # ─── Apply decisions back into the canonical graph ──────────────────────
    from pipeline.ripple_protocol.graph_writer import apply_decisions

    decisions_by_worker_by_round = _read_rounds(artifacts_dir / "decisions")
    if not decisions_by_worker_by_round:
        log_warn("Ripple Protocol: no decisions to apply.")
        return

    # Load the graph fresh (the coordinator wrote a snapshot to artifacts but
    # the canonical graph lives at store.graph_path)
    graph = store.load()
    counts = apply_decisions(graph, decisions_by_worker_by_round)
    total_writes = sum(counts.values())
    log_ok(
        f"Ripple Protocol graph_writer applied {total_writes} field writes "
        f"across {len([w for w, n in counts.items() if n > 0])} workers"
    )
    for worker, n in sorted(counts.items()):
        if n > 0:
            log(f"  {worker}: {n} field writes")

    # Persist
    try:
        store.save(graph)
        log_ok(f"Ripple Protocol enriched graph persisted to {store.graph_path}")
    except Exception as exc:  # noqa: BLE001
        log_warn(f"Ripple Protocol graph save failed: {type(exc).__name__}: {exc}")


def _read_rounds(decisions_dir: Path) -> dict[int, dict[str, list[dict]]]:
    """Parse `decisions/round_NN.json` files into a per-round mapping."""
    out: dict[int, dict[str, list[dict]]] = {}
    if not decisions_dir.exists():
        return out
    for fp in sorted(decisions_dir.glob("round_*.json")):
        try:
            round_idx = int(fp.stem.split("_")[-1])
        except (ValueError, IndexError):
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out[round_idx] = data
        except Exception as exc:  # noqa: BLE001
            logger.debug("round file %s parse failed: %s", fp, exc)
    return out


__all__ = ["run_ripple_protocol"]
