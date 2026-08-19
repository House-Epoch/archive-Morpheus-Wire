from __future__ import annotations

import json

from web import workspace_api, workspace_ui_report


def test_workspace_api_reexports_ui_report_helpers_for_compatibility():
    helper_names = [
        "_artifact_stats",
        "_route_stats",
        "_ui_break_findings",
        "build_ui_phase_report",
        "classify_ui_gate",
        "load_ui_phase_report",
        "write_ui_phase_report",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_ui_report, helper_name)


def test_classify_ui_gate_maps_studio_paths():
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/concept") == "onboarding"
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/skeleton") == "skeleton"
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/entities") == "references"
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/timeline") == "timeline"
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/video") == "video"
    assert workspace_ui_report.classify_ui_gate("/api/projects/p1/workspace") == "workspace"


def test_route_stats_aggregates_errors_and_duration():
    rows = workspace_ui_report._route_stats(
        [
            {"path": "/api/projects/p1/timeline", "statusCode": 200, "durationMs": 10, "timestamp": "t1"},
            {
                "path": "/api/projects/p1/timeline",
                "statusCode": 500,
                "durationMs": 30,
                "timestamp": "t2",
                "error": "boom",
            },
        ]
    )

    assert rows == [
        {
            "route": "/api/projects/p1/timeline",
            "gate": "timeline",
            "total": 2,
            "success": 1,
            "errors": 1,
            "avgDurationMs": 20.0,
            "lastStatus": 500,
            "lastError": "boom",
            "lastAt": "t2",
        }
    ]


def test_artifact_stats_requires_every_beat_act_to_be_compiled(tmp_path):
    graph = {
        "beats": {
            "beat-1": {"act": {"status": "compiled"}},
            "beat-2": "malformed",
        }
    }

    stats = workspace_ui_report._artifact_stats(tmp_path, graph, {})

    assert stats["scriptReady"] is False

    graph["beats"]["beat-2"] = {"act": {"status": "compiled"}}
    stats = workspace_ui_report._artifact_stats(tmp_path, graph, {})

    assert stats["scriptReady"] is True


def test_ui_break_findings_flag_missing_approved_artifacts():
    findings = workspace_ui_report._ui_break_findings(
        {
            "approvals": {
                "skeletonApprovedAt": "now",
                "referencesApprovedAt": "now",
                "scriptApprovedAt": "now",
                "timelineApprovedAt": "now",
                "videoApprovedAt": "now",
            }
        },
        {
            "hasOnboardingConfig": True,
            "hasSkeleton": False,
            "hasCreativeOutput": False,
            "hasGraph": True,
            "scriptReady": False,
            "castReferenceCount": 0,
            "locationReferenceCount": 0,
            "propReferenceCount": 0,
            "expectedFrameCount": 2,
            "frameCount": 2,
            "composedFrameCount": 1,
            "clipCount": 0,
            "imagePromptCount": 2,
            "videoPromptCount": 2,
            "sceneCount": 1,
        },
        [],
    )

    codes = {finding["code"] for finding in findings}
    assert {
        "approved_without_skeleton",
        "approved_without_creative_output",
        "approved_without_references",
        "approved_without_script",
        "approved_without_frames",
        "approved_without_clips",
    }.issubset(codes)


def test_production_errors_report_failed_canonical_artifacts_without_alias_duplicates(
    tmp_path,
):
    state_path = tmp_path / "graph" / "production_state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps(
            {
                "artifacts": {
                    "pkg_cast_campbell": {
                        "package_id": "pkg_cast_campbell",
                        "package_kind": "cast_base",
                        "status": "failed",
                        "error": "provider returned no usable artifact",
                        "input_authoring_revision": "sha256:revision",
                    },
                    "cast_campbell": {
                        "artifact_alias_of": "pkg_cast_campbell",
                        "status": "failed",
                    },
                    "pkg_cast_bowen": {
                        "package_id": "pkg_cast_bowen",
                        "status": "complete",
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    assert workspace_ui_report._production_errors(tmp_path) == [
        {
            "artifactId": "pkg_cast_campbell",
            "packageId": "pkg_cast_campbell",
            "kind": "cast_base",
            "entityId": "",
            "error": "provider returned no usable artifact",
            "authoringRevision": "sha256:revision",
        }
    ]


def test_ui_phase_report_counts_durable_provider_failures_as_errors(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        '{"projectName":"Failure visibility"}', encoding="utf-8"
    )
    (tmp_path / "project_manifest.json").write_text(
        '{"projectName":"Failure visibility"}', encoding="utf-8"
    )
    state_path = tmp_path / "graph" / "production_state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps(
            {
                "artifacts": {
                    "pkg_cast_campbell": {
                        "package_id": "pkg_cast_campbell",
                        "package_kind": "cast_base",
                        "status": "failed",
                        "error": "provider returned no usable artifact",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    report = workspace_ui_report.build_ui_phase_report("project-1", tmp_path)

    assert report["eventSummary"]["routeErrorEvents"] == 0
    assert report["eventSummary"]["productionErrorCount"] == 1
    assert report["eventSummary"]["errorEvents"] == 1
    assert report["productionErrors"][0]["packageId"] == "pkg_cast_campbell"
    assert "production_artifact_failed" in {
        finding["code"] for finding in report["breakFindings"]
    }
