from __future__ import annotations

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
