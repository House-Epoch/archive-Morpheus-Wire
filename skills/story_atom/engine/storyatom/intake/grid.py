"""The coordinate substrate: fixed-width rows a claim can point into.

v1 addressed the source as `L{line}|i{indent}| text`. That row is as wide as
whatever line happened to land on it, so the finest thing a claim could name was
a whole line — a character position meant nothing, because nobody could count to
it the same way twice. Every row here is exactly `ROW_WIDTH` characters, which is
what makes `r0412c04-r0412c37` a thing an agent can write and a thing this module
can resolve back to the same characters every time.

Nothing here reads the text. It stores rows, renders them and hands slices back.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from storyatom.intake.span import Span, format_row

# Wide enough that ordinary prose wraps between clauses rather than inside them,
# narrow enough that two digits address every column of a row.
ROW_WIDTH = 72

GRID_FORMAT = "storyatom.grid/v1.5"


@dataclass(frozen=True)
class Row:
    """One addressable row. `r` is 1-based and continuous across every file.

    `text` is exactly ROW_WIDTH characters, space-padded, and carries its own
    indent as leading spaces. `indent` records the indent the source line was
    written at, which survives on every continuation row of a wrapped paragraph.
    """

    r: int
    indent: int
    text: str
    file: str

    @property
    def coordinate(self) -> str:
        return format_row(self.r)


@dataclass(frozen=True)
class Asset:
    """A non-text source, carried beside the rows rather than inside them.

    An image occupies no rows. v1 wrote a placeholder line into the grid for each
    one, which put text into the coordinate substrate that the source never
    contained — an agent citing that row would be citing this pipeline.
    """

    id: str
    kind: str
    path: str
    mime: str
    note: str = ""
    source_file: str = ""


@dataclass
class Grid:
    rows: list[Row] = field(default_factory=list)
    assets: list[Asset] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    # ---- reading ----------------------------------------------------------

    def row(self, r: int) -> Row | None:
        """Rows are contiguous from 1, so the index is arithmetic, not a search."""
        if r < 1 or r > len(self.rows):
            return None
        return self.rows[r - 1]

    def file_bounds(self) -> list[tuple[str, int, int]]:
        """(file, first row, last row) per contiguous run, so a coordinate traces back.

        Runs, not files: the same name appearing twice stays two runs, because
        collapsing them would report a span of rows the file does not own.
        """
        bounds: list[tuple[str, int, int]] = []
        for row in self.rows:
            if bounds and bounds[-1][0] == row.file and bounds[-1][2] == row.r - 1:
                name, lo, _ = bounds[-1]
                bounds[-1] = (name, lo, row.r)
            else:
                bounds.append((row.file, row.r, row.r))
        return bounds

    # ---- rendering --------------------------------------------------------

    def render(self, *, headers: bool = True) -> str:
        """The payload form: `r0412| <text>`, one row per line.

        The trailing pad is dropped on the way out. It costs tokens on every row
        of every wave and carries nothing — a column past the end of the content
        is padding whether it is printed or not.
        """
        parts: list[str] = []
        current: str | None = None
        for row in self.rows:
            if headers and row.file != current:
                current = row.file
                parts.append(f"# file: {current}")
            parts.append(f"{format_row(row.r)}| {row.text}".rstrip())
        if headers and self.assets:
            parts.append("# assets")
            for asset in self.assets:
                parts.append(
                    f"ASSET {asset.id} kind={asset.kind} mime={asset.mime} "
                    f"path={asset.path} note={asset.note}"
                )
        return "\n".join(parts)

    def slice(self, lo: int, hi: int, *, headers: bool = True) -> str:
        """The same payload form, bounded to a row range. Inclusive at both ends.

        The range is taken as written. Nothing is padded outward to give an agent
        more context than it asked for, and nothing is trimmed to give it less.
        """
        parts: list[str] = []
        if headers:
            parts.append(f"# rows {format_row(lo)}-{format_row(hi)} of {len(self.rows)}")
        current: str | None = None
        for r in range(lo, hi + 1):
            row = self.row(r)
            if row is None:
                continue
            if headers and row.file != current:
                current = row.file
                parts.append(f"# file: {current}")
            parts.append(f"{format_row(row.r)}| {row.text}".rstrip())
        return "\n".join(parts)

    def text_at(self, span: Span, *, pad: bool = False) -> str:
        """The characters the span addresses, rows joined by newline.

        Columns are 1-based and inclusive at both ends, so `c04-c37` is
        `text[3:37]` — thirty-four characters. Rows the grid does not have are
        skipped rather than invented, and an inverted span addresses nothing.
        """
        pieces: list[str] = []
        for r in range(span.r_from, span.r_to + 1):
            row = self.row(r)
            if row is None:
                continue
            start = (span.c_from - 1) if (r == span.r_from and span.c_from is not None) else 0
            end = span.c_to if (r == span.r_to and span.c_to is not None) else len(row.text)
            piece = row.text[max(0, start):max(0, end)]
            pieces.append(piece if pad else piece.rstrip())
        return "\n".join(pieces)

    # ---- serialisation ----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": GRID_FORMAT,
            "row_width": ROW_WIDTH,
            "files": list(self.files),
            "rows": [asdict(row) for row in self.rows],
            "assets": [asdict(asset) for asset in self.assets],
            "row_count": len(self.rows),
            "asset_count": len(self.assets),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Grid":
        """Rehydrate a stored grid verbatim.

        Rows are taken as they were written, padding included. This does not
        re-pad, renumber or repair anything: a grid that came back wrong is a
        fact to report, and silently fixing it here would hide the moment it
        stopped matching the coordinates agents already cited against it.
        """
        grid = cls(files=list(data.get("files") or []))
        for raw in data.get("rows") or []:
            grid.rows.append(
                Row(
                    r=int(raw["r"]),
                    indent=int(raw["indent"]),
                    text=str(raw["text"]),
                    file=str(raw["file"]),
                )
            )
        for raw in data.get("assets") or []:
            grid.assets.append(
                Asset(
                    id=str(raw["id"]),
                    kind=str(raw["kind"]),
                    path=str(raw["path"]),
                    mime=str(raw["mime"]),
                    note=str(raw.get("note") or ""),
                    source_file=str(raw.get("source_file") or ""),
                )
            )
        return grid
