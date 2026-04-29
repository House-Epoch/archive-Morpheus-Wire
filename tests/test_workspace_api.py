from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import workspace_api
from graph.bible_builder import build_bible
from graph.scene_pack_builder import build_scene_packs
from graph.store import GraphStore
from tests.live_smoke_graph import build_live_smoke_graph
from workspace_api import (
    attach_entity_image,
    append_ui_event,
    build_workspace_snapshot,
    clear_pipeline_invalidations,
    create_graph_node,
    delete_graph_node,
    derive_pipeline_blocked,
    load_pipeline_invalidations,
    load_workspace_state,
    mark_project_file_change,
    patch_graph_node,
    pipeline_artifact_progress,
    pipeline_runtime_progress,
    rewind_manifest_phases,
    save_timeline_overrides,
    write_ui_phase_report,
)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_project(tmp_path: Path) -> tuple[str, Path]:
    project_id = "proj_001"
    project_dir = tmp_path / project_id
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {"phase_0": {"status": "complete"}},
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "source_files" / "onboarding_config.json",
        json.dumps({"projectName": "Project One", "creativeFreedom": "balanced"}, indent=2),
    )
    _write(project_dir / "creative_output" / "outline_skeleton.md", "# Outline\n")
    _write(project_dir / "creative_output" / "creative_output.md", "# Creative Output\n")
    _write(
        project_dir / "graph" / "narrative_graph.json",
        json.dumps(
            {
                "scenes": {"scene_01": {"scene_id": "scene_01"}},
                "frames": {"f_001": {"frame_id": "f_001", "scene_id": "scene_01", "location_id": "loc_001"}},
                "locations": {"loc_001": {"location_id": "loc_001", "name": "Apartment"}},
                "dialogue": {},
            },
            indent=2,
        ),
    )
    _write(project_dir / "reports" / "project_cover_summary.md", "# Cover\n")
    cover_path = project_dir / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True, exist_ok=True)
    cover_path.write_bytes(b"png")
    _write(project_dir / "reports" / "project_cover_meta.json", json.dumps({"summary": "Cover summary"}, indent=2))
    return project_id, project_dir


def test_write_ui_phase_report_tracks_route_errors_and_artifact_findings(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps({"approvals": {"timelineApprovedAt": "2026-04-12T00:00:00Z"}, "changeRequests": []}, indent=2),
    )
    append_ui_event(
        project_dir,
        {
            "path": f"/api/projects/{project_id}/timeline/f_001/regenerate",
            "method": "POST",
            "statusCode": 500,
            "durationMs": 25,
            "error": "boom",
        },
    )

    report_path = write_ui_phase_report(project_id, project_dir)
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report_path == project_dir / "logs" / "pipeline" / "ui_phase_report.json"
    assert report["eventSummary"]["totalEvents"] == 1
    assert report["eventSummary"]["errorEvents"] == 1
    assert any(row["route"].endswith("/timeline/f_001/regenerate") and row["errors"] == 1 for row in report["routes"])
    codes = {item["code"] for item in report["breakFindings"]}
    assert "approved_without_frames" in codes
    assert "ui_route_failures" in codes


