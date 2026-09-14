from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path

import pytest

from web.sidecar_pipeline_jobs import (
    REVISION_RETRACK_WAIT_COPY,
    build_pipeline_job_command,
    default_job_complete_message,
    default_job_name,
    default_job_running_message,
    failed_job_blocks_automatic_catchup,
    parse_utc_datetime,
    pipeline_job_status_from_row,
    pipeline_status_for_phase,
    prelaunch_failure_detail,
    producer_job_blocks_approval,
    producer_recovery_for_consumer,
    queue_completion_covers_dirty_state,
    row_is_prerequisite_refusal,
    row_is_revision_retrack,
    stale_lane_retry_targets,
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
    assert default_job_name("media_style_change", 6) == "Media Style Change"
    assert default_job_name("media_restyle", 6) == "Media Style Conversion"
    assert default_job_name("custom_job", 9) == "Custom Job"
    assert default_job_running_message("preproduction_build", 3, 2) == "Building the spatial scene plan..."
    assert default_job_running_message("script_generation", 5, 5) == "Authoring per-scene beats for script review..."
    assert default_job_running_message("video_generation", 6, 6) == "Rendering film clips from approved frames..."
    assert default_job_complete_message("reference_build", 4) == "Entity reference rendering completed"
    assert default_job_complete_message("script_generation", 5) == "Script authoring completed"
    assert default_job_running_message("media_style_change", 6, 6) == (
        "Applying the selected media style..."
    )
    assert default_job_complete_message("media_restyle", 6) == (
        "Media style conversion completed"
    )


def test_atom_outline_phase_list_follows_the_scope_plan() -> None:
    from web.sidecar_pipeline_jobs import atom_outline_phase_list

    # SA v1.5 outline plans are wave ids (adapter._SCOPE_STAGE_WAVES). Every
    # scope now stops before wave 4: the outline reads the source, and the cut
    # runs in stage 3 once the reference images are approved. So the phase list
    # an operator is shown is the same for all three.
    reading = "1 → 2 → 2.2 → 2.5 → 2.7 → 3 → 3.2 → 3.4 → 3.5"
    assert atom_outline_phase_list(["trailer"]) == reading
    assert atom_outline_phase_list(["comic"]) == reading
    assert atom_outline_phase_list(["film"]) == reading


def test_atom_outline_message_stays_silent_when_the_scope_is_unknown() -> None:
    from web.sidecar_pipeline_jobs import atom_outline_phase_list

    # Better no phase list than the film one: a cold summary that has not
    # resolved the scope must not assert a plan the project may not run.
    assert atom_outline_phase_list(None) == ""
    assert atom_outline_phase_list([]) == ""
    assert atom_outline_phase_list([""]) == ""
    assert default_job_running_message("atom_outline", 1, 1) == "Running Story Atom outline..."
    assert (
        default_job_running_message("atom_outline", 1, 1, ["trailer"])
        == "Running Story Atom outline (1 → 2 → 2.2 → 2.5 → 2.7 → 3 → 3.2 → 3.4 → 3.5)..."
    )


def test_build_pipeline_job_command_requires_a_project_dir() -> None:
    """Every job now runs through the worker bridge, which is project-scoped.

    These two cases used to assert the legacy `python orchestrator.py
    --project ... --through-phase N --live` shape. That routing is gone —
    build_pipeline_job_command always emits `-m pipeline.ensemble.worker_bridge`
    and reads the project's onboarding config to derive the phase-6 ladder, so
    a call without a project_dir has no scope to plan against and must fail
    loudly rather than emit a command that skips the per-scope flags.
    """
    with pytest.raises(ValueError, match="project_dir is required"):
        build_pipeline_job_command(
            executable="/usr/bin/python",
            project_id="project_1",
            target_phase=6,
        )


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
        project_id="project_1",
        target_phase=5,
        operation="script_generation",
        project_dir=project,
    )
    assert command[:3] == ["/usr/bin/python", "-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "5"
    assert command[command.index("--operation") + 1] == "script_generation"
    assert command[command.index("--project-dir") + 1] == str(project)


def _phase6_command(project: Path) -> list[str]:
    # No orchestrator_path: the command runs the worker bridge as a module
    # (`-m pipeline.ensemble.worker_bridge`), so build_pipeline_job_command
    # stopped taking a script path. Passing it made every scope assertion
    # below die on a TypeError before it could check anything.
    return build_pipeline_job_command(
        executable="/usr/bin/python",
        project_id="project_1",
        target_phase=6,
        operation="video_generation",
        project_dir=project,
    )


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
        "execution": {
            "state": "paused",
            "readiness": None,
            "reasonCode": "job_cancelled",
            "failureOwner": None,
            "requiresUserInput": None,
            "recoveryMode": None,
            "displayMessage": "Generation is paused.",
            "action": "resume",
            "retryable": True,
            "lane": None,
            "jobKey": None,
            "packageId": None,
            "revisions": {
                "current": None,
                "package": None,
                "input": None,
                "expected": None,
                "retryScope": None,
                "match": None,
            },
            "revisionState": None,
            "replanRequired": False,
            "resolutionAction": None,
            "fence": None,
            "updatedAt": "2026-05-01T00:00:00Z",
        },
    }


