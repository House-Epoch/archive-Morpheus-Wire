"""Shared standard-page PDF report base for all Morpheus Wire diagnostic reports.

Every report renders on a standard **US Letter** page (8.5" x 11") with
consistent margins and — critically — **text that stays within the page width**.

The recurring bug this module exists to prevent: fpdf2's ``multi_cell`` defaults
to ``new_x=XPos.RIGHT``, which leaves the cursor at the right margin. The *next*
line then starts at the page edge, so its content char-wraps into an unreadable
sliver running off the right side (long IDs / JSON blobs are the usual victims).
``StandardReportPDF`` and its ``heading``/``body`` helpers always reset the cursor
to the left margin (``new_x=XPos.LMARGIN, new_y=YPos.NEXT``) and wrap long
unbroken tokens by character within the content width, so output always fits.

New report generators should subclass ``StandardReportPDF`` (or at least adopt
``PAGE_FORMAT``/``PAGE_MARGIN_MM`` + the ``new_x``/``new_y`` discipline) so the
whole report family stays consistent.

Reports that embed imagery (frame contact sheets, run thumbnails) should use
``make_thumbnail`` / ``compose_contact_strip`` to keep embedded pixels *low
resolution* — small JPEG buffers fpdf2 drops straight into ``pdf.image`` or a
table cell ``img=`` — so a per-run report with hundreds of frames stays a
few-megabyte artifact instead of bundling full-resolution PNGs.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos

PAGE_FORMAT = "letter"  # US Letter 8.5" x 11" — the standard page
PAGE_MARGIN_MM = 16.0   # ~0.63" margins on all sides
BODY_FONT = "Helvetica"

# "Low" thumbnail defaults — small pixel dimensions + JPEG so an embedded
# contact sheet adds kilobytes, not megabytes, per frame. fpdf2 embeds the
# returned BytesIO directly via ``pdf.image(buf)`` / a table cell ``img=``.
THUMBNAIL_MAX_PX = 360        # long-edge cap for a single output thumbnail
CONTACT_CELL_PX = 150         # box each input/reference thumbnail fits within
CONTACT_MAX_ITEMS = 6         # input thumbnails composited into one strip cell
THUMBNAIL_JPEG_QUALITY = 70   # low-ish quality is fine at thumbnail size
_CONTACT_GAP_PX = 6
_CANVAS_BG = (255, 255, 255)


def safe_pdf_text(value: Any, *, limit: int = 2500) -> str:
    """Coerce any value to latin-1-safe text fpdf can render, with a length cap.

    fpdf2's core fonts are latin-1 only; unicode dashes/bullets are normalized
    and anything else is replace-encoded so a stray glyph never aborts a report.
    """
    text = str(value or "")
    text = text.replace("—", "-").replace("–", "-").replace("•", "-")
    text = text.encode("latin-1", "replace").decode("latin-1")
    if len(text) <= limit:
        return text
    return text[:limit] + f"...<truncated {len(text) - limit} chars>"


class StandardReportPDF(FPDF):
    """US-Letter report base that keeps all text inside the page width.

    Pass ``title`` to render a bold running header on every page. Use
    ``heading()`` for section titles and ``body()`` for content lines — both
    return the cursor to the left margin so subsequent lines never drift right.
    """

    def __init__(self, *, title: str = "", **kwargs: Any) -> None:
        kwargs.setdefault("orientation", "P")
        kwargs.setdefault("unit", "mm")
        kwargs.setdefault("format", PAGE_FORMAT)
        super().__init__(**kwargs)
        self.report_title = title
        self.set_margins(PAGE_MARGIN_MM, PAGE_MARGIN_MM, PAGE_MARGIN_MM)
        self.set_auto_page_break(auto=True, margin=PAGE_MARGIN_MM)

    def header(self) -> None:  # noqa: D401 - fpdf hook
        if not self.report_title:
            return
        self.set_font(BODY_FONT, "B", 10)
        self.multi_cell(
            self.epw, 7, safe_pdf_text(self.report_title, limit=160),
            new_x=XPos.LMARGIN, new_y=YPos.NEXT,
        )
        self.ln(2)

    def heading(self, title: str, *, size: int = 12) -> None:
        # Guard against a stray right-margin cursor from any prior raw fpdf call.
        self.set_x(self.l_margin)
        self.set_font(BODY_FONT, "B", size)
        self.multi_cell(
            self.epw, 8, safe_pdf_text(title, limit=160),
            new_x=XPos.LMARGIN, new_y=YPos.NEXT,
        )
        self.set_font(BODY_FONT, "", 9)

    def body(self, text: str = "", *, size: int = 9, height: float = 5.0) -> None:
        self.set_x(self.l_margin)
        self.set_font(BODY_FONT, "", size)
        self.multi_cell(
            self.epw, height, safe_pdf_text(text),
            new_x=XPos.LMARGIN, new_y=YPos.NEXT, wrapmode="CHAR",
        )


# ── Low-resolution thumbnail helpers (shared by image-embedding reports) ────


def _load_pil():
    """Lazy Pillow import so importing this base never hard-requires PIL.

    Image-embedding reports depend on Pillow (already a project dependency);
    text-only reports do not pay the import. Returns the ``PIL.Image`` module,
    or None when Pillow is unavailable so callers fall back to a text
    placeholder instead of crashing the whole report.
    """
    try:
        from PIL import Image

        return Image
    except Exception:  # noqa: bare-except-ok — Pillow optional; text reports fall back
        return None


def _open_rgb(image_module: Any, source: Path) -> Any | None:
    """Open `source`, flatten any transparency onto white, return an RGB image.

    Returns None on any failure (missing / unreadable / not an image) so a
    single bad asset never aborts the contact sheet.
    """
    try:
        with image_module.open(source) as im:
            im.load()
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                rgba = im.convert("RGBA")
                canvas = image_module.new("RGB", rgba.size, _CANVAS_BG)
                canvas.paste(rgba, mask=rgba.split()[-1])
                return canvas
            return im.convert("RGB")
    except Exception:  # noqa: bare-except-ok — a bad asset must not abort the sheet
        return None


def make_thumbnail(
    source: str | Path,
    *,
    max_px: int = THUMBNAIL_MAX_PX,
    quality: int = THUMBNAIL_JPEG_QUALITY,
) -> io.BytesIO | None:
    """Return a low-resolution JPEG thumbnail of `source` as an in-memory buffer
    fpdf2 can embed (``pdf.image(buf)`` or a table cell ``img=buf``), or None
    when the source is missing/unreadable/Pillow is absent. Aspect ratio is
    preserved; the long edge is capped at `max_px`.
    """
    image_module = _load_pil()
    src = Path(source)
    if image_module is None or not src.is_file():
        return None
    rgb = _open_rgb(image_module, src)
    if rgb is None:
        return None
    rgb.thumbnail((max_px, max_px), image_module.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    buf.seek(0)
    return buf


def compose_contact_strip(
    sources: Any,
    *,
    cell_px: int = CONTACT_CELL_PX,
    max_items: int = CONTACT_MAX_ITEMS,
    quality: int = THUMBNAIL_JPEG_QUALITY,
    gap_px: int = _CONTACT_GAP_PX,
) -> tuple[io.BytesIO | None, int, int]:
    """Composite up to `max_items` images side-by-side into ONE low-res JPEG
    strip, so a single table cell can show several input/reference thumbnails.

    Returns ``(buffer, included, total)``: the JPEG buffer (or None when no
    source resolved), how many thumbnails were drawn, and how many valid image
    sources existed (``total`` may exceed `included` when capped). Each
    thumbnail is fit within a `cell_px` square and vertically centered on a
    white canvas of uniform height so the strip lines up inside the table.
    """
    image_module = _load_pil()
    if image_module is None:
        return None, 0, 0
    thumbs: list[Any] = []
    total = 0
    for raw in sources or []:
        path = Path(raw)
        if not path.is_file():
            continue
        rgb = _open_rgb(image_module, path)
        if rgb is None:
            continue
        total += 1
        if len(thumbs) >= max_items:
            continue
        rgb.thumbnail((cell_px, cell_px), image_module.Resampling.LANCZOS)
        thumbs.append(rgb)
    if not thumbs:
        return None, 0, total
    height = cell_px
    width = sum(t.width for t in thumbs) + gap_px * (len(thumbs) - 1)
    canvas = image_module.new("RGB", (max(width, 1), height), _CANVAS_BG)
    x = 0
    for thumb in thumbs:
        y = (height - thumb.height) // 2
        canvas.paste(thumb, (x, y))
        x += thumb.width + gap_px
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=quality, optimize=True)
    buf.seek(0)
    return buf, len(thumbs), total


__all__ = [
    "StandardReportPDF",
    "safe_pdf_text",
    "make_thumbnail",
    "compose_contact_strip",
    "PAGE_FORMAT",
    "PAGE_MARGIN_MM",
    "BODY_FONT",
    "THUMBNAIL_MAX_PX",
    "CONTACT_CELL_PX",
    "CONTACT_MAX_ITEMS",
]