def test_workspace_snapshot_exposes_ui_phase_report_link(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    write_ui_phase_report(project_id, project_dir)

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["reports"]["greenlightReport"] == f"/api/projects/{project_id}/file/logs/pipeline/ui_phase_report.json"
    assert snapshot["reports"]["uiPhaseReport"] == f"/api/projects/{project_id}/file/logs/pipeline/ui_phase_report.json"
    assert str(snapshot["reports"]["projectCover"]).startswith(f"/api/projects/{project_id}/file/reports/project_cover.png?v=")


def test_workspace_snapshot_exposes_rich_scene_outline_data(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["locations"]["loc_001"]["name"] = "Glass Rooftop"
    graph["scenes"]["scene_01"].update(
        {
            "scene_number": 1,
            "scene_heading": "EXT. GLASS ROOFTOP - NIGHT",
            "title": "Signal Watch",
            "location_id": "loc_001",
            "time_of_day": "night",
            "int_ext": "EXT",
            "mood_keywords": ["tense", "exposed"],
            "pacing": "measured",
            "emotional_arc": "Nova steadies the group before the signal lands.",
            "cast_present": ["cast_nova"],
            "props_present": ["prop_signal_pager"],
            "entry_conditions": "Nova enters already watching the skyline.",
            "exit_conditions": "The pager starts flashing.",
            "continuity_notes": "Keep Nova at frame left before the handoff.",
            "tension_score": 0.7,
            "frame_ids": ["f_001"],
            "staging_plan": {
                "start": {
                    "cast_positions": {"cast_nova": "frame_left"},
                    "cast_looking_at": {"cast_nova": "prop_signal_pager"},
                    "cast_facing": {"cast_nova": "three_quarter_right"},
                    "cast_eye_direction": {"cast_nova": "downward"},
                    "prop_positions": {"prop_signal_pager": "frame_center"},
                    "prop_cast_relations": {"prop_signal_pager": {"cast_nova": "holding"}},
                }
            },
        }
    )
    graph_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

    snapshot = build_workspace_snapshot(project_id, project_dir)
    scene = snapshot["skeletonPlan"]["scenes"][0]

    assert scene["location"] == "Glass Rooftop"
    assert scene["locationId"] == "loc_001"
    assert scene["propsPresent"] == ["prop_signal_pager"]
    assert scene["moodKeywords"] == ["tense", "exposed"]
    assert scene["stagingPlan"]["start"]["castPositions"]["cast_nova"] == "frame_left"
    assert scene["stagingPlan"]["start"]["propPositions"]["prop_signal_pager"] == "frame_center"
    assert scene["stagingPlan"]["start"]["propCastRelations"]["prop_signal_pager"]["cast_nova"] == "holding"


def test_workspace_snapshot_exposes_phase_one_outline_artifacts(tmp_path: Path) -> None:
    project_id = "proj_outline"
    project_dir = tmp_path / project_id
    _write(
        project_dir / "project_manifest.json",
        json.dumps({"projectName": "Outline Project", "phases": {"phase_1": {"status": "complete"}}}, indent=2),
    )
    _write(project_dir / "source_files" / "onboarding_config.json", json.dumps({"frameBudget": 4}, indent=2))
    _write(
        project_dir / "graph" / "narrative_graph.json",
        json.dumps({"scenes": {}, "frames": {}, "locations": {}, "dialogue": {}}, indent=2),
    )
    _write(
        project_dir / "creative_output" / "outline_skeleton.md",
        """#### A. Story Foundation
- **Story premise** — Mei finds the buried letter.
- **Arc summary** — Discovery becomes confrontation.
- **Thematic through-lines** — Evidence outlives denial.
///CAST: id=cast_mei | name=Mei Tan | age=early 30s | gender=woman | build=lean | hair=black bob | clothing=gray coat | personality=guarded | role=protagonist
///LOCATION: id=loc_library | name=Old Library | type=interior
///PROP: id=prop_letter | name=Sealed Letter
///SCENE: id=scene_01 | title=The Letter | location=loc_library | time_of_day=night | int_ext=INT | cast=cast_mei | props=prop_letter | mood=tense | pacing=slow
Mei finds the letter between two ledgers.
///SCENE_STAGING: id=scene_01 | start: cast_mei=frame_left,prop_letter,profile_right,downward | mid: cast_mei=frame_center,camera,toward_camera,forward | end: cast_mei=frame_right,distance,profile_left,upward
///DLG: speaker=cast_mei | gist=This seal should have been destroyed.
""",
    )
    build_bible(project_dir)
    build_scene_packs(project_dir)

    snapshot = build_workspace_snapshot(project_id, project_dir)
    plan = snapshot["skeletonPlan"]

    assert plan["summary"]["storyPremise"] == "Mei finds the buried letter."
    assert plan["bible"]["cast"][0]["cast_id"] == "cast_mei"
    assert plan["scenePacks"][0]["positionBlockPlan"]["cast_position_block"]["token_template"].startswith("///cast")
    assert plan["scenes"][0]["description"] == "Mei finds the letter between two ledgers."
    assert plan["scenes"][0]["scenePack"]["dialogueBySpeaker"]["cast_mei"] == ["This seal should have been destroyed."]


def test_workspace_snapshot_uses_graph_storage_for_manifest_frames(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["frames"]["f_001"]["storage_object_path"] = "owner/proj_001/frames/composed/f_001_gen.png"
    graph["frames"]["f_001"]["storage_bucket"] = "project-assets"
    graph_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["timelineFrames"][0]["imageUrl"] == f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png"
    assert snapshot["storyboardFrames"][0]["imageUrl"] == f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png"


def test_workspace_snapshot_renders_storage_backed_storyboard_cells_before_final_frames(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["storyboard_grids"] = {
        "grid_01": {
            "grid_id": "grid_01",
            "frame_ids": ["f_001"],
            "frame_count": 1,
            "cell_image_dir": "frames/storyboards/grid_01/frames",
            "storyboard_status": "generated",
            "cell_map": {"0": "f_001"},
        }
    }
    graph_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["timelineFrames"][0]["status"] == "pending"
    assert snapshot["timelineFrames"][0]["imageUrl"] is None
    assert snapshot["storyboardFrames"][0]["status"] == "approved"
    assert snapshot["storyboardFrames"][0]["imageUrl"] == (
        f"/api/projects/{project_id}/file/frames/storyboards/grid_01/frames/f_001.png"
    )


def test_workspace_snapshot_does_not_complete_declared_frame_without_storage(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "No Phantom Frames",
                "phases": {"phase_4": {"status": "complete"}},
                "frames": [{"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"}],
            },
            indent=2,
        ),
    )

    progress = pipeline_artifact_progress(
        project_dir,
        json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8")),
    )
    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert progress["composedFrameCount"] == 0
    assert progress["allComposedFramesReady"] is False
    assert snapshot["timelineFrames"][0]["status"] == "pending"
    assert snapshot["timelineFrames"][0]["imageUrl"] == f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png"
    assert snapshot["storyboardFrames"][0]["status"] == "pending"
    assert snapshot["storyboardFrames"][0]["imageUrl"] == f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png"


def test_workspace_snapshot_counts_storage_backed_video_without_local_clip(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Storage Clips",
                "frames": [{"frameId": "f_001", "videoPath": "video/clips/f_001.mp4"}],
            },
            indent=2,
        ),
    )
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["frames"]["f_001"]["video_storage_object_path"] = "owner/proj/video/clips/f_001.mp4"
    graph_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

    progress = pipeline_artifact_progress(
        project_dir,
        json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8")),
    )
    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert progress["clipCount"] == 1
    assert snapshot["timelineFrames"][0]["videoUrl"] == f"/api/projects/{project_id}/file/video/clips/f_001.mp4"


def test_ui_phase_report_counts_storage_backed_reference_assets(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["cast"] = {"cast_nova": {"cast_id": "cast_nova", "storage_object_path": "owner/proj/cast/composites/cast_nova_ref.png"}}
    graph["locations"]["loc_001"]["storage_object_path"] = "owner/proj/locations/primary/loc_001.png"
    graph["props"] = {"prop_key": {"prop_id": "prop_key", "storage_object_path": "owner/proj/props/generated/prop_key.png"}}
    graph_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

    report_path = write_ui_phase_report(project_id, project_dir)
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["artifacts"]["castReferenceCount"] == 1
    assert report["artifacts"]["locationReferenceCount"] == 1
    assert report["artifacts"]["propReferenceCount"] == 1


def test_workspace_snapshot_reuses_cache_until_signature_changes(tmp_path: Path, monkeypatch) -> None:
    project_id, project_dir = _make_project(tmp_path)
    call_count = 0
    real_builder = workspace_api._build_workspace_snapshot_uncached

    def _counting_builder(project_id_arg: str, project_dir_arg: Path) -> dict:
        nonlocal call_count
        call_count += 1
        return real_builder(project_id_arg, project_dir_arg)

    monkeypatch.setattr(workspace_api, "_build_workspace_snapshot_uncached", _counting_builder)

    build_workspace_snapshot(project_id, project_dir)
    build_workspace_snapshot(project_id, project_dir)

    assert call_count == 1

    time.sleep(0.02)
    _write(project_dir / "creative_output" / "creative_output.md", "# Creative Output\nUpdated beat\n")
    refreshed = build_workspace_snapshot(project_id, project_dir)

    assert call_count == 2
    assert refreshed["scriptText"].endswith("Updated beat\n")


def test_workspace_snapshot_reports_skeleton_review_after_initial_cc_completion(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "skeleton_review"


def _pipeline_runtime_progress_phase_3_fixture(tmp_path: Path) -> dict[str, Any]:
    """Shared fixture for the graph_state_persistence 2026-04-23 Fix 1 tests:
    a project whose manifest has phases 0-2 complete and phase 3 pending,
    with a 3-frame graph where no frame carries enrichment. That produces
    a stable "Building narrative graph..." / ~48% baseline on the main
    runtime-progress path — exactly the state the stalled-pipeline_jobs
    row has historically been frozen at, so it makes the best ground
    truth for the failure / stalled overrides.
    """
    _write(
        tmp_path / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Fix1 Project",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "ready"},
                },
            },
            indent=2,
        ),
    )
    _write(
        tmp_path / "graph" / "narrative_graph.json",
        json.dumps(
            {
                "scenes": {"scene_01": {"scene_id": "scene_01"}},
                "frames": {
                    "f_001": {"frame_id": "f_001", "scene_id": "scene_01"},
                    "f_002": {"frame_id": "f_002", "scene_id": "scene_01"},
                    "f_003": {"frame_id": "f_003", "scene_id": "scene_01"},
                },
                "locations": {},
                "dialogue": {},
            },
            indent=2,
        ),
    )
    return json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))


