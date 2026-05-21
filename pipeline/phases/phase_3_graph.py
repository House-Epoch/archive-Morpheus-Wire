"""Phase 3 graphing driver."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Phase3GraphContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    rebuild_graph: bool
    run_legacy_graphing: Callable[[bool, dict[str, Any]], None]
    timer_factory: Callable[[], Any]
    graph_store_factory: Callable[[Path], Any]
    text_sources_newer_than_graph: Callable[[Path], tuple[bool, Path, float, float]]
    simplified_contract_gaps: Callable[[Path, Any], list[str]]
    ensure_project_cover_art: Callable[..., Any]
    advance_phase: Callable[[int, int, bool], Any]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None] | None = None
    block_phase: Callable[..., Any] | None = None
    fail: Callable[[str], Any] | None = None
    yellow: str = ""


def _run_phase_3_dry_run(context: Phase3GraphContext, timer: Any) -> None:
    context.log_header("PHASE 3 -- Graphing (Parser -> Writer Contracts -> Deterministic Tags -> Validator)")
    context.emit_substage(phase=3, stage="3", label="Building the narrative graph")
    context.phase_timers["phase_3"] = timer

    context.log_header("  STEP 3a -- CC Parser (deterministic)")
    context.log("[DRY-RUN] Would run cc_parser.parse_cc_output() -> NarrativeGraph", context.yellow)
    context.log_header("  STEP 3b -- Writer Frame Contracts")
    context.log("[DRY-RUN] Would hydrate graph from Phase 2 writer frame contracts", context.yellow)
    context.log_header("  STEP 3b.5 -- Deterministic Cinematic Tags")
    context.log("[DRY-RUN] Would assign deterministic cinematic tags from graph state", context.yellow)
    context.log_header("  STEP 3c -- Mechanical Continuity Validation")
    context.log("[DRY-RUN] Would run mechanical validate_continuity(fix=False)", context.yellow)
    context.log("[DRY-RUN] Would run prompt assembly + materialization (_run_phase_3_postprocessing)", context.yellow)
    context.log_header("  PREFLIGHT GATE -- Continuity Score + Phase 4 Cost Estimate")
    context.log(
        "[DRY-RUN] Would run preflight gate (continuity score check + Phase 4 cost estimation)",
        context.yellow,
    )
    context.advance_phase(3, 4, True)
    context.log_ok(f"Phase 3 complete in {timer.elapsed_str()}")


def _try_phase_3_fast_path(context: Phase3GraphContext, *, dry_run: bool) -> bool:
    if dry_run or context.rebuild_graph:
        return False

    try:
        store = context.graph_store_factory(context.project_dir)
        if not store.exists():
            return False

        source_dirty, source_path, source_mtime, graph_mtime = context.text_sources_newer_than_graph(
            context.project_dir
        )
        if source_dirty:
            source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
            graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
            context.log_warn(
                "Phase 3 fast-path bypassed: Phase 2 text is newer than cached graph "
                f"(source={source_path.relative_to(context.project_dir)}, "
                f"source_mtime={source_time}, graph_mtime={graph_time})"
            )
            return False

        graph = store.load()
        frames = list(graph.frames.values())
        if not frames:
            return False

        simplified_gaps = context.simplified_contract_gaps(context.project_dir, graph)
        if simplified_gaps:
            context.log_warn(
                "Phase 3 fast-path bypassed: cached graph fails simplified "
                "beat/frame contract -- " + " | ".join(simplified_gaps[:8])
            )
            return False

        timer = context.timer_factory()
        context.phase_timers["phase_3"] = timer
        context.log_header("PHASE 3 -- Graphing (Parser -> Writer Contracts -> Deterministic Tags -> Validator)")
        context.emit_substage(phase=3, stage="3", label="Building the narrative graph")
        context.emit_substage(
            phase=3,
            stage="3_cached",
            label=f"Phase 3 cached -- {len(frames)} frame(s)",
        )
        context.log_ok(
            f"Phase 3 fast-path: graph already validated "
            f"({len(frames)} frames, {len(graph.cast)} cast, "
            f"{len(graph.locations)} locations). Skipping parse / contract / validate."
        )
        context.ensure_project_cover_art(
            context.project_dir,
            dry_run=dry_run,
            reason="Phase 3 fast-path",
        )
        context.advance_phase(3, 4, dry_run)
        context.log_ok(f"Phase 3 complete (fast-path) in {timer.elapsed_str()}")
        return True
    except Exception as exc:  # noqa: BLE001
        context.log_warn(f"Phase 3 fast-path check failed: {exc}. Falling through to full rebuild.")
        return False


def run_phase_3_graph(context: Phase3GraphContext, *, dry_run: bool = False) -> None:
    """Run authoritative Morpheus beat/frame agent graph Phase 3."""
    if dry_run:
        timer = context.timer_factory()
        context.phase_timers["phase_3"] = timer
        context.log_header("PHASE 3 -- Morpheus Agent Graph")
        context.log("[DRY-RUN] Would run beat-row and frame-row Morpheus agents", context.yellow)
        context.advance_phase(3, 4, dry_run)
        return

    timer = context.timer_factory()
    context.phase_timers["phase_3"] = timer
    context.log_header("PHASE 3 -- Morpheus Agent Graph")
    context.emit_substage(phase=3, stage="3", label="Running Morpheus beat and frame agents")
    try:
        from pipeline.morpheus_pipeline.execution import run_phase_3_graph as _run_morpheus_phase_3

        result = _run_morpheus_phase_3(context.project_dir)
    except Exception as exc:  # noqa: BLE001
        if context.block_phase is not None:
            context.block_phase(
                3,
                "morpheus_agent_graph_failed",
                {"error": f"{type(exc).__name__}: {exc}"},
                dry_run=False,
            )
        if context.fail is not None:
            context.fail(f"Morpheus Phase 3 failed: {type(exc).__name__}: {exc}")
        raise

    if context.save_phase_report is not None:
        context.save_phase_report(3, timer, result.stage_name, None, result.created_files)
    context.log_ok(result.summary)
    context.advance_phase(3, 4, dry_run)
    context.log_ok(f"Phase 3 Morpheus graph complete in {timer.elapsed_str()}")


__all__ = ["Phase3GraphContext", "run_phase_3_graph"]
