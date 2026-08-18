from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from observability.workflow_report import build_workflow_report, refresh_workflow_report
from pipeline.kernel.workflow_ledger import LocalWorkflowLedger
from web.routes.observability import (
    ObservabilityRouteDependencies,
    create_observability_router,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _project(root: Path) -> Path:
    project = root / "project-a"
    _write_json(project / "source_files" / "onboarding_config.json", {"projectName": "A"})
    _write_json(
        project / "project_manifest.json",
        {"projectId": "project-a", "phases": {"phase_0": {"status": "complete"}}},
    )
    return project


def test_phase1_output_patterns_include_frame_intent(tmp_path: Path) -> None:
    from pipeline.kernel.workflow_ledger import STAGE_DEFINITIONS

    patterns = STAGE_DEFINITIONS[1].output_patterns
    assert "creative_output/manifest.md" in patterns
    assert "creative_output/frame_intent.json" in patterns

    project = _project(tmp_path)
    (project / "creative_output").mkdir(parents=True, exist_ok=True)
    (project / "creative_output" / "manifest.md").write_text("///Project\n", encoding="utf-8")
    (project / "creative_output" / "frame_intent.json").write_text(
        '{"f_001": {"camera": {}}}', encoding="utf-8"
    )
    ledger = LocalWorkflowLedger(project, run_id="phase1-outputs", configured_mode="shadow")
    ledger.start_run(start_phase=1, end_phase=1, only_phase=1)
    stage = ledger.begin_stage(1)
    outputs = ledger.finish_stage(stage, status="completed")
    ledger.finish_run(status="completed")
    assert len(outputs) >= 2
    with sqlite3.connect(project / "observability" / "workflow_ledger.sqlite3") as connection:
        rows = connection.execute(
            "SELECT rel_path FROM artifacts WHERE role='output' ORDER BY rel_path"
        ).fetchall()
        rels = {r[0] for r in rows}
        assert "creative_output/manifest.md" in rels
        assert "creative_output/frame_intent.json" in rels
        assert connection.execute(
            "SELECT output_artifact_count FROM stage_runs"
        ).fetchone()[0] >= 2


def test_local_ledger_records_run_stage_attempt_artifacts_and_edges(tmp_path: Path) -> None:
    project = _project(tmp_path)
    run_id = "11111111111111111111111111111111"
    ledger = LocalWorkflowLedger(project, run_id=run_id, configured_mode="shadow")
    ledger.start_run(start_phase=0, end_phase=0)
    stage = ledger.begin_stage(0)
    ledger.finish_stage(stage, status="completed")
    ledger.finish_run(status="completed", duration_seconds=1.25)
    telemetry = project / "logs" / "telemetry" / "events.jsonl"
    telemetry.parent.mkdir(parents=True, exist_ok=True)
    telemetry.write_text(
        json.dumps({"timestamp": "2026-07-10T00:00:00+00:00", "level": "INFO", "event": "pipeline_started", "run_id": run_id}) + "\n",
        encoding="utf-8",
    )

    report = refresh_workflow_report(project, run_id=run_id, verify_hashes=True)

    assert report["recording"] == {
        "enabled": True,
        "mode": "shadow",
        "configuredMode": "shadow",
        "claimAuthority": "jobs",
        "databasePath": "observability/workflow_ledger.sqlite3",
        "reportJsonPath": "observability/workflow_report.json",
        "reportMarkdownPath": "observability/workflow_report.md",
    }
    assert report["run"]["status"] == "completed"
    assert report["counts"]["stages"] == 1
    assert report["counts"]["workItems"] == 1
    assert report["counts"]["attempts"] == 1
    assert report["counts"]["artifacts"] == 2
    assert report["counts"]["edges"] == 1
    assert report["health"]["score"] == 100
    assert report["anomalies"] == []
    assert (project / "observability" / "workflow_report.json").is_file()
    assert (project / "observability" / "workflow_report.md").is_file()

    with sqlite3.connect(project / "observability" / "workflow_ledger.sqlite3") as connection:
        assert connection.execute("SELECT status FROM pipeline_runs").fetchone()[0] == "completed"
        assert connection.execute("SELECT status FROM stage_runs").fetchone()[0] == "completed"
        assert connection.execute("SELECT status FROM work_attempts").fetchone()[0] == "succeeded"


def test_completed_stage_without_outputs_is_not_silent(tmp_path: Path) -> None:
    project = _project(tmp_path)
    ledger = LocalWorkflowLedger(project, run_id="run-missing", configured_mode="shadow")
    ledger.start_run(start_phase=3, end_phase=3, only_phase=3)
    stage = ledger.begin_stage(3)
    ledger.finish_stage(stage, status="completed")
    ledger.finish_run(status="completed")

    report = build_workflow_report(project)
    codes = {item["code"] for item in report["anomalies"]}
    assert "stage_success_without_artifacts" in codes
    assert "current_quality_gate_failed" in codes
    assert report["health"]["critical"] >= 1


def test_manifest_block_details_replace_generic_system_exit(tmp_path: Path) -> None:
    project = _project(tmp_path)
    blocked_path = project / "creative_output" / "checkpoint.json.tmp"
    _write_json(
        project / "project_manifest.json",
        {
            "projectId": "project-a",
            "phases": {
                "phase_2": {
                    "status": "blocked",
                    "blockedReason": "phase_2_node_rep_failed",
                    "blockedDetails": {
                        "errorType": "RuntimeError",
                        "message": (
                            "native checkpoint publish failed: "
                            + str(blocked_path).replace("\\", "\\\\")
                        ),
                    },
                }
            },
        },
    )
    ledger = LocalWorkflowLedger(project, run_id="run-blocked", configured_mode="shadow")
    ledger.start_run(start_phase=2, end_phase=2, only_phase=2)
    stage = ledger.begin_stage(2)
    ledger.finish_stage(stage, status="failed", error=SystemExit(1))
    ledger.finish_run(status="failed", error=SystemExit(1))

    report = build_workflow_report(project)

    assert report["run"]["errorType"] == "RuntimeError"
    assert report["stages"][0]["errorType"] == "RuntimeError"
    normalized_error = report["stages"][0]["errorMessage"].replace("\\", "/")
    assert normalized_error.endswith("<project>/creative_output/checkpoint.json.tmp")
    assert str(project) not in report["stages"][0]["errorMessage"]
    assert "stage_terminal_failure" in {item["code"] for item in report["anomalies"]}


def test_inventory_scan_detects_native3d_handoff_loss(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_json(
        project / "project_manifest.json",
        {"projectId": "project-a", "phases": {"phase_3": {"status": "complete"}}},
    )
    _write_json(
        project / "graph" / "narrative_graph.json",
        {
            "frame_order": ["f1"],
            "frames": {
                "f1": {
                    "frame_id": "f1",
                    "location_id": "loc_a",
                    "camera_facing": "north",
                    "scene_intent": {
                        "placements": [{"id": "cast_a", "x": 2, "z": 1}],
                        "camera": {"x": 3, "z": 4, "facing": "east"},
                    },
                }
            },
            "locations": {"loc_a": {"location_id": "loc_a", "name": "Room"}},
            "spatial_world": {"construct_ref_map": {}},
        },
    )
    _write_json(project / "frames" / "prompts" / "f1_image.json", {"prompt": "Room"})

    report = build_workflow_report(project)
    codes = {item["code"] for item in report["anomalies"]}
    assert report["recording"]["mode"] == "inventory"
    assert "native3d_camera_facing_mismatch" in codes
    assert "native3d_act_frame_missing" in codes
    assert "native3d_grounding_missing" in codes
    assert "native3d_location_construct_missing" in codes
    assert "native3d_previs_not_conditioning_prompt" in codes


def test_observability_routes_return_live_and_persisted_scan(tmp_path: Path) -> None:
    project = _project(tmp_path)
    app = FastAPI()
    app.include_router(
        create_observability_router(
            ObservabilityRouteDependencies(
                assert_project=lambda project_id: project if project_id == project.name else (_ for _ in ()).throw(AssertionError())
            )
        )
    )
    client = TestClient(app)

    live = client.get(f"/api/projects/{project.name}/observability")
    assert live.status_code == 200
    assert live.json()["links"]["json"].endswith("observability/workflow_report.json")

    scan = client.post(f"/api/projects/{project.name}/observability/scan?verify_hashes=true")
    assert scan.status_code == 200
    assert (project / "observability" / "workflow_report.json").is_file()


def test_observability_surfaces_package_revision_alignment(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_json(
        project / "graph" / "production_state.json",
        {
            "schema": "morpheus.production_state/v1",
            "revision": 4,
            "meta": {"current_authoring_revision": "B"},
            "artifacts": {
                "clip_1": {
                    "package_id": "clip_1",
                    "package_kind": "clip",
                    "status": "complete",
                    "input_package_hash": "package-hash-a",
                    "reference_binding_hash": "reference-hash-a",
                    "input_authoring_revision": "A",
                    "current_authoring_revision": "B",
                    "execution_lane": "video_v2_package",
                    "job_key": "video_generation",
                    "stale_reason": "authoring_revision_changed",
                }
            },
        },
    )

    report = build_workflow_report(project)

    execution = report["storyAtomExecution"]
    assert execution["currentAuthoringRevision"] == "B"
    assert execution["summary"] == {
        "decisions": 1,
        "aligned": 0,
        "mismatched": 1,
        "unknown": 0,
    }
    decision = execution["decisions"][0]
    assert decision["selectedLane"] == "video_v2_package"
    assert decision["revisions"] == {
        "current": "B",
        "package": "A",
        "input": "A",
        "expected": None,
        "artifact": None,
        "match": False,
    }
    assert "storyatom_authoring_revision_mismatch" in {
        item["code"] for item in report["anomalies"]
    }


def test_observability_marks_lookup_alias_as_non_authoritative(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_json(
        project / "graph" / "production_state.json",
        {
            "artifacts": {
                "clip_1": {
                    "package_id": "clip_1",
                    "package_kind": "clip",
                    "status": "stale",
                    "input_package_hash": "hash-1",
                },
                "video_frame_1": {
                    "package_id": "clip_1",
                    "package_kind": "clip",
                    "status": "complete",
                    "input_package_hash": "hash-1",
                    "artifact_alias_of": "clip_1",
                },
            }
        },
    )

    report = build_workflow_report(project)
    alias = next(
        item
        for item in report["storyAtomExecution"]["decisions"]
        if item["itemId"] == "video_frame_1"
    )

    assert alias["artifactAliasOf"] == "clip_1"
    assert alias["authoritative"] is False
    assert "storyatom_alias_completion_not_authoritative" in {
        item["code"] for item in report["anomalies"]
    }
