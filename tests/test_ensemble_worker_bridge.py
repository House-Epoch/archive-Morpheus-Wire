"""The worker bridge runs the v0.2.1 ensemble exclusively — no legacy child.

Scenes tell beats what to do, beats are separate per-scene agent calls, and
frames are mechanical; the retired REP/legacy orchestrator must never appear
in any operation's command plan.
"""
from __future__ import annotations

from pathlib import Path

import pipeline.ensemble.worker_bridge as worker_bridge
from pipeline.ensemble.worker_bridge import build_command_plan, parse_args


def _args(
    operation: str | None,
    target_phase: int = 5,
    *,
    compat_export: bool = False,
    comic_pages: bool = False,
):
    argv = [
        "--project-dir",
        str(Path("/projects/project_1")),
        "--project-id",
        "project_1",
        "--target-phase",
        str(target_phase),
    ]
    if operation:
        argv.extend(["--operation", operation])
    if compat_export:
        argv.append("--compat-through-export")
    if comic_pages:
        argv.append("--comic-pages")
    return parse_args(argv)


def _flag_value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1]


def test_no_operation_ever_invokes_the_legacy_orchestrator() -> None:
    for operation in worker_bridge.DIRECT_PHASE_BY_OPERATION:
        for _, command in build_command_plan(_args(operation, target_phase=6)):
            assert "orchestrator.py" not in " ".join(command)
            assert command[1:3] == ["-m", "pipeline.ensemble.cli"]


def test_atom_outline_operation_runs_phases_zero_through_one() -> None:
    """atom_outline (Story Atom 1–4) maps to ensemble authoring through phase 1."""
    plan = build_command_plan(_args("atom_outline", target_phase=1))
    assert len(plan) == 1
    label, command = plan[0]
    assert label == "Graph-v5_authoring_phase_1"
    assert _flag_value(command, "--from-phase") == "0"
    assert _flag_value(command, "--through-phase") == "1"


def test_legacy_skeleton_generation_alias_maps_to_atom_outline() -> None:
    plan = build_command_plan(_args("skeleton_generation", target_phase=1))
    assert len(plan) == 1
    assert _flag_value(plan[0][1], "--through-phase") == "1"


def test_preproduction_operation_runs_phase_two_only() -> None:
    plan = build_command_plan(_args("preproduction_build", target_phase=3))
    assert [label for label, _ in plan] == ["Graph-v5_authoring_phase_2"]
    assert _flag_value(plan[0][1], "--through-phase") == "2"


def test_reference_operation_runs_native_reference_render() -> None:
    plan = build_command_plan(_args("reference_build", target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    assert _flag_value(plan[0][1], "--render") == "references"


def test_script_operation_runs_phase_three_per_scene_beats() -> None:
    plan = build_command_plan(_args("script_generation"))
    assert [label for label, _ in plan] == ["Graph-v5_authoring_phase_3"]
    assert _flag_value(plan[0][1], "--from-phase") == "3"
    assert _flag_value(plan[0][1], "--through-phase") == "3"


def test_frame_operation_runs_mechanical_phase_four_then_native_render() -> None:
    plan = build_command_plan(_args("frame_generation"))
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_4",
        "Native_media_render_frames",
    ]
    assert _flag_value(plan[0][1], "--through-phase") == "4"
    assert _flag_value(plan[1][1], "--render") == "frames"


def test_video_operation_runs_phase_five_then_native_clips() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6))
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_5",
        "Native_media_render_clips",
    ]
    assert _flag_value(plan[1][1], "--render") == "clips"


def test_video_compat_flag_runs_verified_graph_v5_export() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6, compat_export=True))
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_5",
        "Native_media_render_clips",
        "Graph-v5_final_export",
    ]
    assert _flag_value(plan[2][1], "--render") == "export"


def test_film_comic_mix_renders_pages_between_clips_and_export() -> None:
    plan = build_command_plan(
        _args("video_generation", target_phase=6, compat_export=True, comic_pages=True)
    )
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_5",
        "Native_media_render_clips",
        "Native_media_render_pages",
        "Graph-v5_final_export",
    ]
    assert _flag_value(plan[2][1], "--render") == "pages"
    assert _flag_value(plan[3][1], "--render") == "export"


def test_comic_only_renders_pages_then_export_without_clips() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6, comic_pages=True))
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_5",
        "Native_media_render_pages",
        "Graph-v5_final_export",
    ]
    assert _flag_value(plan[1][1], "--render") == "pages"
    assert _flag_value(plan[2][1], "--render") == "export"


def test_ui_target_phase_fallback_maps_to_operations() -> None:
    plan = build_command_plan(_args(None, target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    plan = build_command_plan(_args(None, target_phase=6))
    assert [label for label, _ in plan] == [
        "Graph-v5_authoring_phase_5",
        "Native_media_render_clips",
    ]
