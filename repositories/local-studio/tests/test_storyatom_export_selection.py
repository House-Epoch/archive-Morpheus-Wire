"""A finished Story Atom run is what Morpheus reads: its own sandbox, its scoped export, each line once."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from core.storyatom_paths import export_scopes, find_story_atom_sandbox
from pipeline.directing.story_context import _line_key, _spoken_text
from pipeline.storyatom.v15_graph import _load_packaged_graph_files


def _graph(path: Path, cids: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"nodes": [{"cid": cid} for cid in cids]}), encoding="utf-8")


def test_a_film_project_reads_story_atoms_feature_length_export(tmp_path):
    assert export_scopes("film") == ["feature-length", "film"]
    assert export_scopes("short_story") == ["short-film", "short_story"]
    assert export_scopes("") == []
    sandbox = tmp_path / "story_atom" / "sw_run"
    _graph(sandbox / "graph" / "project_graph.json", ["cast_a", "chr_0001"])
    _graph(sandbox / "graph" / "project_graph.feature-length.json", ["cast_a", *(f"chr_000{i}" for i in range(1, 9))])
    graph = _load_packaged_graph_files(sandbox, "film")
    assert len(graph["nodes"]) == 9


def test_the_marked_run_wins_over_a_seed_outline_rewritten_later(tmp_path):
    root = tmp_path / "story_atom"
    _graph(root / "sw_run" / "graph" / "project_graph.feature-length.json", ["chr_0001", "chr_0002"])
    seed = root / "proj_seed" / "graph" / "project_graph.json"
    _graph(seed, ["chr_0001"])
    later = time.time() + 60
    os.utime(seed, (later, later))  # the seed is touched after the run finishes
    assert find_story_atom_sandbox(tmp_path).name == "proj_seed"  # newest by time alone
    (root / ".morpheuswire_storyatom_project_id.json").write_text(
        json.dumps({"projectId": "sw_run", "sourceProjectId": "proj_seed"}), encoding="utf-8")
    assert find_story_atom_sandbox(tmp_path).name == "sw_run"
    (root / ".morpheuswire_storyatom_project_id.json").write_text(json.dumps({"projectId": "../escape"}), encoding="utf-8")
    assert find_story_atom_sandbox(tmp_path).name == "proj_seed"


def test_a_restated_line_is_the_same_line():
    assert _spoken_text('"Come home, I\'m still here."') == "Come home, I'm still here."
    assert _line_key("“Come home, I’m still here.”") == _line_key("come home, i'm still here")
    assert _line_key("Come home.") != _line_key("Stay away.")
