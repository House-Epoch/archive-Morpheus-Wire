from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops

from image_tagger import tag_image


def _changed_bbox(before: Image.Image, after: Image.Image) -> tuple[int, int, int, int]:
    diff = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
    bbox = diff.getbbox()
    assert bbox is not None
    return bbox


def test_tag_image_scales_label_with_large_uploads(tmp_path: Path) -> None:
    small_path = tmp_path / "small.png"
    large_path = tmp_path / "large.png"
    small_before = Image.new("RGB", (512, 512), "white")
    large_before = Image.new("RGB", (2048, 2048), "white")
    small_before.save(small_path)
    large_before.save(large_path)

    assert tag_image(small_path, "Nova", tmp_path, force=True)
    assert tag_image(large_path, "Nova", tmp_path, force=True)

    small_bbox = _changed_bbox(small_before, Image.open(small_path))
    large_bbox = _changed_bbox(large_before, Image.open(large_path))
    small_height = small_bbox[3] - small_bbox[1]
    large_height = large_bbox[3] - large_bbox[1]

    assert large_bbox[1] < 70
    assert abs(((large_bbox[0] + large_bbox[2]) / 2) - 1024) < 12
    assert large_height >= small_height * 3
