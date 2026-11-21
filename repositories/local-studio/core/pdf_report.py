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
"""

from __future__ import annotations

from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos

PAGE_FORMAT = "letter"  # US Letter 8.5" x 11" — the standard page
PAGE_MARGIN_MM = 16.0   # ~0.63" margins on all sides
BODY_FONT = "Helvetica"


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


__all__ = ["StandardReportPDF", "safe_pdf_text", "PAGE_FORMAT", "PAGE_MARGIN_MM", "BODY_FONT"]
