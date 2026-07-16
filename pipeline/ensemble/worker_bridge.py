"""Pre-release Studio/worker bridge for the graph-v5 ensemble.

The graph-v5 phase runs first and is the tuning/quality artifact authority.
The retained orchestrator then projects the currently supported Studio media
surfaces until native v5 reference/frame/video render adapters replace it.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import signal
import sys
from pathlib import Path

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.runtime.processes import isolated_process_kwargs, terminate_process_tree

DIRECT_PHASE_BY_UI_TARGET = {1: 1, 3: 2, 4: 3, 5: 4, 6: 5}
DIRECT_PHASE_BY_OPERATION = {
    "skeleton_generation": 1,
    "preproduction_build": 2,
    "reference_build": None,
    "script_generation": 3,
    "frame_generation": 4,
    "video_generation": 5,
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run graph-v5 then Studio compatibility media")
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--target-phase", required=True, type=int)
    parser.add_argument("--operation", choices=tuple(DIRECT_PHASE_BY_OPERATION))
    parser.add_argument("--orchestrator-path", required=True, type=Path)
    parser.add_argument("--skeleton-only", action="store_true")
    parser.add_argument("--compat-through-export", action="store_true")
    return parser.parse_args(argv)


def _direct_phase(args: argparse.Namespace) -> int | None:
    if args.operation:
        return DIRECT_PHASE_BY_OPERATION[args.operation]
    return DIRECT_PHASE_BY_UI_TARGET.get(args.target_phase)


def _ensemble_command(args: argparse.Namespace) -> list[str] | None:
    direct_phase = _direct_phase(args)
    if direct_phase is None:
        return None
    command = [
        sys.executable,
        "-m",
        "pipeline.ensemble.cli",
        "--project-dir",
        str(args.project_dir),
        "--from-phase",
        "0" if direct_phase == 1 else str(direct_phase),
        "--through-phase",
        str(direct_phase),
        "--sync-ui-approvals",
        "--approval-actor",
        "studio-user",
    ]
    return command


def _compatibility_command(args: argparse.Namespace) -> list[str] | None:
    if args.operation == "script_generation":
        return None
    command = [sys.executable, str(args.orchestrator_path), "--project", args.project_id]
    if args.target_phase == 6 and args.compat_through_export:
        command.extend(["--resume", "--through-phase", "7"])
    elif args.skeleton_only:
        command.extend(["--phase", "1", "--skeleton-only"])
    elif args.target_phase in {3, 4}:
        command.extend(["--resume", "--through-phase", str(args.target_phase)])
    elif args.target_phase >= 5:
        command.extend(["--phase", str(args.target_phase)])
    else:
        command.extend(["--resume", "--through-phase", str(args.target_phase)])
    command.append("--live")
    return command


async def _run_child(command: list[str], active: dict[str, asyncio.subprocess.Process]) -> int:
    process = await asyncio.create_subprocess_exec(*command, **isolated_process_kwargs())
    active["process"] = process
    try:
        return await process.wait()
    finally:
        active.pop("process", None)


async def _main_async(args: argparse.Namespace) -> int:
    os.environ["MORPHEUSWIRE_ENSEMBLE_BRIDGE_ACTIVE"] = "1"
    active: dict[str, asyncio.subprocess.Process] = {}
    loop = asyncio.get_running_loop()

    stop_requested = asyncio.Event()

    def stop_child() -> None:
        stop_requested.set()
        process = active.get("process")
        if process is not None and process.returncode is None:
            asyncio.create_task(terminate_process_tree(process))

    handled_signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        handled_signals.append(signal.SIGBREAK)
    for signum in handled_signals:
        try:
            loop.add_signal_handler(signum, stop_child)
        except (NotImplementedError, RuntimeError):
            try:
                signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop_child))
            except (OSError, ValueError):
                pass

    ensemble = _ensemble_command(args)
    if ensemble is not None:
        direct_phase = _direct_phase(args)
        print(
            f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
            f"label=Graph-v5_authoring_phase_{direct_phase}",
            flush=True,
        )
        code = await _run_child(ensemble, active)
        if code != 0:
            return code
        if stop_requested.is_set():
            return 130

    if os.getenv("MORPHEUSWIRE_ENSEMBLE_BRIDGE_SKIP_COMPATIBILITY") == "1":
        return 0
    compatibility = _compatibility_command(args)
    if compatibility is None:
        return 0
    print(
        f"SUBSTAGE phase={args.target_phase} stage=studio_media_compatibility "
        "label=Retained_Studio_media_adapter",
        flush=True,
    )
    return await _run_child(compatibility, active)


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main_async(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DIRECT_PHASE_BY_OPERATION",
    "DIRECT_PHASE_BY_UI_TARGET",
    "main",
    "parse_args",
]
