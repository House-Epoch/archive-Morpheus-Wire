from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path

from web.sidecar_pipeline_jobs import (
    build_pipeline_job_command,
    default_job_complete_message,
    default_job_name,
    default_job_running_message,
    parse_utc_datetime,
    pipeline_job_status_from_row,
    pipeline_status_for_phase,
    queue_completion_covers_dirty_state,
    stop_phase_and_approvals_for_target_phase,
)


def test_pipeline_job_labels_and_statuses() -> None:
    assert pipeline_status_for_phase(2) == "generating_assets"
    assert pipeline_status_for_phase(4) == "generating_references"
    assert pipeline_status_for_phase(5, "script_generation") == "generating_script"
    assert pipeline_status_for_phase(5) == "generating_frames"
    assert pipeline_status_for_phase(6) == "generating_video"
    assert default_job_name("preproduction_build", 3) == "Spatial Scene Plan"
    assert default_job_name("script_generation", 5) == "Script Authoring"
    assert default_job_name("frame_generation", 5) == "Story Atom Frame Images"
    assert default_job_name("custom_job", 9) == "Custom Job"
    assert default_job_running_message("preproduction_build", 3, 2) == "Building the spatial scene plan..."
    assert default_job_running_message("script_generation", 5, 5) == "Authoring per-scene beats for script review..."
    assert default_job_running_message("video_generation", 6, 6) == "Rendering film clips from approved frames..."
    assert default_job_complete_message("reference_build", 4) == "Entity reference rendering completed"
    assert default_job_complete_message("script_generation", 5) == "Script authoring completed"


def test_build_pipeline_job_command_routes_video_through_export() -> None:
    orchestrator = Path("/repo/pipeline/orchestrator.py")

    assert build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=orchestrator,
        project_id="project_1",
        target_phase=6,
    ) == [
        "/usr/bin/python",
        str(orchestrator),
        "--project",
        "project_1",
        "--resume",
        "--through-phase",
        "7",
        "--live",
    ]
    assert build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=orchestrator,
        project_id="project_1",
        target_phase=1,
        skeleton_only=True,
    )[-4:] == ["--phase", "1", "--skeleton-only", "--live"]


def test_build_pipeline_job_command_routes_preproduction_through_resume() -> None:
    orchestrator = Path("/repo/pipeline/orchestrator.py")

    assert build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=orchestrator,
        project_id="project_1",
        target_phase=3,
    ) == [
        "/usr/bin/python",
        str(orchestrator),
        "--project",
        "project_1",
        "--resume",
        "--through-phase",
        "3",
        "--live",
    ]
    assert build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=orchestrator,
        project_id="project_1",
        target_phase=4,
    )[-4:] == ["--resume", "--through-phase", "4", "--live"]


def test_build_pipeline_job_command_routes_v021_project_operation_through_worker_bridge(tmp_path: Path) -> None:
    project = tmp_path / "project_1"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v0_2_1"}),
        encoding="utf-8",
    )
    command = build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=Path("/repo/pipeline/orchestrator.py"),
        project_id="project_1",
        target_phase=5,
        operation="script_generation",
        project_dir=project,
    )
    assert command[:3] == ["/usr/bin/python", "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "5"
    assert command[command.index("--operation") + 1] == "script_generation"
    assert command[command.index("--project-dir") + 1] == str(project)


def _ensemble_project(
    tmp_path: Path,
    *,
    scope: str | None,
    project_scopes: list[str] | None = None,
) -> Path:
    project = tmp_path / "project_1"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    config: dict[str, object] = {"pipelineEngine": "ensemble_v0_2_1"}
    if project_scopes is not None:
        config["projectScopes"] = project_scopes
    (source_dir / "onboarding_config.json").write_text(json.dumps(config), encoding="utf-8")
    if scope is not None:
        graph_dir = project / "graph"
        graph_dir.mkdir(parents=True)
        (graph_dir / "narrative_graph.v5.json").write_text(
            json.dumps({"schema_version": 5, "project": {"scope": scope}}),
            encoding="utf-8",
        )
    return project


def _phase6_command(project: Path) -> list[str]:
    return build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=Path("/repo/pipeline/orchestrator.py"),
        project_id="project_1",
        target_phase=6,
        operation="video_generation",
        project_dir=project,
    )


