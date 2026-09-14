"""Studio/worker bridge for the Story Atom-native Morpheus pipeline.

Story Atom authoring stops after the story plan: outline/foundation first, then
scope containers plus beats/events. Frame and video production are Morpheus
Director operations and MUST arrive at the worker with a validated
``ms.director`` production-run binding. The worker routes those jobs directly
to ``pipeline.directing.runtime`` before this bridge is invoked.

This module therefore exists for Story Atom story authoring and legacy/native
maintenance renders only. It deliberately refuses an unbound frame/video job
instead of falling back to Story Atom waves 6-11 or packaged image/video leaves.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

from pipeline.ensemble.spec import GATE_CONTRACTS_BY_NAME, PIPELINE_ENGINE
from pipeline.runtime.processes import isolated_process_kwargs, terminate_process_tree

# Story Atom authoring stage per operation. Media director operations are None:
# their validated queue binding bypasses this bridge entirely.
DIRECT_PHASE_BY_OPERATION = {
    "atom_outline": 1,
    "skeleton_generation": 1,  # deprecated alias for in-flight jobs
    "reference_build": None,
    "media_restyle": None,
    "entity_swap": None,
    "media_style_change": None,
    **{
        contract.continue_operation: contract.resume_phase
        for contract in GATE_CONTRACTS_BY_NAME.values()
    },
    "preproduction_build": None,
    "frame_generation": None,
    "video_generation": None,
}

# Native renderer paths retained for reference/export/maintenance only.
# frame_generation/video_generation are intentionally absent: those are paid
# sequential director lanes and may not consume legacy Story Atom media leaves.
RENDER_BY_OPERATION = {
    "atom_outline": None,
    "skeleton_generation": None,
    "preproduction_build": None,
    "reference_build": "references",
    "script_generation": None,
    "frame_generation": None,
    "video_generation": None,
    "export": "export",
    "media_restyle": "restyle",
    "media_style_change": None,
    "entity_swap": "swap",
}

# UI target fallback is compatibility only. Operation identity remains
# authoritative; bare phase 5 is ambiguous and therefore omitted.
OPERATION_BY_UI_TARGET = {
    1: "atom_outline",
    2: "preproduction_build",
    3: "preproduction_build",
    4: "reference_build",
    6: "video_generation",
    7: "export",
}

PARK_ONLY_OPERATIONS = frozenset({"preproduction_build"})
FENCE_COMPLETED_OPERATIONS = frozenset({"media_style_change"})
DIRECTOR_ONLY_OPERATIONS = frozenset({"frame_generation", "video_generation"})


def normalize_pipeline_operation(operation: str | None) -> str | None:
    """Map legacy job keys onto canonical operation names."""
    raw = str(operation or "").strip()
    if not raw:
        return None
    if raw == "skeleton_generation":
        return "atom_outline"
    return raw


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Story Atom-native pipeline for one Studio operation"
    )
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--target-phase", required=True, type=int)
    parser.add_argument("--operation", choices=tuple(DIRECT_PHASE_BY_OPERATION))
    parser.add_argument("--skeleton-only", action="store_true")
    parser.add_argument(
        "--media-only",
        action="store_true",
        help="Compatibility flag for already-authored maintenance media",
    )
    parser.add_argument("--compat-through-export", action="store_true")
    parser.add_argument(
        "--expected-authoring-revision",
        default="",
        help="Refuse paid/native media when Story Atom no longer matches this revision",
    )
    parser.add_argument("--comic-pages", action="store_true")
    parser.add_argument("--dirty-only", action="store_true")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="Restrict maintenance media children to these durable item ids",
    )
    return parser.parse_args(argv)


def _operation(args: argparse.Namespace) -> str | None:
    if args.operation:
        return normalize_pipeline_operation(args.operation)
    return _operation_from_ui_target(args.target_phase)


def _operation_from_ui_target(target_phase: int) -> str | None:
    """Phase-only compatibility fallback through the canonical rung resolver."""
    from pipeline.phase_schedule import resolve_rung

    if int(target_phase) == 5:
        return None
    mapped = OPERATION_BY_UI_TARGET.get(int(target_phase))
    if not mapped:
        return None
    rung = resolve_rung(mapped, int(target_phase))
    return rung.job if rung is not None else mapped


def _require_expected_authoring_revision(args: argparse.Namespace) -> str:
    """Fail closed before planning/executing paid work from another revision."""
    expected = str(getattr(args, "expected_authoring_revision", "") or "").strip()
    if not expected:
        return ""
    from pipeline.storyatom.adapter import current_authoring_revision

    current = str(current_authoring_revision(args.project_dir) or "").strip()
    if current != expected:
        raise ValueError(
            "authoring_revision_mismatch: "
            f"expected={expected or 'missing'} current={current or 'missing'}"
        )
    return current


def _phase_command(args: argparse.Namespace, phase: int) -> list[str]:
    # Active production Story Atom stops after Stage 3 (waves 4-5). Stages 4
    # and 5 are legacy media authoring and must never be scheduled here.
    story_atom_stage = {1: 1, 3: 3}.get(phase)
    if story_atom_stage is None:
        raise ValueError(
            f"phase {phase} has no active Story Atom author; media direction belongs to Morpheus"
        )
    return [
        sys.executable,
        "-m",
        "pipeline.storyatom",
        "--project-dir",
        str(args.project_dir),
        "--stage",
        str(story_atom_stage),
        "--package-wiki",
    ]


def _render_command(
    args: argparse.Namespace,
    render: str,
    *,
    only: Sequence[str] | None = None,
) -> list[str]:
    if render not in {"references", "pages", "export", "restyle", "swap"}:
        raise ValueError(
            f"legacy native render {render!r} is not an active frame/video production lane"
        )
    command = [
        sys.executable,
        "-m",
        "pipeline.media.cli",
        "--project-dir",
        str(args.project_dir),
        "--render",
        render,
    ]
    expected_revision = str(
        getattr(args, "expected_authoring_revision", "") or ""
    ).strip()
    if expected_revision:
        command.extend(["--expected-authoring-revision", expected_revision])
    targets = getattr(args, "only", ()) if only is None else only
    for target in dict.fromkeys(
        str(item).strip() for item in targets if str(item).strip()
    ):
        command.extend(["--only", target])
    return command


def build_command_plan(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """Return ordered child commands, refusing unbound director operations."""
    operation = _operation(args)
    if operation is None:
        return []
    if operation in DIRECTOR_ONLY_OPERATIONS:
        raise ValueError(
            "director_binding_required: frame/video production must execute through "
            "a validated ms.director production run"
        )

    plan: list[tuple[str, list[str]]] = []
    render = RENDER_BY_OPERATION[operation]
    phase = DIRECT_PHASE_BY_OPERATION[operation]
    requested_only = tuple(getattr(args, "only", ()) or ())
    targeted_media_retry = bool(
        requested_only and render not in {None, "export", "restyle", "swap"}
    )
    if targeted_media_retry:
        _require_expected_authoring_revision(args)

    if phase is not None and not targeted_media_retry and not bool(
        getattr(args, "media_only", False)
    ):
        plan.append((f"Story_Atom_authoring_stage_{phase}", _phase_command(args, phase)))

    # References own the complete pre-frame handoff: render the paid reference
    # lane first, then author Story Atom's scene/beat plan (waves 4-5). This
    # keeps the references approval as the single human boundary before frame
    # generation. ``script_generation`` remains a compatibility operation for
    # already queued legacy rows, but new references work must not depend on it.
    if render is None:
        return plan

    if targeted_media_retry:
        from pipeline.media.items import paid_stage_scopes_for_job

        render_by_stage = {"references": "references", "pages": "pages"}
        for stage, stage_only in paid_stage_scopes_for_job(
            args.project_dir,
            operation,
            only=requested_only,
        ):
            child_render = render_by_stage.get(stage)
            if child_render is None:
                continue
            plan.append(
                (
                    f"Native_media_render_{child_render}",
                    _render_command(args, child_render, only=stage_only),
                )
            )
        if not plan:
            raise ValueError(
                f"targeted maintenance retry for {operation} has no executable scope"
            )
        return plan

    if render == "restyle":
        plan.append(("Native_media_restyle", _render_command(args, "restyle")))
        return plan

    plan.append((f"Native_media_render_{render}", _render_command(args, render)))
    if operation == "reference_build":
        plan.append(("Story_Atom_authoring_stage_3", _phase_command(args, 3)))
    return plan


async def _run_child(
    command: list[str], active: dict[str, asyncio.subprocess.Process]
) -> int:
    process = await asyncio.create_subprocess_exec(
        *command, **isolated_process_kwargs()
    )
    active["process"] = process
    try:
        return await process.wait()
    finally:
        active.pop("process", None)


def _complete_entity_review_park(args: argparse.Namespace) -> int:
    """Exit 0 after the entity-review park; no retired spatial author runs."""
    print(
        f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
        "label=Entity_review_park",
        flush=True,
    )
    return 0


async def _main_async(args: argparse.Namespace) -> int:
    """Run planned story/maintenance children with revision fencing."""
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

    try:
        plan = build_command_plan(args)
    except ValueError as exc:
        print(f"FAIL: {exc}", flush=True)
        return 2

    operation = _operation(args) or ""
    if not plan:
        if operation in PARK_ONLY_OPERATIONS:
            return _complete_entity_review_park(args)
        if operation in FENCE_COMPLETED_OPERATIONS:
            print(
                f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
                "label=Fence_completed_no_child",
                flush=True,
            )
            return 0
        if not args.operation and int(args.target_phase) == 5:
            print("FAIL: ambiguous_ui_target_phase", flush=True)
            return 2
        print(
            f"FAIL: unmapped_empty_command_plan operation={operation or 'missing'} "
            f"target_phase={args.target_phase}",
            flush=True,
        )
        return 2

    for stage_label, command in plan:
        print(
            f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
            f"label={stage_label}",
            flush=True,
        )
        if stage_label.startswith("Native_media_"):
            try:
                _require_expected_authoring_revision(args)
            except Exception as exc:  # noqa: BLE001
                print(f"FAIL: {exc}", flush=True)
                return 75
        code = await _run_child(command, active)
        if code != 0:
            return code
        if stop_requested.is_set():
            return 130
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main_async(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DIRECT_PHASE_BY_OPERATION",
    "DIRECTOR_ONLY_OPERATIONS",
    "FENCE_COMPLETED_OPERATIONS",
    "OPERATION_BY_UI_TARGET",
    "PARK_ONLY_OPERATIONS",
    "RENDER_BY_OPERATION",
    "build_command_plan",
    "_main_async",
    "normalize_pipeline_operation",
    "main",
    "parse_args",
]
