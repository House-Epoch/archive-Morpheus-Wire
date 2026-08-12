"""Shared workspace graph snapshot loading helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_state import load_json
from web.workspace_graph_v5 import load_graph_v5, project_graph_v5_for_workspace


def workspace_graph_data_path(project_dir: Path) -> Path:
    return project_dir / "graph" / "narrative_graph.json"


def load_workspace_graph_data(project_dir: Path) -> dict[str, Any]:
    # Active projects project their UI read model directly from Story Atom.
    # Do not let a migration-era v5 file become the fallback simply because it
    # remains beside the sandbox.
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if story_atom.ready:
            def keyed(prefix: str) -> dict[str, dict[str, Any]]:
                return {
                    str(row.get("cid") or ""): row
                    for row in story_atom.nodes(prefix)
                    if str(row.get("cid") or "").strip()
                }

            frames: dict[str, dict[str, Any]] = {}
            for picture in story_atom.frames():
                frames[picture.cid] = {
                    **picture.fields,
                    "id": picture.cid,
                    "cid": picture.cid,
                    "frame_id": picture.cid,
                    "scene_id": picture.scene_id,
                    "beat_id": picture.beat_id,
                    "location_id": picture.location_id,
                    "subjects": list(picture.subjects),
                    "dialogue_ids": list(picture.dialogue_ids),
                    "image_artifact_id": story_atom.image_artifact(picture.cid),
                    "video_artifact_id": story_atom.video_artifact(picture.cid),
                }

            worlds = story_atom.nodes("world_")
            return {
                "schema_version": "story_atom/v1.5",
                "world": worlds[0] if worlds else {},
                "cast": keyed("cast_"),
                "locations": keyed("loc_"),
                "props": keyed("prop_"),
                "scenes": keyed("scene_"),
                "beats": keyed("beat_"),
                "dialogue": keyed("dlg_"),
                "frames": frames,
            }
    except Exception:  # noqa: BLE001 - old projects keep the compatibility reader
        pass
    legacy = load_json(workspace_graph_data_path(project_dir), {})
    return project_graph_v5_for_workspace(load_graph_v5(project_dir), legacy)
