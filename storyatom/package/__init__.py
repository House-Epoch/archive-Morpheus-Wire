"""Wave 8 package surface.

The wiki/media projections remain optional views. Generation package manifests
are a service contract for Morpheuse Wire and are therefore written through an
observable boundary whose failures propagate.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from storyatom.package.rehydrate import (
    DELIVERED_PREFIXES,
    DELIVERY,
    DISPLAY_FIELDS,
    GRAPH_FORMAT,
    LINE_FIELDS,
    REFERENCE,
    build_resolver,
    display_text,
    rehydrate_graph,
    rehydrate_value,
)
from storyatom.package import render as _render
from storyatom.package.handoff import write_generation_handoff
from storyatom.package.comic_page import (
    LETTERING_CAP,
    assemble_comic_pages,
    package_comic_page,
)
from storyatom.package.media import (
    assemble,
    assemble_picture,
    attach_media_index,
    package_all_media,
    package_frame,
    package_panel,
    package_picture,
)
from storyatom.package.surface import (
    attach_surface_summary,
    surface_for_chr,
    surface_for_frame,
    surface_for_roots,
)

GRAPH_JSON = _render.GRAPH_JSON
MAP_DIR = _render.MAP_DIR
REPORT_MD = _render.REPORT_MD
WIKI_PDF = _render.WIKI_PDF
write_map = _render.write_map
write_report = _render.write_report
write_wiki = _render.write_wiki

# Keep the original projection writer private. It deliberately treats wiki/media
# views as optional and catches their failures. The wrapper below adds the
# generation handoff *after* that boundary, where a compiler/filesystem failure
# must propagate because Morpheus cannot treat a missing manifest as an empty one.
_projection_write_graph = _render.write_graph


def write_graph(store: Any, out: Path, *, scope: str | None = None) -> Path:
    """Write graph/views, then the mandatory deterministic generation handoff."""
    dest = _projection_write_graph(store, out, scope=scope)
    write_generation_handoff(store, Path(out), scope=scope)
    return dest


# CLI and other callers historically import directly from storyatom.package.render.
# Package initialization completes before that submodule import is returned, so
# publishing the same wrapper on the render module keeps the existing API while
# making the production path observable instead of maintaining two entrypoints.
_render.write_graph = write_graph

__all__ = [
    "DELIVERED_PREFIXES",
    "DELIVERY",
    "DISPLAY_FIELDS",
    "GRAPH_FORMAT",
    "GRAPH_JSON",
    "LINE_FIELDS",
    "MAP_DIR",
    "REFERENCE",
    "REPORT_MD",
    "WIKI_PDF",
    "LETTERING_CAP",
    "assemble",
    "assemble_comic_pages",
    "assemble_picture",
    "attach_media_index",
    "attach_surface_summary",
    "build_resolver",
    "display_text",
    "package_all_media",
    "package_comic_page",
    "package_frame",
    "package_panel",
    "package_picture",
    "rehydrate_graph",
    "rehydrate_value",
    "surface_for_chr",
    "surface_for_frame",
    "surface_for_roots",
    "write_graph",
    "write_map",
    "write_report",
    "write_wiki",
]
