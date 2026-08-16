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
            packages: list[dict[str, Any]] = []
            package_gaps: list[dict[str, Any]] = []
            try:
                from pipeline.storyatom.packages import PackageRegistry, packages_available

                if packages_available(project_dir):
                    registry = PackageRegistry.load(project_dir)
                    packages = [dict(record.package) for record in registry.iter_records()]
                    package_gaps = [dict(gap) for gap in registry.gaps()]
            except Exception:  # noqa: BLE001 - authored graph remains readable
                packages = []
            production = {}
            try:
                from pipeline.storyatom.production_state import load_production_state

                production = load_production_state(project_dir)
            except Exception:  # noqa: BLE001
                production = {}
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
                "packages": packages,
                "package_gaps": package_gaps,
                "production_state": production,
            }
    except Exception:  # noqa: BLE001 - old projects keep the compatibility reader
        pass
    legacy = load_json(workspace_graph_data_path(project_dir), {})
    return project_graph_v5_for_workspace(load_graph_v5(project_dir), legacy)
