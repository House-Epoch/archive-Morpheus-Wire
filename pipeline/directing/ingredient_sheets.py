"""Ingredient sheets: a board's reference plates stitched into one image per type.

A board and its clip send the cast sheet, the props sheet and the locations sheet (plus the moodboard)
instead of every plate on its own. Each sheet has one row per person, prop or place, holding that row's
plates side by side in the order given: a person's states, a prop and its modes, a place, its sublocations
and its tour. Every plate already carries its name stamp, so the rows stay legible.

A sheet's file name is a fingerprint of its rows and their plates' bytes: the same ingredients reuse the same
sheet, and a redone plate makes a new sheet (and so a board that must be redone).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.directing import media_revision as revisions
from pipeline.media.reference_determinism import is_reference_satisfied

SHEET_DIR = Path("frames") / "director_boards" / "ingredients"
ROW_HEIGHT = 1024          # every plate in a row is scaled to this height
GAP = 24                   # space between plates and between rows
MAX_SIDE = 7680            # a sheet is scaled down to fit this on its longest side
BACKGROUND = (18, 20, 24)
KINDS = ("cast", "props", "locations")


def sheet_path(root: Path, kind: str, rows: list[dict[str, Any]]) -> Path:
    """Where this set of rows is stitched: named by the rows and the bytes of every plate in them."""
    stamp = revisions.digest([kind, [[row["id"], [[rel, revisions.file_digest(root / rel)
                                                   if is_reference_satisfied(root / rel) else None]
                                                  for rel in row["plates"]]] for row in rows]])
    return root / SHEET_DIR / f"{kind}_{stamp[:16]}.png"


def build_sheet(root: Path, kind: str, rows: list[dict[str, Any]]) -> Path | None:
    """Stitch the rows into one image, once; ``None`` while any plate is not rendered yet."""
    from PIL import Image

    target = sheet_path(root, kind, rows)
    if is_reference_satisfied(target):
        return target
    if not rows or any(not is_reference_satisfied(root / rel) for row in rows for rel in row["plates"]):
        return None
    strips = []
    for row in rows:
        images = []
        for rel in row["plates"]:
            with Image.open(root / rel) as image:
                image = image.convert("RGB")
                images.append(image.resize((max(1, round(image.width * ROW_HEIGHT / image.height)), ROW_HEIGHT)))
        width = sum(i.width for i in images) + GAP * (len(images) - 1)
        strip = Image.new("RGB", (width, ROW_HEIGHT), BACKGROUND)
        x = 0
        for image in images:
            strip.paste(image, (x, 0))
            x += image.width + GAP
        strips.append(strip)
    sheet = Image.new("RGB", (max(s.width for s in strips) + 2 * GAP,
                              sum(s.height for s in strips) + GAP * (len(strips) + 1)), BACKGROUND)
    y = GAP
    for strip in strips:
        sheet.paste(strip, (GAP, y))
        y += strip.height + GAP
    if max(sheet.size) > MAX_SIDE:
        scale = MAX_SIDE / max(sheet.size)
        sheet = sheet.resize((round(sheet.width * scale), round(sheet.height * scale)))
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial.png")
    sheet.save(partial)
    partial.replace(target)
    return target


def sheet_rows(sheets: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """``id -> (image number, row number)`` for everything on the sheets, the moodboard following them."""
    return {row["id"]: (index, number) for index, sheet in enumerate(sheets, 1)
            for number, row in enumerate(sheet["rows"], 1)}
