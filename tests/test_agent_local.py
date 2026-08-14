"""Local Morpheus-agent loop: sockets, missing plates, one-state plans."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.llm.agent_local import inventory, missing, open_project, plan_state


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


def test_inventory_lists_mei_state_as_a_hole(tmp_path: Path) -> None:
    sa = open_project(_project(tmp_path))
    items = {row["item"]: row for row in inventory(sa)}
    assert "cast:cast_mei:base" in items
    assert "cast:cast_mei:age_mei_adolescent:state_mei_bridal_flowering" in items
    assert items["cast:cast_mei:age_mei_adolescent:state_mei_bridal_flowering"]["present"] is False
    holes = {row["item"] for row in missing(sa)}
    assert "cast:cast_mei:age_mei_adolescent:state_mei_bridal_flowering" in holes


def test_plan_state_names_the_hole_and_the_touching_panel(tmp_path: Path) -> None:
    sa = open_project(_project(tmp_path))
    plan = plan_state(sa, "state_mei_bridal_flowering")
    assert plan["ok"] is True
    assert plan["cast_id"] == "cast_mei"
    assert plan["media_present"] is False
    assert "panel_0001" in plan["touching_pictures"]
    assert plan["regen"]["state_tag"] == "state_mei_bridal_flowering"
    assert plan["regen"]["dry_run"] is True
    assert plan["cause"] == "runs to flower shop"
    assert plan["wardrobe"]["top"] == "deep red bridal robes"


def test_a_written_plate_drops_off_the_missing_list(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_project(project)
    hole = next(
        row
        for row in missing(sa)
        if row["kind"] == "state"
    )
    path = project / hole["media"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"plate")
    sa = open_project(project)
    assert hole["item"] not in {row["item"] for row in missing(sa)}
