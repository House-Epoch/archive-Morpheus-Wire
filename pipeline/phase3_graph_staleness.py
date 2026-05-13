"""Phase 3 graph cache staleness checks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def phase_3_text_source_paths(project_dir: Path) -> list[Path]:
    creative_dir = project_dir / "creative_output"
    paths = [
        creative_dir / "manifest.md",
        creative_dir / "outline_skeleton.md",
        creative_dir / "creative_output.md",
    ]
    scenes_dir = creative_dir / "scenes"
    if scenes_dir.exists():
        paths.extend(sorted(scenes_dir.glob("scene_*_draft.md")))
    return [path for path in paths if path.exists()]


def resumed_graph_missing_world_lock(project_dir: Path, graph: Any) -> int:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return 0
    try:
        outline_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0

    cast_re = re.compile(r"^///CAST:\s*(.+)$", re.MULTILINE)
    loc_re = re.compile(r"^///LOCATION:\s*(.+)$", re.MULTILINE)
    prop_re = re.compile(r"^///PROP:\s*(.+)$", re.MULTILINE)
    kv_re = re.compile(r"([\w\-]+)\s*=\s*(.*)$")

    def fields(line_body: str) -> dict[str, str]:
        parsed: dict[str, str] = {}
        segments = line_body.split(" | ") if " | " in line_body else line_body.split("|")
        for segment in segments:
            segment = segment.strip()
            match = kv_re.match(segment)
            if match:
                parsed[match.group(1).strip()] = match.group(2).strip()
        return parsed

    cast_map = getattr(graph, "cast", {}) or {}
    loc_map = getattr(graph, "locations", {}) or {}
    prop_map = getattr(graph, "props", {}) or {}
    stale = 0

    for match in cast_re.finditer(outline_text):
        parsed = fields(match.group(1))
        cast_id = parsed.get("id") or ""
        if not cast_id or not parsed.get("era"):
            continue
        node = cast_map.get(cast_id)
        identity = getattr(node, "identity", None) if node is not None else None
        node_era = (getattr(identity, "era", "") or "").strip() if identity is not None else ""
        if not node_era:
            stale += 1

    for match in loc_re.finditer(outline_text):
        parsed = fields(match.group(1))
        location_id = parsed.get("id") or ""
        if not location_id or not parsed.get("era"):
            continue
        node = loc_map.get(location_id)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    for match in prop_re.finditer(outline_text):
        parsed = fields(match.group(1))
        prop_id = parsed.get("id") or ""
        if not prop_id or not parsed.get("era"):
            continue
        node = prop_map.get(prop_id)
        node_era = (getattr(node, "era", "") or "").strip() if node is not None else ""
        if not node_era:
            stale += 1

    return stale


def phase_3_text_sources_newer_than_graph(project_dir: Path) -> tuple[bool, Path, float, float]:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_mtime = graph_path.stat().st_mtime if graph_path.exists() else 0.0
    newest_path = project_dir / "creative_output" / "creative_output.md"
    newest_mtime = 0.0
    for path in phase_3_text_source_paths(project_dir):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime > newest_mtime:
            newest_mtime = mtime
            newest_path = path
    return bool(newest_mtime and newest_mtime > graph_mtime), newest_path, newest_mtime, graph_mtime
