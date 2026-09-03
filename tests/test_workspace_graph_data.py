from __future__ import annotations

import json

from web import workspace_api
from web.workspace_graph_data import load_workspace_graph_data


def test_workspace_api_graph_data_alias_uses_shared_loader(tmp_path):
    assert workspace_api._graph_data is load_workspace_graph_data