def test_pipeline_job_status_converts_authoring_revision_failure_to_replanning() -> None:
    projected = pipeline_job_status_from_row(
        {
            "id": "row-1",
            "job_key": "video_generation",
            "status": "error",
            "expected_authoring_revision": "rev-a",
            "retry_scope_revision": "rev-a",
            "payload": {
                "failure_cause": "authoring_revision_mismatch",
                "currentAuthoringRevision": "rev-b",
                "input_authoring_revision": "rev-a",
                "revisionState": "stale",
                "replanRequired": True,
                "resolutionAction": "retry_current_revision",
                "execution_lane": "video_v2_package",
            },
        }
    )

    assert projected is not None
    assert projected["execution"] == {
        "state": "replanning",
        "readiness": "stale",
        "reasonCode": "authoring_revision_mismatch",
        "failureOwner": "morpheus",
        "requiresUserInput": None,
        "recoveryMode": None,
        "displayMessage": "Story changes need a new plan. Resume this step to continue.",
        "action": "retry",
        "retryable": True,
        "lane": "video_v2_package",
        "jobKey": "video_generation",
        "packageId": None,
        "revisions": {
            "current": "rev-b",
            "package": None,
            "input": "rev-a",
            "expected": "rev-a",
            "retryScope": "rev-a",
            "match": False,
        },
        "revisionState": "stale",
        "replanRequired": True,
        "resolutionAction": "retry_current_revision",
        "fence": None,
        "updatedAt": None,
    }


def test_pipeline_job_status_surfaces_safe_file_hydration_failure() -> None:
    projected = pipeline_job_status_from_row(
        {
            "job_key": "atom_outline",
            "status": "error",
            "message": (
                "Pipeline job failed (exit 1, unknown): FileNotFoundError: "
                "[Errno 2] No such file or directory: "
                "'C:\\private\\member\\project'"
            ),
            "payload": {"failure_cause": "unknown"},
        }
    )

    assert projected is not None
    execution = projected["execution"]
    assert execution["state"] == "failed"
    assert execution["reasonCode"] == "project_files_missing"
    assert execution["failureClass"] == "FileNotFoundError"
    assert execution["displayMessage"] == (
        "This operation could not find a required project file. Verify the "
        "project's durable data, then retry."
    )
    assert "C:\\private" not in repr(execution)


def test_pipeline_job_status_explains_classified_windows_path_limit() -> None:
    projected = pipeline_job_status_from_row(
        {
            "job_key": "atom_outline",
            "status": "error",
            "message": "Pipeline job failed (exit 1, project_path_too_long)",
            "payload": {"failure_cause": "project_path_too_long"},
        }
    )

    assert projected is not None
    execution = projected["execution"]
    assert execution["reasonCode"] == "project_path_too_long"
    assert execution["displayMessage"] == (
        "A generated project path exceeded the local Windows path limit. "
        "Restart local development with a shorter data directory, then retry."
    )


def test_revision_retrack_does_not_block_approval_when_the_gate_fact_is_true() -> None:
    leftover = {
        "job_key": "script_generation",
        "status": "running",
        "payload": {
            "failure_cause": "authoring_revision_mismatch",
            "replanRequired": True,
        },
    }
    assert row_is_revision_retrack(leftover) is True
    assert producer_job_blocks_approval(leftover, fact_true=True) is False
    assert producer_job_blocks_approval(leftover, fact_true=False) is True


