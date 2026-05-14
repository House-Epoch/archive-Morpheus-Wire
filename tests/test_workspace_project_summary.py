from __future__ import annotations

import json

from web import workspace_api, workspace_project_summary


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_workspace_api_reexports_project_summary_helpers_for_compatibility():
    assert workspace_api._build_project_summary is workspace_project_summary._build_project_summary
    assert workspace_api._project_selection_description is workspace_project_summary._project_selection_description


def test_project_selection_description_prefers_graph_world_then_bible_then_onboarding(tmp_path):
    _write_json(
        tmp_path / "graph" / "narrative_graph.json",
        {"world": {"world_description": "A lunar city.", "culture": "Guild-run."}},
    )
    assert workspace_project_summary._project_selection_description(tmp_path, {"extraDetails": "Fallback"}) == (
        "A lunar city. Guild-run."
    )

    (tmp_path / "graph" / "narrative_graph.json").unlink()
    _write_json(tmp_path / "bible" / "bible_summary.json", {"story_premise": "A courier changes sides."})
    assert workspace_project_summary._project_selection_description(tmp_path, {"extraDetails": "Fallback"}) == (
        "A courier changes sides."
    )

    (tmp_path / "bible" / "bible_summary.json").unlink()
    assert workspace_project_summary._project_selection_description(tmp_path, {"extraDetails": "Fallback"}) == "Fallback"


def test_build_project_summary_uses_manifest_name_and_cover_meta(tmp_path):
    _write_json(tmp_path / "reports" / "project_cover_meta.json", {"summary": "Cover summary."})
    manifest = {
        "projectName": "Manifest Name",
        "updatedAt": "2026-01-02T00:00:00+00:00",
        "phases": {"phase_0": {"completedAt": "2026-01-01T00:00:00+00:00"}},
        "coverImagePath": "reports/project_cover.png",
    }
    onboarding = {"projectName": "Onboarding Name", "creativeFreedom": "wild", "extraDetails": "Fallback"}

    summary = workspace_project_summary._build_project_summary(
        "project_a",
        tmp_path,
        manifest,
        onboarding,
        completion_state={idx: False for idx in range(8)},
    )

    assert summary["id"] == "project_a"
    assert summary["name"] == "Manifest Name"
    assert summary["description"] == "Cover summary."
    assert summary["createdAt"] == "2026-01-01T00:00:00+00:00"
    assert summary["updatedAt"] == "2026-01-02T00:00:00+00:00"
    assert summary["creativityLevel"] == "wild"
    assert summary["coverImageUrl"] == f"/api/projects/{tmp_path.name}/file/reports/project_cover.png"
    assert summary["coverSummary"] == "Cover summary."