def test_pipeline_runtime_progress_running_job_preserves_existing_progress(tmp_path: Path) -> None:
    """Fix 1 — baseline: a running job with a fresh `updated_at` must
    pass through the existing on-disk progress verbatim. This guards
    against regressions when the new `pipeline_job_status` parameter is
    wired in everywhere."""
    manifest = _pipeline_runtime_progress_phase_3_fixture(tmp_path)

    baseline = pipeline_runtime_progress(tmp_path, manifest, 3)

    running_status = {
        "status": "running",
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "message": "Building narrative graph...",
        "payload": {"failure_cause": None},
    }
    decorated = pipeline_runtime_progress(
        tmp_path, manifest, 3, pipeline_job_status=running_status
    )

    assert decorated["activePhase"] == baseline["activePhase"] == 3
    assert decorated["progress"] == baseline["progress"]
    assert decorated["message"] == baseline["message"]
    # The enrichment sub-progress shape (or None) must pass through
    # untouched when the job is healthy.
    assert decorated["subProgress"] == baseline["subProgress"]


def test_pipeline_runtime_progress_error_job_emits_failure_tuple(tmp_path: Path) -> None:
    """Fix 1 — `status='error'` flips the workspace out of the frozen
    "Building narrative graph..." string into a structured failure
    sentinel. Progress pins to the top of the active phase band (not
    100%!) so the segmented bar lands at a stable, recognizable
    position. `retryable` defaults to True so the UI shows the Retry CTA.
    """
    manifest = _pipeline_runtime_progress_phase_3_fixture(tmp_path)

    error_status = {
        "status": "error",
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "message": "Pipeline job failed with exit 1",
        "payload": {
            "failure_cause": "pydantic_validation",
            "circuit_breaker": {"signature": "a1238c29", "same_count": 3},
        },
    }
    result = pipeline_runtime_progress(
        tmp_path, manifest, 3, pipeline_job_status=error_status
    )

    assert result["activePhase"] == 3
    # End of phase 3 band (30 + 12 = 42). Must NOT be 100 because that
    # would let the workspace read as "done" for a failed build.
    assert result["progress"] == 42
    assert result["message"] == "pydantic_validation"

    sub = result["subProgress"]
    assert isinstance(sub, dict)
    assert sub["kind"] == "failure"
    assert sub["retryable"] is True
    assert sub["lastFailureMessage"] == "Pipeline job failed with exit 1"


def test_pipeline_runtime_progress_error_job_without_failure_cause_falls_back(
    tmp_path: Path,
) -> None:
    """Fix 1 — when `failure_cause` is missing (e.g. the row was written
    by the generic-exit handler before Fix 3 lands), the surfaced message
    falls back to the literal "Build failed" copy so the UI still
    surfaces *something* actionable."""
    manifest = _pipeline_runtime_progress_phase_3_fixture(tmp_path)

    error_status = {
        "status": "error",
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "message": "",
        "payload": {},
    }
    result = pipeline_runtime_progress(
        tmp_path, manifest, 3, pipeline_job_status=error_status
    )

    assert result["message"] == "Build failed"
    assert result["subProgress"]["kind"] == "failure"
    assert result["subProgress"]["retryable"] is True


def test_pipeline_runtime_progress_stale_running_job_emits_stalled_tuple(
    tmp_path: Path,
) -> None:
    """Fix 1 — a job still in `status='running'` whose `updated_at` is
    >60 s old is a dead worker. The workspace overlays the stalled
    sentinel so the UI renders an amber "Investigating" banner instead
    of freezing on a "Building..." string that will never advance. The
    underlying progress number is preserved so the segmented bar does
    not visually reset when the stall detector fires."""
    manifest = _pipeline_runtime_progress_phase_3_fixture(tmp_path)
    baseline = pipeline_runtime_progress(tmp_path, manifest, 3)

    stale_ts = (datetime.now(timezone.utc)).timestamp() - 120  # 2 min old
    stale_iso = datetime.fromtimestamp(stale_ts, tz=timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )
    running_stale_status = {
        "status": "running",
        "updated_at": stale_iso,
        "message": "Building narrative graph...",
        "payload": {},
    }

    result = pipeline_runtime_progress(
        tmp_path, manifest, 3, pipeline_job_status=running_stale_status
    )

    assert result["activePhase"] == 3
    assert result["progress"] == baseline["progress"]
    assert result["message"] == "Build appears stalled — investigating..."
    sub = result["subProgress"]
    assert isinstance(sub, dict)
    assert sub["kind"] == "stalled"
    assert sub["stalledForSeconds"] >= 60


