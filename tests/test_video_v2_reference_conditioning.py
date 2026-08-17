"""Video v2 must transport declared cast and location images to the provider."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from pipeline.handlers.models import VideoClipInput
from pipeline.handlers.video_clip import VideoClipHandler, _is_video_conditioning_reference


def _image(path: Path, size: tuple[int, int] = (64, 64)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=(32, 64, 96)).save(path)
    return path


def test_cast_identity_and_location_images_are_video_conditioning_references() -> None:
    assert _is_video_conditioning_reference(Path("cast/composites/cast_lyra.png")) is True
    assert _is_video_conditioning_reference(Path("cast/variants/cast_lyra_uniform.png")) is True
    assert _is_video_conditioning_reference(Path("cast/states/cast_lyra_wet.png")) is True
    assert _is_video_conditioning_reference(Path("locations/primary/loc_bridge.png")) is True
    assert _is_video_conditioning_reference(Path("locations/variants/loc_bridge_night.png")) is True
    # Chronological frame anchors travel through owned_frame_images instead;
    # arbitrary composed frames must never leak into a neighbouring clip.
    assert _is_video_conditioning_reference(Path("frames/composed/frame_other.png")) is False


@pytest.mark.asyncio
async def test_cast_identity_and_location_reach_xai_reference_payload(tmp_path: Path) -> None:
    frame = _image(tmp_path / "frames" / "frame_001.png", (128, 72))
    cast_identity = _image(tmp_path / "cast" / "composites" / "cast_lyra.png")
    location = _image(tmp_path / "locations" / "primary" / "loc_bridge.png", (128, 72))

    handler = VideoClipHandler(replicate_token="unused", xai_key="xai-key")
    normalized_sources: list[Path] = []
    submitted: list[dict[str, Any]] = []

    def normalize(source: Path, _output_dir: Path, _frame_id: str, _slot: str) -> Path:
        normalized_sources.append(source)
        return source

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/jpeg;base64,{index}" for index, _path in enumerate(paths)]

    async def xai_video_generate(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        submitted.append(kwargs)
        return (
            {"model": kwargs["model"], "reference_images": kwargs["reference_uris"]},
            {"status": "done", "video": {"url": "https://example.test/clip.mp4", "duration": 4}},
        )

    async def download_output(_url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler._normalize_reference_to_16x9 = normalize  # type: ignore[method-assign]
    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="frame_001",
            dialogue_text="",
            motion_prompt="Maintain the authored blocking and move continuously through the shot.",
            frame_image_path=frame,
            reference_images=[cast_identity, location],
            suggested_duration=4,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert cast_identity in normalized_sources
    assert location in normalized_sources
    # Opening frame + declared cast identity + declared location all reach the
    # native reference-to-video request.
    assert len(submitted) == 1
    assert len(submitted[0]["reference_uris"]) == 3
