from __future__ import annotations

import json

from web import workspace_api
from web.workspace_graph_data import load_workspace_graph_data, workspace_graph_data_path


def test_workspace_graph_data_path_points_to_local_snapshot(tmp_path):
    assert workspace_graph_data_path(tmp_path) == tmp_path / "graph" / "narrative_graph.json"


def test_load_workspace_graph_data_reads_dict_or_returns_empty(tmp_path):
    assert load_workspace_graph_data(tmp_path) == {}

    graph_path = workspace_graph_data_path(tmp_path)
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text(json.dumps({"frames": {"f_001": {"scene_id": "scene_1"}}}), encoding="utf-8")

    assert load_workspace_graph_data(tmp_path) == {"frames": {"f_001": {"scene_id": "scene_1"}}}


def test_workspace_api_graph_data_alias_uses_shared_loader(tmp_path):
    assert workspace_api._graph_data is load_workspace_graph_data