def test_pipeline_runtime_progress_reports_phase_1_scene_checkpoint(tmp_path: Path) -> None:
    _write(
        tmp_path / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Checkpoint Project",
                "phases": {
                    "phase_0": {"status": "complete"},
                        "phase_1": {"status": "complete"},
                        "phase_2": {"status": "running"},
                        "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
    )
    _write(tmp_path / "creative_output" / "outline_skeleton.md", "# Scene 1\n# Scene 2\n# Scene 3\n# Scene 4\n")
    _write(
        tmp_path / "logs" / "pipeline" / "phase_2_checkpoint.json",
        json.dumps(
            {
                "phase": 2,
                "stage": "prose_running",
                "expected_scene_count": 4,
                "completed_scene_count": 2,
                "missing_scene_count": 2,
                "skeleton_exists": True,
            },
            indent=2,
        ),
    )

    details = pipeline_runtime_progress(
        tmp_path,
        json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8")),
        3,
    )

    assert details["activePhase"] == 2
    assert 20 < details["progress"] < 30
    assert details["message"] == "Writing scene prose (2/4 scenes complete)..."


def test_workspace_snapshot_falls_back_to_graph_entities_and_frames(tmp_path: Path) -> None:
    project_id = "proj_graph_only"
    project_dir = tmp_path / project_id
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Graph First",
                "phases": {"phase_2": {"status": "complete"}},
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "source_files" / "onboarding_config.json",
        json.dumps({"projectName": "Graph First", "creativeFreedom": "balanced"}, indent=2),
    )
    _write(project_dir / "creative_output" / "creative_output.md", "# Creative Output\n")
    _write(
        project_dir / "graph" / "narrative_graph.json",
        json.dumps(
            {
                "scene_order": ["scene_01"],
                "frame_order": ["f_001"],
                "cast": {
                    "cast_001": {
                        "cast_id": "cast_001",
                        "name": "Nova",
                        "display_name": "Nova",
                        "personality": "guarded courier",
                    }
                },
                "locations": {
                    "loc_001": {
                        "location_id": "loc_001",
                        "name": "Clocktower Roof",
                        "description": "wind-whipped rooftop with beacon towers",
                    }
                },
                "props": {
                    "prop_001": {
                        "prop_id": "prop_001",
                        "name": "Analog Key",
                        "description": "brass restart key",
                    }
                },
                "scenes": {
                    "scene_01": {
                        "scene_id": "scene_01",
                        "scene_number": 1,
                        "title": "Roofline Watch",
                        "location_id": "loc_001",
                        "cast_present": ["cast_001"],
                        "frame_ids": ["f_001"],
                    }
                },
                "frames": {
                    "f_001": {
                        "frame_id": "f_001",
                        "scene_id": "scene_01",
                        "sequence_index": 1,
                        "location_id": "loc_001",
                        "narrative_beat": "Nova scans the district from the roof edge.",
                        "source_text": "Nova scans the district from the roof edge.",
                        "suggested_duration": 4,
                        "dialogue_ids": ["dlg_001"],
                        "composition": {"shot": "wide"},
                        "background": {"camera_facing": "east"},
                    }
                },
                "cast_frame_states": {
                    "cast_001@f_001": {
                        "cast_id": "cast_001",
                        "frame_id": "f_001",
                        "frame_role": "subject",
                    }
                },
                "dialogue": {
                    "dlg_001": {
                        "dialogue_id": "dlg_001",
                        "speaker": "Nova",
                        "cast_id": "cast_001",
                        "line": "They're early.",
                        "raw_line": "They're early.",
                        "primary_visual_frame": "f_001",
                        "reaction_frame_ids": [],
                    }
                },
            },
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "skeleton_review"
    assert [entity["id"] for entity in snapshot["entities"]] == ["cast_001", "loc_001", "prop_001"]
    entities = {entity["id"]: entity for entity in snapshot["entities"]}
    assert entities["cast_001"]["storySummary"] == "guarded courier"
    assert entities["prop_001"]["storySummary"] == "brass restart key"
    assert snapshot["timelineFrames"][0]["id"] == "f_001"
    assert snapshot["timelineFrames"][0]["prompt"] == "Nova scans the district from the roof edge."
    assert snapshot["storyboardFrames"][0]["shotType"] == "Wide"
    assert snapshot["dialogueBlocks"][0]["text"] == "They're early."


def test_workspace_snapshot_versions_asset_urls_when_files_exist(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Versioned Assets",
                "phases": {"phase_2": {"status": "complete"}},
                "cast": [{"castId": "cast_001", "compositePath": "cast/composites/cast_001_ref.png"}],
                "locations": [{"locationId": "loc_001", "primaryImagePath": "locations/primary/loc_001.png"}],
                "props": [{"propId": "prop_001", "imagePath": "props/generated/prop_001.png"}],
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "narrativeBeat": "Nova scans the district.",
                        "sourceText": "Nova scans the district.",
                        "composition": {"shot": "wide"},
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                    }
                ],
            },
            indent=2,
        ),
    )

    for rel_path in [
        "cast/composites/cast_001_ref.png",
        "locations/primary/loc_001.png",
        "props/generated/prop_001.png",
        "frames/composed/f_001_gen.png",
    ]:
        asset = project_dir / rel_path
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"png")

    snapshot = build_workspace_snapshot(project_id, project_dir)
    entities = {entity["id"]: entity for entity in snapshot["entities"]}

    assert str(entities["cast_001"]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/cast/composites/cast_001_ref.png?v=")
    assert str(entities["loc_001"]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/locations/primary/loc_001.png?v=")
    assert str(entities["prop_001"]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/props/generated/prop_001.png?v=")
    assert str(snapshot["timelineFrames"][0]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png?v=")
    assert str(snapshot["storyboardFrames"][0]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/frames/composed/f_001_gen.png?v=")


def test_workspace_snapshot_exposes_video_urls_for_existing_clips(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Versioned Clips",
                "phases": {"phase_5": {"status": "complete"}},
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "narrativeBeat": "Nova scans the district.",
                        "sourceText": "Nova scans the district.",
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                        "videoPath": "video/clips/f_001.mp4",
                    }
                ],
            },
            indent=2,
        ),
    )

    for rel_path, payload in [
        ("frames/composed/f_001_gen.png", b"png"),
        ("video/clips/f_001.mp4", b"mp4"),
    ]:
        asset = project_dir / rel_path
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(payload)

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert str(snapshot["timelineFrames"][0]["videoUrl"]).startswith(
        f"/api/projects/{project_id}/file/video/clips/f_001.mp4?v="
    )


def test_workspace_snapshot_resolves_uploaded_frame_extensions(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Uploaded Frame Extension",
                "phases": {"phase_4": {"status": "complete"}},
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "narrativeBeat": "Nova scans the district.",
                        "sourceText": "Nova scans the district.",
                    }
                ],
            },
            indent=2,
        ),
    )

    image_path = project_dir / "frames" / "composed" / "f_001_gen.jpg"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"jpg")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert str(snapshot["timelineFrames"][0]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/frames/composed/f_001_gen.jpg?v=")
    assert str(snapshot["storyboardFrames"][0]["imageUrl"]).startswith(f"/api/projects/{project_id}/file/frames/composed/f_001_gen.jpg?v=")


def test_workspace_snapshot_preserves_fractional_timeline_duration_before_video_generation(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Fractional Duration",
                "phases": {"phase_2": {"status": "complete"}},
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "narrativeBeat": "Nova scans the district.",
                        "sourceText": "Nova scans the district.",
                        "composition": {"shot": "wide"},
                    }
                ],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "video" / "prompts" / "f_001_video.json",
        json.dumps({"duration": 2.7}, indent=2),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["timelineFrames"][0]["duration"] == 2.7


