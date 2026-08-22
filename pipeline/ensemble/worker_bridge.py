"""Studio/worker bridge for the Story Atom-native Morpheus pipeline.

Authoring operations execute Story Atom stages directly. Media operations only
read the packaged handoff and Morpheus production state through
``pipeline.media.cli``. They do not rewrite Story Atom nodes. The retired
REP/legacy orchestrator is never invoked.

Picture authoring (waves 6-8 / ``image_`` leaves) runs in ``script_generation``
so ``frame_generation`` is consume-only. Video directing (waves 9-11) still
runs in ``video_generation`` because it needs rendered-frame context; after
that child exits, Morpheus adopts Story Atom's packaged ``authoring_revision``
and renders. It does not fail-close on the planned next-wave stamp.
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

# Authoring phase (ensemble 0-5) per operation; None = render-only operation.
# atom_outline runs ensemble phases 0→1 which execute Story Atom 1–4
# (world/story/enrich/scenes) under the storyatom story engine.
DIRECT_PHASE_BY_OPERATION = {
    "atom_outline": 1,
    "skeleton_generation": 1,  # deprecated alias for in-flight jobs
    # Stage 2 auto-chain: spatial job then reference render. reference_build
    # is no longer a human-gate continue_operation (entity park removed).
    # Story Atom already owns cast/prop/location identity. The former phase-2
    # spatial pass wrote those entities into graph-v5; active projects now park
    # directly at the upload/reference gate without creating that mirror.
    "reference_build": None,
    # Media-style change on a project that has already rendered. Authoring is
    # untouched — the story did not change, only how it is drawn.
    "media_restyle": None,
    # Free swaps and branch restores complete entirely inside the queue's
    # durable prelaunch fence. The claimed row deliberately has no child.
    "media_style_change": None,
    **{
        contract.continue_operation: contract.resume_phase
        for contract in GATE_CONTRACTS_BY_NAME.values()
    },
    # Keep this after the contract expansion: the legacy pre-assets contract
    # also names preproduction_build and would otherwise restore phase 2.
    "preproduction_build": None,
    # Pictures are authored during script_generation. Frames only consume
    # the packaged handoff; do not invoke Story Atom again.
    "frame_generation": None,
}
# Native media render executed after (or instead of) the authoring phase.
RENDER_BY_OPERATION = {
    "atom_outline": None,
    "skeleton_generation": None,  # deprecated alias
    "preproduction_build": None,
    "reference_build": "references",
    "script_generation": None,
    "frame_generation": "frames",
    "video_generation": "clips",
    "export": "export",
    "media_restyle": "restyle",
    "media_style_change": None,
}
# UI target-phase fallback (jobs enqueued without an explicit operation).
# Job/operation key is authoritative. Bare target 5 is omitted on purpose:
# script_generation and frame_generation share that number, so the fallback
# must fail closed instead of defaulting to frames.
OPERATION_BY_UI_TARGET = {
    1: "atom_outline",
    2: "preproduction_build",
    3: "preproduction_build",
    4: "reference_build",
    6: "video_generation",
    7: "export",
}
# Validated no-child parks. preproduction_build exits 0 only after the
# entity-review park fact is recorded or confirmed. media_style_change is
# already finished inside the durable prelaunch fence.
PARK_ONLY_OPERATIONS = frozenset({"preproduction_build"})
FENCE_COMPLETED_OPERATIONS = frozenset({"media_style_change"})


def normalize_pipeline_operation(operation: str | None) -> str | None:
    """Map legacy job keys onto the canonical product operation names."""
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
        help="Execute the already-authored revision without rerunning its Story Atom stage",
    )
    parser.add_argument("--compat-through-export", action="store_true")
    parser.add_argument(
        "--expected-authoring-revision",
        default="",
        help="Refuse paid media when Story Atom no longer matches this revision",
    )
    # Comic scope active: schedule the pages render (and the export that
    # assembles the pages zip + PDF) inside the phase-6 job.
    parser.add_argument("--comic-pages", action="store_true")
    # Opt-in: scope media renders to graph-v5 DirtyRecords instead of the
    # full operation (full renders remain the default everywhere).
    parser.add_argument("--dirty-only", action="store_true")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="Restrict paid media children to these durable item ids",
    )
    return parser.parse_args(argv)


def _operation(args: argparse.Namespace) -> str | None:
    if args.operation:
        return normalize_pipeline_operation(args.operation)
    return _operation_from_ui_target(args.target_phase)


def _operation_from_ui_target(target_phase: int) -> str | None:
    """Phase-only fallback through resolve_rung (both numbering schemes)."""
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


def _base_command(args: argparse.Namespace) -> list[str]:
    return [
        sys.executable,
        "-m",
        "pipeline.ensemble.cli",
        "--project-dir",
        str(args.project_dir),
        "--sync-ui-approvals",
        "--approval-actor",
        "studio-user",
    ]


def _phase_command(args: argparse.Namespace, phase: int) -> list[str]:
    story_atom_stage = {1: 1, 3: 3, 4: 4, 5: 5}.get(phase)
    if story_atom_stage is not None:
        command = [
            sys.executable,
            "-m",
            "pipeline.storyatom",
            "--project-dir",
            str(args.project_dir),
            "--stage",
            str(story_atom_stage),
        ]
        # The wiki is a story/script deliverable. Media authoring stages 4 and
        # 5 must reach their renderer immediately: stage 4's wave 8 already
        # packages the graph, and running `storyatom package` again here can
        # consume minutes and gigabytes before the first image-provider call.
        # Keep the existing wiki harvest on outline/script authoring only.
        if story_atom_stage in {1, 3}:
            command.append("--package-wiki")
        return command
    return [
        *_base_command(args),
        "--from-phase",
        "0" if phase == 1 else str(phase),
        "--through-phase",
        str(phase),
    ]


def _render_command(
    args: argparse.Namespace,
    render: str,
    *,
    only: Sequence[str] | None = None,
) -> list[str]:
    # Every media operation executes directly from Story Atom plus Morpheus
    # production state.
    if render in {"references", "frames", "clips", "pages", "export", "restyle"}:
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
            command.extend(
                ["--expected-authoring-revision", expected_revision]
            )
        force_phase6 = str(os.getenv("MORPHEUSWIRE_FORCE_PHASE6_REGEN") or "").strip().lower()
        if render in {"clips", "pages"} and force_phase6 in {"1", "true", "yes", "on"}:
            command.append("--force")
        targets = getattr(args, "only", ()) if only is None else only
        for target in dict.fromkeys(
            str(item).strip() for item in targets if str(item).strip()
        ):
            command.extend(["--only", target])
        return command
    raise ValueError(f"unsupported native media operation: {render}")


def build_command_plan(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """Return the ordered (stage_label, command) children for this operation."""
    operation = _operation(args)
    if operation is None:
        return []
    plan: list[tuple[str, list[str]]] = []
    render = RENDER_BY_OPERATION[operation]
    phase = DIRECT_PHASE_BY_OPERATION[operation]
    requested_only = tuple(getattr(args, "only", ()) or ())
    targeted_media_retry = bool(
        requested_only and render not in {None, "export", "restyle"}
    )
    if targeted_media_retry:
        _require_expected_authoring_revision(args)
    if phase is not None and not targeted_media_retry and not bool(
        getattr(args, "media_only", False)
    ):
        label = "Spatial_build_phase_2" if phase == 2 else f"Story_Atom_authoring_stage_{phase}"
        plan.append((label, _phase_command(args, phase)))
        if operation == "script_generation":
            # Story Atom authors picture leaves here so the later frames job
            # is a consume-only render against a frozen packaged revision.
            plan.append(("Story_Atom_authoring_stage_4", _phase_command(args, 4)))
    if render is None:
        return plan
    if targeted_media_retry:
        # A retry target is already-authored media. Do not rerun Story Atom or
        # widen to the whole paid stage. The same dependency scopes used for
        # authorization become ordered CLI children so missing references and
        # stills are repaired before the failed frame/clip/page itself.
        from pipeline.media.items import paid_stage_scopes_for_job

        render_by_stage = {
            "references": "references",
            "frames": "frames",
            "clips": "clips",
            "pages": "pages",
        }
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
                f"targeted media retry for {operation} has no executable paid scope"
            )
        return plan
    if render == "restyle":
        # The sidecar authorizes the clip child from this same classifier.  A
        # comic-only project (or a package family with no executable clips)
        # therefore stops after its still conversion instead of entering an
        # unpriced clips command that must fail at runtime.
        from pipeline.ensemble.spend import stage_spend_required

        plan.append(("Native_media_restyle", _render_command(args, "restyle")))
        if stage_spend_required(None, "clips", project_dir=args.project_dir):
            clip_command = _render_command(args, "clips")
            plan.append(("Native_media_render_clips", clip_command))
        return plan
    if render != "clips":
        if render == "frames":
            # Stage 4 is still real authoring for a comic: Story Atom lays out
            # its panels and pages here.  The paid Morpheus unit is the whole
            # page, though, so a comic-only project has no frame render lane.
            # The gate/spawn planners already use this same scope-aware answer;
            # the child plan must agree or it authors the complete issue and
            # then dies on ``frames plan has no payable items``.
            from pipeline.media.items import paid_stages_for_job

            if "frames" not in paid_stages_for_job(args.project_dir, operation):
                return plan
        plan.append((f"Native_media_render_{render}", _render_command(args, render)))
        return plan
    # Phase-6 render ladder per active scope mix: video scopes render clips,
    # the comic scope renders pages, and the export assembles every active
    # deliverable (render_export handles comic-only). Comic-only mixes skip
    # the clip render entirely — the scoped plan has no payable clips.
    if not (args.comic_pages and not args.compat_through_export):
        plan.append(("Native_media_render_clips", _render_command(args, "clips")))
    if args.comic_pages:
        plan.append(("Native_media_render_pages", _render_command(args, "pages")))
    # Export is NOT chained here. Northstar stage 5 ends at GATE video
    # (video_review / videoApprovedAt) and stage 6 export is that gate's
    # continuation, so assembling the MP4 / comic zip / PDF inside the clip job
    # shipped deliverables with no human approval boundary. Export now runs as
    # its own operation, routed by ensemble_next_operation once video is
    # approved.
    return plan


def _with_expected_revision(command: list[str], revision: str) -> list[str]:
    """Point an already-built media child at Story Atom's packaged stamp."""
    rewritten = list(command)
    flag = "--expected-authoring-revision"
    value = str(revision or "").strip()
    if not value:
        return rewritten
    if flag in rewritten:
        rewritten[rewritten.index(flag) + 1] = value
    else:
        rewritten.extend([flag, value])
    return rewritten


