"""W14 regression: cast-image PNG normalization failures must FAIL the step.

prunaai/p-image always emits JPG bytes; before this fix a normalization
failure was only logged, leaving JPG (or garbage) bytes behind a ``.png``
name that every downstream exists() check then trusted forever.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image

from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.models import CastImageInput


def _handler_with_download(tmp_path: Path, content: bytes) -> CastImageHandler:
    handler = CastImageHandler(replicate_token="rep-token")

    async def fake_chain(handler_name, pred_input, *, extra_headers=None, generation_metadata=None):
        return {"id": "pred_1", "status": "succeeded", "output": "https://x/y.jpg"}, "prunaai/p-image"

    async def fake_download(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(content)
        return output_path

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]
    handler.download_output = fake_download  # type: ignore[method-assign]
    return handler


def _cast_input(tmp_path: Path) -> CastImageInput:
    return CastImageInput(
        cast_id="cast_a",
        prompt="full body reference",
        media_style="anime_flat",  # non-live-action: no upscale step
        output_dir=tmp_path,
    )


def test_unreadable_image_bytes_fail_the_step_and_remove_the_artifact(tmp_path: Path) -> None:
    handler = _handler_with_download(tmp_path, b"definitely not an image")

    result = asyncio.run(handler.generate(_cast_input(tmp_path)))

    assert result.success is False
    assert "PNG normalization failed" in (result.error or "")
    # The mislabeled artifact must not survive as a fake checkpoint.
    assert not (tmp_path / "cast" / "composites" / "cast_a_ref.png").exists()


def test_jpg_bytes_are_normalized_to_real_png(tmp_path: Path) -> None:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (8, 16), color=(200, 30, 40)).save(buf, format="JPEG")
    handler = _handler_with_download(tmp_path, buf.getvalue())

    result = asyncio.run(handler.generate(_cast_input(tmp_path)))

    assert result.success is True
    assert result.image_path is not None
    with Image.open(result.image_path) as image:
        assert image.format == "PNG"
