from __future__ import annotations

import json
import os
from pathlib import Path

from graph.store import GraphStore
from llm.morpheus_agent import DEFAULT_MORPHEUS_AGENT_MODEL, MorpheusAgent, extract_visual_references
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
    assert "update_manifest_frame_blocks" in names
    assert "update_graph_node" in names
    assert "update_graph_nodes" in names
    assert "refresh_manifest_projection" in names
    assert "regenerate_cast_composite" in names
    assert "regenerate_location_reference" in names
    assert "regenerate_prop_reference" in names


def test_read_only_tool_list_excludes_mutations() -> None:
    names = {tool["name"] for tool in build_project_tools(allow_mutations=False)}

    assert "get_graph_node" in names
    assert "read_project_file" in names
    assert "audit_storyboard_continuity" in names
    assert "update_manifest_frame_blocks" not in names
    assert "update_graph_node" not in names
    assert "regenerate_frame_image" not in names


def test_morpheus_agent_uses_same_grok43_model_for_both_modes() -> None:
    assert DEFAULT_MORPHEUS_AGENT_MODEL == "grok-4.3"
    if not (os.getenv("MORPHEUSWIRE_MORPHEUS_AGENT_MODEL") or os.getenv("MORPHEUSWIRE_AGENT_MODEL")):
        assert MorpheusAgent.CONVERSATE_MODEL == "grok-4.3"
    assert MorpheusAgent.EXECUTE_MODEL == MorpheusAgent.CONVERSATE_MODEL


def test_visual_reference_extraction_keeps_readable_id() -> None:
    text, refs = extract_visual_references("I would inspect {{frame:f_007}} first.")

    assert text == "I would inspect f_007 first."
    assert refs == [{"type": "frame", "id": "f_007"}]


def test_morpheus_requests_permission_before_mutation(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
        client=object(),  # type: ignore[arg-type]
    )

    response = agent.run(
        "Change frame f_008 so Lin is downstairs on the street.",
        system_prompt="",
        conversation_history=[],
    )

    assert "confirm" in response.lower()
    assert "Lin is downstairs" in response


def test_morpheus_approval_resolves_previous_permission_request(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
        client=object(),  # type: ignore[arg-type]
    )
    history = [
        {"role": "user", "content": "Change frame f_008 so Lin is downstairs on the street."},
        {"role": "agent", "content": "Confirm and I will apply: Change frame f_008 so Lin is downstairs on the street."},
        {"role": "user", "content": "yes do it"},
    ]

    assert agent._approved_pending_task("yes do it", history) == "Change frame f_008 so Lin is downstairs on the street."


def test_update_manifest_frame_blocks_patches_source_manifest(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    manifest_dir = tmp_path / "creative_output"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///Beats",
                "/:id=beat_001",
                "//:Frames",
                "/:id=f_008",
                "/:location=loc_sub_balcony",
                "/:cast_visible::cast_mei::frame_left::foreground::left::left::base=Mei watches from upstairs",
                "/:cast_visible::cast_lin::frame_right::midground::up::up::base=Lin looks up",
                "/:shot_description=upstairs balcony composition",
                "/:lighting=shadowed balcony",
                "//:Frames",
                "/:id=f_009",
                "/:location=loc_sub_balcony",
                "/:shot_description=old shot",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
    )

    result = json.loads(
        executor(
            "update_manifest_frame_blocks",
            json.dumps(
                {
                    "patches": [
                        {
                            "frame_id": "f_008",
                            "updates": {
                                "location": "loc_lin_flower_shop",
                                "cast_visible": [
                                    "/:cast_visible::cast_lin::frame_center::foreground::forward::toward_camera::base=Lin stands downstairs on the street outside the flower shop"
                                ],
                                "shot_description": "street-level composition on Lin downstairs; Mei is not visible",
                            },
                        }
                    ]
                }
            ),
        )
    )

    assert result["ok"] is True
    text = (manifest_dir / "manifest.md").read_text(encoding="utf-8")
    assert "/:location=loc_lin_flower_shop" in text
    assert "Mei watches from upstairs" not in text
    assert "street-level composition on Lin downstairs" in text
    assert (manifest_dir / ".morpheus_stash" / "creative_output__manifest.md.v0").exists()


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
    assert workspace_state["pipelineInvalidations"]["phase_5"]["source"] == "morpheus_apply_mode"


def test_update_graph_nodes_batches_range_edits(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "skills",
    )

    result = json.loads(
        executor(
            "update_graph_nodes",
            json.dumps(
                {
                    "patches": [
                        {
                            "node_type": "frame",
                            "node_id": "f_001",
                            "updates": {"location_id": "loc_rooftop", "shot_description": "Nova holds frame one."},
                        },
                        {
                            "node_type": "frame",
                            "node_id": "f_002",
                            "updates": {"location_id": "loc_rooftop", "shot_description": "Nova holds frame two."},
                        },
                    ]
                }
            ),
        )
    )

    assert result["ok"] is True
    assert result["updated_count"] == 2
    assert [item["node_id"] for item in result["results"]] == ["f_001", "f_002"]
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    frames = {item["frameId"]: item for item in manifest["frames"]}
    assert frames["f_001"]["shotDescription"] == "Nova holds frame one."
    assert frames["f_002"]["shotDescription"] == "Nova holds frame two."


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
