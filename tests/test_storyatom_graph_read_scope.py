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
