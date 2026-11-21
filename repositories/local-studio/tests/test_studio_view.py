import json
from pathlib import Path

from pipeline.studio_view import studio_view


def test_studio_view_reads_world_moments_and_media_from_files(tmp_path: Path) -> None:
    root = tmp_path / "neon"
    (root / "story").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": "Neon", "scope": "trailer", "media_style": "live_clear",
        "aspect_ratio": "16:9", "meta": {"conversation_context": {
            "premise": "A courier runs.", "synopsis": "A courier runs the night market.",
            "notes": "Wet streets. No guns.", "look": "live action, real life, sodium lamps",
            "agreed_duration_seconds": 20}}}))
    (root / "story_context.json").write_text(json.dumps({
        "project_id": "p", "name": "Neon", "scope": "trailer", "media_style": "live_clear", "aspect_ratio": "16:9",
        "cast": {"cast_a": {"cid": "cast_a", "name": "The Courier"}},
        "locations": {"loc_market": {"cid": "loc_market", "name": "the market"}}, "props": {},
        "events": [{"cid": "chr_0001", "seq": 1, "line": "cast_a runs through subloc_market_stall", "cast_ids": ["cast_a"],
                    "participants": ["cast_a", "subloc_market_stall"], "dialogue": [{"speaker_name": "The Courier", "text": "Go."}]},
                   {"cid": "chr_0002", "seq": 2, "line": "cast_a hides", "cast_ids": ["cast_a"]}],
    }))
    (root / "story" / "cut.json").write_text(json.dumps({"moments": ["chr_0001"]}))
    for rel in ("cast/composites/cast_a_ref.png", "frames/composed/frame_0001_chr_0001.png"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"png")

    view = studio_view(root)
    assert view["brief"]["premise"] == "A courier runs." and view["brief"]["durationSec"] == 20
    assert view["brief"]["synopsis"] == "A courier runs the night market."
    assert view["brief"]["notes"] == "Wet streets. No guns."
    assert view["brief"]["look"] == "live action, real life, sodium lamps"
    assert view["cast"][0]["imageUrl"].startswith("/api/projects/neon/file/cast/composites/cast_a_ref.png?v=")
    assert view["cast"][0]["moments"] == [1, 2]
    assert view["locations"][0]["imageUrl"] is None
    first, second = view["moments"]
    assert first["inCut"] and not second["inCut"]
    assert first["line"] == "The Courier runs through market stall"
    assert first["locationIds"] == ["loc_market"] and first["frameUrl"] and first["clipUrl"] is None
    assert first["dialogue"] == [{"speaker": "The Courier", "text": "Go."}]
    assert view["finalCut"] is None and view["audio"] == []


def test_studio_view_reads_story_atom_flat_graph_nodes(tmp_path: Path) -> None:
    """Story Atom's own projection keeps each node's fields on the node and its provenance under `tags`."""
    root = tmp_path / "bottle"
    (root / "graph").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": "Bottle", "scope": "trailer"}))
    (root / "graph" / "project_graph.json").write_text(json.dumps({"format": "storyatom.graph/v1.5", "nodes": [
        {"cid": "thm_wonder", "name": "wonder pierces solitude", "statement": "The heart yields.",
         "tags": {"authored_by": "thematic_agent", "wave": "2.7", "scope": "trailer"}},
        {"cid": "rel_0001", "type": "residence", "from": "cast_keeper", "to": "loc_lighthouse",
         "tags": {"authored_by": "relation_agent", "wave": "3"}},
        {"cid": "vw_0001", "chr_id": "chr_0001", "tension": "Is anyone here?", "tags": {"authored_by": "viewer_agent", "wave": "3.5"}},
    ], "edges": []}))

    graph = {n["id"]: n for n in studio_view(root)["authoredGraph"]}
    assert graph["thm_wonder"]["title"] == "wonder pierces solitude"
    assert graph["thm_wonder"]["fields"]["statement"] == "The heart yields."
    assert graph["thm_wonder"]["wave"] == "2.7" and graph["thm_wonder"]["authoredBy"] == "thematic_agent"
    assert graph["rel_0001"]["type"] == "rel" and graph["rel_0001"]["fields"]["type"] == "residence"
    assert graph["vw_0001"]["fields"]["tension"] == "Is anyone here?" and "tags" not in graph["vw_0001"]["fields"]


def test_studio_view_reads_the_graph_file_when_the_story_store_is_empty(tmp_path: Path, monkeypatch) -> None:
    """A Story Atom store with no nodes yet (newer than the graph file) must not blank the project's graph."""
    import pipeline.studio_view as sv

    root = tmp_path / "pulse"
    (root / "graph").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": "Pulse", "scope": "trailer"}))
    (root / "graph" / "project_graph.json").write_text(json.dumps({"format": "storyatom.graph/v1.5", "nodes": [
        {"cid": "dlgx_chr_0005_0001", "chr_id": "chr_0005", "speaker": "xtr_patron", "text": "Hey! Watch the table!",
         "tags": {"authored_by": "dlgx_agent", "wave": "3.2"}},
    ]}))
    monkeypatch.setattr(sv, "_live_graph_nodes", lambda *_: [])

    graph = {n["id"]: n for n in studio_view(root)["authoredGraph"]}
    assert graph["dlgx_chr_0005_0001"]["fields"]["text"] == "Hey! Watch the table!"
    assert graph["dlgx_chr_0005_0001"]["type"] == "dlgx" and graph["dlgx_chr_0005_0001"]["wave"] == "3.2"
