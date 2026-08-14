from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image

from web.sidecar_upload_helpers import (
    UPLOAD_HANDLE_MAX_EDGE,
    normalize_uploaded_image,
    save_cover_upload_as_png,
    save_entity_upload_as_png,
)


def _png_bytes(width: int, height: int, color: tuple[int, int, int] = (40, 90, 180)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_normalize_leaves_2k_or_smaller_alone() -> None:
    image = normalize_uploaded_image(_png_bytes(1920, 1080))
    assert image.size == (1920, 1080)


def test_normalize_downsizes_above_2k_to_handle_edge() -> None:
    image = normalize_uploaded_image(_png_bytes(3000, 2000))
    assert image.size == (UPLOAD_HANDLE_MAX_EDGE, 1365)


def test_normalize_accepts_4500_and_scales_it() -> None:
    image = normalize_uploaded_image(_png_bytes(4500, 3000))
    assert image.size == (UPLOAD_HANDLE_MAX_EDGE, 1365)


def test_normalize_scales_an_8k_still_instead_of_refusing_it() -> None:
    image = normalize_uploaded_image(_png_bytes(8000, 2000))
    assert image.size == (UPLOAD_HANDLE_MAX_EDGE, 512)


def test_entity_upload_writes_downsized_png(tmp_path: Path) -> None:
    target, _stale = save_entity_upload_as_png(
        tmp_path,
        "cast_lana",
        "cast",
        _png_bytes(3000, 2000),
        log_exception=lambda *args, **kwargs: None,
    )
    with Image.open(target) as written:
        assert written.format == "PNG"
        assert written.size == (UPLOAD_HANDLE_MAX_EDGE, 1365)


def test_cover_upload_uses_the_same_normalize(tmp_path: Path) -> None:
    target = save_cover_upload_as_png(tmp_path, _png_bytes(3000, 2000))
    assert target == tmp_path / "reports" / "project_cover.png"
    with Image.open(target) as written:
        assert written.format == "PNG"
        assert written.size == (UPLOAD_HANDLE_MAX_EDGE, 1365)
