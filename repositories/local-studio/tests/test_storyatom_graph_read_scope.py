from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.storyatom import v15_graph


def test_graph_read_scope_decodes_each_sandbox_once(tmp_path: Path, monkeypatch) -> None:
    sandbox = tmp_path / "story_atom" / "sa_project"
    sandbox.mkdir(parents=True)
    calls = 0

    def refresh(_sandbox: Path | str) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"nodes": [{"cid": f"scene_{calls}"}]}

    monkeypatch.setattr(v15_graph, "refresh_project_graph_if_store_ahead", refresh)

    with v15_graph.story_atom_graph_read_scope():
        first = v15_graph.load_project_graph(sandbox)
        with v15_graph.story_atom_graph_read_scope():
            second = v15_graph.load_project_graph(sandbox)

    assert calls == 1
    assert first is second

    third = v15_graph.load_project_graph(sandbox)
    assert calls == 2
    assert third is not first


def test_the_handle_is_opened_once_per_read_scope(tmp_path: Path, monkeypatch) -> None:
    """Clip binding recovery opens the handle per package; inside one composite
    read that must be one open, not thirty (live gateway, 2026-09-04)."""
    from pipeline.storyatom import graph_handle

    opens = 0
    real_open = graph_handle.StoryAtomGraph.open

    def counted(cls, project_dir):
        nonlocal opens
        opens += 1
        return real_open.__func__(cls, project_dir)

    monkeypatch.setattr(graph_handle.StoryAtomGraph, "open", classmethod(counted))

    with v15_graph.story_atom_graph_read_scope():
        first = graph_handle.open_story_atom_graph(tmp_path)
        second = graph_handle.open_story_atom_graph(tmp_path)
        other = graph_handle.open_story_atom_graph(tmp_path / "other")
    assert first is second and other is not first
    assert opens == 2

    fresh = graph_handle.open_story_atom_graph(tmp_path)
    assert fresh is not first and opens == 3
