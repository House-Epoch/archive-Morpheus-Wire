"""Shared workspace graph snapshot loading helpers.

Story Atom is the only story model. The workspace read model is projected
straight off the authored Story Atom graph plus Morpheus production state;
there is no second schema and no legacy snapshot file to fall back to.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pipeline.storyatom.graph_handle import open_story_atom_graph

LOGGER = logging.getLogger(__name__)


def _empty_workspace_graph() -> dict[str, Any]:
    """The shape every reader expects, with nothing authored in it yet.

    A project that has not reached Story Atom stage 1 has no graph at all.
    Returning the shape (rather than raising) keeps the Studio shell rendering
    an empty-but-honest workspace instead of a 500.
    """
    return {
        "schema_version": "story_atom/v1.5",
        "world": {},
        "cast": {},
        "locations": {},
        "props": {},
        "scenes": {},
        "beats": {},
        "dialogue": {},
        "frames": {},
        "packages": [],
        "package_gaps": [],
        "production_state": {},
    }


def load_workspace_graph_data(project_dir: Path) -> dict[str, Any]:
    """Project the UI read model directly from Story Atom."""
    try:
        story_atom = open_story_atom_graph(project_dir)
        if not story_atom.ready:
            return _empty_workspace_graph()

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
        production: dict[str, Any] = {}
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
    except Exception:  # noqa: BLE001 - the shell must never blank on a bad sandbox
        LOGGER.warning(
            "workspace_graph_projection_failed dir=%s", project_dir, exc_info=True
        )
        return _empty_workspace_graph()
