from __future__ import annotations

from workers import supabase_pipeline_worker as worker


def test_worker_skeleton_command_runs_phase_1_directly() -> None:
    command = worker._build_pipeline_command("project-test", 1, skeleton_only=True)

    assert "--phase" in command
    assert command[command.index("--phase") + 1] == "1"
    assert "--skeleton-only" in command
    assert "--resume" not in command


def test_worker_preproduction_command_runs_phase_3_directly() -> None:
    command = worker._build_pipeline_command("project-test", 3)

    assert "--phase" in command
    assert command[command.index("--phase") + 1] == "3"
    assert "--resume" not in command


def test_worker_reference_command_runs_phase_4_directly() -> None:
    command = worker._build_pipeline_command("project-test", 4)

    assert "--phase" in command
    assert command[command.index("--phase") + 1] == "4"
    assert "--resume" not in command


def test_worker_frame_checkpoint_requests_sync_without_timeout_state() -> None:
    state = worker.JobProgressState(target_phase=5)

    state.apply_checkpoint(
        {
            "kind": "frame",
            "id": "f_001",
            "status": "succeeded",
            "path": "frames/composed/f_001.png",
        }
    )

    assert state.sync_requested is True
