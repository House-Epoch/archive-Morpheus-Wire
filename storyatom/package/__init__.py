"""Wave 8 — package. Mechanical, no LLM, and it corrects nothing.

`rehydrate` is the join that turns a stored pointer back into text at render
time; `render` writes the four views — the graph document, the document map, the
wiki PDF and the report. Rehydration never writes back: the store keeps
pointers, the views resolve them, and an id that resolves to nothing stays
visible in every one of them.
"""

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
from storyatom.package.render import (
    GRAPH_JSON,
    MAP_DIR,
    REPORT_MD,
    WIKI_PDF,
    write_graph,
    write_map,
    write_report,
    write_wiki,
)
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