def test_leftover_producer_error_does_not_block_approval_when_fact_is_true() -> None:
    leftover = {
        "job_key": "reference_build",
        "status": "error",
        "payload": {"failure_cause": "worker_gate_contract_failed"},
    }
    assert producer_job_blocks_approval(leftover, fact_true=True) is False
    assert producer_job_blocks_approval(leftover, fact_true=False) is True


def test_stale_prerequisite_refusal_does_not_block_catchup_when_fact_is_true() -> None:
    leftover = {
        "job_key": "script_generation",
        "status": "error",
        "message": "Worker error: worker_prerequisite_incomplete: reference_build status is error",
        "payload": {"failure_cause": "worker_prerequisite_incomplete"},
    }
    assert row_is_prerequisite_refusal(leftover) is True
    assert failed_job_blocks_automatic_catchup(
        leftover, producer_fact_ready=True
    ) is False
    assert failed_job_blocks_automatic_catchup(
        leftover, producer_fact_ready=False
    ) is True


def test_stale_lane_retry_targets_are_the_fingerprint_replan_ids() -> None:
    assert producer_recovery_for_consumer("script_generation") == (
        "reference_build",
        4,
        "references",
    )
    assert stale_lane_retry_targets(
        {
            "references": {
                "ready": False,
                "action": "replan",
                "reasonCode": "artifact_fingerprint_changed",
                "retryTargets": ["pkg_cast_mei"],
            }
        },
        "references",
    ) == ["pkg_cast_mei"]
    assert stale_lane_retry_targets(
        {"references": {"ready": True, "retryTargets": ["pkg_cast_mei"]}},
        "references",
    ) == []


def test_frame_and_video_consumers_recover_from_reference_build() -> None:
    assert producer_recovery_for_consumer("frame_generation") == (
        "reference_build",
        5,
        "references",
    )
    assert producer_recovery_for_consumer("video_generation") == (
        "frame_generation",
        5,
        "frames",
    )
    assert stale_lane_retry_targets(
        {
            "references": {
                "ready": False,
                "stale": ["pkg_cast_mei"],
                "retryTargets": ["pkg_cast_mei"],
            }
        },
        "references",
    ) == ["pkg_cast_mei"]


def test_provider_transient_window_does_not_block_catchup() -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    leftover = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": (now - timedelta(seconds=120)).isoformat(),
            "replicateRetryAttempt": 1,
            "failedItemIds": ["pkg_xtr_ernie_freeman"],
        },
        "message": "Things are busy right now. Retrying leftover references shortly.",
    }
    assert failed_job_blocks_automatic_catchup(
        leftover, producer_fact_ready=False
    ) is False


def test_provider_transient_waiting_projects_as_blocked_wait() -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    row = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": (now - timedelta(seconds=120)).isoformat(),
            "replicateRetryAttempt": 1,
            "resolutionAction": "wait_provider_retry",
        },
        "message": "Things are busy right now. Retrying leftover references shortly.",
    }
    execution = pipeline_job_status_from_row(row)["execution"]
    assert execution["state"] == "blocked"
    assert execution["reasonCode"] == "provider_transient"
    assert execution["action"] == "wait"
    assert execution["resolutionAction"] == "wait_provider_retry"


def test_provider_transient_after_retry_window_asks_for_manual_retry() -> None:
    row = {
        "status": "error",
        "job_key": "video_generation",
        "updated_at": "2026-01-01T00:30:00+00:00",
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": "2026-01-01T00:00:00+00:00",
            "replicateRetryAttempt": 6,
        },
    }

    execution = pipeline_job_status_from_row(row)["execution"]

    assert execution["state"] == "failed"
    assert execution["action"] == "retry"
    assert execution["displayMessage"] == (
        "Things are busy right now. Try again when provider capacity recovers."
    )
    assert execution["retryable"] is True


