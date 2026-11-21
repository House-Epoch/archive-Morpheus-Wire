"""Resolve an author's verbatim evidence to the immutable request grid.

Only whitespace introduced by rendering/reflow may differ. The character map
retains original one-based row/column positions; no model number is repaired.
"""
from __future__ import annotations

import re
from copy import deepcopy

from storyatom.contracts import digest, require
from storyatom.intake.grid import Grid, ROW_WIDTH
from storyatom.intake.span import Span

FORMAT = "storyatom.source_anchor/v1"


def resolve_source_quote(
    item: dict,
    grid_data: dict,
    *,
    expected_grid_digest: str,
    occurrence: int | None = None,
) -> dict:
    """Return a separate canonical node, leaving the provider output untouched.

    ``occurrence`` (1-based) selects one of several verbatim matches. It is
    only accepted when the quote is genuinely repeated, and it is written into
    the receipt so any later re-resolution of the persisted node reproduces the
    same anchor. Without it a repeated quote is refused as ambiguous.
    """
    return _resolve(item, grid_data, expected_grid_digest=expected_grid_digest,
                    occurrence=occurrence)[0]


def resolve_source_quote_in_order(
    item: dict,
    grid_data: dict,
    *,
    expected_grid_digest: str,
    after: tuple[int, int] | None,
) -> tuple[dict, tuple[int, int]]:
    """Resolve a quote emitted by a source-ordered owner (e.g. dialogue).

    A unique quote resolves exactly as ``resolve_source_quote`` does. A
    repeated quote resolves to the first occurrence starting at or after
    ``after`` -- the start of the owner's previous resolved quote -- because
    the owner mints its records in source order. If no occurrence lies at or
    after that point, the quote is still refused as ambiguous. Returns the
    canonical node and the (row, column) start of the chosen match, which the
    caller carries forward as the next ``after``.
    """
    return _resolve(item, grid_data, expected_grid_digest=expected_grid_digest,
                    after=after or (0, 0))


def _resolve(
    item: dict,
    grid_data: dict,
    *,
    expected_grid_digest: str,
    occurrence: int | None = None,
    after: tuple[int, int] | None = None,
) -> tuple[dict, tuple[int, int]]:
    pointer = "/nodes/" + item["cid"] + "/source_quote"
    require(isinstance(expected_grid_digest, str) and bool(expected_grid_digest)
            and digest(grid_data) == expected_grid_digest,
            "SOURCE_ANCHOR_GRID_CHANGED", pointer, "source grid must match the canonical request snapshot")
    require("extent" not in item and "source_anchor_receipt" not in item,
            "SOURCE_ANCHOR_CONFLICT", pointer, "coordinates and anchor receipt are runtime-owned when quoting evidence")
    quote = item.get("source_quote")
    require(isinstance(quote, str) and bool(quote.strip()),
            "SOURCE_ANCHOR_INVALID", pointer, "nonempty verbatim source quote required")
    require(occurrence is None or (type(occurrence) is int and occurrence >= 1),
            "SOURCE_ANCHOR_INVALID", pointer, "occurrence must be a positive integer")
    grid = Grid.from_dict(grid_data)
    require(len(grid.files) == len(set(grid.files)), "SOURCE_ANCHOR_GRID_AMBIGUOUS", pointer,
            "duplicate source file names require durable file-instance boundaries before anchoring")
    require(grid_data.get("format") == "storyatom.grid/v1.5"
            and bool(grid.rows) and all(row.r == i + 1 and len(row.text) == ROW_WIDTH
                                       for i, row in enumerate(grid.rows)),
            "SOURCE_ANCHOR_GRID_INVALID", pointer, "contiguous original fixed-width source grid required")
    # Duplicate names are refused above: file_bounds cannot distinguish two
    # consecutive inputs with one display name. Patterns preserve every
    # non-whitespace character and matching never crosses a file boundary.
    pattern = re.compile(r"\s+".join(re.escape(word) for word in re.split(r"\s+", quote.strip())))
    matches = []
    for name, lo, hi in grid.file_bounds():
        rows = grid.rows[lo - 1:hi]
        rendered, coordinates = [], []
        for index, row in enumerate(rows):
            text = row.text.rstrip()
            rendered.append(text)
            coordinates.extend((row.r, col + 1) for col in range(len(text)))
            if index + 1 < len(rows):
                rendered.append("\n")
                coordinates.append(None)
        text = "".join(rendered)
        # Lookahead also catches overlapping occurrences. More than one is
        # ambiguous, even when both would resolve to the same row pair.
        for found in re.finditer("(?=(" + pattern.pattern + "))", text):
            first, last = coordinates[found.start(1)], coordinates[found.end(1) - 1]
            if first is not None and last is not None:
                matches.append((name, Span(first[0], first[1], last[0], last[1])))
    require(bool(matches), "SOURCE_ANCHOR_NOT_FOUND", pointer, "verbatim quote is absent from the original source grid")
    chosen: int | None = None
    if len(matches) == 1:
        require(occurrence is None, "SOURCE_ANCHOR_INVALID", pointer,
                "occurrence is only meaningful for a repeated quote")
        chosen = 0
    elif occurrence is not None:
        require(occurrence <= len(matches), "SOURCE_ANCHOR_INVALID", pointer,
                f"occurrence {occurrence} exceeds the {len(matches)} verbatim matches")
        chosen = occurrence - 1
    elif after is not None:
        # Matches are collected file by file, row by row, so list order is
        # reading order: the first one at/after the cursor is the next line.
        chosen = next((index for index, (_, span) in enumerate(matches)
                       if (span.r_from, span.c_from or 0) >= after), None)
    require(chosen is not None, "SOURCE_ANCHOR_AMBIGUOUS", pointer,
            "quote must occur exactly once within one source file")
    name, span = matches[chosen]
    result = deepcopy(item)
    result["extent"] = [span.r_from, span.r_to]
    receipt = {"format": FORMAT, "source_grid_digest": expected_grid_digest,
               "source_file": name, "grid_span": span.render()}
    if len(matches) > 1:
        # Persist the disambiguation so `_check_source` re-derives this anchor.
        receipt["occurrence"] = chosen + 1
    result["source_anchor_receipt"] = receipt
    return result, (span.r_from, span.c_from or 0)
