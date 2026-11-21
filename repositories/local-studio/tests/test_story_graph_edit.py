"""Editing the Story Atom graph directly, with the replaced copy kept.

The graph is truth. These pin the three ways that can go quietly wrong: writing
to a different file than the one being read, a backup being mistaken for the
graph, and an edit failing to invalidate the media it changed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.graph_edit import (
    GraphEditError,
    apply_graph_edit,
    list_graph_backups,
    resolve_project_graph_path,
    restore_graph_backup,
    set_node_fields,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.v15_graph import load_project_graph


def _sandbox(project: Path) -> Path:
    return project / "story_atom" / "sw_test"


def _write(project: Path, name: str, nodes: list[dict]) -> Path:
    graph_dir = _sandbox(project) / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    path = graph_dir / name
    path.write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}), encoding="utf-8"
    )
    return path


def _nodes(prompt: str = "Lira on the shore at dawn") -> list[dict]:
    return [
        {"cid": "cast_lira", "fields": {"name": "Lira"}},
        {
            "cid": "chr_0001",
            "fields": {"line": "cast_lira finds prop_tube"},
            "rehydrated": {"fields": {"line": "Lira finds the tube"}},
        },
        {"cid": "frame_0001", "fields": {"composition": prompt, "subjects": ["cast_lira"]}},
        {"cid": "image_frame_0001", "fields": {"prompt": prompt, "of": "frame_0001"}},
    ]


def test_edit_targets_the_file_the_reader_actually_reads(tmp_path: Path) -> None:
    """Story Atom packages a scoped sibling; that one carries the media leaves.

    Writing the base file while the reader prefers the scoped package is an edit
    that silently does nothing.
    """
    project = tmp_path / "proj"
    _write(project, "project_graph.json", [{"cid": "cast_lira", "fields": {"name": "Lira"}}])
    scoped = _write(project, "project_graph.short-film.json", _nodes())

    assert resolve_project_graph_path(project) == scoped

    set_node_fields(project, "image_frame_0001", {"prompt": "Lira at night"}, reason="test")

    loaded = load_project_graph(_sandbox(project))
    prompts = {
        n["cid"]: n["fields"].get("prompt") for n in loaded["nodes"] if n["cid"].startswith("image_")
    }
    assert prompts["image_frame_0001"] == "Lira at night"


def test_a_backup_is_never_mistaken_for_the_graph(tmp_path: Path) -> None:
    """`load_project_graph` globs `project_graph.*.json` in the graph dir.

    A backup written beside the graph under that pattern could be selected AS
    the graph — silently reverting the story to an older copy.
    """
    project = tmp_path / "proj"
    _write(project, "project_graph.json", _nodes())

    for i in range(3):
        set_node_fields(project, "image_frame_0001", {"prompt": f"take {i}"}, reason="test")

    backups = list_graph_backups(project)
    assert len(backups) == 3
    graph_dir = _sandbox(project) / "graph"
    assert all(b.parent != graph_dir for b in backups), "backups must not sit beside the graph"
    # Belt and braces: the NAME alone must not look like a scoped package, so
    # moving a backup next to the graph could never turn it into the graph.
    assert all(not b.name.startswith("project_graph.") for b in backups)
    assert all("_prev_" in b.name for b in backups)
    for b in backups:
        moved = graph_dir / b.name
        moved.write_bytes(b.read_bytes())
        try:
            assert resolve_project_graph_path(project) != moved
        finally:
            moved.unlink()

    loaded = load_project_graph(_sandbox(project))
    prompt = next(
        n["fields"]["prompt"] for n in loaded["nodes"] if n["cid"] == "image_frame_0001"
    )
    assert prompt == "take 2", "the newest edit must remain operational, not a backup"


def test_the_replaced_copy_is_kept_and_restorable(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    _write(project, "project_graph.json", _nodes("original prompt"))

    edit = set_node_fields(project, "image_frame_0001", {"prompt": "changed prompt"}, reason="user asked")
    assert edit.backup.is_file()
    assert edit.changed_cids == ("image_frame_0001",)

    kept = json.loads(edit.backup.read_text(encoding="utf-8"))
    assert any(n["fields"].get("prompt") == "original prompt" for n in kept["nodes"])

    restore_graph_backup(project, edit.backup)
    sa = open_story_atom_graph(project)
    pic = next(p for p in sa.pictures() if p.cid == "frame_0001")
    assert pic.image_prompt == "original prompt"
    # Restoring is itself an edit, so the state it replaced is kept too.
    assert len(list_graph_backups(project)) == 2


def test_an_edit_invalidates_only_the_media_it_changed(tmp_path: Path) -> None:
    """The payoff of fingerprints: no dirty ledger, no cascade, no over-billing."""
    project = tmp_path / "proj"
    nodes = _nodes() + [
        {"cid": "frame_0002", "fields": {"composition": "the empty shore", "subjects": []}},
        {"cid": "image_frame_0002", "fields": {"prompt": "the empty shore", "of": "frame_0002"}},
    ]
    _write(project, "project_graph.json", nodes)

    sa = open_story_atom_graph(project)
    before = {p.cid: sa.unit_input_hash(p) for p in sa.pictures()}

    set_node_fields(project, "image_frame_0001", {"prompt": "Lira at night"}, reason="test")

    after_sa = open_story_atom_graph(project)
    after = {p.cid: after_sa.unit_input_hash(p) for p in after_sa.pictures()}

    assert after["frame_0001"] != before["frame_0001"], "the edited picture must be stale"
    assert after["frame_0002"] == before["frame_0002"], "an untouched picture must not be re-billed"


def test_the_display_copy_does_not_keep_showing_the_old_words(tmp_path: Path) -> None:
    """Story Atom ships a rehydrated mirror; a stale one shows the old line."""
    project = tmp_path / "proj"
    _write(project, "project_graph.json", _nodes())

    set_node_fields(project, "chr_0001", {"line": "Lira pockets the tube"}, reason="test")

    loaded = load_project_graph(_sandbox(project))
    node = next(n for n in loaded["nodes"] if n["cid"] == "chr_0001")
    assert node["fields"]["line"] == "Lira pockets the tube"
    assert node["rehydrated"]["fields"]["line"] == "Lira pockets the tube"


def test_editing_a_missing_node_is_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    _write(project, "project_graph.json", _nodes())
    with pytest.raises(GraphEditError):
        set_node_fields(project, "cast_nobody", {"name": "Nobody"})


def test_a_failed_edit_leaves_the_graph_intact(tmp_path: Path) -> None:
    """Never a half-written story."""
    project = tmp_path / "proj"
    path = _write(project, "project_graph.json", _nodes())
    before = path.read_text(encoding="utf-8")

    def _explode(_graph: dict) -> None:
        raise RuntimeError("edit failed midway")

    with pytest.raises(RuntimeError):
        apply_graph_edit(project, _explode, reason="test")

    assert path.read_text(encoding="utf-8") == before


def test_upsert_node_initializes_and_expands_graph(tmp_path: Path) -> None:
    """Conversational turns can create and expand character, place, and prop nodes live from scratch."""
    from pipeline.storyatom.graph_edit import upsert_node
    from pipeline.studio_view import studio_view

    project = tmp_path / "live_proj"
    project.mkdir(parents=True, exist_ok=True)
    (project / "project.json").write_text(json.dumps({"name": "Live Vault", "scope": "music_video"}), encoding="utf-8")

    res1 = upsert_node(
        project,
        "cast_elena",
        "cast",
        {"name": "Elena Vance", "role": "Lead vocalist", "appearance": "Silver jacket"},
        body="Lead singer on the rain-soaked stage.",
    )
    assert res1.changed_cids == ("cast_elena",)
    assert res1.graph_path.is_file()

    # Expanding the same character node merges new fields without losing existing ones
    upsert_node(
        project,
        "cast_elena",
        "cast",
        {"wardrobe": "Chrome trench coat", "voice": "Electric soprano"},
        edges=[{"source": "cast_elena", "target": "loc_stage", "type": "LOCATED_AT"}],
    )
    upsert_node(
        project,
        "loc_stage",
        "loc",
        {"name": "Neon Stage", "atmosphere": "Laser fog"},
    )

    view = studio_view(project)
    graph_by_id = {n["id"]: n for n in view["authoredGraph"]}
    assert "cast_elena" in graph_by_id
    assert graph_by_id["cast_elena"]["title"] == "Elena Vance"
    assert graph_by_id["cast_elena"]["fields"]["role"] == "Lead vocalist"
    assert graph_by_id["cast_elena"]["fields"]["wardrobe"] == "Chrome trench coat"
    assert any(e["source"] == "cast_elena" and e["target"] == "loc_stage" for e in view["authoredEdges"])