def test_build_pipeline_job_command_gates_export_on_video_render_scopes(tmp_path: Path) -> None:
    # Comic-only: no video deliverable, so the final-export step (which is
    # pinned to fail for comic-only) must never be scheduled.
    comic_only = _phase6_command(_ensemble_project(tmp_path / "comic", scope="comic"))
    assert comic_only[:3] == ["/usr/bin/python", "-m", "pipeline.ensemble.worker_bridge"]
    assert "--compat-through-export" not in comic_only

    film = _phase6_command(_ensemble_project(tmp_path / "film", scope="film"))
    assert "--compat-through-export" in film

    # A comic primary with a trailer extra still renders video.
    trailer_mix = _phase6_command(
        _ensemble_project(
            tmp_path / "mix", scope="comic", project_scopes=["comic", "trailer"]
        )
    )
    assert "--compat-through-export" in trailer_mix

    # Missing graph defaults the primary scope to film (export kept).
    no_graph = _phase6_command(_ensemble_project(tmp_path / "legacy", scope=None))
    assert "--compat-through-export" in no_graph


def test_build_pipeline_job_command_schedules_comic_pages_for_comic_scopes(tmp_path: Path) -> None:
    # Comic-only: the pages render (and comic export) must be scheduled or
    # the deliverable can never exist; no clip-export compat flag.
    comic_only = _phase6_command(_ensemble_project(tmp_path / "comic", scope="comic"))
    assert "--comic-pages" in comic_only
    assert "--compat-through-export" not in comic_only

    # Film+comic mix: both lanes ship inside the one phase-6 job.
    film_comic = _phase6_command(
        _ensemble_project(
            tmp_path / "mix", scope="film", project_scopes=["film", "comic"]
        )
    )
    assert "--comic-pages" in film_comic
    assert "--compat-through-export" in film_comic

    # Pure film never schedules the pages render.
    film = _phase6_command(_ensemble_project(tmp_path / "film", scope="film"))
    assert "--comic-pages" not in film

    # Missing graph defaults to film: no comic lane for legacy-shaped projects.
    no_graph = _phase6_command(_ensemble_project(tmp_path / "legacy", scope=None))
    assert "--comic-pages" not in no_graph


def test_build_pipeline_job_command_accepts_v31_migration_alias(tmp_path: Path) -> None:
    project = tmp_path / "project_1"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": "ensemble_v3_1"}),
        encoding="utf-8",
    )

    command = build_pipeline_job_command(
        executable="/usr/bin/python",
        orchestrator_path=Path("/repo/pipeline/orchestrator.py"),
        project_id="project_1",
        target_phase=4,
        operation="reference_build",
        project_dir=project,
    )

    assert command[:3] == ["/usr/bin/python", "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--operation") + 1] == "reference_build"


def test_pipeline_job_status_from_row_projects_cached_queue_row() -> None:
    assert pipeline_job_status_from_row(None) is None
    assert pipeline_job_status_from_row({"status": ""}) is None

    projected = pipeline_job_status_from_row(
        {
            "status": "ERROR",
            "updated_at": "2026-05-01T00:00:00Z",
            "message": "Stopped",
            "payload": {"phaseNumbers": [6]},
            "cancel_requested": True,
        }
    )

    assert projected == {
        "status": "error",
        "updated_at": "2026-05-01T00:00:00Z",
        "message": "Stopped",
        "payload": {"phaseNumbers": [6]},
        "cancel_requested": True,
    }


def test_stop_phase_and_approvals_for_target_phase() -> None:
    assert stop_phase_and_approvals_for_target_phase(4) is None
    assert stop_phase_and_approvals_for_target_phase(5) == (
        5,
        ("timelineApprovedAt", "videoApprovedAt"),
    )
    assert stop_phase_and_approvals_for_target_phase(6) == (
        6,
        ("videoApprovedAt",),
    )
    assert stop_phase_and_approvals_for_target_phase(5, "script_generation") == (
        5,
        ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )


def test_parse_utc_datetime_normalizes_timezone() -> None:
    parsed = parse_utc_datetime("2026-05-01T12:30:00Z")

    assert parsed is not None
    assert parsed.tzinfo == timezone.utc
    assert parsed.isoformat() == "2026-05-01T12:30:00+00:00"
    assert parse_utc_datetime("not a datetime") is None


def test_queue_completion_covers_dirty_state() -> None:
    complete_row = {
        "status": "complete",
        "target_phase": 6,
        "updated_at": "2026-05-01T12:30:00Z",
    }

    assert queue_completion_covers_dirty_state(
        complete_row,
        target_phase=6,
        invalidations={"phase_5": {"dirtyAt": "2026-05-01T12:00:00Z"}},
    )
    assert not queue_completion_covers_dirty_state(
        complete_row,
        target_phase=6,
        invalidations={"phase_5": {"dirtyAt": "2026-05-01T12:31:00Z"}},
    )
    assert not queue_completion_covers_dirty_state(
        {"status": "complete", "target_phase": 5, "updated_at": "2026-05-01T12:30:00Z"},
        target_phase=6,
        invalidations={},
    )
