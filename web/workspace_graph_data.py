"""Shared workspace graph snapshot loading helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_state import load_json


def workspace_graph_data_path(project_dir: Path) -> Path:
    return project_dir / "graph" / "narrative_graph.json"


def load_workspace_graph_data(project_dir: Path) -> dict[str, Any]:
    return load_json(workspace_graph_data_path(project_dir), {})
