"""MCP storyatom_ingest / storyatom_query tools: Laya build + graph reads."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from core.local_project import LocalProject
from mcp.morpheus_mcp_server import MorpheusMCPServer
from pipeline.storyatom.v15_graph import find_sandbox_dir

SCRIPT_TEXT = "A cup touches a table in the bar\nEvan Mercer orders another round\n"


def _tiny_laya_graph() -> dict:
    return {
        "stats": {"words": 100, "standing_points": 2, "time_pockets": 1},
        "timePockets": [{
            "pocket_id": "TP_01", "member_time_ids": ["T_1", "T_2"],
            "location": "bar", "viewer_perspectives": ["unknowing"],
            "l6_expression_digest": "a cup touches a table",
        }],
        "standingTimePoints": [
            {"time_id": "T_1", "global_token_start": 0, "global_token_end": 50,
             "raw_50_tokens": "A cup touches a table in the bar",
             "viewer_perspective": "unknowing",
             "minted_or_touched_nodes": ["L4:CHAR:evan_mercer", "L4:LOC:bar"]},
            {"time_id": "T_2", "global_token_start": 50, "global_token_end": 100,
             "raw_50_tokens": "Evan Mercer orders another round",
             "viewer_perspective": "unknowing",
             "minted_or_touched_nodes": ["L4:CHAR:evan_mercer"]},
        ],
        "canonicalGraphNodes": [
            {"node_id": "L4:CHAR:evan_mercer", "level": 4, "category": "characters",
             "specificity_rank": 1, "display_name": "Evan Mercer",
             "akas": ["Evan"], "time_points": ["T_1", "T_2"],
             "semantic_notes": {"T_1": "Evan at the bar."},
             "relationships": [{"target_node_id": "L4:LOC:bar",
                                "relation": "co_appears_with", "time_id": "T_1"}]},
            {"node_id": "L4:LOC:bar", "level": 4, "category": "locations",
             "specificity_rank": 2, "display_name": "Bar", "akas": [],
             "time_points": ["T_1"], "semantic_notes": {}, "relationships": []},
        ],
        "mergedNodes": [],
    }


@pytest.fixture
def project(tmp_path: Path) -> LocalProject:
    proj_dir = tmp_path / "laya_mcp_project"
    return LocalProject.initialize(target_dir=proj_dir, name="Laya MCP Test")


@pytest.fixture
def laya_export(tmp_path: Path) -> Path:
    path = tmp_path / "laya.json"
    path.write_text(json.dumps(_tiny_laya_graph()), encoding="utf-8")
    return path


def _run(coro):
    return asyncio.run(coro)


def _ingest(server: MorpheusMCPServer, project: LocalProject, laya_export: Path) -> dict:
    return _run(server._tool_storyatom_ingest({
        "project_path_or_id": str(project.root),
        "laya_graph_json": str(laya_export),
        "script_path": str(_write_script(project)),
    }))


def _write_script(project: LocalProject) -> Path:
    script = project.root / "source_files" / "script.txt"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(SCRIPT_TEXT, encoding="utf-8")
    return script


def test_ingest_requires_export_or_engine(project: LocalProject) -> None:
    server = MorpheusMCPServer()
    res = _run(server._tool_storyatom_ingest({"project_path_or_id": str(project.root)}))
    assert "error" in res
    assert "laya_graph_json" in res["error"]


def test_ingest_builds_sandbox_and_marks_it(project: LocalProject, laya_export: Path) -> None:
    server = MorpheusMCPServer()
    res = _ingest(server, project, laya_export)
    assert res["status"] == "ingested", res
    assert res["nodes"] == 5
    assert res["store_cids"] == 5
    assert res["by_type"] == {"cast": 1, "loc": 1, "scene": 1, "ke": 2}

    sandbox = find_sandbox_dir(project.root)
    # A fresh project ships a pre-seeded empty sandbox; ingest replaces its
    # graph build in place rather than minting a second sandbox.
    assert sandbox is not None and sandbox == Path(res["sandbox"])
    assert (sandbox / "store.db").is_file()
    assert (sandbox / "graph" / "project_graph.json").is_file()
    assert (sandbox / "source" / "grid.json").is_file()
    marker = json.loads(
        (project.root / "story_atom" / ".morpheuswire_storyatom_project_id.json")
        .read_text(encoding="utf-8"))
    assert marker["projectId"] == sandbox.name

    # Re-ingest replaces the same sandbox rather than minting a new one.
    res2 = _ingest(server, project, laya_export)
    assert res2["status"] == "ingested"
    assert Path(res2["sandbox"]) == sandbox


def test_query_requires_sandbox(project: LocalProject) -> None:
    server = MorpheusMCPServer()
    res = _run(server._tool_storyatom_query(
        {"project_path_or_id": str(project.root), "op": "summary"}))
    assert "error" in res
    assert "storyatom_ingest" in res["error"]


def test_query_summary_search_node(project: LocalProject, laya_export: Path) -> None:
    server = MorpheusMCPServer()
    _ingest(server, project, laya_export)
    pid = str(project.root)

    summary = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "summary"}))
    assert summary["counts"]["nodes"] == 5
    assert summary["store_cids"] == 5

    hits = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "search", "query": "evan"}))
    assert [n["cid"] for n in hits["nodes"]] == ["cast_evan_mercer"]

    locs = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "search", "node_type": "loc"}))
    assert [n["cid"] for n in locs["nodes"]] == ["loc_bar"]

    node = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "node", "cid": "scene_tp_001"}))
    assert node["node"]["fields"]["location"] == "bar"
    assert node["edge_count"] == 2  # contains ke_t_1, ke_t_2

    missing = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "node", "cid": "cast_nobody"}))
    assert "error" in missing


def test_query_neighbors_scenes_timeline_span(project: LocalProject, laya_export: Path) -> None:
    server = MorpheusMCPServer()
    _ingest(server, project, laya_export)
    pid = str(project.root)

    neighbors = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "neighbors", "cid": "cast_evan_mercer"}))
    assert neighbors["incoming_count"] == 2  # touched at T_1 and T_2
    assert neighbors["outgoing_count"] == 1  # co_appears_with loc_bar

    scenes = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "scenes"}))
    assert scenes["count"] == 1
    assert scenes["scenes"][0]["cid"] == "scene_tp_001"
    assert scenes["scenes"][0]["member_count"] == 2

    timeline = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "timeline"}))
    assert timeline["total"] == 2
    assert [e["cid"] for e in timeline["events"]] == ["ke_t_1", "ke_t_2"]
    assert timeline["events"][0]["span_from"] == 0

    window = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "span", "span_from": 0, "span_to": 60}))
    assert [e["cid"] for e in window["events"]] == ["ke_t_1", "ke_t_2"]
    touched = {t["cid"] for t in window["touched"]}
    assert touched == {"cast_evan_mercer", "loc_bar"}

    bad = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "span"}))
    assert "error" in bad

    unknown = _run(server._tool_storyatom_query(
        {"project_path_or_id": pid, "op": "frobnicate"}))
    assert "error" in unknown