def test_leftover_story_atom_clips_wait_without_try_again() -> None:
    row = {
        "job_key": "video_generation",
        "status": "error",
        "payload": {
            "failure_cause": "waiting_for_story_atom",
            "failedItemIds": ["clip_scene_0002_0002", "clip_scene_0003_0001"],
            "retryTargets": [],
        },
        "message": "Some clips are waiting for Story Atom. Ready clips already rendered.",
    }
    execution = pipeline_job_status_from_row(row)["execution"]
    assert execution["state"] == "blocked"
    assert execution["reasonCode"] == "waiting_for_story_atom"
    assert execution["action"] == "wait"
    assert execution["resolutionAction"] == "wait_story_atom"
    assert execution["retryable"] is False
    assert execution["failureOwner"] == "story_atom"


def test_media_authorization_failure_is_owned_by_morpheus() -> None:
    row = {
        "job_key": "frame_generation",
        "status": "error",
        "payload": {"failure_cause": "media_authorization_missing"},
    }

    execution = pipeline_job_status_from_row(row)["execution"]

    assert execution["state"] == "failed"
    assert execution["failureOwner"] == "morpheus"
    assert "Morpheus received the authored package" in execution["displayMessage"]


def test_payable_leftover_clips_wait_without_retry() -> None:
    row = {
        "job_key": "video_generation",
        "status": "error",
        "payload": {
            "failure_cause": "waiting_for_story_atom",
            "failedItemIds": ["clip_scene_0004_0001"],
            "retryTargets": ["clip_scene_0004_0001"],
        },
        "message": "Some clips are waiting for Story Atom. Ready clips already rendered.",
    }
    execution = pipeline_job_status_from_row(row)["execution"]
    assert execution["state"] == "blocked"
    assert execution["retryable"] is False
    assert execution["action"] == "wait"
    assert execution["resolutionAction"] == "wait_story_atom"


def test_genuine_provider_failure_still_blocks_catchup() -> None:
    failed = {
        "job_key": "script_generation",
        "status": "error",
        "message": "Provider refused the prompt",
        "payload": {"failure_cause": "provider_error"},
    }
    assert row_is_prerequisite_refusal(failed) is False
    assert failed_job_blocks_automatic_catchup(
        failed, producer_fact_ready=True
    ) is True


def test_plain_running_producer_still_blocks_approval() -> None:
    running = {"job_key": "script_generation", "status": "running"}
    assert row_is_revision_retrack(running) is False
    assert producer_job_blocks_approval(running, fact_true=True) is True


def test_execute_current_revision_is_not_a_retrack_wait() -> None:
    executing = {
        "job_key": "video_generation",
        "status": "running",
        "payload": {"resolutionAction": "execute_current_revision"},
    }
    assert row_is_revision_retrack(executing) is False
    assert producer_job_blocks_approval(executing, fact_true=True) is True


def test_pipeline_job_status_keeps_automatic_revision_handoff_as_a_wait() -> None:
    projected = pipeline_job_status_from_row(
        {
            "job_key": "video_generation",
            "status": "queued",
            "expected_authoring_revision": "rev-b",
            "payload": {
                "revisionState": "replanned",
                "replanRequired": False,
                "resolutionAction": "execute_current_revision",
                "wait_reason": "revision_replanned",
            },
        }
    )

    assert projected is not None
    assert projected["execution"]["state"] == "queued"
    assert projected["execution"]["action"] == "wait"
    assert projected["execution"]["resolutionAction"] == "execute_current_revision"


def test_pipeline_job_status_converts_project_fence_without_exposing_token() -> None:
    projected = pipeline_job_status_from_row(
        {
            "job_key": "frame_generation",
            "status": "queued",
            "project_fence_token": "secret-capability-token",
            "project_fence_version": 3,
            "project_fence_expires_at": "2026-08-17T02:00:00Z",
            "payload": {
                "wait_reason": "project_fence",
                "blockedByJobKey": "video_generation",
            },
        }
    )

    assert projected is not None
    execution = projected["execution"]
    assert execution["state"] == "blocked"
    assert execution["reasonCode"] == "project_execution_fence_busy"
    assert execution["fence"] == {
        "version": 3,
        "expiresAt": "2026-08-17T02:00:00Z",
        "blockedByJobKey": "video_generation",
    }
    assert "secret-capability-token" not in repr(execution)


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
    assert stop_phase_and_approvals_for_target_phase(6, "media_style_change") is None
    assert stop_phase_and_approvals_for_target_phase(6, "media_restyle") is None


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
