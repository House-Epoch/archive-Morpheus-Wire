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
    "build_resolver",
    "display_text",
    "rehydrate_graph",
    "rehydrate_value",
    "write_graph",
    "write_map",
    "write_report",
    "write_wiki",
]
