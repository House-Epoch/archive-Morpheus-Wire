"""Laya local ingest: export -> v1.5 projection mapping, sandbox round-trip."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from pipeline.storyatom.laya_ingest import ingest_laya_graph, laya_to_v15
from pipeline.storyatom.v15_graph import (
    is_v15_sandbox,
    load_project_graph,
    store_current_nodes,
    store_node_cids,
)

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
             "active_levels": {"1": False, "2": False, "3": False, "4": True, "5": False, "6": False},
             "viewer_perspective": "unknowing",
             "minted_or_touched_nodes": ["L4:CHAR:evan_mercer", "L4:LOC:bar"]},
            {"time_id": "T_2", "global_token_start": 50, "global_token_end": 100,
             "raw_50_tokens": "Evan Mercer orders another round",
             "active_levels": {"1": False, "2": False, "3": False, "4": True, "5": False, "6": False},
             "viewer_perspective": "unknowing",
             "minted_or_touched_nodes": ["L4:CHAR:evan_mercer"]},
        ],
        "canonicalGraphNodes": [
            {"node_id": "L4:CHAR:evan_mercer", "level": 4, "category": "characters",
             "specificity_rank": 1, "display_name": "Evan Mercer",
             "akas": ["Evan", "L4:CHAR:evan"], "merged_into_id": None,
             "parent_node_ids": [], "time_points": ["T_1", "T_2"],
             "semantic_notes": {"T_1": "Evan at the bar."},
             "attributes": {},
             "relationships": [{"target_node_id": "L4:LOC:bar",
                                "relation": "co_appears_with", "time_id": "T_1"}]},
            {"node_id": "L4:LOC:bar", "level": 4, "category": "locations",
             "specificity_rank": 2, "display_name": "Bar",
             "akas": [], "merged_into_id": None, "parent_node_ids": [],
             "time_points": ["T_1"], "semantic_notes": {}, "attributes": {},
             "relationships": []},
        ],
        "mergedNodes": [],
    }


def test_laya_to_v15_shape_and_mapping() -> None:
    payload = laya_to_v15(_tiny_laya_graph(), run_id="test-run")
    assert payload["format"] == "storyatom.graph/v1.5"
    by_type = payload["counts"]["by_type"]
    assert by_type == {"cast": 1, "loc": 1, "scene": 1, "ke": 2}
    assert payload["counts"]["nodes"] == 5

    cast = next(n for n in payload["nodes"] if n["type"] == "cast")
    assert cast["cid"] == "cast_evan_mercer"
    assert cast["authored_by"] == "laya_local_ingest"
    assert cast["fields"]["aliases"] == ["Evan"]
    assert cast["fields"]["temporal_presence"] == 2
    assert cast["fields"]["tags"]["laya_rank"] == "1"

    ke = next(n for n in payload["nodes"] if n["cid"] == "ke_t_1")
    assert ke["fields"]["span_from"] == 0 and ke["fields"]["span_to"] == 50

    edge_types = {(e["from_cid"], e["to_cid"], e["type"]) for e in payload["edges"]}
    assert ("scene_tp_001", "ke_t_1", "contains") in edge_types
    assert ("ke_t_1", "cast_evan_mercer", "touches") in edge_types
    rel = next(e for e in payload["edges"] if e["type"] == "co_appears_with")
    assert rel["span_from"] == 0 and rel["span_to"] == 50
    assert rel["evidence"] == "T_1"


def test_laya_ingest_deterministic_guids() -> None:
    a = laya_to_v15(_tiny_laya_graph(), run_id="r1")
    b = laya_to_v15(_tiny_laya_graph(), run_id="r2")
    assert [n["guid"] for n in a["nodes"]] == [n["guid"] for n in b["nodes"]]


def test_ingest_roundtrip_loads_through_v15(tmp_path: Path) -> None:
    src = tmp_path / "laya.json"
    src.write_text(json.dumps(_tiny_laya_graph()), encoding="utf-8")
    sandbox = tmp_path / "sandbox"
    dest = ingest_laya_graph(src, sandbox, script_text=SCRIPT_TEXT)
    assert dest.is_file()
    assert (sandbox / "source" / "laya_export.json").is_file()

    payload = load_project_graph(sandbox)
    assert payload is not None
    assert payload["format"] == "storyatom.graph/v1.5"
    assert payload["counts"]["nodes"] == 5
    assert payload["counts"]["edges"] == len(payload["edges"])

    # Laya is the authoring path: the sandbox is a full v1.5 citizen with a
    # canonical store.db (nodes + edges + write patches) and a source grid.
    expected_cids = {"cast_evan_mercer", "loc_bar", "scene_tp_001",
                     "ke_t_1", "ke_t_2"}
    assert (sandbox / "store.db").is_file()
    assert store_node_cids(sandbox) == expected_cids
    assert len(store_current_nodes(sandbox)) == 5
    assert is_v15_sandbox(sandbox)

    grid = json.loads((sandbox / "source" / "grid.json").read_text(encoding="utf-8"))
    assert grid["format"] == "storyatom.grid/v1.5"
    assert len(grid["rows"]) == 2

    con = sqlite3.connect(sandbox / "store.db")
    try:
        (patches,) = con.execute("SELECT COUNT(*) FROM patches").fetchone()
        (edges,) = con.execute("SELECT COUNT(*) FROM edges").fetchone()
    finally:
        con.close()
    assert patches == 5  # one write patch per authored node
    assert edges == payload["counts"]["edges"]


def test_ingest_projection_only_when_store_disabled(tmp_path: Path) -> None:
    src = tmp_path / "laya.json"
    src.write_text(json.dumps(_tiny_laya_graph()), encoding="utf-8")
    sandbox = tmp_path / "sandbox"
    ingest_laya_graph(src, sandbox, author_store_db=False)
    assert not (sandbox / "store.db").exists()
    assert (sandbox / "graph" / "project_graph.json").is_file()
