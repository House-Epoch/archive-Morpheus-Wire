from __future__ import annotations

import json
from pathlib import Path

from graph.store import GraphStore
from llm.morpheus_agent import extract_visual_references
from llm.project_tools import build_project_tools, make_project_tool_executor
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def _disable_remote_persistence(monkeypatch) -> None:
    import supabase_persistence
    import workspace_api

    monkeypatch.setattr(supabase_persistence, "schedule_graph_snapshot_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_api, "schedule_graph_persistence", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_api, "sync_graph_snapshot_to_local", lambda *args, **kwargs: None)


def _seed_graph(project_dir: Path) -> None:
    graph = build_live_smoke_graph(project_dir)
    store = GraphStore(project_dir)
    store.save(graph)


def test_agent_tool_list_exposes_current_schema_actions() -> None:
    names = {tool["name"] for tool in build_project_tools()}

    assert "audit_storyboard_continuity" in names
    assert "update_graph_node" in names
    assert "refresh_manifest_projection" in names
    assert "regenerate_cast_composite" in names
    assert "regenerate_location_reference" in names
    assert "regenerate_prop_reference" in names


def test_visual_reference_extraction_keeps_readable_id() -> None:
    text, refs = extract_visual_references("I would inspect {{frame:f_007}} first.")

    assert text == "I would inspect f_007 first."
    assert refs == [{"type": "frame", "id": "f_007"}]


def test_update_graph_node_refreshes_manifest_projection(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
    )

    result = json.loads(
        executor(
            "update_graph_node",
            json.dumps(
                {
                    "node_type": "frame",
                    "node_id": "f_001",
                    "updates": {"shot_description": "Morpheus keeps Nova locked on the ledge."},
                }
            ),
        )
    )

    assert result["shot_description"] == "Morpheus keeps Nova locked on the ledge."
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    frame = next(item for item in manifest["frames"] if item["frameId"] == "f_001")
    assert frame["shotDescription"] == "Morpheus keeps Nova locked on the ledge."

    workspace_state = json.loads((tmp_path / "logs/ui_workspace_state.json").read_text(encoding="utf-8"))
    assert workspace_state["pipelineInvalidations"]["phase_4"]["source"] == "morpheus_apply_mode"


def test_storyboard_continuity_audit_reports_targeted_issues(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
    )

    report = json.loads(
        executor(
            "audit_storyboard_continuity",
            json.dumps({"scene_id": "scene_01", "max_issues": 8}),
        )
    )

    assert report["checked_frames"] == 2
    assert report["issue_count"] >= 1
    assert any(issue["type"] == "frame_image_missing_or_unresolved" for issue in report["issues"])
    assert any("regenerate_frame_image" in hint for hint in report["repair_hints"])