def test_workspace_snapshot_waits_for_full_reference_pack_before_reference_review(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {"phase_2": {"status": "complete"}},
                "cast": [{"castId": "cast_001", "compositePath": "cast/composites/cast_001_ref.png"}],
                "locations": [{"locationId": "loc_001", "primaryImagePath": "locations/primary/loc_001.png"}],
                "props": [{"propId": "prop_001", "imagePath": "props/generated/prop_001.png"}],
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )

    cast_ref = project_dir / "cast" / "composites" / "cast_001_ref.png"
    cast_ref.parent.mkdir(parents=True, exist_ok=True)
    cast_ref.write_bytes(b"png")

    snapshot = build_workspace_snapshot(project_id, project_dir)
    assert snapshot["project"]["status"] == "skeleton_review"

    location_ref = project_dir / "locations" / "primary" / "loc_001.png"
    location_ref.parent.mkdir(parents=True, exist_ok=True)
    location_ref.write_bytes(b"png")
    prop_ref = project_dir / "props" / "generated" / "prop_001.png"
    prop_ref.parent.mkdir(parents=True, exist_ok=True)
    prop_ref.write_bytes(b"png")

    refreshed = build_workspace_snapshot(project_id, project_dir)
    assert refreshed["project"]["status"] == "reference_review"


def test_workspace_snapshot_rejects_declared_reference_paths_without_storage_backing(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Deploy References",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                },
                "cast": [{"castId": "cast_001", "compositePath": "cast/composites/cast_001_ref.png"}],
                "locations": [{"locationId": "loc_001", "primaryImagePath": "locations/primary/loc_001.png"}],
                "props": [{"propId": "prop_001", "imagePath": "props/generated/prop_001.png"}],
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {"skeletonApprovedAt": "2026-04-13T07:00:00Z"},
                "pipelineInvalidations": {
                    "phase_4": {"phase": 4, "dirtyAt": "2026-04-13T07:01:00Z"},
                    "phase_5": {"phase": 5, "dirtyAt": "2026-04-13T07:01:00Z"},
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "entity_review"
    assert [entity["imageUrl"] for entity in snapshot["entities"]] == [
        "/api/projects/proj_001/file/cast/composites/cast_001_ref.png",
        "/api/projects/proj_001/file/locations/primary/loc_001.png",
        "/api/projects/proj_001/file/props/generated/prop_001.png",
    ]


def test_workspace_snapshot_reports_reference_generation_after_entity_gate(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Reference Generation",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "ready"},
                },
                "cast": [{"castId": "cast_001", "compositePath": "cast/composites/cast_001_ref.png"}],
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-04-13T07:00:00Z",
                    "preAssetsApprovedAt": "2026-04-13T07:05:00Z",
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)
    runtime = pipeline_runtime_progress(project_dir, json.loads((project_dir / "project_manifest.json").read_text()), 7)

    assert snapshot["project"]["status"] == "generating_references"
    assert snapshot["project"]["progress"] == runtime["progress"] == 42


def test_workspace_snapshot_counts_storage_backed_reference_paths_without_local_media(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Deploy References",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                },
                "cast": [{"castId": "cast_001", "compositePath": "cast/composites/cast_001_ref.png"}],
                "locations": [{"locationId": "loc_001", "primaryImagePath": "locations/primary/loc_001.png"}],
                "props": [{"propId": "prop_001", "imagePath": "props/generated/prop_001.png"}],
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "graph" / "narrative_graph.json",
        json.dumps(
            {
                "cast": {
                    "cast_001": {
                        "cast_id": "cast_001",
                        "name": "Nova",
                        "storage_object_path": "proj_001/cast/composites/cast_001_ref.png",
                    }
                },
                "locations": {
                    "loc_001": {
                        "location_id": "loc_001",
                        "name": "Vault",
                        "storage_object_path": "proj_001/locations/primary/loc_001.png",
                    }
                },
                "props": {
                    "prop_001": {
                        "prop_id": "prop_001",
                        "name": "Key",
                        "storage_object_path": "proj_001/props/generated/prop_001.png",
                    }
                },
                "frames": {"f_001": {"frame_id": "f_001", "scene_id": "scene_01"}},
                "scenes": {"scene_01": {"scene_id": "scene_01"}},
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {"skeletonApprovedAt": "2026-04-13T07:00:00Z"},
                "pipelineInvalidations": {
                    "phase_4": {"phase": 4, "dirtyAt": "2026-04-13T07:01:00Z"},
                    "phase_5": {"phase": 5, "dirtyAt": "2026-04-13T07:01:00Z"},
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "reference_review"
    assert all(entity["imageUrl"] for entity in snapshot["entities"])


def test_workspace_snapshot_keeps_generating_frames_until_all_expected_frames_exist(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Partial Frames",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                },
                "frames": [
                    {"frameId": "f_001", "sequenceIndex": 1, "generatedImagePath": "frames/composed/f_001_gen.png"},
                    {"frameId": "f_002", "sequenceIndex": 2},
                ],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )
    composed = project_dir / "frames" / "composed" / "f_001_gen.png"
    composed.parent.mkdir(parents=True, exist_ok=True)
    composed.write_bytes(b"png")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "generating_frames"
    assert [frame["status"] for frame in snapshot["timelineFrames"]] == ["complete", "pending"]


def test_workspace_snapshot_keeps_generating_video_until_all_expected_clips_exist(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Partial Clips",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "complete"},
                },
                "frames": [
                    {"frameId": "f_001", "sequenceIndex": 1, "generatedImagePath": "frames/composed/f_001_gen.png"},
                    {"frameId": "f_002", "sequenceIndex": 2, "generatedImagePath": "frames/composed/f_002_gen.png"},
                ],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )
    for frame_id in ("f_001", "f_002"):
        image = project_dir / "frames" / "composed" / f"{frame_id}_gen.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"png")
    clip = project_dir / "video" / "clips" / "f_001.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"mp4")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "generating_video"


def test_workspace_snapshot_treats_dirty_frames_as_generating_even_when_files_exist(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Dirty Frames",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "complete"},
                },
                "frames": [
                    {"frameId": "f_001", "sequenceIndex": 1, "generatedImagePath": "frames/composed/f_001_gen.png"},
                ],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {"referencesApprovedAt": "2026-04-13T07:00:00Z"},
                "pipelineInvalidations": {"phase_5": {"phase": 5, "dirtyAt": "2026-04-13T07:01:00Z"}},
            },
            indent=2,
        ),
    )
    image = project_dir / "frames" / "composed" / "f_001_gen.png"
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"png")

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "generating_frames"


