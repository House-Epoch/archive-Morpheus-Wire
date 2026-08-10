"""Wave 0. Read the files, reflow them to fixed width, assign coordinates.

Every rule below is the same rule: move, never judge. Wrapping moves characters
onto a row. Indent is carried so the shape of the text survives the move. A blank
line stays a blank row, because deciding a blank line *is* a break — or is noise
— is a reading of the manuscript, and readings belong to agents. Nothing here
detects a scene, a speaker or a heading, and nothing is dropped.
"""

from __future__ import annotations

from pathlib import Path, PurePath

from storyatom.intake.docx_mod import extract_text as extract_docx
from storyatom.intake.grid import ROW_WIDTH, Asset, Grid, Row
from storyatom.intake.image import IMAGE_SUFFIXES, mime_for
from storyatom.intake.pdf import extract_text as extract_pdf
from storyatom.intake.text import extract_text as extract_text_file

PDF_SUFFIXES = {".pdf"}
DOCX_SUFFIXES = {".docx"}


def reflow(text: str, file: str, *, start_row: int = 1) -> list[Row]:
    """One source line becomes one or more rows, numbered from `start_row`.

    `start_row` is what makes coordinates stable across a concatenation: rows
    already assigned keep their numbers when another file is appended after them.
    """
    rows: list[Row] = []
    r = start_row
    stream = text.replace("\r\n", "\n").replace("\r", "\n")
    # A final newline terminates the last line; it does not open an empty one.
    # Splitting without this rule puts a phantom blank row between every pair of
    # concatenated files, and a blank row is the one thing here that reads as a
    # break. Interior blank lines are untouched.
    if stream.endswith("\n"):
        stream = stream[:-1]
    for line in stream.split("\n"):
        indent = len(line) - len(line.lstrip(" "))
        body = line[indent:]
        pad = " " * min(indent, ROW_WIDTH - 1)
        for chunk in _wrap(body, len(pad)):
            rows.append(Row(r=r, indent=indent, text=(pad + chunk).ljust(ROW_WIDTH), file=file))
            r += 1
    return rows


def normalize(paths: list[Path], *, asset_root: Path | None = None) -> Grid:
    """Read every path in order into one coordinate space.

    Files are concatenated in the order given and rows run continuously across
    them, so appending a second file never moves a coordinate already cited in
    the first. Every row carries the file it came from; `Grid.file_bounds()`
    turns that back into the boundaries.

    Images occupy no rows. They become assets, which waves 1 and 2 read natively.
    `asset_root`, when given, records asset paths relative to it — path
    bookkeeping only, so a sandbox can store its own spelling of the location.
    """
    grid = Grid()
    for raw_path in paths:
        path = Path(raw_path)
        name = path.name
        # No dedupe: two files with the same name are two files, and saying so
        # once would report a single run of rows that neither of them owns.
        grid.files.append(name)
        suffix = path.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            asset_id = f"asset_{len(grid.assets) + 1:03d}"
            grid.assets.append(
                Asset(
                    id=asset_id,
                    kind="image",
                    path=_asset_path(path, asset_root),
                    mime=mime_for(path),
                    note=f"visual source {name}",
                    source_file=name,
                )
            )
            continue
        grid.rows.extend(reflow(_read(path, suffix), name, start_row=len(grid.rows) + 1))
    return grid


def _read(path: Path, suffix: str) -> str:
    if suffix in PDF_SUFFIXES:
        return extract_pdf(path)
    if suffix in DOCX_SUFFIXES:
        return extract_docx(path)
    # Anything else is decoded as text. Refusing an unfamiliar extension is a
    # judgment about the file; whether a file is acceptable source is a decision
    # the intake boundary makes, not the reflow.
    return extract_text_file(path)


def _asset_path(path: Path, asset_root: Path | None) -> str:
    if asset_root is None:
        return str(path)
    try:
        return PurePath(path.resolve()).relative_to(PurePath(asset_root.resolve())).as_posix()
    except ValueError:
        return str(path)


def _wrap(body: str, pad: int) -> list[str]:
    """Break one source line into chunks that fit beside their indent.

    Wrapping is at a word boundary where there is one, and mid-word where there
    is not: a word wider than the row is split rather than dropped. The single
    space a break lands on is consumed by the break, which is what makes the rows
    re-join into the line they came from.
    """
    avail = ROW_WIDTH - pad
    if not body:
        return [""]
    chunks: list[str] = []
    rest = body
    while rest:
        if len(rest) <= avail:
            chunks.append(rest)
            break
        cut = rest.rfind(" ", 0, avail + 1)
        if cut <= 0:
            chunks.append(rest[:avail])
            rest = rest[avail:]
        else:
            chunks.append(rest[:cut])
            rest = rest[cut + 1 :]
    return chunks
