"""Coordinates — the second of the two universal join keys.

A claim points in and out of the source by row and column, and this module is the
only place that knows how that token is spelled. Keeping the grammar in one file
is what lets six blind lenses cite the same source and be joined afterwards
without anyone reconciling them.

`Span` is deliberately a *single* range. Context Assembly §7 allows one claim to
carry several ranges — `(r0412-r0428, r0466)` — and folding those into one span
would claim r0429..r0465, which nobody claimed. So several ranges parse to
several spans; see `parse_spans`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The design notes print these ranges with an en dash and agents copy the shape
# they are shown, so reading accepts three dashes while writing emits exactly one.
_DASH = "\\-\u2013\u2014"

_ENDPOINT = r"(?:[rR]\d+(?:[cC]\d+)?|[cC]\d+)"

_RANGE_RE = re.compile(
    rf"^\s*(?P<a>{_ENDPOINT})\s*(?:[{_DASH}]\s*(?P<b>{_ENDPOINT})\s*)?$"
)

_PART_RE = re.compile(r"^(?:[rR](?P<r>\d+))?(?:[cC](?P<c>\d+))?$")

# Used to pick coordinates out of running prose, where an agent writes them
# inline. The lookbehind keeps `chr_0117` and friends from ever looking like one.
_FIND_RE = re.compile(
    rf"(?<![A-Za-z0-9_])[rR]\d+(?:[cC]\d+)?(?:\s*[{_DASH}]\s*{_ENDPOINT})?"
)


def format_row(r: int) -> str:
    """`r%04d`. Wider than four digits past r9999, which canon allows."""
    return f"r{r:04d}"


def format_col(c: int) -> str:
    """`c%02d`. Two digits address every column of a 72-wide row."""
    return f"c{c:02d}"


@dataclass(frozen=True)
class Span:
    """One range. Rows are 1-based; columns are 1-based and inclusive at both ends.

    `c_from`/`c_to` are None where the claim is on whole rows. A span is recorded
    exactly as it was written — endpoints are never reordered and out-of-range
    numbers are never clamped, because correcting a claim is judging it.
    """

    r_from: int
    c_from: int | None
    r_to: int
    c_to: int | None

    def render(self) -> str:
        if self.c_from is None and self.c_to is None and self.r_from == self.r_to:
            return f"({format_row(self.r_from)})"
        return f"({self._end(self.r_from, self.c_from)}-{self._end(self.r_to, self.c_to)})"

    @staticmethod
    def _end(r: int, c: int | None) -> str:
        return format_row(r) if c is None else format_row(r) + format_col(c)


def render_spans(spans: list[Span]) -> str:
    """The several-ranges-one-claim form: `(r0412-r0428, r0466)`."""
    if not spans:
        return ""
    return "(" + ", ".join(s.render()[1:-1] for s in spans) + ")"


def parse_spans(token: str) -> list[Span]:
    """Every range the token carries, in the order written.

    Accepts the forms in Context Assembly §7 — a row range, a column span inside
    one row, several ranges separated by commas, and a bare single row — with or
    without the surrounding parentheses, in either case, and with any of the
    three dashes. A token with any unreadable part returns `[]` rather than the
    parts that happened to scan: a partial coordinate silently accepted is a
    claim quietly moved.
    """
    body = token.strip()
    if body.startswith("(") and body.endswith(")"):
        body = body[1:-1]
    if not body.strip():
        return []
    spans: list[Span] = []
    for part in body.split(","):
        span = _parse_one(part)
        if span is None:
            return []
        spans.append(span)
    return spans


def parse_span(token: str) -> Span | None:
    """The first range the token carries, or None if nothing reads as one.

    A `Span` holds one range, so a several-ranges token cannot be returned whole
    here. Callers that must see the entire claim use `parse_spans`; this returns
    the range the claim opens with.
    """
    spans = parse_spans(token)
    return spans[0] if spans else None


def find_spans(text: str) -> list[Span]:
    """Every coordinate written inline in running prose, in order of appearance."""
    out: list[Span] = []
    for match in _FIND_RE.finditer(text):
        span = _parse_one(match.group(0))
        if span is not None:
            out.append(span)
    return out


def _parse_one(part: str) -> Span | None:
    match = _RANGE_RE.match(part)
    if not match:
        return None
    left = _endpoint(match.group("a"))
    if left is None:
        return None
    r_from, c_from = left
    if r_from is None:
        # A range has to open on a row; a bare column has no anchor to sit on.
        return None
    raw_right = match.group("b")
    if raw_right is None:
        return Span(r_from=r_from, c_from=c_from, r_to=r_from, c_to=c_from)
    right = _endpoint(raw_right)
    if right is None:
        return None
    r_to, c_to = right
    # `r0412c04-c37` closes on the row it opened on. That is the only thing it
    # can mean, so reading it is not guessing.
    return Span(r_from=r_from, c_from=c_from, r_to=r_from if r_to is None else r_to, c_to=c_to)


def _endpoint(raw: str) -> tuple[int | None, int | None] | None:
    match = _PART_RE.match(raw.strip())
    if not match:
        return None
    r = match.group("r")
    c = match.group("c")
    if r is None and c is None:
        return None
    return (int(r) if r is not None else None, int(c) if c is not None else None)
