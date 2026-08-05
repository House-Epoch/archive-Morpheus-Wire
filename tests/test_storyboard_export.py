from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path

import pytest

from core.pdf_report import PAGE_MARGIN_MM
from pipeline.export_archives import (
    STORYBOARD_PANELS_PER_PAGE,
    ExportArchiveError,
    StoryboardPanel,
    frame_prompt_entry_name,
    frame_prompt_sidecar_text,
    is_renderable_image,
    write_frame_storyboard_pdf,
)
from web.routes.frame_review import _read_project_export_asset


def test_read_project_export_asset_reads_local_media(tmp_path) -> None:
    image = tmp_path / "frames" / "composed" / "frame_001.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"png-bytes")

    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "frames/composed/frame_001.png",
            persistence=None,
        )
    )

    assert data == b"png-bytes"


def test_read_project_export_asset_falls_back_to_storage(tmp_path) -> None:
    class FakePersistence:
        async def get_asset_by_rel_path(self, project_id, rel_path):
            assert project_id == tmp_path.name
            assert rel_path == "frames/composed/frame_001.png"
            return {
                "storage_bucket": "project-assets",
                "storage_object_path": "projects/p1/frames/composed/frame_001.png",
            }

        async def download_storage_object(self, bucket, object_path):
            assert bucket == "project-assets"
            assert object_path == "projects/p1/frames/composed/frame_001.png"
            return b"remote-png-bytes"

    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "frames/composed/frame_001.png",
            persistence=FakePersistence(),
        )
    )

    assert data == b"remote-png-bytes"


def test_read_project_export_asset_blocks_path_escape(tmp_path) -> None:
    data = asyncio.run(
        _read_project_export_asset(
            tmp_path,
            "../outside.png",
            persistence=None,
        )
    )

    assert data is None


# ── prompt sidecars (export style 1: images paired with prompt .txt) ─────────


def test_frame_prompt_entry_name_swaps_the_image_extension() -> None:
    assert frame_prompt_entry_name("frames/001_f_001.png") == "frames/001_f_001.txt"
    assert frame_prompt_entry_name("frames/002_f_002.webp") == "frames/002_f_002.txt"


def test_frame_prompt_sidecar_text_drops_blank_header_fields() -> None:
    text = frame_prompt_sidecar_text(
        {"Frame": "001", "Frame ID": "f_001", "Scene": "", "Beat": None},
        "Nova waits in the airlock.",
    )

    assert "Frame: 001" in text
    assert "Frame ID: f_001" in text
    assert "Scene:" not in text
    assert "Beat:" not in text
    assert text.endswith("Nova waits in the airlock.\n")


def test_frame_prompt_sidecar_text_marks_an_absent_prompt() -> None:
    assert "(no prompt recorded for this frame)" in frame_prompt_sidecar_text(
        {"Frame": "001"}, "   "
    )


# ── paged storyboard PDF (export style 2: six frames per sheet) ──────────────


def _panel(index: int, size: tuple[int, int] = (320, 180)) -> StoryboardPanel:
    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", size, (30, 90, 160)).save(buffer, format="PNG")
    return StoryboardPanel(
        image=buffer.getvalue(),
        heading=f"#{index}  Frame  -  sc_1",
        caption="Nova steps through the hatch as the corridor lights fail behind her. " * 6,
    )


@pytest.mark.parametrize(
    ("panel_count", "expected_pages"),
    [(1, 1), (6, 1), (7, 2), (12, 2), (13, 3)],
)
def test_write_frame_storyboard_pdf_paginates_six_frames_per_sheet(
    tmp_path: Path, panel_count: int, expected_pages: int
) -> None:
    from pypdf import PdfReader

    assert STORYBOARD_PANELS_PER_PAGE == 6
    target = tmp_path / "board.pdf"

    write_frame_storyboard_pdf(
        [_panel(index) for index in range(1, panel_count + 1)],
        target,
        title="Demo Project - Storyboard",
    )

    assert len(PdfReader(str(target)).pages) == expected_pages


def test_write_frame_storyboard_pdf_fits_portrait_and_landscape_frames(tmp_path: Path) -> None:
    from pypdf import PdfReader

    target = tmp_path / "board.pdf"

    write_frame_storyboard_pdf(
        [_panel(1, (320, 180)), _panel(2, (180, 320)), _panel(3, (256, 256))],
        target,
    )

    assert len(PdfReader(str(target)).pages) == 1