async def _run_child(command: list[str], active: dict[str, asyncio.subprocess.Process]) -> int:
    process = await asyncio.create_subprocess_exec(*command, **isolated_process_kwargs())
    active["process"] = process
    try:
        return await process.wait()
    finally:
        active.pop("process", None)



def _complete_entity_review_park(args: argparse.Namespace) -> int:
    """Exit 0 only after the entity-review park is valid and will not re-queue.

    ``spatial_ready`` is true when spatial is bypassed. Stamp the park fact
    only if spatial is enabled, so ``ensemble_next_operation`` cannot enqueue
    ``preproduction_build`` again. Never runs the retired phase-2 writer.
    """
    from web.workspace_progress_v5 import spatial_bypassed

    if not spatial_bypassed():
        try:
            _stamp_entity_park_fact(args.project_dir)
        except Exception as exc:  # noqa: BLE001 - deterministic worker signal
            print(f"FAIL: entity_review_park_unconfirmed: {exc}", flush=True)
            return 2
    print(
        f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
        "label=Entity_review_park",
        flush=True,
    )
    return 0


def _stamp_entity_park_fact(project_dir: Path) -> None:
    """Make spatial_ready true without reviving the spatial writer."""
    import json

    path = Path(project_dir) / "graph" / "narrative_graph.v5.json"
    if not path.is_file():
        raise RuntimeError("graph missing; cannot stamp entity-review park")
    graph = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(graph, dict):
        raise RuntimeError("graph unreadable; cannot stamp entity-review park")
    world = graph.get("spatial_world")
    world = dict(world) if isinstance(world, dict) else {}
    if str(world.get("status") or "") not in {"built", "failed"}:
        world["status"] = "failed"
        graph["spatial_world"] = world
        payload = json.dumps(graph, indent=2, ensure_ascii=False) + "\n"
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(path)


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

    plan = build_command_plan(args)
    operation = _operation(args) or ""
    if not plan:
        if operation == "frame_generation":
            print(
                f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} "
                "label=Consume_only_no_frame_render",
                flush=True,
            )
            return 0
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
    for index, (stage_label, command) in enumerate(plan):
        if operation == "atom_outline":
            stage_label = f"{stage_label}_atom_outline_story_atom_1_4"
        print(
            f"SUBSTAGE phase={args.target_phase} stage={PIPELINE_ENGINE} label={stage_label}",
            flush=True,
        )
        future_media_child = any(
            next_label.startswith("Native_media_")
            for next_label, _next_command in plan[index + 1 :]
        )
        if stage_label.startswith("Native_media_"):
            try:
                _require_expected_authoring_revision(args)
            except Exception as exc:  # noqa: BLE001 - deterministic worker signal
                print(f"FAIL: {exc}", flush=True)
                return 75
        code = await _run_child(command, active)
        if code != 0:
            return code
        if (
            stage_label.startswith("Story_Atom_authoring_stage_")
            and future_media_child
        ):
            from pipeline.storyatom.consumption import resolve_presentation_revision

            packaged, _source, _available = resolve_presentation_revision(
                args.project_dir
            )
            new_revision = str(packaged or "").strip()
            if not new_revision:
                from pipeline.storyatom.adapter import current_authoring_revision

                new_revision = str(
                    current_authoring_revision(args.project_dir) or ""
                ).strip()
            old_revision = str(
                getattr(args, "expected_authoring_revision", "") or ""
            ).strip()
            if not new_revision:
                print(
                    "FAIL: authoring_revision_replan_required: "
                    f"old={old_revision} new=missing",
                    flush=True,
                )
                return 75
            # Story Atom just packaged the next wave. Morpheus does not rewrite
            # that graph. Adopt the stamped authoring_revision and continue
            # into consume-only media in this same claim.
            if new_revision != old_revision:
                print(
                    "AUTHORING_REVISION_ADOPTED "
                    f"old={old_revision or 'none'} new={new_revision} "
                    f"operation={operation}",
                    flush=True,
                )
                args.expected_authoring_revision = new_revision
                plan[index + 1 :] = [
                    (next_label, _with_expected_revision(next_command, new_revision))
                    for next_label, next_command in plan[index + 1 :]
                ]
        if stop_requested.is_set():
            return 130
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main_async(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DIRECT_PHASE_BY_OPERATION",
    "FENCE_COMPLETED_OPERATIONS",
    "OPERATION_BY_UI_TARGET",
    "PARK_ONLY_OPERATIONS",
    "RENDER_BY_OPERATION",
    "build_command_plan",
    "normalize_pipeline_operation",
    "main",
    "parse_args",
]
