"""Wave 8 package surface.

The wiki/media projections remain optional views. Generation package manifests
are a service contract for Morpheuse Wire and are therefore written through an
observable boundary whose failures propagate.
"""
from __future__ import annotations

from storyatom.package.outline import (
    FORMAT as OUTLINE_FORMAT,
    compile_outline,
    write_outline,
)
from storyatom.package.scripts import (
    FORMAT as SCRIPTS_FORMAT,
    compile_scripts,
    write_scripts,
)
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

# ``render.write_graph`` owns the one mandatory handoff call.  Re-wrapping and
# monkey-patching it here used to compile/write the same contract twice.
write_graph = _render.write_graph

__all__ = [
    "DELIVERED_PREFIXES",
    "DELIVERY",
    "DISPLAY_FIELDS",
    "GRAPH_FORMAT",
    "GRAPH_JSON",
    "LINE_FIELDS",
    "MAP_DIR",
    "OUTLINE_FORMAT",
    "SCRIPTS_FORMAT",
    "compile_outline",
    "compile_scripts",
    "write_outline",
    "write_scripts",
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
