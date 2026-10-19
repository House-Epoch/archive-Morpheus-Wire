#!/usr/bin/env python3
"""ScreenWire AI — Swarm-native Headless Pipeline Runner.

Drives the full ScreenWire AI pipeline from Phase 0 -> Phase 6 using the
Morpheus swarm multi-agent approach for Phase 2 (graph construction).

Phases 0, 1, 3-6 delegate to the legacy phase functions (in
`pipeline.legacy_runner`). Phase 2 delegates to `swarm.standalone`.

Usage:
    python run_pipeline.py [--dry-run] [--phase N] [--project NAME] [--model MODEL]
                           [--parallel-phase4 N] [--skip-tts]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from pipeline import legacy_runner as lr  # noqa: E402
from swarm.standalone import run_standalone_phase_2  # noqa: E402


def phase_2_swarm(dry_run: bool, phase_timers: dict, model: str) -> None:
    """Phase 2 via swarm — parallel Wave 1 + Wave 2 + Governor + Wave 3."""
    lr.log_header("PHASE 2 -- Morpheus Swarm (Wave 1 + Wave 2 + Wave 3)")
    timer = lr.Timer()
    phase_timers["phase_2"] = timer

    if dry_run:
        lr.log_warn("DRY-RUN: skipping swarm Phase 2.")
        lr.advance_phase(2, 3, dry_run)
        lr.log_ok(f"Phase 2 complete in {timer.elapsed_str()}")
        return

    # Initialize graph if needed (swarm standalone also handles this via _ensure_graph)
    lr.log("Starting swarm Phase 2 standalone runner...")
    try:
        result = run_standalone_phase_2(lr.PROJECT_DIR, model=model)
    except Exception as exc:
        lr.log_err(f"Swarm Phase 2 failed: {exc}")
        raise

    gc = result.get("graph_counts", {})
    lr.log_ok(
        f"Swarm Phase 2: cast={gc.get('cast', 0)} "
        f"locations={gc.get('locations', 0)} "
        f"props={gc.get('props', 0)} "
        f"scenes={gc.get('scenes', 0)} "
        f"frames={gc.get('frames', 0)} "
        f"dialogue={gc.get('dialogue', 0)} "
        f"edges={gc.get('edges', 0)}"
    )
    w1 = result.get("wave_1", {})
    w2 = result.get("wave_2", {})
    w3 = result.get("wave_3", {})
    lr.log(
        f"Wave 1 outputs: {w1.get('outputs_present', 0)}/{w1.get('assignments', 0)} | "
        f"Wave 2 outputs: {w2.get('outputs_present', 0)}/{w2.get('assignments', 0)} | "
        f"Wave 3 outputs: {w3.get('outputs_present', 0)}/{w3.get('assignments', 0)}"
    )
    lr.log(f"Apply round 1: {result.get('apply_summary_1')}")
    lr.log(f"Apply round 2: {result.get('apply_summary_2')}")

    # Quality gate
    if not lr.run_quality_gate(2, lr.PROJECT_DIR):
        lr.log_warn("Phase 2 quality gate FAILED — proceeding with warnings.")

    # Report
    created_files = []
    for sub in ("cast", "locations", "props", "graph", "frames/prompts", "video/prompts"):
        created_files.extend(lr.collect_files_in(lr.PROJECT_DIR / sub))
    lr.save_phase_report(2, timer, "morpheus_swarm", None, created_files)

    lr.advance_phase(2, 3, dry_run)
    lr.log_ok(f"Phase 2 complete in {timer.elapsed_str()}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="No agents spawned, no files written.")
    parser.add_argument("--phase", type=int, choices=range(0, 7),
                        help="Run a single phase only.")
    parser.add_argument("--project", type=str,
                        help="Project name under test_projects/ (or absolute path).")
    parser.add_argument("--model", type=str, default="claude-opus-4-6",
                        help="Claude model to use.")
    parser.add_argument("--parallel-phase4", type=int, default=0,
                        help="Number of parallel Phase 4 workers (0 = sequential).")
    parser.add_argument("--skip-tts", action="store_true",
                        help="Skip TTS generation in Phase 4.")
    return parser.parse_args()


def _resolve_project_dir(name: str | None) -> Path:
    if not name:
        return lr.APP_DIR / "test_projects" / "sw_test001_mei_lin_original"
    path = Path(name)
    if path.is_absolute() and path.exists():
        return path
    candidate = lr.APP_DIR / "test_projects" / name
    return candidate


def main() -> None:
    args = parse_args()
    dry_run = args.dry_run
    only_phase = args.phase
    parallel_p4 = args.parallel_phase4
    skip_tts = args.skip_tts
    model = args.model

    project_dir = _resolve_project_dir(args.project)
    lr.configure(project_dir, model=model)
    lr.log(f"Using project: {project_dir}")
    lr.log(f"Model: {model}")

    if dry_run:
        lr.log_warn("DRY-RUN MODE -- no agents will be spawned, no files modified.")

    pipeline_timer = lr.Timer()
    phase_timers: dict = {}
    export_path: str | None = None

    # Start server (needed for Phases 3-5 skill gateways)
    lr.start_server(dry_run)
    lr.wait_for_server(dry_run)

    try:
        if only_phase is not None:
            lr.log(f"Running single phase: {only_phase}")
            if not dry_run:
                lr.verify_prerequisites(only_phase)

            if only_phase == 0:
                lr.phase_0_verify(dry_run)
            elif only_phase == 1:
                lr.phase_1_narrative(dry_run, phase_timers)
            elif only_phase == 2:
                phase_2_swarm(dry_run, phase_timers, model)
            elif only_phase == 3:
                lr.phase_3_assets(dry_run, phase_timers)
            elif only_phase == 4:
                if parallel_p4 > 0:
                    lr.phase_4_production_parallel(dry_run, phase_timers, num_workers=parallel_p4)
                else:
                    lr.phase_4_production(dry_run, phase_timers, skip_tts=skip_tts)
            elif only_phase == 5:
                lr.phase_5_video(dry_run, phase_timers)
            elif only_phase == 6:
                export_path = lr.phase_6_export(dry_run, phase_timers)
        else:
            lr.phase_0_verify(dry_run)
            lr.phase_1_narrative(dry_run, phase_timers)
            phase_2_swarm(dry_run, phase_timers, model)
            lr.phase_3_assets(dry_run, phase_timers)
            if parallel_p4 > 0:
                lr.phase_4_production_parallel(dry_run, phase_timers, num_workers=parallel_p4)
            else:
                lr.phase_4_production(dry_run, phase_timers, skip_tts=skip_tts)
            lr.phase_5_video(dry_run, phase_timers)
            export_path = lr.phase_6_export(dry_run, phase_timers)
    finally:
        lr.stop_server()

    lr.print_summary(pipeline_timer, phase_timers, export_path)


if __name__ == "__main__":
    main()
