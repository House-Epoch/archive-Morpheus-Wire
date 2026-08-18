from __future__ import annotations

from datetime import datetime, timedelta, timezone

from web import workspace_api, workspace_phase_status


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def test_workspace_api_reexports_phase_status_helpers_for_compatibility():
    helper_names = [
        "CHECKPOINT_PROGRESS",
        "PHASE_SEGMENTS",
        "PHASE_WEIGHTS",
        "_active_phase_detail",
        "_compute_active_phase_detail",
        "_frame_has_core_enrichment",
        "_lookup_nested",
        "_manifest_export_path",
        "_phase_1_progress_value",
        "_phase_1_scene_state",
        "_phase_checkpoint_path",
        "_phase_progress_value",
        "_phase_weight_cumulative",
        "_pipeline_job_stalled_seconds",
        "_safe_ratio",
        "_status_from_phase_files",
        "_sub_progress",
        "derive_pipeline_blocked",
        "is_phase_artifact_complete",
        "load_phase_checkpoint",
        "phase_completion_state",
        "pipeline_artifact_progress",
        "pipeline_runtime_progress",
        "resolve_clean_phase_status",
        "resolve_dirty_phase_status",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_phase_status, helper_name)


def test_phase_progress_pure_helpers():
    assert workspace_phase_status._safe_ratio(2, 4) == 0.5
    assert workspace_phase_status._safe_ratio(2, 0) == 0.0
    assert workspace_phase_status._phase_weight_cumulative(5) == (58, 75)
    assert workspace_phase_status._phase_progress_value(5, 0.5) == 66
    assert workspace_phase_status._sub_progress(5, 3, 10) == {
        "kind": "frames_composed",
        "done": 3,
        "expected": 10,
    }
    assert workspace_phase_status._lookup_nested({"a": {"b": 1}}, ("missing",), ("a", "b")) == 1


def test_pipeline_artifact_progress_counts_local_media(tmp_path):
    _touch(tmp_path / "frames/composed/f_001_gen.png")
    _touch(tmp_path / "video/clips/f_001.mp4")
    manifest = {"frames": [{"frameId": "f_001"}]}

    assert workspace_phase_status.pipeline_artifact_progress(tmp_path, manifest) == {
        "expectedFrameCount": 1,
        "composedFrameCount": 1,
        "clipCount": 1,
        "expectedTransitionCount": 0,
        "transitionCount": 0,
        "hasAnyComposedFrames": True,
        "hasAnyClips": True,
        "allComposedFramesReady": True,
        "allClipsReady": True,
        "allTransitionsTracked": True,
    }


def test_materialized_frames_are_the_delivery_denominator_not_planning_alternates(tmp_path):
    _touch(tmp_path / "frames/composed/f_001_gen.png")
    intent = tmp_path / "creative_output/frame_intent.json"
    intent.parent.mkdir(parents=True)
    intent.write_text('{"f_001": {}, "planned_alternate": {}}', encoding="utf-8")

    progress = workspace_phase_status.pipeline_artifact_progress(
        tmp_path,
        {"frames": [{"frameId": "f_001"}]},
    )

    assert progress["expectedFrameCount"] == 1
    assert progress["allComposedFramesReady"] is True


def test_phase6_progress_ignores_retired_legacy_transition_manifests(tmp_path):
    manifest = {
        "frames": [
            {"frameId": "f_001", "videoPath": "video/clips/f_001.mp4"},
            {"frameId": "f_002"},
        ]
    }
    _touch(tmp_path / "video/clips/f_001.mp4")

    progress, message, sub = workspace_phase_status._compute_active_phase_detail(tmp_path, manifest, 6)

    assert message == "Rendering video clips (1 of 2)..."
    assert sub == {"kind": "clips_rendered", "done": 1, "expected": 2}

    _touch(tmp_path / "video/clips/f_002.mp4")
    transition_manifest = tmp_path / "video/transitions/manifest.json"
    transition_manifest.parent.mkdir(parents=True)
    transition_manifest.write_text(
        '{"transitions":[{"pairId":"f_001__f_002","status":"skipped_failed","attemptCount":3}]}',
        encoding="utf-8",
    )

    progress, message, sub = workspace_phase_status._compute_active_phase_detail(tmp_path, manifest, 6)

    assert message == "Rendering video clips (2 of 2)..."
    assert sub == {"kind": "clips_rendered", "done": 2, "expected": 2}


def test_phase_status_resolvers_and_blocked_inference():
    assert workspace_phase_status.resolve_clean_phase_status(
        {"timelineApprovedAt": "now"},
        {"allClipsReady": False, "allComposedFramesReady": False, "hasAnyClips": False, "hasAnyComposedFrames": False},
        has_skeleton=True,
        has_reference_assets=True,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=True,
    ) == "generating_frames"

    assert workspace_phase_status.resolve_dirty_phase_status(
        {"timelineApprovedAt": "now"},
        {"phase_6"},
        {"allComposedFramesReady": True},
        has_skeleton=True,
        has_reference_assets=True,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=True,
    ) == "generating_video"

    assert workspace_phase_status.resolve_clean_phase_status(
        {"preAssetsApprovedAt": "now"},
        {
            "allClipsReady": False,
            "allComposedFramesReady": False,
            "hasAnyClips": False,
            "hasAnyComposedFrames": False,
        },
        has_skeleton=True,
        has_reference_assets=False,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=True,
    ) == "generating_references"

    assert workspace_phase_status.resolve_clean_phase_status(
        {},
        {
            "allClipsReady": False,
            "allComposedFramesReady": False,
            "hasAnyClips": False,
            "hasAnyComposedFrames": False,
        },
        has_skeleton=True,
        has_reference_assets=False,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=False,
    ) == "entity_review"

    assert workspace_phase_status.resolve_dirty_phase_status(
        {"preAssetsApprovedAt": "now"},
        {"phase_4"},
        {"allComposedFramesReady": False},
        has_skeleton=True,
        has_reference_assets=False,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=True,
    ) == "generating_references"

    assert workspace_phase_status.resolve_dirty_phase_status(
        {},
        {"phase_4"},
        {"allComposedFramesReady": False},
        has_skeleton=True,
        has_reference_assets=False,
        phase_2_complete=True,
        phase_3_complete=True,
        pre_assets_approved=False,
    ) == "entity_review"

    blocked = workspace_phase_status.derive_pipeline_blocked(
        {"phases": {"phase_6": {"status": "complete"}}},
        {"expectedFrameCount": 2, "allClipsReady": False, "clipCount": 1},
    )
    assert blocked == {
        "phase": 6,
        "phaseLabel": "Film Render",
        "reason": "video_clips_incomplete",
        "blockedAt": None,
        "details": {"expected_clips": 2, "produced_clips": 1},
        "source": "inferred_from_artifacts",
        "execution": {
            "state": "blocked",
            "readiness": None,
            "reasonCode": "video_clips_incomplete",
            "displayMessage": "This step is waiting for required output before it can continue.",
            "action": "retry",
            "retryable": True,
        },
    }


def test_pipeline_job_stalled_seconds_parses_timezone_aware_timestamp():
    updated = datetime.now(timezone.utc) - timedelta(seconds=90)

    assert workspace_phase_status._pipeline_job_stalled_seconds({"updated_at": updated.isoformat()}) >= 80
