"""Wave 0 — the coordinate substrate. Mechanical, no LLM.

`multi` is deliberately not re-exported here. It reaches into the sandbox, which
reaches into run policy, and every module that only wants to read a coordinate
would otherwise pay for that whole import chain. Import it by path:
`from storyatom.intake.multi import intake_files`.
"""

from storyatom.intake.grid import GRID_FORMAT, ROW_WIDTH, Asset, Grid, Row
from storyatom.intake.normalize import normalize, reflow
from storyatom.intake.span import (
    Span,
    find_spans,
    format_col,
    format_row,
    parse_span,
    parse_spans,
    render_spans,
)

__all__ = [
    "GRID_FORMAT",
    "ROW_WIDTH",
    "Asset",
    "Grid",
    "Row",
    "Span",
    "find_spans",
    "format_col",
    "format_row",
    "normalize",
    "parse_span",
    "parse_spans",
    "reflow",
    "render_spans",
]
