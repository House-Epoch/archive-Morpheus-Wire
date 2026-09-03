from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import os
from io import BytesIO
from pathlib import Path

from PIL import Image

import web.sidecar_app as server
import web.workspace_api as workspace_api
import web.workspace_graph as workspace_graph


def _image_bytes(fmt: str = "JPEG", *, color: tuple[int, int, int] = (180, 40, 90)) -> bytes:
    buffer = BytesIO()
    image = Image.new("RGB", (96, 96), color)
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _write_image(
    path: Path,
    fmt: str = "PNG",
    *,
    color: tuple[int, int, int] = (40, 90, 180),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 96), color).save(path, format=fmt)


def test_entity_upload_jpeg_is_saved_as_canonical_png_and_removes_stale_sibling(
    tmp_path: Path,
) -> None:
    stale = workspace_api.entity_upload_path(tmp_path, "cast_nova", "cast", "upload.jpg")
    _write_image(stale, "JPEG")

    target, stale_rels = server._save_entity_upload_as_png(
        tmp_path,
        "cast_nova",
        "cast",
        _image_bytes("JPEG"),
    )

    assert target == workspace_api.entity_upload_path(tmp_path, "cast_nova", "cast", ".png")
    assert target.exists()
    assert not stale.exists()
    assert "cast/composites/cast_nova_ref.jpg" in stale_rels
    with Image.open(target) as image:
        assert image.format == "PNG"