def test_graph_entity_mutations_refresh_projection_and_review_tracking(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_mutations"
    graph = build_live_smoke_graph(project_dir)
    store = GraphStore(project_dir)
    store.save(graph)

    created = create_graph_node(
        project_dir,
        "prop",
        {
            "name": "Emergency Flare",
            "description": "red magnesium flare kept near the pager case",
        },
    )
    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    assert any(item.get("propId") == created["prop_id"] for item in manifest.get("props") or [])

    patch_graph_node(
        project_dir,
        "cast",
        "cast_nova",
        {"personality": "hyper-vigilant courier"},
    )
    image_path = project_dir / "cast" / "composites" / "cast_nova_ref.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")
    attach_entity_image(project_dir, "cast", "cast_nova", image_path)

    state = load_workspace_state(project_dir)
    tracked = {
        (item["nodeType"], item["nodeId"]): item
        for item in state["reviewEntityChanges"]
    }
    assert ("cast", "cast_nova") in tracked
    assert "updated" in tracked[("cast", "cast_nova")]["actions"]
    assert "image_updated" in tracked[("cast", "cast_nova")]["actions"]
    assert set(state["pipelineInvalidations"]) >= {"phase_4", "phase_5"}


def test_graph_frame_patch_invalidates_downstream_without_reopening_reference_gate(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_frame_dirty"
    graph = build_live_smoke_graph(project_dir)
    store = GraphStore(project_dir)
    store.save(graph)
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:00:00Z",
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                    "videoApprovedAt": "2026-04-13T07:10:00Z",
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )

    patch_graph_node(
        project_dir,
        "frame",
        "f_001",
        {"action_summary": "Nova pivots harder toward the train doors."},
    )

    state = load_workspace_state(project_dir)
    assert state["approvals"]["referencesApprovedAt"] == "2026-04-13T07:00:00Z"
    assert "timelineApprovedAt" not in state["approvals"]
    assert "videoApprovedAt" not in state["approvals"]
    assert set(state["pipelineInvalidations"]) >= {"phase_4", "phase_5"}


def test_save_timeline_overrides_marks_video_generation_dirty(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "timelineApprovedAt": "2026-04-13T07:05:00Z",
                    "videoApprovedAt": "2026-04-13T07:10:00Z",
                },
                "changeRequests": [],
            },
            indent=2,
        ),
    )

    save_timeline_overrides(
        project_dir,
        {
            "frameOverrides": {
                "f_001": {
                    "trimStart": 0.2,
                    "trimEnd": 0.1,
                }
            }
        },
    )

    invalidations = load_pipeline_invalidations(project_dir)
    state = load_workspace_state(project_dir)
    assert "phase_5" in invalidations
    assert "timelineApprovedAt" not in state["approvals"]
    assert "videoApprovedAt" not in state["approvals"]


def test_delete_graph_node_rejects_location_in_use(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_delete_guard"
    graph = build_live_smoke_graph(project_dir)
    store = GraphStore(project_dir)
    store.save(graph)

    try:
        delete_graph_node(project_dir, "location", "loc_rooftop")
    except ValueError as exc:
        assert "still reference" in str(exc)
    else:
        raise AssertionError("Expected location deletion to fail while frames still reference it")


def test_rewind_manifest_phases_marks_requested_phase_ready(tmp_path: Path) -> None:
    _, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Project One",
                    "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(8)},
            },
            indent=2,
        ),
    )

    rewind_manifest_phases(project_dir, 2, "creative_output_updated", source="test")

    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    assert manifest["phases"]["phase_1"]["status"] == "complete"
    assert manifest["phases"]["phase_2"]["status"] == "ready"
    assert manifest["phases"]["phase_3"]["status"] == "pending"
    assert manifest["phases"]["phase_6"]["status"] == "pending"


def test_mark_project_file_change_rewinds_preproduction_for_creative_output_updates(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(7)},
                "frames": [{"frameId": "f_001"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-04-13T07:00:00Z",
                    "referencesApprovedAt": "2026-04-13T07:05:00Z",
                    "timelineApprovedAt": "2026-04-13T07:10:00Z",
                    "videoApprovedAt": "2026-04-13T07:15:00Z",
                }
            },
            indent=2,
        ),
    )

    mark_project_file_change(project_dir, "creative_output/creative_output.md", source="test")

    state = load_workspace_state(project_dir)
    manifest = json.loads((project_dir / "project_manifest.json").read_text(encoding="utf-8"))
    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert "skeletonApprovedAt" not in state["approvals"]
    assert "referencesApprovedAt" not in state["approvals"]
    assert "timelineApprovedAt" not in state["approvals"]
    assert "videoApprovedAt" not in state["approvals"]
    assert set(state["pipelineInvalidations"]) >= {"phase_3", "phase_4", "phase_5", "phase_6", "phase_7"}
    assert manifest["phases"]["phase_3"]["status"] == "ready"
    assert manifest["phases"]["phase_4"]["status"] == "pending"
    assert snapshot["project"]["status"] == "skeleton_review"


def test_mark_project_file_change_for_graph_artifacts_only_invalidates_downstream(tmp_path: Path) -> None:
    _, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "approvals": {
                    "referencesApprovedAt": "2026-04-13T07:05:00Z",
                    "timelineApprovedAt": "2026-04-13T07:10:00Z",
                    "videoApprovedAt": "2026-04-13T07:15:00Z",
                }
            },
            indent=2,
        ),
    )

    mark_project_file_change(project_dir, "graph/narrative_graph.json", source="test")

    state = load_workspace_state(project_dir)
    assert state["approvals"]["referencesApprovedAt"] == "2026-04-13T07:05:00Z"
    assert "timelineApprovedAt" not in state["approvals"]
    assert "videoApprovedAt" not in state["approvals"]
    assert set(state["pipelineInvalidations"]) >= {"phase_5", "phase_6", "phase_7"}