def test_write_frame_storyboard_pdf_keeps_the_bottom_row_inside_the_margin(
    tmp_path: Path,
) -> None:
    """A full sheet's last row must not run into the page's bottom margin.

    fpdf's ``set_auto_page_break(auto, margin=0)`` *assigns* ``b_margin``, so
    disabling the automatic break without passing the margin back zeroes it --
    and the grid height is measured from ``b_margin``. That silently stretched
    the third row into the print cutoff.
    """
    from pypdf import PdfReader

    target = tmp_path / "board.pdf"
    write_frame_storyboard_pdf(
        [_panel(index) for index in range(1, STORYBOARD_PANELS_PER_PAGE + 1)],
        target,
        title="Demo Project - Storyboard",
    )

    page = PdfReader(str(target)).pages[0]
    baselines: list[float] = []

    def record(text: str, _cm, tm, _font, _size) -> None:
        # The visitor also fires for the empty begin/end of each text object,
        # which carries an unset matrix; only drawn glyphs place ink.
        if text.strip():
            baselines.append(tm[5])

    page.extract_text(visitor_text=record)
    bottom_margin_pt = PAGE_MARGIN_MM * 72 / 25.4

    assert len(baselines) >= STORYBOARD_PANELS_PER_PAGE, "expected a caption per panel"
    assert min(baselines) >= bottom_margin_pt


def test_is_renderable_image_separates_decodable_bytes_from_the_rest() -> None:
    assert is_renderable_image(_panel(1).image) is True
    assert is_renderable_image(b"not-an-image") is False
    assert is_renderable_image(b"") is False
    assert is_renderable_image(None) is False


def _crc_valid_but_undecodable_png() -> bytes:
    """A PNG whose chunk CRCs agree but whose pixel stream is corrupt.

    This is the case ``Image.verify()`` cannot catch: it checks integrity, not
    decodability, so it never decompresses the IDAT stream. Scramble the
    compressed bytes and recompute the CRC over them and the file looks intact
    right up until something actually decodes it.
    """
    import struct
    import zlib

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (400, 400), (200, 30, 30)).save(buffer, format="PNG")
    data = bytearray(buffer.getvalue())
    position = 8  # past the PNG signature
    while position < len(data):
        length = struct.unpack(">I", data[position : position + 4])[0]
        chunk_type = bytes(data[position + 4 : position + 8])
        start = position + 8
        if chunk_type == b"IDAT":
            for index in range(start + 5, min(start + 40, start + length)):
                data[index] ^= 0xFF
            crc = zlib.crc32(bytes(data[position + 4 : start + length])) & 0xFFFFFFFF
            data[start + length : start + length + 4] = struct.pack(">I", crc)
            break
        position = start + length + 4
    return bytes(data)


def test_is_renderable_image_rejects_bytes_that_only_fail_on_pixel_decode() -> None:
    from PIL import Image

    payload = _crc_valid_but_undecodable_png()

    # Precondition: verify() is genuinely fooled, so this test cannot pass for
    # the wrong reason if the predicate ever regresses to verify().
    with Image.open(BytesIO(payload)) as image:
        image.verify()

    assert is_renderable_image(payload) is False


def test_is_renderable_image_rejects_a_decompression_bomb() -> None:
    from PIL import Image

    # A header claiming far more pixels than Pillow's bomb threshold. It must
    # answer False rather than raise, so one hostile frame costs one panel.
    original = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 16
    try:
        assert is_renderable_image(_panel(1, (320, 180)).image) is False
    finally:
        Image.MAX_IMAGE_PIXELS = original


def test_write_frame_storyboard_pdf_rejects_an_empty_board(tmp_path: Path) -> None:
    with pytest.raises(ExportArchiveError, match="at least one frame image"):
        write_frame_storyboard_pdf([], tmp_path / "board.pdf")


def test_write_frame_storyboard_pdf_rejects_an_unreadable_frame(tmp_path: Path) -> None:
    panels = [_panel(1), StoryboardPanel(image=b"not-an-image", heading="#2")]

    with pytest.raises(ExportArchiveError, match="unreadable"):
        write_frame_storyboard_pdf(panels, tmp_path / "board.pdf")
