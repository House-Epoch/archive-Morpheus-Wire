"""Phase 5 final frame generation driver."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn


@dataclass(frozen=True)
class Phase5FramesContext:
    project_dir: Path
    skills_dir: Path
    phase_timers: dict[str, Any]
    frame_continuity_ladder: bool
    frame_continuity_lookback: int
    frame_gen_concurrency: int
    timer_factory: Callable[[], Any]
    read_manifest: Callable[[], dict[str, Any]]
    graph_store_factory: Callable[..., Any]
    audit_phase4_assets: Callable[[], dict[str, Any]]
    programmatic_asset_validation_and_regen: Callable[[Path], None]
    generate_final_frames: Callable[[bool], tuple[int, int, int]]
    stream_subprocess: Callable[..., Any]
    run_project_report: Callable[[Path], None]
    list_dir_files: Callable[[Path], None]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    run_quality_gate: Callable[[int, Path], bool]
    advance_phase: Callable[[int, int, bool], Any]
    fail: Callable[[str], NoReturn]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]


def _phase_5_world_lock_check(context: Phase5FramesContext) -> None:
    manifest = context.read_manifest()
    world_grounding = manifest.get("worldGrounding") or {}
    world_era = (world_grounding.get("era") or "").strip()
    force_skip = os.getenv("MORPHEUSWIRE_PHASE5_SKIP_WORLD_LOCK_CHECK", "0").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    entity_enrich_enabled = os.getenv(
        "MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE", "0"
    ).strip().lower() in {"1", "true", "yes", "on"}
    if not world_era and not force_skip:
        if not entity_enrich_enabled:
            context.log_warn(
                "Phase 5 world-lock check soft-skipped because Phase 2 entity "
                "enrichment is disabled; proceeding with Stage 1 entity fields."
            )
        else:
            context.log_err(
                "Phase 5 hard-gate: manifest.worldGrounding is missing or empty. "
                "Phase 2 entity_enrichment did not establish a world lock -- frames "
                "would render in a generic envelope. Re-run Phase 2 with the "
                "entity enricher enabled (MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE=1 "
                "and XAI_API_KEY set) to populate worldGrounding before Phase 5."
            )
            context.fail(
                "Phase 5 blocked by missing world lock -- Phase 2 entity_enrichment "
                "must populate manifest.worldGrounding.era. Set "
                "MORPHEUSWIRE_PHASE5_SKIP_WORLD_LOCK_CHECK=1 to bypass for debugging."
            )
    if world_era:
        context.log_ok(f"Phase 5 world-lock check passed -- era: {world_era}")


def _phase_5_reference_asset_check(context: Phase5FramesContext) -> None:
    context.graph_store_factory(str(context.project_dir)).load()
    audit = context.audit_phase4_assets()
    if audit["missing_cast"] or audit["missing_locations"] or audit["missing_props"]:
        context.log_warn(f"Phase 5 asset audit: {audit['total_missing']} missing asset(s)")
        if audit["missing_cast"]:
            context.log_warn(f"  Cast: {', '.join(audit['missing_cast'])}")
        if audit["missing_locations"]:
            context.log_warn(f"  Locations: {', '.join(audit['missing_locations'])}")
        if audit["missing_props"]:
            context.log_warn(f"  Props: {', '.join(audit['missing_props'])}")
        context.log("Falling back to Phase 4 reference regen for missing items...")
        context.programmatic_asset_validation_and_regen(context.project_dir)


def run_phase_5_frames(context: Phase5FramesContext, *, dry_run: bool = False) -> None:
    """Run Phase 5 final frame generation and post-generation reporting."""
    context.log_header("PHASE 5 -- Final Frame Generation")
    context.emit_substage(phase=5, stage="5", label="Generating final frames")
    timer = context.timer_factory()
    context.phase_timers["phase_5"] = timer
    base = context.project_dir

    if not dry_run:
        _phase_5_world_lock_check(context)
        _phase_5_reference_asset_check(context)

    if context.frame_continuity_ladder:
        context.log(
            "Generating final frames with the sequential continuity ladder "
            f"(same-location lookback={context.frame_continuity_lookback})..."
        )
    else:
        context.log(
            "Generating final frames with a continuously topped-up pool "
            f"({context.frame_gen_concurrency} concurrent workers)..."
        )
    generated, skipped, failed = context.generate_final_frames(dry_run)
    context.log_ok(f"Final frame generation done: {generated} generated, {skipped} skipped, {failed} failed")

    if not dry_run:
        context.log("Refreshing prompt audit logs from graph-backed composed frames...")
        phase5_assemble = context.stream_subprocess(
            [
                sys.executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(context.project_dir),
            ],
            cwd=context.project_dir,
            label="graph_assemble_prompts_phase4",
        )
        if phase5_assemble.returncode == 0:
            context.run_project_report(context.project_dir)
        context.log_ok("Prompt audit logs refreshed with final composed frames")

        context.log("Files created by Phase 5:")
        context.list_dir_files(base / "frames" / "composed")
        created_files = context.collect_files_in(base / "frames" / "composed")
        context.save_phase_report(5, timer, "phase_5_sequential_generation", None, created_files)

        if not context.run_quality_gate(5, base):
            context.log_warn("Phase 5 quality gate has warnings -- proceeding")

    if failed > 0:
        raise RuntimeError(
            f"Phase 5 final frame generation failed for {failed} frame(s); "
            "not advancing to video generation with missing composed frames."
        )

    context.advance_phase(5, 6, dry_run)
    context.log_ok(f"Phase 5 complete in {timer.elapsed_str()}")


__all__ = ["Phase5FramesContext", "run_phase_5_frames"]
