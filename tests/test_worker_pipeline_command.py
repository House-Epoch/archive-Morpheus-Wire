from __future__ import annotations

import json
from pathlib import Path

from workers import supabase_pipeline_worker as worker


def test_worker_skeleton_command_runs_phase_1_directly() -> None:
    command = worker._build_pipeline_command("project-test", 1, skeleton_only=True)

    assert command[1] == str(worker.ORCHESTRATOR_PATH)
    assert "--phase" in command
    assert command[command.index("--phase") + 1] == "1"
    assert "--skeleton-only" in command
    assert "--resume" not in command


def test_worker_preproduction_command_runs_resume_through_phase_3() -> None:
    command = worker._build_pipeline_command("project-test", 3)

    assert command[1] == str(worker.ORCHESTRATOR_PATH)
    assert "--resume" in command
    assert "--through-phase" in command
    assert command[command.index("--through-phase") + 1] == "3"
    assert "--phase" not in command


def test_worker_reference_command_runs_resume_through_phase_4() -> None:
    command = worker._build_pipeline_command("project-test", 4)

    assert command[1] == str(worker.ORCHESTRATOR_PATH)
    assert "--resume" in command
    assert "--through-phase" in command
    assert command[command.index("--through-phase") + 1] == "4"
    assert "--phase" not in command


def test_worker_routes_v021_operation_through_ensemble_bridge(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v0_2_1"}),
        encoding="utf-8",
    )
    command = worker._build_pipeline_command(
        "project-test",
        5,
        project_dir=project,
        operation="script_generation",
    )
    assert command[:3] == [worker.sys.executable, "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "5"
    assert command[command.index("--operation") + 1] == "script_generation"


def test_worker_accepts_v31_project_migration_alias(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v3_1"}),
        encoding="utf-8",
    )

    command = worker._build_pipeline_command(
        "project-test",
        3,
        project_dir=project,
        operation="preproduction_build",
    )

    assert command[:3] == [worker.sys.executable, "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--operation") + 1] == "preproduction_build"


def test_worker_video_command_requests_export_compatibility(tmp_path: Path) -> None:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v0_2_1"}),
        encoding="utf-8",
    )

    command = worker._build_pipeline_command("project-test", 6, project_dir=project)

    assert "--compat-through-export" in command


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


def test_stuck_progress_watchdog_fires_after_semantic_progress_stalls() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=6,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )
    payload = {
        "subStage": {"phase": "6", "stage": "6", "label": "Generating video clips"},
        "currentActivity": {"kind": "frame", "id": "f_016", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_015", "status": "succeeded"},
        "completedCount": 15,
        "failedCount": 0,
    }

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=0,
    )
    assert stuck is False
    assert idle == 0

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=599,
    )
    assert stuck is False
    assert idle == 599

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=81,
        message="Generating approved video clips (15/71 complete) · generate f_016",
        payload=payload,
        now_seconds=601,
    )
    assert stuck is True
    assert idle == 601


def test_stuck_progress_watchdog_resets_when_checkpoint_advances() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=6,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )
    payload = {
        "currentActivity": {"kind": "frame", "id": "f_016", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_015", "status": "succeeded"},
        "completedCount": 15,
        "failedCount": 0,
    }

    watchdog.observe(active_phase=6, progress=81, message="generate f_016", payload=payload, now_seconds=0)

    advanced_payload = {
        "currentActivity": {"kind": "frame", "id": "f_017", "action": "generate"},
        "lastCompleted": {"kind": "frame", "id": "f_016", "status": "succeeded"},
        "completedCount": 16,
        "failedCount": 0,
    }
    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=82,
        message="generate f_017",
        payload=advanced_payload,
        now_seconds=590,
    )
    assert stuck is False
    assert idle == 0

    stuck, idle, _ = watchdog.observe(
        active_phase=6,
        progress=82,
        message="generate f_017",
        payload=advanced_payload,
        now_seconds=1189,
    )
    assert stuck is False
    assert idle == 599


def test_stuck_progress_watchdog_ignores_disabled_phases() -> None:
    watchdog = worker.StuckProgressWatchdog(
        target_phase=1,
        threshold_seconds=600,
        enabled_phases={4, 5, 6},
    )

    stuck, idle, signature = watchdog.observe(
        active_phase=1,
        progress=20,
        message="long skeleton call",
        payload={"completedCount": 0, "failedCount": 0},
        now_seconds=1200,
    )

    assert stuck is False
    assert idle == 0
    assert signature == ""


def _write_onboarding(project: Path, payload: dict) -> None:
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(json.dumps(payload), encoding="utf-8")


def test_phase1_contract_accepts_ensemble_graph_v5_skeleton(tmp_path: Path) -> None:
    """Ensemble projects author graph-v5, not the retired REP outline files."""
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, "scenes": [{"title": "Dawn"}]}),
        encoding="utf-8",
    )
    assert worker._phase1_skeleton_success_contract_issues(project) == []


def test_phase1_contract_flags_missing_graph_for_ensemble(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    issues = worker._phase1_skeleton_success_contract_issues(project)
    assert issues == ["narrative_graph.v5.json missing or invalid after Stage 1 success"]


def test_phase1_contract_flags_sceneless_graph_for_ensemble(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, "scenes": []}),
        encoding="utf-8",
    )
    issues = worker._phase1_skeleton_success_contract_issues(project)
    assert issues == ["narrative_graph.v5.json has 0 scenes after Stage 1 success"]


def test_phase1_contract_rejects_non_list_scenes_for_ensemble(tmp_path: Path) -> None:
    """NarrativeGraphV5 defines scenes as a list; an object shape is invalid."""
    project = tmp_path / "project"
    _write_onboarding(project, {"pipelineEngine": "ensemble_v0_2_1"})
    graph_dir = project / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, "scenes": {"scene_1": {"title": "Dawn"}}}),
        encoding="utf-8",
    )
    issues = worker._phase1_skeleton_success_contract_issues(project)
    assert issues == ["narrative_graph.v5.json has 0 scenes after Stage 1 success"]


def test_phase1_contract_keeps_legacy_outline_check_for_legacy_projects(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _write_onboarding(project, {})
    issues = worker._phase1_skeleton_success_contract_issues(project)
    assert issues == ["outline_skeleton.md missing after Stage 1 success"]