def test_workspace_snapshot_prefers_dirty_preproduction_over_existing_complete_artifacts(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(7)},
                "frames": [
                    {
                        "frameId": "f_001",
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                        "videoPath": "video/clips/f_001.mp4",
                    }
                ],
            },
            indent=2,
        ),
    )
    (project_dir / "frames" / "composed").mkdir(parents=True, exist_ok=True)
    (project_dir / "frames" / "composed" / "f_001_gen.png").write_bytes(b"png")
    (project_dir / "video" / "clips").mkdir(parents=True, exist_ok=True)
    (project_dir / "video" / "clips" / "f_001.mp4").write_bytes(b"mp4")
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "pipelineInvalidations": {
                    "phase_2": {"phase": 2, "dirtyAt": "2026-04-13T07:00:00Z"},
                    "phase_3": {"phase": 3, "dirtyAt": "2026-04-13T07:00:01Z"},
                }
            },
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    assert snapshot["project"]["status"] == "skeleton_review"


def test_workspace_snapshot_and_ui_phase_report_tolerate_malformed_numeric_fields(tmp_path: Path) -> None:
    project_id, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Malformed Numerics",
                "phases": {"phase_2": {"status": "complete"}},
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": "not-a-number",
                        "narrativeBeat": "Nova scans the district.",
                        "sourceText": "Nova scans the district.",
                        "suggestedDuration": "fast-ish",
                        "dialogueRef": "dlg_001",
                    }
                ],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "video" / "prompts" / "f_001_video.json",
        json.dumps({"duration": "unknown"}, indent=2),
    )
    _write(
        project_dir / "logs" / "ui_timeline_overrides.json",
        json.dumps(
            {
                "frameOverrides": {"f_001": {"trimStart": "soon", "trimEnd": "later"}},
                "dialogueOverrides": {"dlg_001": {"startFrame": "start", "endFrame": "end", "duration": "medium"}},
            },
            indent=2,
        ),
    )
    append_ui_event(
        project_dir,
        {
            "path": f"/api/projects/{project_id}/chat/focus",
            "method": "POST",
            "statusCode": "bad-status",
            "durationMs": "slow",
            "error": "noise",
        },
    )
    _write(
        project_dir / "dialogue.json",
        json.dumps(
            {"dialogue": [{"dialogueId": "dlg_001", "line": "Hold.", "speaker": "Nova", "frameId": "f_001"}]},
            indent=2,
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)
    report_path = write_ui_phase_report(project_id, project_dir)
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert snapshot["timelineFrames"][0]["duration"] == 5.0
    assert snapshot["timelineFrames"][0]["trimStart"] == 0.0
    assert snapshot["dialogueBlocks"][0]["startFrame"] == 1
    assert report["eventSummary"]["errorEvents"] == 0


def test_clear_pipeline_invalidations_preserves_newer_dirty_state(tmp_path: Path) -> None:
    _, project_dir = _make_project(tmp_path)
    _write(
        project_dir / "logs" / "ui_workspace_state.json",
        json.dumps(
            {
                "pipelineInvalidations": {
                    "phase_4": {
                        "phase": 4,
                        "dirtyAt": "2026-04-13T07:15:00+00:00",
                        "reason": "graph_downstream_updated",
                    },
                    "phase_5": {
                        "phase": 5,
                        "dirtyAt": "2026-04-13T07:05:00+00:00",
                        "reason": "video_prompt_updated",
                    },
                }
            },
            indent=2,
        ),
    )

    clear_pipeline_invalidations(
        project_dir,
        4,
        5,
        not_after=datetime(2026, 4, 13, 7, 10, tzinfo=timezone.utc),
    )

    invalidations = load_workspace_state(project_dir)["pipelineInvalidations"]
    assert "phase_4" in invalidations
    assert "phase_5" not in invalidations


def test_entity_status_falls_back_to_graph_when_manifest_status_empty(tmp_path: Path) -> None:
    """Live-bug regression: locations/props showed status="pending" on the
    web pod even when the worker had stamped `image_status="generated"` on
    the corresponding graph node. The cause was workspace_api reading
    `item.get("imageStatus")` from the manifest only — the manifest writer
    lags behind the graph writer, so the FE got a stale "pending" until a
    manifest sync caught up. Falling through to graph_item's status field
    gives the FE an authoritative reading without waiting for manifest
    sync."""
    project_id = "proj_status_fallthrough"
    project_dir = tmp_path / project_id
    _write(
        project_dir / "project_manifest.json",
        json.dumps(
            {
                "projectName": "Status Fallthrough",
                "phases": {"phase_2": {"status": "complete"}},
                # Manifest entries WITHOUT compositeStatus / imageStatus —
                # this mirrors the live state where the manifest writer
                # hasn't synced after the graph writer stamped the status.
                "cast": [{"castId": "cast_julie", "name": "Julie", "compositePath": "cast/composites/cast_julie_ref.png"}],
                "locations": [{"locationId": "loc_field", "name": "Field", "primaryImagePath": "locations/primary/loc_field.png"}],
                "props": [{"propId": "prop_football", "name": "Football", "imagePath": "props/generated/prop_football.png"}],
            },
            indent=2,
        ),
    )
    _write(
        project_dir / "source_files" / "onboarding_config.json",
        json.dumps({"projectName": "Status Fallthrough"}, indent=2),
    )
    _write(
        project_dir / "graph" / "narrative_graph.json",
        json.dumps(
            {
                "cast": {
                    "cast_julie": {
                        "cast_id": "cast_julie",
                        "name": "Julie",
                        "composite_path": "cast/composites/cast_julie_ref.png",
                        "composite_status": "generated",
                        "storage_object_path": "owner/proj/cast/composites/cast_julie_ref.png",
                        "storage_bucket": "project-assets",
                    }
                },
                "locations": {
                    "loc_field": {
                        "location_id": "loc_field",
                        "name": "Field",
                        "primary_image_path": "locations/primary/loc_field.png",
                        "image_status": "generated",
                        "storage_object_path": "owner/proj/locations/primary/loc_field.png",
                        "storage_bucket": "project-assets",
                    }
                },
                "props": {
                    "prop_football": {
                        "prop_id": "prop_football",
                        "name": "Football",
                        "image_path": "props/generated/prop_football.png",
                        "image_status": "generated",
                        "storage_object_path": "owner/proj/props/generated/prop_football.png",
                        "storage_bucket": "project-assets",
                    }
                },
            }
        ),
    )

    snapshot = build_workspace_snapshot(project_id, project_dir)

    by_id = {entity["id"]: entity for entity in snapshot["entities"]}
    # All three entity types must surface the graph's writer-stamped status
    # (or a stricter "complete") instead of falling all the way through to
    # "pending".
    assert by_id["cast_julie"]["status"] == "generated"
    assert by_id["loc_field"]["status"] == "generated"
    assert by_id["prop_football"]["status"] == "generated"


# -- derive_pipeline_blocked ---------------------------------------------------
# Covers both surfacing paths added 2026-04-27 to fix the live "FEED STALLED"
# behavior on Frame Budget Test (phase 5 worker reported complete with
# failedCount=192, completedCount=0, project stuck at generating_video for ~16h).

def test_derive_pipeline_blocked_returns_none_when_no_phase_blocked() -> None:
    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_5": {"status": "running"},
        }
    }
    assert derive_pipeline_blocked(manifest) is None


