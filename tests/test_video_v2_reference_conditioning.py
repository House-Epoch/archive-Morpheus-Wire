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
    authored_prop = _image(tmp_path / "props" / "grids" / "prop_case.png")

    handler = VideoClipHandler(replicate_token="unused", xai_key="xai-key")
    normalized_sources: list[Path] = []
    submitted: list[dict[str, Any]] = []

    def normalize(source: Path, _output_dir: Path, _frame_id: str, slot: str) -> Path:
        del slot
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
            reference_images=[cast_identity, authored_prop, location],
            authoritative_reference_plan=True,
            suggested_duration=4,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert cast_identity in normalized_sources
    assert authored_prop in normalized_sources
    assert location in normalized_sources
    # Opening frame + declared cast identity + declared location all reach the
    # native reference-to-video request.
    assert len(submitted) == 1
    assert len(submitted[0]["reference_uris"]) == 4


@pytest.mark.asyncio
async def test_authoritative_reference_plan_rejects_out_of_project_path(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    frame = _image(project / "frames" / "frame_001.png", (128, 72))
    outside = _image(tmp_path / "outside" / "prop.png")
    handler = VideoClipHandler(replicate_token="unused", xai_key="xai-key")
    uploaded = False

    async def forbidden_upload(_paths: list[Path]) -> list[str]:
        nonlocal uploaded
        uploaded = True
        raise AssertionError("unsafe authoritative path must stop before upload")

    handler.upload_many = forbidden_upload  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="frame_001",
            dialogue_text="",
            motion_prompt="Exact agent-authored motion.",
            frame_image_path=frame,
            reference_images=[outside],
            authoritative_reference_plan=True,
            suggested_duration=4,
            output_dir=project,
        )
    )

    assert result.success is False
    assert "escapes project" in result.error
    assert uploaded is False


@pytest.mark.asyncio
async def test_required_authored_refs_displace_generated_prompt_sheet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    frame = _image(project / "frames" / "frame_001.png", (128, 72))
    references = [
        _image(project / "references" / f"required_{index}.png")
        for index in range(6)
    ]
    handler = VideoClipHandler(replicate_token="unused", xai_key="xai-key")
    normalized_sources: list[Path] = []
    submitted: list[list[str]] = []

    def prompt_sheet(_text: str, path: Path) -> Path:
        return _image(path)

    def normalize(source: Path, _output_dir: Path, _frame_id: str, slot: str) -> Path:
        del slot
        normalized_sources.append(source)
        return source

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/png;base64,{index}" for index, _path in enumerate(paths)]

    async def xai_video_generate(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        submitted.append(list(kwargs["reference_uris"]))
        return (
            {},
            {"status": "done", "video": {"url": "https://example.test/clip.mp4", "duration": 4}},
        )

    async def download_output(_url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    monkeypatch.setattr("pipeline.handlers.video_clip.prompt_sheet_image", prompt_sheet)
    handler._normalize_reference_to_16x9 = normalize  # type: ignore[method-assign]
    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="frame_001",
            dialogue_text="",
            motion_prompt="Exact agent-authored motion.",
            frame_image_path=frame,
            reference_images=references,
            authoritative_reference_plan=True,
            prompt_sheet_video_text="Morpheus-generated sheet",
            suggested_duration=4,
            output_dir=project,
        )
    )

    assert result.success is True
    assert normalized_sources == references
    assert len(submitted) == 1
    assert len(submitted[0]) == 7  # opening + all six authored references


@pytest.mark.asyncio
async def test_owned_later_frame_stills_reach_xai_reference_payload(tmp_path: Path) -> None:
    opening = _image(tmp_path / "frames" / "composed" / "frame_001.png", (128, 72))
    mid = _image(tmp_path / "frames" / "composed" / "frame_002.png", (128, 72))
    close = _image(tmp_path / "frames" / "composed" / "frame_003.png", (128, 72))
    handler = VideoClipHandler(replicate_token="unused", xai_key="xai-key")
    normalized_sources: list[Path] = []
    submitted: list[dict[str, Any]] = []

    def normalize(source: Path, _output_dir: Path, _frame_id: str, slot: str) -> Path:
        del slot
        normalized_sources.append(source)
        return source

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/jpeg;base64,{index}" for index, _path in enumerate(paths)]

    async def xai_video_generate(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        submitted.append(kwargs)
        return (
            {"model": kwargs["model"], "reference_images": kwargs["reference_uris"]},
            {"status": "done", "video": {"url": "https://example.test/clip.mp4", "duration": 6}},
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
            motion_prompt="Hold the authored blocking through the three stills.",
            frame_image_path=opening,
            reference_images=[mid, close],
            owned_frame_images=[mid, close],
            authoritative_reference_plan=True,
            suggested_duration=6,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert mid in normalized_sources
    assert close in normalized_sources
    assert len(submitted) == 1
    assert len(submitted[0]["reference_uris"]) == 3
