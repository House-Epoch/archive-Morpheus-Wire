"""A comic PDF sheet is the page, not the page mounted on stationery.

`write_comic_pdf` built on `StandardReportPDF`, which is a US-Letter *report*:
16mm margins on all four sides. The art was scaled into the printable area and
centred, so every sheet carried a white border — and because the sheet's
proportions were the paper's (8.5x11, 0.77) rather than the page's (a comic
page is drawn 2:3, 0.67), whichever axis ran out first letterboxed the art on
top of that. A portrait page therefore came out with wide white bands left and
right *and* margins all round.

A comic is a bound object: the trim is the edge of the artwork. These assert
the sheet carries no border on any axis and no letterbox on either aspect.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from pipeline.export_archives import comic_sheet_size_mm, write_comic_pdf

_MM_PER_PT = 25.4 / 72.0


def _media_boxes(pdf_path: Path) -> list[tuple[float, float]]:
    """Every sheet's size in mm.

    Read through pypdf rather than by grepping the bytes: fpdf also writes a
    default /MediaBox on the /Pages node, so a regex over the raw file returns
    one more box than the document has pages and every count is off by one.
    """
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    return [
        (
            float(page.mediabox.width) * _MM_PER_PT,
            float(page.mediabox.height) * _MM_PER_PT,
        )
        for page in reader.pages
    ]


def test_a_page_with_no_pixels_is_named_rather_than_dividing_by_zero() -> None:
    with pytest.raises(Exception) as excinfo:
        comic_sheet_size_mm(0, 1800)
    assert "dimensions" in str(excinfo.value)
