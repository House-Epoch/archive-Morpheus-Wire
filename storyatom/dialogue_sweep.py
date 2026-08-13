"""Catch a dialogue extract that stopped early and still called itself complete.

`dialogue_agent` is one call over the whole source. The live failure is always
the same shape: the last `extent` sits a few pages in, `coverage` claims the
final row, `finish_reason` is `stop`, and nothing downstream can tell the file
is mute. The role prompt already names this. The model still does it.

This module does not ask the model again. Asking again was how seven passes
reached 60% — stopping was on offer. What it does instead:

- read the last extent off the nodes that were actually written
- compare it to the grid's last row
- when the sweep stopped more than `SILENT_SLACK` rows early, mint a `dlg_`
  for every quoted span the extract did not already hold, verbatim

The harvested ids are visible (`authored_by: dialogue_sweep`). They are still
`dlg_` so page_agent and the host can claim them. Nothing invents a speaker.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from storyatom import canon
from storyatom.agents.runner import AgentResult
from storyatom.intake.grid import Grid
from storyatom.store.db import Store

__all__ = [
    "AUTHOR",
    "SILENT_SLACK",
    "complete_dialogue_sweep",
    "last_extent",
    "quoted_spans",
    "sweep_abandoned",
]

AUTHOR = "dialogue_sweep"

# Same fifty-row stretch the role prompt tells the agent to declare in silent[].
# A closing page of description is ordinary. A thousand unread rows is not.
SILENT_SLACK = 50

_QUOTE_RE = re.compile(r'["\u201c]([^"\u201d]{2,})["\u201d]')
_HEADER_RE = re.compile(
    r"^(STORY PAGE|ACT\b|EPISODE\b|A NOVELIZED|AN ORIGINAL|#\s)",
    re.IGNORECASE,
)


def last_extent(raw: dict[str, Any] | None) -> int:
    """Highest extent end-row the extract actually wrote. 0 if it wrote none."""
    highest = 0
    for item in (raw or {}).get("nodes") or []:
        if not isinstance(item, dict):
            continue
        highest = max(highest, _extent_end(item.get("extent")))
    return highest


def sweep_abandoned(extent_end: int, source_rows: int, *, slack: int = SILENT_SLACK) -> bool:
    """True when the last written extent cannot be a finished sweep."""
    if source_rows <= 0:
        return False
    if extent_end <= 0:
        return source_rows > slack
    return extent_end < source_rows - slack


def quoted_spans(grid: Grid) -> list[tuple[int, int, str]]:
    """`(start_row, end_row, text)` for every quote mark pair on the grid.

    Rows wrap at 72 characters, so a spoken line often begins on one row and
    ends on the next. The join is a single space — that is how the wrap was
    made — and the row numbers come from the character that opened and closed
    the quote.
    """
    chars: list[str] = []
    at_row: list[int] = []
    for row in grid.rows:
        text = row.text.rstrip()
        if chars:
            chars.append(" ")
            at_row.append(row.r)
        for ch in text:
            chars.append(ch)
            at_row.append(row.r)
    blob = "".join(chars)
    found: list[tuple[int, int, str]] = []
    for match in _QUOTE_RE.finditer(blob):
        start = at_row[match.start()]
        end = at_row[match.end() - 1]
        text = _clean_quote(match.group(1))
        if not text:
            continue
        if _header_row(grid, start):
            continue
        # Title-page quotes ("The Last Fall") sit before the story starts.
        if start <= 12 and not any(ch in text for ch in "!?") and len(text.split()) <= 6:
            continue
        found.append((start, end, text))
    return found


def complete_dialogue_sweep(
    *,
    store: Store,
    grid: Grid,
    result: AgentResult,
    run: str,
    spec: Any,
    slack: int = SILENT_SLACK,
) -> AgentResult:
    """Mark an abandoned sweep and mint the quoted lines it left behind.

    The LLM call is not repeated. What it wrote stays written. Harvested nodes
    continue the `dlg_` ordinals from the next free number.
    """
    source_rows = len(grid.rows)
    extent_end = max(last_extent(result.raw), _store_last_extent(store))
    if not sweep_abandoned(extent_end, source_rows, slack=slack):
        return result

    minted = harvest_quoted_lines(
        store,
        grid,
        run=run,
        wave=getattr(spec, "wave", "2.5"),
        after_row=0,
    )
    problems = list(result.problems)
    problems.append(
        f"{getattr(spec, 'name', 'dialogue_agent')}: last extent is "
        f"r{extent_end:04d} of r{source_rows:04d} — the sweep stopped early "
        f"and still declared the source covered. No second LLM call was made. "
        f"{AUTHOR} harvested {len(minted)} quoted line"
        f"{'' if len(minted) == 1 else 's'} the extract left behind."
    )
    writes = list(result.cid_writes)
    writes.extend(minted)
    return replace(result, has_more=True, problems=problems, cid_writes=writes)


def harvest_quoted_lines(
    store: Store,
    grid: Grid,
    *,
    run: str,
    wave: str = "2.5",
    after_row: int = 0,
) -> list[str]:
    """Mint a `dlg_` for each quote not already held as a `line`."""
    held = _held_lines(store)
    next_n = _next_ordinal(store)
    minted: list[str] = []
    for start, end, text in quoted_spans(grid):
        if end <= after_row:
            continue
        key = _line_key(text)
        if not key or key in held:
            continue
        cid = canon.mint_ordinal("dlg_", next_n)
        fields = {
            "cid": cid,
            "line": text,
            "extent": [start, end],
            "mode": "quoted",
            "attribution": "unnamed",
            "speaker_gap": "harvested from source quotes; speaker not attributed",
            "tags": {
                "wave": wave,
                "kind": "harvest",
                "authored_by": AUTHOR,
            },
        }
        store.write_node(
            cid=cid,
            type="dlg",
            wave=wave,
            authored_by=AUTHOR,
            run=run,
            fields=fields,
            tags={
                "wave": wave,
                "kind": "harvest",
                "authored_by": AUTHOR,
            },
        )
        held.add(key)
        minted.append(cid)
        next_n += 1
    return minted


def _held_lines(store: Store) -> set[str]:
    held: set[str] = set()
    for node in store.nodes(prefix="dlg_"):
        fields = node.fields if isinstance(node.fields, dict) else {}
        for key in ("line", "text"):
            value = fields.get(key)
            if isinstance(value, str) and value.strip():
                held.add(_line_key(value))
    return held


def _next_ordinal(store: Store) -> int:
    highest = 0
    for node in store.nodes(prefix="dlg_"):
        parsed = canon.parse(node.cid)
        if parsed is not None and parsed.ordinal is not None:
            highest = max(highest, parsed.ordinal)
    return highest + 1


def _store_last_extent(store: Store) -> int:
    highest = 0
    for node in store.nodes(prefix="dlg_"):
        fields = node.fields if isinstance(node.fields, dict) else {}
        highest = max(highest, _extent_end(fields.get("extent")))
    return highest


def _extent_end(extent: Any) -> int:
    if isinstance(extent, (list, tuple)) and extent:
        try:
            return max(int(part) for part in extent)
        except (TypeError, ValueError):
            return 0
    if isinstance(extent, int) and not isinstance(extent, bool):
        return extent
    return 0


def _line_key(text: str) -> str:
    return " ".join(text.split()).casefold()


def _clean_quote(text: str) -> str:
    cleaned = " ".join(text.split()).strip()
    cleaned = cleaned.strip(".,;:")
    return cleaned


def _header_row(grid: Grid, row_n: int) -> bool:
    row = grid.row(row_n)
    if row is None:
        return True
    stripped = row.text.strip()
    if _HEADER_RE.match(stripped):
        return True
    # A quoted title sitting alone on a heading row ("The Last Fall").
    if stripped.startswith('"') and stripped.endswith('"') and len(stripped) < 80:
        if not any(ch.islower() for ch in stripped[1:-1]):
            return True
    return False
