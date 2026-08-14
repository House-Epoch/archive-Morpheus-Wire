"""Morpheus product assistant: inventory tools, personality, local CLI."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.llm.morpheus_agent import MorpheusAgent
from pipeline.llm.project_tools import build_project_tools, make_project_tool_executor
from scripts.morpheus_agent_local import PRODUCT_READ_TOOLS, PRODUCT_WRITE_TOOLS, main as local_main


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "orchid"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "cast_mei", "fields": {"name": "Mei"}},
                    {
                        "cid": "age_mei_adolescent",
                        "fields": {
                            "band": "adolescent",
                            "edges": [{"to": "cast_mei", "type": "belongs_to"}],
                        },
                    },
                    {
                        "cid": "state_mei_bridal_flowering",
                        "fields": {
                            "name": "bridal red at flowering",
                            "cast_id": "cast_mei",
                            "age_id": "age_mei_adolescent",
                            "wardrobe": {"top": "deep red bridal robes"},
                            "condition": "jade pin not yet set",
                            "cause": "runs to flower shop",
                        },
                    },
                    {"cid": "loc_pavilion", "fields": {"name": "Lu Xian Pavilion"}},
                    {"cid": "cast_lin", "fields": {"name": "Lin"}},
                    {
                        "cid": "panel_0001",
                        "fields": {
                            "subjects": ["cast_mei"],
                            "cast_age_state": ["state_mei_bridal_flowering"],
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return project


def _executor(project: Path):
    return make_project_tool_executor(
        project_root=project,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )


def test_product_tools_are_read_only() -> None:
    names = {tool["name"] for tool in build_project_tools(allow_mutations=False)}
    assert {
        "inventory_media",
        "list_missing_media",
        "locate_change",
        "plan_media_edit",
        "preview_contact_tree",
        "plan_lineage_edit",
    } <= names
    assert "apply_lineage_edit" not in names


def test_product_tools_stay_when_mutations_are_on() -> None:
    names = {tool["name"] for tool in build_project_tools()}
    assert set(PRODUCT_READ_TOOLS) <= names
    assert set(PRODUCT_WRITE_TOOLS) <= names


def test_personality_is_the_product_assistant() -> None:
    text = MorpheusAgent.PERSONALITY_PROMPT
    assert "product assistant" in text
    assert "ANSWER" in text
    assert "HELP" in text
    assert "ENACT" in text
    assert "CONTACT TREE" in text or "contact tree" in text.lower()
    assert "apply_lineage_edit" in text
    assert "inventory_media" in text
    assert "list_missing_media" in text
    assert "locate_change" in text
    assert "state_" in text
    assert "run_mass_edit" in text
    assert "cinematic co-director" not in text


def test_natural_wants_are_changes_not_questions() -> None:
    wants = [
        "Mei should be in bridal red",
        "I want her hair shorter",
        "I'd like her hair shorter",
        "the pavilion needs to be dusk",
        "make her coat indigo",
    ]
    for prompt in wants:
        assert not MorpheusAgent._looks_like_question(prompt), prompt
        assert MorpheusAgent._looks_like_desired_change(prompt), prompt

    # Questions that mention a want-word stay questions.
    assert MorpheusAgent._looks_like_question("what should her coat be?")
    assert MorpheusAgent._looks_like_question("What does the set look like?")


def test_inventory_media_lists_mei_state_hole(tmp_path: Path) -> None:
    report = json.loads(_executor(_project(tmp_path))("inventory_media", json.dumps({})))
    assert report["ok"] is True
    assert report["missing"] >= 1
    items = {row["item"] for row in report["rows"]}
    assert "cast:cast_mei:age_mei_adolescent:state_mei_bridal_flowering" in items


def test_list_missing_media_is_only_holes(tmp_path: Path) -> None:
    report = json.loads(
        _executor(_project(tmp_path))("list_missing_media", json.dumps({"kind": "state"}))
    )
    assert report["ok"] is True
    assert report["present"] == 0
    assert report["missing"] == report["total"]
    assert all(row["kind"] == "state" for row in report["rows"])
    assert all(row["present"] is False for row in report["rows"])


def test_locate_change_puts_clothes_on_the_state_not_the_cast(tmp_path: Path) -> None:
    report = json.loads(
        _executor(_project(tmp_path))(
            "locate_change",
            json.dumps({"query": "Mei should be wearing a longer bridal robe"}),
        )
    )
    assert report["ok"] is True
    assert report["facet"] == "wardrobe"
    assert report["who"]["cid"] == "cast_mei"
    assert report["owner"]["cid"] == "state_mei_bridal_flowering"
    assert report["owner"]["kind"] == "state"
    assert report["owner"]["write"]["node_type"] == "state"
    assert "cast_mei" not in str(report["owner"]["write"]["node_id"])
    assert "state_" in report["law"]


def test_update_graph_node_writes_wardrobe_on_the_state(tmp_path: Path) -> None:
    project = _project(tmp_path)
    executor = _executor(project)
    written = json.loads(
        executor(
            "update_graph_node",
            json.dumps(
                {
                    "node_type": "state",
                    "node_id": "state_mei_bridal_flowering",
                    "updates": {"wardrobe": {"top": "longer deep red bridal robes"}},
                }
            ),
        )
    )
    assert written["ok"] is True
    again = json.loads(
        executor(
            "locate_change",
            json.dumps({"query": "Mei's bridal robe"}),
        )
    )
    current = again["owner"]["current"]
    assert "longer" in json.dumps(current)


def test_core_prompt_says_clothes_are_state() -> None:
    from pipeline.llm.morpheus_agent import MORPHEUS_CORE_PROMPT_PATH

    text = MORPHEUS_CORE_PROMPT_PATH.read_text(encoding="utf-8")
    assert "locate_change" in text
    assert "state_" in text
    assert "cast_" in text
    assert "wardrobe" in text.lower()


def test_plan_media_edit_names_the_propagate_call(tmp_path: Path) -> None:
    report = json.loads(
        _executor(_project(tmp_path))(
            "plan_media_edit",
            json.dumps({"state_id": "state_mei_bridal_flowering"}),
        )
    )
    assert report["ok"] is True
    assert report["cast_id"] == "cast_mei"
    assert report["media_present"] is False
    assert report["regen"]["state_tag"] == "state_mei_bridal_flowering"
    assert report["agent_tool"] == "update_entity_reference_and_propagate"


def test_plan_media_edit_by_item_id(tmp_path: Path) -> None:
    report = json.loads(
        _executor(_project(tmp_path))(
            "plan_media_edit",
            json.dumps({"item": "cast:cast_mei:base"}),
        )
    )
    assert report["ok"] is True
    assert report["kind"] == "base"
    assert report["media_present"] is False


def test_contact_tree_walks_mei_to_the_panel(tmp_path: Path) -> None:
    report = json.loads(
        _executor(_project(tmp_path))(
            "preview_contact_tree",
            json.dumps({"entity_id": "cast_mei"}),
        )
    )
    assert report["ok"] is True
    desc = {row["cid"] for row in report["descendants"]}
    assert "state_mei_bridal_flowering" in desc
    assert "age_mei_adolescent" in desc
    pictures = {row["cid"] for row in report["pictures"]}
    assert "panel_0001" in pictures


def test_plan_remove_lists_the_panel_and_does_not_spend(tmp_path: Path) -> None:
    project = _project(tmp_path)
    report = json.loads(
        _executor(project)(
            "plan_lineage_edit",
            json.dumps({"entity_id": "cast_mei", "action": "remove"}),
        )
    )
    assert report["ok"] is True
    assert report["action"] == "remove"
    assert any(row["picture"] == "panel_0001" for row in report["rewire"])
    assert "state_mei_bridal_flowering" in report["drop_descendants"]
    # Plan must not have deleted her yet.
    after = json.loads(
        _executor(project)("preview_contact_tree", json.dumps({"entity_id": "cast_mei"}))
    )
    assert after["ok"] is True


def test_apply_remove_strips_mei_and_drops_her_state(tmp_path: Path) -> None:
    project = _project(tmp_path)
    report = json.loads(
        _executor(project)(
            "apply_lineage_edit",
            json.dumps({"entity_id": "cast_mei", "action": "remove"}),
        )
    )
    assert report["ok"] is True, report
    assert "panel_0001" in report["patched"]
    assert "cast_mei" in report["dropped"]
    assert "state_mei_bridal_flowering" in report["dropped"]
    gone = json.loads(
        _executor(project)("preview_contact_tree", json.dumps({"entity_id": "cast_mei"}))
    )
    assert gone["ok"] is False


def test_apply_replace_rewires_the_panel_to_lin(tmp_path: Path) -> None:
    project = _project(tmp_path)
    report = json.loads(
        _executor(project)(
            "apply_lineage_edit",
            json.dumps(
                {
                    "entity_id": "cast_mei",
                    "action": "replace",
                    "replacement_id": "cast_lin",
                }
            ),
        )
    )
    assert report["ok"] is True, report
    assert "panel_0001" in report["patched"]
    from pipeline.llm.agent_local import open_project

    panel = open_project(project).node("panel_0001")
    assert panel is not None
    subjects = panel.get("subjects") or (panel.get("fields") or {}).get("subjects")
    assert "cast_lin" in subjects
    assert "cast_mei" not in subjects


def test_local_tools_command_lists_the_product_surface(tmp_path: Path, capsys) -> None:
    code = local_main(["--project", str(_project(tmp_path)), "tools"])
    captured = capsys.readouterr()
    assert code == 0
    assert "inventory_media" in captured.out
    assert "run_mass_edit" in captured.out
    assert "MISSING" not in captured.out