def test_derive_pipeline_blocked_explicit_phase_status() -> None:
    manifest = {
        "phases": {
            "phase_4": {
                "status": "blocked",
                "blockedReason": "reference_assets_incomplete",
                "blockedAt": "2026-04-26T11:25:43+00:00",
                "blockedDetails": {"cast_ready": 1, "cast_expected": 5},
            }
        }
    }
    blocked = derive_pipeline_blocked(manifest)
    assert blocked is not None
    assert blocked["phase"] == 4
    assert blocked["phaseLabel"] == "Reference Image Populate"
    assert blocked["reason"] == "reference_assets_incomplete"
    assert blocked["blockedAt"] == "2026-04-26T11:25:43+00:00"
    assert blocked["details"] == {"cast_ready": 1, "cast_expected": 5}
    assert blocked["source"] == "manifest"


def test_derive_pipeline_blocked_picks_latest_explicit_block() -> None:
    # Multiple blocks shouldn't be possible in practice (the pipeline halts on
    # the first one), but the highest-numbered phase is the most recent
    # operator-actionable signal — assert the tie-break behaviour explicitly.
    manifest = {
        "phases": {
            "phase_4": {
                "status": "blocked",
                "blockedReason": "reference_assets_incomplete",
            },
            "phase_6": {
                "status": "blocked",
                "blockedReason": "video_clips_incomplete",
            },
        }
    }
    blocked = derive_pipeline_blocked(manifest)
    assert blocked is not None
    assert blocked["phase"] == 6
    assert blocked["reason"] == "video_clips_incomplete"


def test_derive_pipeline_blocked_infers_phase6_from_artifacts() -> None:
    # The exact shape behind the live Frame Budget Test stall: manifest claims
    # phase_6 complete (worker subprocess returned 0), but allClipsReady is
    # False because every Replicate call in the sweep failed. derive_pipeline_blocked
    # must infer the block so the UI surfaces "Video blocked" instead of parking
    # on a stale "RENDERING VIDEO 75%" pill.
    manifest = {
        "phases": {
            "phase_5": {"status": "complete"},
            "phase_6": {"status": "complete"},
        }
    }
    artifact_progress = {
        "expectedFrameCount": 64,
        "composedFrameCount": 64,
        "clipCount": 0,
        "allComposedFramesReady": True,
        "allClipsReady": False,
    }
    blocked = derive_pipeline_blocked(manifest, artifact_progress)
    assert blocked is not None
    assert blocked["phase"] == 6
    assert blocked["reason"] == "video_clips_incomplete"
    assert blocked["details"] == {"expected_clips": 64, "produced_clips": 0}
    assert blocked["source"] == "inferred_from_artifacts"


def test_derive_pipeline_blocked_infers_phase5_from_artifacts() -> None:
    manifest = {"phases": {"phase_5": {"status": "complete"}}}
    artifact_progress = {
        "expectedFrameCount": 20,
        "composedFrameCount": 0,
        "clipCount": 0,
        "allComposedFramesReady": False,
        "allClipsReady": False,
    }
    blocked = derive_pipeline_blocked(manifest, artifact_progress)
    assert blocked is not None
    assert blocked["phase"] == 5
    assert blocked["reason"] == "composed_frames_incomplete"
    assert blocked["details"] == {"expected_frames": 20, "produced_frames": 0}
    assert blocked["source"] == "inferred_from_artifacts"


def test_derive_pipeline_blocked_no_inference_without_artifact_progress() -> None:
    # Without artifact_progress, only explicit manifest blocks count. A phase
    # marked complete with no artifacts argument must NOT be treated as blocked
    # — we don't have enough info to know whether the artifacts are missing.
    manifest = {"phases": {"phase_5": {"status": "complete"}}}
    assert derive_pipeline_blocked(manifest) is None


def test_derive_pipeline_blocked_no_inference_when_expected_count_zero() -> None:
    # An empty graph (no frames yet) shouldn't trigger an inferred block —
    # there's nothing to compose / generate clips from in the first place.
    manifest = {"phases": {"phase_5": {"status": "complete"}}}
    artifact_progress = {
        "expectedFrameCount": 0,
        "composedFrameCount": 0,
        "clipCount": 0,
        "allComposedFramesReady": False,
        "allClipsReady": False,
    }
    assert derive_pipeline_blocked(manifest, artifact_progress) is None


def test_derive_pipeline_blocked_explicit_wins_over_inference() -> None:
    # If a phase is explicitly blocked (operator has actionable detail), surface
    # that record even when artifact-floor inference would also fire — the
    # explicit reason carries the failure_cause + counts the operator needs.
    manifest = {
        "phases": {
            "phase_3": {
                "status": "blocked",
                "blockedReason": "reference_assets_incomplete",
                "blockedDetails": {"cast_ready": 1},
            },
            "phase_5": {"status": "complete"},
        }
    }
    artifact_progress = {
        "expectedFrameCount": 10,
        "composedFrameCount": 10,
        "clipCount": 0,
        "allComposedFramesReady": True,
        "allClipsReady": False,
    }
    blocked = derive_pipeline_blocked(manifest, artifact_progress)
    assert blocked is not None
    assert blocked["phase"] == 3
    assert blocked["source"] == "manifest"
    assert blocked["reason"] == "reference_assets_incomplete"
