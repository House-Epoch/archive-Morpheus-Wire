"""The comic PDF has to be small enough for Storage to accept it.

Live on 2026-08-05 an 11-page issue rendered every page and then lost the whole
deliverable on the upload: fpdf2 embeds a PNG losslessly, so the assembled PDF
exceeded the bucket's per-object cap and the export job died with
``PUT .../project_..._comic.pdf -> 413 EntityTooLarge``. Deterministic in the
page count, so no retry could have cleared it.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.export_archives import _pdf_page_image, write_comic_pdf
from pipeline.graph.v5.models import PageNode


# What the page renderer actually produces, measured off the live issue that
# hit the 413: a 3:4 sheet at 3584x4800, ~20 MB of PNG per page.
_PAGE_W, _PAGE_H = 3584, 4800


def _page_art():
    """A page that compresses like drawn art, not like noise or a flat fill.

    Smooth ramps with hard-edged panel borders. A flat fill would shrink to
    nothing under either encoding and prove nothing; per-pixel noise is the
    opposite pathology, where PNG beats JPEG and the comparison inverts.
    """
    from PIL import Image, ImageDraw

    # Painted small and scaled up: a 3584x4800 per-pixel loop costs seconds.
    small = Image.new("RGB", (_PAGE_W // 8, _PAGE_H // 8))
    draw = ImageDraw.Draw(small)
    for y in range(small.height):
        shade = int(255 * y / small.height)
        draw.line([(0, y), (small.width, y)], fill=(shade, (shade * 2) % 256, 200))
    image = small.resize((_PAGE_W, _PAGE_H), Image.BILINEAR)
    draw = ImageDraw.Draw(image)
    for row in range(3):
        top = 90 + row * 1550
        draw.rectangle([90, top, _PAGE_W - 90, top + 1400], outline=(0, 0, 0), width=18)
    small.close()
    return image


def _render_pages(project_dir: Path, count: int) -> list[PageNode]:
    pages_dir = project_dir / "comic" / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    nodes: list[PageNode] = []
    art = _page_art()
    try:
        for index in range(count):
            rel = f"comic/pages/page_{index + 1:03d}.png"
            art.save(project_dir / rel)
            nodes.append(
                PageNode(
                    page_id=f"page_{index + 1:03d}",
                    scene_id="scene_1",
                    page_number=index + 1,
                    media_artifact_id=rel,
                    render_status="complete",
                )
            )
    finally:
        art.close()
    return nodes


def test_an_eleven_page_issue_stays_well_under_the_storage_object_cap(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    pages = _render_pages(tmp_path, 11)
    pdf_path = write_comic_pdf(tmp_path, pages, tmp_path / "comic" / "export" / "issue.pdf")

    size_mb = pdf_path.stat().st_size / (1024 * 1024)
    # The bucket that rejected the original enforces a 50 MB default. Hold a
    # wide margin so a longer issue does not walk back into the same 413.
    assert size_mb < 15, f"comic PDF is {size_mb:.1f} MB"


def test_a_page_is_embedded_at_print_size_not_at_render_size(tmp_path: Path) -> None:
    """The invariant the size result rests on, asserted directly.

    Size alone depends on how the art happens to compress; what this code
    guarantees is that a page never enters the PDF larger than the sheet it is
    printed on, and never as a lossless surface.
    """
    pytest.importorskip("PIL")
    from PIL import Image

    # A 7.5x10in printable area — US Letter less the report's 0.5in margins.
    with _page_art() as art:
        buffer = _pdf_page_image(art, 190.5, 254.0)
    with Image.open(buffer) as embedded:
        assert embedded.format == "JPEG"
        assert embedded.width <= 1500 and embedded.height <= 2000
        # The live page is 3584x4800: the sheet, not the render, sets the size.
        assert (embedded.width, embedded.height) < (_PAGE_W, _PAGE_H)


def test_a_transparent_page_does_not_come_out_black(tmp_path: Path) -> None:
    """JPEG has no alpha, so the flatten target matters."""
    pytest.importorskip("PIL")
    from PIL import Image

    pages_dir = tmp_path / "comic" / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    rel = "comic/pages/page_001.png"
    Image.new("RGBA", (600, 800), (255, 255, 255, 0)).save(tmp_path / rel)

    with Image.open(tmp_path / rel) as image:
        buffer = _pdf_page_image(image, 150.0, 200.0)
    with Image.open(buffer) as flattened:
        assert flattened.mode == "RGB"
        assert flattened.getpixel((10, 10)) == (255, 255, 255)

    page = PageNode(
        page_id="page_001",
        scene_id="scene_1",
        page_number=1,
        media_artifact_id=rel,
        render_status="complete",
    )
    assert write_comic_pdf(tmp_path, [page], tmp_path / "out.pdf").is_file()


def test_a_page_below_print_resolution_is_not_upscaled() -> None:
    pytest.importorskip("PIL")
    from PIL import Image

    with Image.new("RGB", (300, 400), (10, 20, 30)) as image:
        buffer = _pdf_page_image(image, 180.0, 240.0)
    with Image.open(buffer) as encoded:
        assert encoded.size == (300, 400)
