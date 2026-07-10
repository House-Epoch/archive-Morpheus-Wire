"""Solid-lit labeled 3D previs (ported from creation-engine media3d).

Primary camera plate for Phase-5 spatial grounding — higher detail than
flat MapCog SVG/capture boxes.
"""

from pipeline.spatial.media3d.render import (
    actors_from_beat,
    build_scene3d_from_location,
    render_labeled_frame,
)

__all__ = [
    "actors_from_beat",
    "build_scene3d_from_location",
    "render_labeled_frame",
]
