from __future__ import annotations

import asyncio
from typing import Any

from pipeline.handlers import base
from pipeline.handlers.base import BaseHandler, _media_generation_metadata


class DummyHandler(BaseHandler):
    handler_name = "video_clip"

    async def generate(self, inp: Any) -> Any:
        return inp


def test_media_generation_metadata_counts_prompt_and_reference_payloads() -> None:
    metadata = _media_generation_metadata(
        handler_name="frame",
        request_kind="image",
        billing_input={
            "prompt": "Frame prompt",
            "image_input": ["data:image/png;base64,AAAA", "https://example.test/ref.png"],
        },
        extra={"output_asset_path": "frames/composed/f_001_gen.png"},
    )

    assert metadata["media_generation"] is True
    assert metadata["generation_kind"] == "image"
    assert metadata["request_prompt_chars"] == len("Frame prompt")
    assert metadata["reference_image_count"] == 2
    assert metadata["output_asset_path"] == "frames/composed/f_001_gen.png"


def test_track_replicate_cost_records_video_generation_metadata(monkeypatch) -> None:
    recorded: list[dict[str, Any]] = []

    class Tracker:
        async def record_flat_rate_call(self, **kwargs: Any) -> float:
            recorded.append(kwargs)
            return 0.25

    monkeypatch.setattr(base, "get_usage_tracker", lambda: Tracker())
    monkeypatch.setattr(base, "get_current_context", lambda: None)
    monkeypatch.setenv("SCREENWIRE_CURRENT_PROJECT_ID", "project-a")
    monkeypatch.setenv("SCREENWIRE_CURRENT_TEAM_ID", "team-a")
    monkeypatch.setenv("SCREENWIRE_CURRENT_USER_ID", "user-a")

    async def run() -> None:
        handler = DummyHandler(replicate_token="token")
        handler._track_replicate_cost(
            model="xai/grok-imagine-video",
            prediction={"id": "pred-a", "status": "succeeded"},
            extra_headers={"X-ScreenWire-Frame-Id": "f_001"},
            per_call_multiplier=5.0,
            request_kind="video",
            billing_input={
                "prompt": "Video prompt",
                "reference_images": ["data:image/jpeg;base64,AAAA"],
                "duration": 5,
                "resolution": "720p",
            },
            generation_metadata={"output_asset_path": "video/clips/f_001.mp4"},
        )
        await asyncio.sleep(0)

    asyncio.run(run())

    assert recorded
    row = recorded[0]
    assert row["provider"] == "replicate"
    assert row["project_id"] == "project-a"
    assert row["request_kind"] == "video"
    assert row["per_call_multiplier"] == 5.0
    metadata = row["metadata"]
    assert metadata["media_generation"] is True
    assert metadata["generation_kind"] == "video"
    assert metadata["prediction_id"] == "pred-a"
    assert metadata["frame_id"] == "f_001"
    assert metadata["request_prompt_chars"] == len("Video prompt")
    assert metadata["reference_image_count"] == 1
    assert metadata["duration_seconds"] == 5.0
    assert metadata["output_asset_path"] == "video/clips/f_001.mp4"
