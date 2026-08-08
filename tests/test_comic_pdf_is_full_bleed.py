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
from pipeline.graph.v5.models import PageNode

_MM_PER_PT = 25.4 / 72.0


def _page(project_dir: Path, rel: str, size: tuple[int, int]) -> PageNode:
    from PIL import Image

    (project_dir / rel).parent.mkdir(parents=True, exist_ok=True)
    with Image.new("RGB", size, (12, 34, 56)) as art:
        art.save(project_dir / rel)
    return PageNode(
        page_id=Path(rel).stem,
        scene_id="scene_1",
        page_number=1,
        media_artifact_id=rel,
        render_status="complete",
    )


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


@pytest.mark.parametrize(
    ("size", "label"),
    [((1200, 1800), "2:3 — what the renderer is asked for"),
     ((3584, 4800), "3:4 — what the live issue measured")],
)
def test_the_sheet_takes_the_page_s_own_proportions(tmp_path: Path, size, label) -> None:
    pytest.importorskip("PIL")
    page = _page(tmp_path, "comic/pages/page_001.png", size)

    pdf_path = write_comic_pdf(tmp_path, [page], tmp_path / "issue.pdf")

    (sheet_w, sheet_h), = _media_boxes(pdf_path)
    # A letterbox is exactly a sheet whose aspect disagrees with the art's.
    assert sheet_w / sheet_h == pytest.approx(size[0] / size[1], rel=1e-3), label


def test_the_sheet_is_never_larger_than_us_letter(tmp_path: Path) -> None:
    # Full-bleed must not mean unprintable: an issue still has to come out of
    # an ordinary tray.
    pytest.importorskip("PIL")
    page = _page(tmp_path, "comic/pages/page_001.png", (1200, 1800))

    pdf_path = write_comic_pdf(tmp_path, [page], tmp_path / "issue.pdf")

    (sheet_w, sheet_h), = _media_boxes(pdf_path)
    assert sheet_w <= 215.9 + 1e-6
    assert sheet_h <= 279.4 + 1e-6
    # ...and it is cut to the paper on the binding axis rather than shrunk
    # away from it, or the border comes back as a smaller page on a big sheet.
    assert sheet_h == pytest.approx(279.4, rel=1e-3)


def test_the_art_is_drawn_corner_to_corner(tmp_path: Path) -> None:
    """No margin offset and no gap: the image covers the whole MediaBox."""
    pytest.importorskip("PIL")
    page = _page(tmp_path, "comic/pages/page_001.png", (1200, 1800))

    pdf_path = write_comic_pdf(tmp_path, [page], tmp_path / "issue.pdf")

    (sheet_w, sheet_h), = _media_boxes(pdf_path)
    from pypdf import PdfReader

    # Decoded through pypdf: fpdf compresses content streams, so a regex over
    # the raw file finds nothing and the assertion below would never run.
    reader = PdfReader(str(pdf_path))
    stream = reader.pages[0].get_contents().get_data().decode("latin-1")
    # fpdf places an image with a `cm` transform whose scale terms are the drawn
    # width/height in points and whose translation is its lower-left corner.
    placements = re.findall(
        r"q\s+([\d.]+)\s+0\s+0\s+([\d.]+)\s+([\d.-]+)\s+([\d.-]+)\s+cm\s*/I", stream
    )
    assert placements, f"no image placement found in the content stream: {stream[:200]!r}"
    draw_w, draw_h, offset_x, offset_y = (float(value) for value in placements[0])
    assert offset_x == pytest.approx(0.0, abs=0.01)
    assert offset_y == pytest.approx(0.0, abs=0.01)
    assert draw_w * _MM_PER_PT == pytest.approx(sheet_w, rel=1e-3)
    assert draw_h * _MM_PER_PT == pytest.approx(sheet_h, rel=1e-3)


def test_pages_of_different_shapes_each_get_their_own_sheet(tmp_path: Path) -> None:
    # One fitted shape and the rest bordered is the bug in miniature.
    pytest.importorskip("PIL")
    portrait = _page(tmp_path, "comic/pages/page_001.png", (1200, 1800))
    spread = _page(tmp_path, "comic/pages/page_002.png", (2400, 1600))

    pdf_path = write_comic_pdf(tmp_path, [portrait, spread], tmp_path / "issue.pdf")

    boxes = _media_boxes(pdf_path)
    assert len(boxes) == 2
    assert boxes[0][0] / boxes[0][1] == pytest.approx(1200 / 1800, rel=1e-3)
    assert boxes[1][0] / boxes[1][1] == pytest.approx(2400 / 1600, rel=1e-3)


def test_a_full_bleed_sheet_does_not_emit_a_blank_page_after_it(tmp_path: Path) -> None:
    """Art reaching the bottom edge is what auto page break triggers on."""
    pytest.importorskip("PIL")
    pages = [
        _page(tmp_path, f"comic/pages/page_{index:03d}.png", (1200, 1800))
        for index in range(1, 4)
    ]

    pdf_path = write_comic_pdf(tmp_path, pages, tmp_path / "issue.pdf")

    assert len(_media_boxes(pdf_path)) == 3


def test_a_page_with_no_pixels_is_named_rather_than_dividing_by_zero() -> None:
    with pytest.raises(Exception) as excinfo:
        comic_sheet_size_mm(0, 1800)
    assert "dimensions" in str(excinfo.value)
