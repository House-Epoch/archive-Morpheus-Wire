"""Media-tools persistence service (non-route).

The service-boundary cleanup is documented in docs/README.md.

``web/routes/media_tools.py`` is the route handler for the admin Media Tools
surface (add/transform/revert frames, log revision audit events). It needs
two persistence concerns:

  - the assets persistence client (``get_assets_persistence``) for listing
    project assets;
  - the revision-audit log (``record_revision_event`` / ``list_revision_events``)
    for the Media Tools revision history feature.

Importing these from ``persistence`` directly violates the
``test_module_boundaries.py`` rule that **route modules must not import
persistence** (they must go through a BL/context dep). This service module
mediates that coupling. The route imports from this BL module; this module
imports from persistence. Same pattern as
``web/featured_demo_service.py`` (Phase B.4).
"""

from __future__ import annotations

from pathlib import Path

from persistence import get_assets_persistence
from persistence.media_revisions_audit import (
    list_revision_events,
    record_revision_event,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph


def attach_story_atom_frame_image(
    project_dir: Path,
    frame_id: str,
    rel_path: str,
    *,
    status: str = "complete",
) -> bool:
    """Stamp a committed image onto one Story Atom picture unit."""
    rel = str(rel_path or "").strip().replace("\\", "/")
    if not rel or not frame_id:
        return False
    graph = open_story_atom_graph(project_dir)
    if not graph.ready:
        return False
    graph.stamp_image(frame_id, image_artifact_id=rel, status=status)
    graph.save_production()
    return True

__all__ = [
    "attach_story_atom_frame_image",
    "get_assets_persistence",
    "list_revision_events",
    "record_revision_event",
]
