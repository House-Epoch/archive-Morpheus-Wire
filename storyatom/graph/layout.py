"""Page geometry: how a printed issue's pages sit against each other.

A comic is read as a physical object. Page 1 is seen alone; after that pages
arrive in spreads — (2,3), (4,5) — and a page turn happens only after a recto.
That decides whether a reveal is withheld or seen beside its own setup, and it
is arithmetic rather than judgement, so it lives here.

This module used to *paginate* a finished issue, numbering pages after the beats
existed so a turn on the wrong side could be reported. Pages are authored with
their own numbers now, so the call knows the side while it composes and the
checks moved into `graph/pages.py`. What remains is the arithmetic that both
approaches need.
"""

from __future__ import annotations

from typing import Any

# Page 1 is a recto, seen alone. From there the reader sees (verso, recto)
# pairs, so odd pages are rectos and even pages are versos.
RECTO, VERSO = "recto", "verso"

# How many consecutive pages may share a panel count before the sequence reads
# as a grid rather than a rhythm. Three is the point at which it stops looking
# like a deliberate repeat.
FLAT_RUN = 3


def page_side(page: int) -> str:
    """`recto` for an odd page, `verso` for an even one."""
    return RECTO if page % 2 else VERSO


def spread_of(page: int) -> tuple[int, int] | None:
    """The pair of pages visible at once, or None for the unpaired page 1."""
    if page <= 1:
        return None
    return (page, page + 1) if page % 2 == 0 else (page - 1, page)


def flat_runs(counts: list[int]) -> list[dict[str, Any]]:
    """Runs of consecutive pages carrying the same panel count.

    The reader does not see sequence boundaries, only consecutive pages, so this
    reads straight across them.
    """
    runs: list[dict[str, Any]] = []
    start = 0
    for i in range(1, len(counts) + 1):
        if i < len(counts) and counts[i] == counts[start]:
            continue
        if i - start >= FLAT_RUN:
            runs.append({"from_page": start + 1, "to_page": i, "panels": counts[start]})
        start = i
    return runs
