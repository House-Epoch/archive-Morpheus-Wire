"""Graph snapshot path must prefer narrative_graph.v5.json for Supabase wiring."""

from __future__ import annotations

import json
from pathlib import Path

from persistence.graph_snapshots import resolve_local_graph_path, write_local_graph_files


def test_resolve_local_graph_path_prefers_v5(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    legacy = graph_dir / "narrative_graph.json"
    v5 = graph_dir / "narrative_graph.v5.json"
    legacy.write_text('{"schema_version": 4}', encoding="utf-8")
    v5.write_text('{"schema_version": 5, "scenes": []}', encoding="utf-8")
    assert resolve_local_graph_path(tmp_path) == v5


def test_resolve_local_graph_path_falls_back_to_legacy(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    legacy = graph_dir / "narrative_graph.json"
    legacy.write_text('{"schema_version": 4}', encoding="utf-8")
    assert resolve_local_graph_path(tmp_path) == legacy


def test_write_local_graph_files_dual_writes(tmp_path: Path) -> None:
    payload = {"schema_version": 5, "scenes": [{"scene_id": "scene_001"}]}
    written = write_local_graph_files(tmp_path, payload)
    assert written.name == "narrative_graph.v5.json"
    assert written.is_file()
    legacy = tmp_path / "graph" / "narrative_graph.json"
    assert legacy.is_file()
    assert json.loads(legacy.read_text(encoding="utf-8"))["schema_version"] == 5
