from __future__ import annotations

import asyncio
from typing import Any

from core import cost_tracking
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
    """End-to-end check of the BaseHandler → CostTracker → tracker pipeline.

    Phase B.3 (PR #B3) consolidated attribution + scheduling into
    ``core.cost_tracking.CostTracker``. The handler's ``_track_replicate_cost``
    now composes provider-specific metadata and delegates to the tracker
    singleton — so this test injects a fake tracker via the testing hook
    rather than monkey-patching the handler module's name table.
    """
    recorded: list[dict[str, Any]] = []

    class Tracker:
        async def record_flat_rate_call(self, **kwargs: Any) -> float:
            recorded.append(kwargs)
            return 0.25

    cost_tracking.set_cost_tracker_for_testing(
        cost_tracking.CostTracker(tracker_factory=lambda: Tracker()),
    )
    try:
        monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "project-a")
        monkeypatch.setenv("MORPHEUSWIRE_CURRENT_TEAM_ID", "team-a")
        monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "user-a")
        # The handler still imports get_cost_tracker() at module load time,
        # so the testing hook must be in place before instantiation. We
        # repoint the handler's cached reference to honor the override.
        from pipeline.handlers import base as _base
        monkeypatch.setattr(_base, "_COST_TRACKER", cost_tracking.get_cost_tracker())

        async def run() -> None:
            handler = DummyHandler(replicate_token="token")
            handler._track_replicate_cost(
                model="xai/grok-imagine-video",
                prediction={"id": "pred-a", "status": "succeeded"},
                extra_headers={"X-MorpheusWire-Frame-Id": "f_001"},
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
    finally:
        cost_tracking.set_cost_tracker_for_testing(None)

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


def test_model_chain_does_not_repost_safety_flagged_payload_to_same_model() -> None:
    """W8: a safety flag is deterministic for an unchanged (model, input)
    pair — the chain must move to the NEXT model instead of re-POSTing the
    identical payload to the model that just flagged it."""
    calls: list[str] = []

    async def run() -> tuple[dict[str, Any], str]:
        handler = DummyHandler(replicate_token="token")

        async def predict(model: str, _pred_input: dict[str, Any], *, extra_headers: dict | None = None) -> dict[str, Any]:
            calls.append(model)
            if model == "google/nano-banana-2-lite":
                return {
                    "id": f"pred-{len(calls)}",
                    "status": "succeeded",
                    "output": ["https://example.test/blocked.png"],
                    "nsfw_content_detected": True,
                }
            return {
                "id": "pred-pro",
                "status": "succeeded",
                "output": ["https://example.test/out.png"],
            }

        async def resolve(prediction: dict[str, Any], *, extra_headers: dict | None = None) -> dict[str, Any]:
            return prediction

        handler._replicate_predict = predict  # type: ignore[method-assign]
        handler._resolve_prediction = resolve  # type: ignore[method-assign]
        handler._track_replicate_cost = lambda **_kwargs: None  # type: ignore[method-assign]
        return await handler._run_model_chain("frame", {"prompt": "p", "resolution": "1K"})

    prediction, model = asyncio.run(run())

    assert model == "google/nano-banana-pro"
    assert prediction["id"] == "pred-pro"
    assert calls == ["google/nano-banana-2-lite", "google/nano-banana-pro"]


def test_cast_image_chain_falls_back_after_safety_filter() -> None:
    calls: list[str] = []

    async def run() -> tuple[dict[str, Any], str]:
        handler = DummyHandler(replicate_token="token")

        async def predict(model: str, _pred_input: dict[str, Any], *, extra_headers: dict | None = None) -> dict[str, Any]:
            calls.append(model)
            if model == "google/nano-banana-2-lite":
                return {
                    "id": f"blocked-{len(calls)}",
                    "status": "failed",
                    "error": "Generated image was flagged by the upstream safety filter",
                }
            return {
                "id": "cast-rescue",
                "status": "succeeded",
                "output": ["https://example.test/cast.png"],
            }

        async def resolve(prediction: dict[str, Any], *, extra_headers: dict | None = None) -> dict[str, Any]:
            return prediction

        handler._replicate_predict = predict  # type: ignore[method-assign]
        handler._resolve_prediction = resolve  # type: ignore[method-assign]
        handler._track_replicate_cost = lambda **_kwargs: None  # type: ignore[method-assign]
        return await handler._run_model_chain("cast_image", {"prompt": "p", "aspect_ratio": "9:16"})

    prediction, model = asyncio.run(run())

    assert model == "google/nano-banana-pro"
    assert prediction["id"] == "cast-rescue"
    # W8: exactly one attempt on the flagging model before falling back —
    # identical re-POSTs were deterministic re-flags (3x billing).
    assert calls == [
        "google/nano-banana-2-lite",
        "google/nano-banana-pro",
    ]
