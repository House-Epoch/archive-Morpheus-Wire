from __future__ import annotations

from pathlib import Path

from pipeline.ensemble.worker_bridge import (
    _compatibility_command,
    _direct_phase,
    _ensemble_command,
    parse_args,
)


def _args(operation: str, target_phase: int = 5):
    return parse_args(
        [
            "--project-dir",
            str(Path("/projects/project_1")),
            "--project-id",
            "project_1",
            "--target-phase",
            str(target_phase),
            "--operation",
            operation,
            "--orchestrator-path",
            str(Path("/repo/pipeline/orchestrator.py")),
        ]
    )


def test_reference_operation_only_runs_compatibility_renderer() -> None:
    args = _args("reference_build", target_phase=4)

    assert _direct_phase(args) is None
    assert _ensemble_command(args) is None
    assert _compatibility_command(args) is not None


def test_script_operation_runs_phase_three_without_legacy_compatibility() -> None:
    args = _args("script_generation")

    command = _ensemble_command(args)
    assert _direct_phase(args) == 3
    assert command is not None
    assert command[command.index("--from-phase") + 1] == "3"
    assert command[command.index("--through-phase") + 1] == "3"
    assert _compatibility_command(args) is None


def test_frame_operation_runs_direct_phase_four_then_compatibility_media() -> None:
    args = _args("frame_generation")

    command = _ensemble_command(args)
    assert _direct_phase(args) == 4
    assert command is not None
    assert command[command.index("--through-phase") + 1] == "4"
    assert _compatibility_command(args) is not None


def test_video_operation_runs_direct_phase_five() -> None:
    args = _args("video_generation", target_phase=6)

    command = _ensemble_command(args)
    assert _direct_phase(args) == 5
    assert command is not None
    assert command[command.index("--through-phase") + 1] == "5"
