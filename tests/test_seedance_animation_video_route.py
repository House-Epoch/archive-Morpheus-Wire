"""Animation media styles use the explicit Seedance 2.5 transport route."""

from pathlib import Path

import pytest
from PIL import Image

from pipeline.handlers.base import adapt_input_for_model, video_model_provider
from pipeline.handlers.models import SEEDANCE_VIDEO_MODEL, video_model_for_media_style
from pipeline.handlers.models import VideoClipInput
from pipeline.handlers.video_clip import (
    VideoClipHandler,
    _seedance_audio_copyright_failure,
    _seedance_retryable_failure,
)


def test_only_animation_styles_route_to_seedance() -> None:
    for style in (
        "new_digital_anime",
        "chiaroscuro_anime",
        "black_ink_anime",
        "2d_animation",
        "claymation",
        "chiaroscuro_3d",
    ):
        assert video_model_for_media_style(style) == SEEDANCE_VIDEO_MODEL

    for style in ("live_clear", "live_soft_light", "western_comic", "unknown"):
        assert video_model_for_media_style(style) == "grok-imagine-video-1.5"


def test_seedance_payload_is_replicate_image_to_video_at_480p() -> None:
    payload = VideoClipHandler.seedance_video_payload(
        prompt="The animated character turns toward the light.",
        image_uri="data:image/jpeg;base64,abc",
        duration=5,
    )

    assert video_model_provider(SEEDANCE_VIDEO_MODEL) == "replicate"
    assert payload == {
        "prompt": "The animated character turns toward the light.",
        "image": "data:image/jpeg;base64,abc",
        "duration": 5,
        "resolution": "480p",
        "aspect_ratio": "adaptive",
        "generate_audio": True,
        "watermark": False,
        "output_format": "mp4",
    }
    assert adapt_input_for_model(SEEDANCE_VIDEO_MODEL, {**payload, "extra": "drop"}) == payload


def test_seedance_only_retries_capacity_failures() -> None:
    assert _seedance_retryable_failure({
        "error": "Service is currently unavailable due to high demand. Please try again later. (E003)"
    })
    assert not _seedance_retryable_failure({
        "error": "The input was invalid. Duration must be between 4 and 30 seconds. (E006)"
    })


def test_seedance_recognizes_generated_audio_copyright_failure() -> None:
    assert _seedance_audio_copyright_failure({
        "id": "prediction-1",
        "error": "The request failed because the output audio may be related to copyright restrictions.",
    })
    assert not _seedance_audio_copyright_failure({
        "id": "prediction-2",
        "error": "The input image may be related to copyright restrictions.",
    })


@pytest.mark.asyncio
async def test_seedance_clamps_short_authored_clip_to_provider_minimum(tmp_path: Path) -> None:
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)
    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    captured: list[dict] = []

    async def upload_many(_paths: list[Path]) -> list[str]:
        return ["data:image/jpeg;base64,abc"]

    async def predict(_model: str, payload: dict, **_kwargs):
        captured.append(payload)
        return {"id": "pred-1", "status": "succeeded", "output": "https://example.test/video.mp4"}

    async def download(_url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._replicate_predict = predict  # type: ignore[method-assign]
    handler.download_output = download  # type: ignore[method-assign]

    result = await handler.generate(VideoClipInput(
        frame_id="frame-short",
        dialogue_text="",
        motion_prompt="A clean animated turn.",
        frame_image_path=frame_path,
        reference_images=[],
        media_style="2d_animation",
        suggested_duration=3,
        output_dir=tmp_path,
    ))

    assert result.success is True
    assert captured[0]["duration"] == 4


@pytest.mark.asyncio
async def test_seedance_resubmits_terminal_capacity_failure(monkeypatch, tmp_path: Path) -> None:
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)
    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    submissions = 0

    async def upload_many(_paths: list[Path]) -> list[str]:
        return ["data:image/jpeg;base64,abc"]

    async def predict(_model: str, _payload: dict, **_kwargs):
        nonlocal submissions
        submissions += 1
        if submissions == 1:
            return {
                "id": "pred-capacity",
                "status": "failed",
                "error": "Service is currently unavailable due to high demand. (E003)",
            }
        return {"id": "pred-ok", "status": "succeeded", "output": "https://example.test/video.mp4"}

    async def poll(_prediction_id: str, **_kwargs):
        return {
            "id": "pred-capacity",
            "status": "failed",
            "error": "Service is currently unavailable due to high demand. (E003)",
        }

    async def download(_url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    async def no_wait(_delay: float) -> None:
        return None

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._replicate_predict = predict  # type: ignore[method-assign]
    handler._poll_prediction = poll  # type: ignore[method-assign]
    handler.download_output = download  # type: ignore[method-assign]
    monkeypatch.setattr("pipeline.handlers.video_clip.asyncio.sleep", no_wait)

    result = await handler.generate(VideoClipInput(
        frame_id="frame-capacity",
        dialogue_text="",
        motion_prompt="A clean animated turn.",
        frame_image_path=frame_path,
        reference_images=[],
        media_style="2d_animation",
        suggested_duration=4,
        output_dir=tmp_path,
    ))

    assert result.success is True
    assert submissions == 2


@pytest.mark.asyncio
async def test_seedance_recovers_generated_audio_copyright_failure(tmp_path: Path) -> None:
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)
    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    submitted: list[dict] = []

    async def upload_many(_paths: list[Path]) -> list[str]:
        return ["data:image/jpeg;base64,abc"]

    async def predict(_model: str, payload: dict, **_kwargs):
        submitted.append(dict(payload))
        if len(submitted) == 1:
            return {
                "id": "pred-audio-copyright",
                "status": "failed",
                "error": (
                    "The request failed because the output audio may be related "
                    "to copyright restrictions."
                ),
            }
        return {
            "id": "pred-visual-only",
            "status": "succeeded",
            "output": "https://example.test/video.mp4",
        }

    async def poll(_prediction_id: str, **_kwargs):
        return {
            "id": "pred-audio-copyright",
            "status": "failed",
            "error": (
                "The request failed because the output audio may be related "
                "to copyright restrictions."
            ),
        }

    async def download(_url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._replicate_predict = predict  # type: ignore[method-assign]
    handler._poll_prediction = poll  # type: ignore[method-assign]
    handler.download_output = download  # type: ignore[method-assign]

    result = await handler.generate(VideoClipInput(
        frame_id="frame-audio-copyright",
        dialogue_text="",
        motion_prompt="A clean animated reaction shot.",
        frame_image_path=frame_path,
        reference_images=[],
        media_style="2d_animation",
        suggested_duration=4,
        output_dir=tmp_path,
    ))

    assert result.success is True
    assert [request["generate_audio"] for request in submitted] == [True, False]
