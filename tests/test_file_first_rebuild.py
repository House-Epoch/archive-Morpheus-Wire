"""Tests verifying the file-first contract and index rebuildability.

Verifies:
1. Projects export canonical narrative files into story/ and graph/.
2. SQLite databases (project.sqlite3 and store.db) are derived indexes, NOT canonical storage.
3. Deleting SQLite databases and running rebuild restores all indexes with full fidelity.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from core.local_project import LocalProject


def test_optional_conversation_context_round_trips_without_graph_mutation(tmp_path: Path) -> None:
    project = LocalProject.initialize(tmp_path / "context-project", name="Context Project")

    saved = project.update_project_context(
        intent="A quiet botanical mystery",
        desired_output="comic",
        media_style="ink wash",
        aspect_ratio="4:3",
        supplied_materials=["dialogue.mp3"],
        open_notes="Ask about audio role",
        unknown_value=None,
    )

    reopened = LocalProject(project.root)
    assert reopened.get_project_context() == saved
    assert saved["desired_output"] == "comic"
    assert "unknown_value" not in saved
    config = json.loads((project.root / "source_files" / "onboarding_config.json").read_text(encoding="utf-8"))
    assert config["conversationContext"] == saved


def test_file_first_canonical_export_and_rebuild(tmp_path: Path):
    proj_dir = tmp_path / "test_file_first_proj"
    project = LocalProject.initialize(
        target_dir=proj_dir,
        name="File First Narrative Test",
        scope="film",
        media_style="live_clear",
    )

    # 1. Author mock story nodes and export canonical files
    mock_nodes = {
        "cast_hero": {
            "type": "cast",
            "name": "Aria Cross",
            "body": {
                "name": "Aria Cross",
                "role": "protagonist",
                "description": "Tactical courier with cybernetic augments.",
            },
        },
        "loc_docks": {
            "type": "location",
            "name": "Neo Seattle Docks",
            "body": {
                "name": "Neo Seattle Docks",
                "description": "Salt-crusted industrial container terminal.",
            },
        },
        "prop_shard": {
            "type": "prop",
            "name": "Quantum Shard",
            "body": {
                "name": "Quantum Shard",
                "description": "Unstable containment device humming with static.",
            },
        },
    }

    # Write project graph and export canonical files
    graph_path = proj_dir / "graph" / "project_graph.json"
    graph_data = {
        "nodes": mock_nodes,
        "edges": {},
    }
    graph_path.write_text(json.dumps(graph_data, indent=2), encoding="utf-8")

    # Update story context
    context_data = {
        "premise": "A lone courier races against the clock across rain-slick Neo-Seattle.",
        "logline": "Deliver the shard or watch the city fall.",
    }
    (proj_dir / "story_context.json").write_text(json.dumps(context_data, indent=2), encoding="utf-8")

    # Export canonical files
    exported = project.export_canonical_files()
    assert exported["ok"] is True
    assert Path(exported["graph_file"]).exists()
    assert (proj_dir / "story" / "cast.json").exists()
    assert (proj_dir / "story" / "locations.json").exists()
    assert (proj_dir / "story" / "props.json").exists()
    assert (proj_dir / "story" / "synopsis.md").exists()

    cast_content = json.loads((proj_dir / "story" / "cast.json").read_text(encoding="utf-8"))
    assert "cast_hero" in cast_content
    assert cast_content["cast_hero"]["name"] == "Aria Cross"

    synopsis_md = (proj_dir / "story" / "synopsis.md").read_text(encoding="utf-8")
    assert "A lone courier races" in synopsis_md

    # 2. Rebuild derived SQLite indexes from disk files
    result = project.rebuild_all_indexes()
    assert result["ok"] is True

    # Check project.sqlite3 contents
    sqlite_path = proj_dir / "project.sqlite3"
    assert sqlite_path.exists()
    conn = sqlite3.connect(sqlite_path)
    try:
        cursor = conn.cursor()
        nodes_rows = cursor.execute("SELECT id, node_type, name FROM story_nodes").fetchall()
        assert len(nodes_rows) == 3
        node_ids = {r[0] for r in nodes_rows}
        assert node_ids == {"cast_hero", "loc_docks", "prop_shard"}
    finally:
        conn.close()

    # 3. Simulate database loss/corruption: Delete project.sqlite3
    sqlite_path.unlink()
    assert not sqlite_path.exists()

    # Rebuild again from disk files
    rebuilt = project.rebuild_all_indexes()
    assert rebuilt["ok"] is True
    assert sqlite_path.exists()

    conn = sqlite3.connect(sqlite_path)
    try:
        cursor = conn.cursor()
        nodes_rows = cursor.execute("SELECT id, node_type, name FROM story_nodes").fetchall()
        assert len(nodes_rows) == 3
        info_rows = dict(cursor.execute("SELECT key, value FROM project_info").fetchall())
        assert info_rows["name"] == "File First Narrative Test"
        assert info_rows["scope"] == "film"
    finally:
        conn.close()

    # 4. Simulate Story Atom store.db deletion: Delete store.db
    manifest = project.get_manifest()
    store_db = proj_dir / "story_atom" / manifest.id / "store.db"
    assert store_db.exists()
    store_db.unlink()
    assert not store_db.exists()

    rebuilt2 = project.rebuild_all_indexes()
    assert rebuilt2["ok"] is True
    assert store_db.exists()

    conn2 = sqlite3.connect(store_db)
    try:
        cur2 = conn2.cursor()
        cids = [r[0] for r in cur2.execute("SELECT cid FROM nodes WHERE is_current=1").fetchall()]
        assert len(cids) == 3
        assert set(cids) == {"cast_hero", "loc_docks", "prop_shard"}
    finally:
        conn2.close()


def test_author_node_and_synopsis_writes_files_first_and_refreshes_indexes(tmp_path: Path):
    proj_dir = tmp_path / "test_authoring_proj"
    project = LocalProject.initialize(
        target_dir=proj_dir,
        name="Authoring File First Test",
        scope="film",
    )

    # 1. Author synopsis
    logline = "A rogue hacker uncovers an AI conspiracy in Neo-Tokyo."
    premise = "When her sister vanishes, Yuki must infiltrate the digital underground."
    synopsis = "Yuki dives into the quarantined networks of the old city."
    res = project.author_synopsis(logline=logline, premise=premise, synopsis=synopsis)
    assert res["ok"] is True

    # Verify canonical files were written first
    assert (proj_dir / "story" / "synopsis.md").is_file()
    md_content = (proj_dir / "story" / "synopsis.md").read_text(encoding="utf-8")
    assert logline in md_content
    assert premise in md_content

    assert (proj_dir / "story_context.json").is_file()
    ctx = json.loads((proj_dir / "story_context.json").read_text(encoding="utf-8"))
    assert ctx["logline"] == logline

    graph = json.loads((proj_dir / "graph" / "project_graph.json").read_text(encoding="utf-8"))
    syn_node = next((n for n in graph["nodes"] if n.get("type") == "syn"), None)
    assert syn_node is not None
    assert syn_node["fields"]["logline"] == logline

    # 2. Author nodes
    c_res = project.author_node(
        cid="cast_yuki",
        ntype="cast",
        name="Yuki Sato",
        fields={"role": "protagonist", "specialty": "cyber-intrusion"},
    )
    assert c_res["ok"] is True

    l_res = project.author_node(
        cid="loc_underground",
        ntype="location",
        name="Quarantined Grid Node",
        fields={"environment": "flooded server vaults"},
    )
    assert l_res["ok"] is True

    # Verify canonical files
    cast_data = json.loads((proj_dir / "story" / "cast.json").read_text(encoding="utf-8"))
    assert "cast_yuki" in cast_data
    assert cast_data["cast_yuki"]["name"] == "Yuki Sato"

    loc_data = json.loads((proj_dir / "story" / "locations.json").read_text(encoding="utf-8"))
    assert "loc_underground" in loc_data
    assert loc_data["loc_underground"]["name"] == "Quarantined Grid Node"

    # Verify derived indexes exist and match
    assert (proj_dir / "project.sqlite3").is_file()
    conn = sqlite3.connect(proj_dir / "project.sqlite3")
    try:
        cur = conn.cursor()
        nodes = dict(cur.execute("SELECT id, name FROM story_nodes").fetchall())
        assert "cast_yuki" in nodes
        assert nodes["cast_yuki"] == "Yuki Sato"
        assert "loc_underground" in nodes
    finally:
        conn.close()

    manifest = project.get_manifest()
    store_path = proj_dir / "story_atom" / manifest.id / "store.db"
    assert store_path.is_file()
    conn2 = sqlite3.connect(store_path)
    try:
        cur2 = conn2.cursor()
        cids = [r[0] for r in cur2.execute("SELECT cid FROM nodes WHERE is_current=1").fetchall()]
        assert "cast_yuki" in cids
        assert "loc_underground" in cids
    finally:
        conn2.close()


def test_deletion_test_opens_with_full_content_after_both_sqlite_deleted(tmp_path: Path):
    import shutil
    from web.workspace_snapshot import build_workspace_snapshot

    # Copy local_gemini_test_2 project to tmp_path
    source_proj = Path(__file__).resolve().parents[1] / "projects" / "local_gemini_test_2"
    assert source_proj.is_dir()
    proj_dir = tmp_path / "gemini_test_copy"
    # SQLite WAL/SHM files are transient open-connection state. They can be
    # listed between copytree's scan and copy on Windows, so never carry them
    # into a deterministic fixture copy.
    shutil.copytree(
        source_proj,
        proj_dir,
        ignore=shutil.ignore_patterns("*.db-wal", "*.db-shm", "-wal", "-shm"),
    )

    project = LocalProject(proj_dir)
    manifest = project.get_manifest()
    project_id = manifest.id

    # Verify initial state
    snap_before = build_workspace_snapshot(project_id, proj_dir)
    entities_before = len(snap_before.get("entities", []))
    assert entities_before > 0

    # DELETION TEST: Permanently delete both project.sqlite3 and story_atom/*/store.db
    sqlite_path = proj_dir / "project.sqlite3"
    if sqlite_path.is_file():
        sqlite_path.unlink()
    assert not sqlite_path.exists()

    for store_file in proj_dir.glob("**/store.db*"):
        store_file.unlink()

    # Even delete the entire story_atom folder to prove complete independence from derived folder
    story_atom_folder = proj_dir / "story_atom"
    if story_atom_folder.is_dir():
        shutil.rmtree(story_atom_folder)
    assert not story_atom_folder.exists()

    # Open workspace snapshot after total deletion of SQLite files
    snap_after = build_workspace_snapshot(project_id, proj_dir)

    # Prove snapshot self-healed and restored 100% full content
    assert len(snap_after.get("entities", [])) == entities_before
    assert snap_after.get("outlineSockets", {}).get("ready") is True
    assert bool(snap_after.get("creativeConcept", {}).get("synopsis")) is True

    # Prove both SQLite files were regenerated from canonical files
    assert (proj_dir / "project.sqlite3").is_file()
    assert (proj_dir / "story_atom" / project_id / "store.db").is_file()

    # Verify newly regenerated sqlite databases contain the nodes
    conn = sqlite3.connect(proj_dir / "project.sqlite3")
    try:
        cur = conn.cursor()
        count = cur.execute("SELECT count(*) FROM story_nodes").fetchone()[0]
        assert count >= entities_before
    finally:
        conn.close()

    conn2 = sqlite3.connect(proj_dir / "story_atom" / project_id / "store.db")
    try:
        cur2 = conn2.cursor()
        cids = cur2.execute("SELECT count(*) FROM nodes WHERE is_current=1").fetchone()[0]
        assert cids >= entities_before
    finally:
        conn2.close()


def test_cli_workspace_end_to_end_rebuild_after_sqlite_deleted(tmp_path: Path):
    """End-to-end test verifying that 'cli.morpheus_cli workspace <path>' restores full JSON and rebuilds indexes after complete deletion of SQLite files."""
    import shutil
    import subprocess
    import sys

    source_proj = Path(__file__).resolve().parents[1] / "projects" / "local_gemini_test_2"
    assert source_proj.is_dir()
    proj_dir = tmp_path / "cli_workspace_test_copy"
    shutil.copytree(
        source_proj,
        proj_dir,
        ignore=shutil.ignore_patterns("*.db-wal", "*.db-shm", "-wal", "-shm"),
    )

    project = LocalProject(proj_dir)
    manifest = project.get_manifest()
    project_id = manifest.id

    # Delete project.sqlite3 and story_atom directory entirely
    sqlite_path = proj_dir / "project.sqlite3"
    if sqlite_path.is_file():
        sqlite_path.unlink()
    assert not sqlite_path.exists()

    story_atom_folder = proj_dir / "story_atom"
    if story_atom_folder.is_dir():
        shutil.rmtree(story_atom_folder)
    assert not story_atom_folder.exists()

    # Execute morpheus_cli workspace via subprocess
    cmd = [sys.executable, "-m", "cli.morpheus_cli", "workspace", str(proj_dir)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"morpheus_cli workspace failed: {res.stderr}"

    # Verify stdout is valid JSON matching WorkspaceSnapshot
    data = json.loads(res.stdout)
    assert isinstance(data, dict)
    assert data["project"]["id"] == project_id
    assert len(data.get("entities", [])) > 0
    assert data.get("outlineSockets", {}).get("ready") is True
    assert bool(data.get("creativeConcept", {}).get("synopsis")) is True

    # Verify that SQLite databases were automatically restored on disk
    assert (proj_dir / "project.sqlite3").is_file()
    assert (proj_dir / "story_atom" / project_id / "store.db").is_file()


