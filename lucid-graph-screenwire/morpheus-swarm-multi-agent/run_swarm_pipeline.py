#!/usr/bin/env python3
"""Pilot runner for the Morpheus-governed swarm graph architecture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from swarm.apply import apply_merge_decisions
from swarm.models import WaveName
from swarm.orchestrator import SwarmOrchestrator
from swarm.pilot_test import run_pilot_test
from swarm.standalone import run_standalone_phase_2
from swarm.workspace import SwarmWorkspace


APP_DIR = Path(__file__).resolve().parent
DEFAULT_PROJECT = APP_DIR / "test_projects" / "sw_test001_mei_lin_original"


def _resolve_project(path_arg: str | None) -> Path:
    if not path_arg:
        return DEFAULT_PROJECT
    path = Path(path_arg)
    if not path.is_absolute():
        candidate = (APP_DIR / "test_projects" / path).resolve()
        path = candidate if candidate.exists() else (APP_DIR / path).resolve()
    return path


def _load_decision_paths(project_dir: Path, explicit_path: str | None) -> list[Path]:
    workspace = SwarmWorkspace(project_dir)
    if explicit_path:
        path = Path(explicit_path)
        if not path.is_absolute():
            path = (APP_DIR / path).resolve()
        if path.is_dir():
            return workspace.list_jsonl_files(path)
        return [path]

    paths: list[Path] = []
    for wave in WaveName:
        paths.extend(workspace.list_jsonl_files(workspace.wave_dir(wave, "decisions")))
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)

    subparsers = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", help="Project directory. Defaults to the sample project.")

    subparsers.add_parser(
        "bootstrap",
        parents=[common],
        help="Create compatibility baseline, partitions, and Wave 1 assignments.",
    )

    prepare = subparsers.add_parser(
        "prepare-wave",
        parents=[common],
        help="Prepare assignments for Wave 2 or Wave 3.",
    )
    prepare.add_argument("--wave", required=True, choices=["2", "3"], help="Wave number to prepare.")

    subparsers.add_parser(
        "summarize",
        parents=[common],
        help="Summarize the current swarm workspace.",
    )

    apply_cmd = subparsers.add_parser(
        "apply-decisions",
        parents=[common],
        help="Apply accepted Morpheus decisions to the canonical graph.",
    )
    apply_cmd.add_argument(
        "--decisions",
        help="Decision file or directory. Defaults to all decision files under graph/swarm/waves/*/decisions.",
    )

    pilot = subparsers.add_parser(
        "pilot-test",
        parents=[common],
        help="Run an end-to-end compatibility-preserving 10-frame swarm rebuild test.",
    )
    pilot.add_argument("--frames", type=int, default=10, help="Number of primary frames to include in the test window.")
    pilot.add_argument(
        "--target-project",
        help="Target project directory for the rebuild test. Defaults under test_projects/.",
    )

    standalone = subparsers.add_parser(
        "standalone-phase2",
        parents=[common],
        help="Run standalone swarm Phase 2 from source material for a fresh project.",
    )
    standalone.add_argument(
        "--model",
        default="claude-opus-4-6",
        help="Claude model to use for wave workers and governor.",
    )

    run_full = subparsers.add_parser(
        "run-full",
        parents=[common],
        help="Run the full end-to-end pipeline (Phase 0 -> 6) using swarm Phase 2.",
    )
    run_full.add_argument("--model", default="claude-opus-4-6", help="Claude model.")
    run_full.add_argument("--dry-run", action="store_true")
    run_full.add_argument("--parallel-phase4", type=int, default=0)
    run_full.add_argument("--skip-tts", action="store_true")

    args = parser.parse_args()
    project_dir = _resolve_project(args.project)
    orchestrator = SwarmOrchestrator(project_dir)

    if args.command == "bootstrap":
        result = orchestrator.bootstrap()
    elif args.command == "prepare-wave":
        wave = WaveName.WAVE_2_REVIEW if args.wave == "2" else WaveName.WAVE_3_ENRICHMENT
        result = orchestrator.prepare_wave(wave)
    elif args.command == "summarize":
        result = orchestrator.summarize()
    elif args.command == "apply-decisions":
        decision_paths = _load_decision_paths(project_dir, args.decisions)
        result = apply_merge_decisions(project_dir, decision_paths)
    elif args.command == "pilot-test":
        target_project = args.target_project
        if not target_project:
            source_name = project_dir.name
            target_project = APP_DIR / "test_projects" / f"{source_name}_swarm_pilot_{args.frames}_frame"
        else:
            target_project = Path(target_project)
            if not target_project.is_absolute():
                target_project = (APP_DIR / target_project).resolve()
        result = run_pilot_test(project_dir, target_project, primary_frame_count=args.frames)
    elif args.command == "standalone-phase2":
        result = run_standalone_phase_2(project_dir, model=args.model)
    elif args.command == "run-full":
        from pipeline import legacy_runner as lr
        from run_pipeline import phase_2_swarm

        lr.configure(project_dir, model=args.model)
        phase_timers: dict = {}
        lr.start_server(args.dry_run)
        lr.wait_for_server(args.dry_run)
        export_path = None
        try:
            lr.phase_0_verify(args.dry_run)
            lr.phase_1_narrative(args.dry_run, phase_timers)
            phase_2_swarm(args.dry_run, phase_timers, args.model)
            lr.phase_3_assets(args.dry_run, phase_timers)
            if args.parallel_phase4 > 0:
                lr.phase_4_production_parallel(args.dry_run, phase_timers, num_workers=args.parallel_phase4)
            else:
                lr.phase_4_production(args.dry_run, phase_timers, skip_tts=args.skip_tts)
            lr.phase_5_video(args.dry_run, phase_timers)
            export_path = lr.phase_6_export(args.dry_run, phase_timers)
        finally:
            lr.stop_server()
        result = {"project_dir": str(project_dir), "export_path": export_path}
    else:
        raise ValueError(f"Unknown command: {args.command}")

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
