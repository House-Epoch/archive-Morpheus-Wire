"""Clips render on xAI's own reference-to-video API, not Replicate's proxy.

The lane was always reference-to-video; this is the same capability from the
vendor that owns it. What makes the migration safe rather than merely possible
is that the native contract fits the pack this handler already builds:

    docs.x.ai -> Model Capabilities -> Video -> Reference-to-Video (2026-08-05)
      POST /v1/videos/generations   {"model", "prompt", "reference_images":
                                     [{"url"}], "duration", "aspect_ratio",
                                     "resolution"}
      GET  /v1/videos/{request_id}  -> {"status": "done", "video": {"url"}}

      "A maximum of 7 reference images can be provided per request."
      "The maximum resolution for reference-to-video is 720p."
      "Reference-to-video cannot be combined with image-to-video or video
       editing. Only one mode can be active per request, determined by the
       parameters on the request."

Seven slots and 720p are exactly what this lane already asks Replicate for, so
the reference pack crosses unchanged and either API can answer it. That last
line is the one with teeth: mode is chosen by which parameters are present, so
sending an `image_url` beside the references would silently switch the request
to image-to-video and lock the first frame — which is precisely the behaviour
reference mode exists to avoid.

Billing moves with the route. The same model is a $0.05/sec `replicate` row and
a $0.080/sec native `xai` row, and the rate card is keyed by both halves, so the
provider is not cosmetic — see test_xai_native_video_pricing for the flat-rate
rules and tests/test_spend_ceiling_tracks_rate_card for the ceiling.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from pipeline.handlers.base import video_model_provider
from pipeline.handlers.models import MODEL_ROUTES, VideoClipInput
from pipeline.handlers.video_clip import (
    R2V_REFERENCE_IMAGE_LIMIT,
    XAI_VIDEO_PROMPT_MAX_CHARS,
    XAI_VIDEO_RESOLUTION,
    VideoClipHandler,
    XAIVideoError,
    _split_xai_video_prompt,
)
from pipeline.video_clip_preset import VIDEO_CLIP_MECHANICAL_PREFIX

NATIVE_MODEL = "grok-imagine-video-1.5"
REPLICATE_MODEL = "xai/grok-imagine-r2v"


# ---------------------------------------------------------------------------
# The route
# ---------------------------------------------------------------------------


def test_every_clip_renders_on_the_native_api_with_no_second_path() -> None:
    route = MODEL_ROUTES["video_clip"]
    assert route.primary == NATIVE_MODEL
    # No fallback, by direction: a second provider would mean clips silently
    # rendering on a different SKU at a different price. An outage has to fail
    # loudly instead.
    assert not route.fallback


def test_the_model_id_shape_is_what_selects_the_api() -> None:
    """`xai/...` names the model's vendor, not the API that bills it.

    Anything keying off the "xai" substring rather than the slug shape reads
    the Replicate SKU as native and prices it off the wrong rate-card row.
    """
    assert video_model_provider(NATIVE_MODEL) == "xai"
    assert video_model_provider(REPLICATE_MODEL) == "replicate"


def test_the_reference_limit_is_the_models_not_either_apis() -> None:
    # docs.x.ai: "A maximum of 7 reference images can be provided per
    # request." The same 7 the Replicate proxy takes, which is what lets one
    # pack serve both paths.
    assert R2V_REFERENCE_IMAGE_LIMIT == 7


def test_the_lane_renders_at_480p() -> None:
    """480p by direction, and it is both faster and cheaper.

    docs.x.ai lists three tiers -- 1080p / 720p / 480p, the last described as
    "Standard definition, faster processing (default)" -- and reference-to-
    video is capped at 720p, so 480p is well inside what the mode accepts.
    """
    assert XAI_VIDEO_RESOLUTION == "480p"
    assert XAI_VIDEO_RESOLUTION in {"480p", "720p"}, "reference-to-video caps at 720p"


def test_dropping_to_480p_is_the_cheapest_tier() -> None:
    """The lane's own resolution must be its cheapest reachable one.

    grok-imagine-video-1.5 tiers 480p $0.08 / 720p $0.14 / 1080p $0.25, so
    this is a 43% saving against the 720p the lane used to request.
    """
    from pipeline.handlers.base import _replicate_cost_shape

    at_lane, _ = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 6, "resolution": XAI_VIDEO_RESOLUTION}
    )
    at_720, _ = _replicate_cost_shape(NATIVE_MODEL, {"duration": 6, "resolution": "720p"})
    assert at_lane == pytest.approx(6.0)
    assert at_720 == pytest.approx(6.0 * 1.75)
    assert at_lane < at_720


# ---------------------------------------------------------------------------
# The request body
# ---------------------------------------------------------------------------


def _payload(**overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "model": NATIVE_MODEL,
        "prompt": "a clip",
        "reference_uris": ["https://example/a.jpg", "data:image/jpeg;base64,AAAA"],
        "duration": 6,
    }
    kwargs.update(overrides)
    return VideoClipHandler.xai_video_payload(**kwargs)


def test_reference_images_are_objects_not_bare_strings() -> None:
    """The SDK's `reference_image_urls=[...]` maps onto this REST shape."""
    payload = _payload()
    assert payload["reference_images"] == [
        {"url": "https://example/a.jpg"},
        {"url": "data:image/jpeg;base64,AAAA"},
    ]


def test_a_data_uri_is_a_valid_reference_and_needs_no_file_host() -> None:
    # docs.x.ai: each reference may be "a public HTTPS URL, a base64-encoded
    # data URI, or a file_id". `upload_to_replicate` yields the data-URI form,
    # which is why this lane uploads nothing anywhere to call xAI.
    payload = _payload(reference_uris=["data:image/jpeg;base64,ZZZZ"])
    assert payload["reference_images"] == [{"url": "data:image/jpeg;base64,ZZZZ"}]


def test_the_request_selects_reference_mode_and_only_reference_mode() -> None:
    """Mode is chosen by which parameters are present.

    An `image`/`image_url` beside the references would switch the request to
    image-to-video, which locks the first frame — the one behaviour reference
    mode exists to avoid.
    """
    payload = _payload()
    assert "image" not in payload
    assert "image_url" not in payload
    assert payload["reference_images"]


def test_the_request_carries_the_shape_the_lane_renders_at() -> None:
    payload = _payload(duration=8)
    assert payload["model"] == NATIVE_MODEL
    assert payload["duration"] == 8
    assert payload["resolution"] == "480p"
    assert payload["aspect_ratio"] == "16:9"


def test_the_request_enforces_xai_video_prompt_limit() -> None:
    prompt = "A" * 5000
    payload = _payload(prompt=prompt)

    assert len(payload["prompt"]) == 4096
    assert payload["prompt"].endswith("...")


def test_the_request_does_not_modify_valid_prompts() -> None:
    prompt = "Dialogue first, then a precise camera move."

    assert _payload(prompt=prompt)["prompt"] == prompt


def test_video_prompt_overflow_moves_losslessly_to_the_final_image() -> None:
    prompt = "start " + ("instruction " * 600)

    provider_prompt, overflow = _split_xai_video_prompt(prompt)

    assert len(provider_prompt) <= XAI_VIDEO_PROMPT_MAX_CHARS
    assert provider_prompt.endswith("final reference image prompt.png.")
    assert overflow
    head_limit = XAI_VIDEO_PROMPT_MAX_CHARS - len(
        "\n\nAdditional instructions continue in the final reference image prompt.png."
    )
    assert prompt[:head_limit].rstrip() in provider_prompt
    assert overflow == prompt[head_limit:].lstrip()


def test_video_prompt_overflow_enforces_utf8_byte_limit_without_loss() -> None:
    prompt = "Opening dialogue. " + ("é🎬" * 1400)

    provider_prompt, overflow = _split_xai_video_prompt(prompt)

    assert len(provider_prompt.encode("utf-8")) <= XAI_VIDEO_PROMPT_MAX_CHARS
    assert overflow
    assert "�" not in provider_prompt
    assert "�" not in overflow


# ---------------------------------------------------------------------------
# The response
# ---------------------------------------------------------------------------


def test_the_clip_url_is_read_from_the_video_object() -> None:
    assert (
        VideoClipHandler.xai_video_url({"status": "done", "video": {"url": "https://x/v.mp4"}})
        == "https://x/v.mp4"
    )


def test_a_completed_response_with_no_url_is_not_mistaken_for_a_clip() -> None:
    for body in ({}, {"status": "done"}, {"status": "done", "video": {}}, {"video": None}):
        assert VideoClipHandler.xai_video_url(body) == ""


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------


class _Response:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self) -> Any:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _Client:
    """Stands in for the handler's httpx client, one scripted body per GET."""

    def __init__(self, bodies: list[Any]) -> None:
        self._bodies = list(bodies)
        self.get_calls: list[str] = []
        self.post_calls: list[dict[str, Any]] = []

    async def get(self, url: str, **_kwargs: Any) -> _Response:
        self.get_calls.append(url)
        body = self._bodies.pop(0)
        if isinstance(body, Exception):
            raise body
        return _Response(body)

    async def post(self, url: str, **kwargs: Any) -> _Response:
        self.post_calls.append({"url": url, **kwargs})
        return _Response({"request_id": "req_1"})


def _handler(client: _Client) -> VideoClipHandler:
    handler = VideoClipHandler(replicate_token="rep", xai_key="xai-key")
    handler._client = client  # type: ignore[assignment]
    handler._owns_client = False
    return handler


@pytest.mark.asyncio
async def test_polling_keeps_going_until_done(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pipeline.handlers.video_clip.POLL_INITIAL_INTERVAL_S", 0)
    client = _Client([
        {"status": "pending"},
        {"status": "processing"},
        {"status": "done", "video": {"url": "https://x/v.mp4", "duration": 6}},
    ])
    completed = await _handler(client)._xai_video_poll("req_1", extra_headers={})

    assert completed["video"]["url"] == "https://x/v.mp4"
    assert len(client.get_calls) == 3
    assert client.get_calls[0].endswith("/videos/req_1")


@pytest.mark.asyncio
async def test_an_unknown_status_is_not_treated_as_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Abandoning a job xAI is still rendering loses a clip we are billed for."""
    monkeypatch.setattr("pipeline.handlers.video_clip.POLL_INITIAL_INTERVAL_S", 0)
    client = _Client([
        {"status": "queued"},
        {"status": "some-status-we-have-never-seen"},
        {"status": "done", "video": {"url": "https://x/v.mp4"}},
    ])
    completed = await _handler(client)._xai_video_poll("req_1", extra_headers={})
    assert completed["video"]["url"] == "https://x/v.mp4"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["failed", "expired", "cancelled"])
async def test_a_terminal_failure_status_stops_polling(
    status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("pipeline.handlers.video_clip.POLL_INITIAL_INTERVAL_S", 0)
    client = _Client([{"status": status, "error": "no clip"}])
    with pytest.raises(XAIVideoError, match=status):
        await _handler(client)._xai_video_poll("req_1", extra_headers={})
    assert len(client.get_calls) == 1


@pytest.mark.asyncio
async def test_one_transient_poll_failure_does_not_abandon_the_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A job abandoned mid-render keeps rendering, and keeps billing."""
    monkeypatch.setattr("pipeline.handlers.video_clip.POLL_INITIAL_INTERVAL_S", 0)
    client = _Client([
        RuntimeError("503 upstream"),
        {"status": "processing"},
        {"status": "done", "video": {"url": "https://x/v.mp4"}},
    ])
    completed = await _handler(client)._xai_video_poll("req_1", extra_headers={})
    assert completed["video"]["url"] == "https://x/v.mp4"


@pytest.mark.asyncio
async def test_sustained_poll_failure_eventually_gives_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pipeline.handlers.video_clip.POLL_INITIAL_INTERVAL_S", 0)
    client = _Client([RuntimeError("503 upstream")] * 12)
    with pytest.raises(XAIVideoError, match="consecutive"):
        await _handler(client)._xai_video_poll("req_1", extra_headers={})


@pytest.mark.asyncio
async def test_a_missing_key_declines_rather_than_calling_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    handler = VideoClipHandler(replicate_token="rep", xai_key="")
    with pytest.raises(XAIVideoError, match="XAI_API_KEY"):
        await handler._xai_video_generate(
            model=NATIVE_MODEL,
            prompt="a clip",
            reference_uris=["data:image/jpeg;base64,AAAA"],
            duration=5,
            extra_headers={},
        )


# ---------------------------------------------------------------------------
# End to end through generate()
# ---------------------------------------------------------------------------


def _frame(tmp_path: Path) -> Path:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)
    return frame_path


def _stub_transport(handler: VideoClipHandler, tmp_path: Path) -> None:
    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/jpeg;base64,{path.name.encode().hex()}" for path in paths]

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_a_clip_renders_through_the_native_api(tmp_path: Path) -> None:
    frame_path = _frame(tmp_path)
    handler = VideoClipHandler(replicate_token="rep", xai_key="xai-key")
    _stub_transport(handler, tmp_path)
    sent: list[dict[str, Any]] = []

    async def xai_video_generate(**kwargs: Any) -> tuple[dict, dict]:
        sent.append(kwargs)
        payload = VideoClipHandler.xai_video_payload(
            model=kwargs["model"],
            prompt=kwargs["prompt"],
            reference_uris=kwargs["reference_uris"],
            duration=kwargs["duration"],
        )
        return payload, {
            "request_id": "req_1",
            "status": "done",
            "video": {"url": "https://x/v.mp4", "duration": 4},
        }

    async def replicate_predict(*_a: Any, **_k: Any) -> dict:
        raise AssertionError("the native primary succeeded; Replicate must not be called")

    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]
    handler._replicate_predict = replicate_predict  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="Danny: We wait here.",
            motion_prompt="Camera holds steady.",
            frame_image_path=frame_path,
            reference_images=[],
            suggested_duration=5,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert result.model_used == NATIVE_MODEL
    assert result.video_path is not None and result.video_path.read_bytes() == b"video"
    assert sent and sent[0]["model"] == NATIVE_MODEL
    # The composed frame still leads the pack, exactly as on the old path.
    assert sent[0]["reference_uris"]
    assert sent[0]["prompt"].startswith(VIDEO_CLIP_MECHANICAL_PREFIX)
    assert 'DIALOGUE (spoken aloud on camera, exact words, in this order, lip-synced):\nDanny: "We wait here."' in sent[0]["prompt"]


@pytest.mark.asyncio
async def test_a_native_failure_never_reaches_for_replicate(tmp_path: Path) -> None:
    """The old proxy is not a safety net any more — it is not reachable.

    Silently rendering the same clip on a second SKU is exactly the drift this
    route removed: it bills a different rate-card row than the one the spend
    plan authorized against.
    """
    frame_path = _frame(tmp_path)
    handler = VideoClipHandler(replicate_token="rep", xai_key="xai-key")
    _stub_transport(handler, tmp_path)

    async def xai_video_generate(**_kwargs: Any) -> tuple[dict, dict]:
        raise XAIVideoError("xAI video request req_1 ended as 'failed': [internal_error] boom")

    async def replicate_predict(*_a: Any, **_k: Any) -> dict:
        raise AssertionError("all video must go through xAI; Replicate must not be called")

    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]
    handler._replicate_predict = replicate_predict  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="",
            motion_prompt="Camera holds steady.",
            frame_image_path=frame_path,
            reference_images=[],
            suggested_duration=5,
            output_dir=tmp_path,
        )
    )

    assert result.success is False
    assert result.model_used == NATIVE_MODEL
    # The provider's own error code survives to the caller rather than being
    # flattened into a bare "Video generation failed".
    assert "internal_error" in (result.error or "")


def test_the_documented_failure_object_is_flattened_not_stringified() -> None:
    """A failed poll returns {"error": {"code", "message"}}, not a string.

    `code` is the actionable half — invalid_argument means fix the request,
    service_unavailable means retry — so a bare str() of the dict would bury
    the one field worth reading.
    """
    from pipeline.handlers.video_clip import _xai_error_text

    text = _xai_error_text({
        "status": "failed",
        "error": {"code": "invalid_argument", "message": "Prompt cannot be empty."},
    })
    assert "invalid_argument" in text
    assert "Prompt cannot be empty." in text


def test_the_spend_plan_names_the_api_the_clip_call_actually_reaches() -> None:
    """plan-vs-actual reconciliation compares the recorded call to these two.

    They were a hardcoded ("replicate", "xai/grok-imagine-r2v") pair that
    could not follow the route, which is the same drift that had every comic
    page reconciled against a model it never called.
    """
    from pipeline.ensemble.spend import _model_provider, _stage_route_primary

    assert _stage_route_primary("clips") == NATIVE_MODEL
    assert _model_provider(_stage_route_primary("clips")) == "xai"


def test_the_clip_ceiling_follows_the_route_to_the_native_price() -> None:
    from pipeline.ensemble.spend import _WORST_CASE_CLIP_SECONDS, _clip_second_price, _price

    # $0.080/sec flat — no 720p scale, because the native row already carries
    # the full price (the Replicate row seeds a 480p base and bills 720p 1.4x).
    assert _clip_second_price() == pytest.approx(0.08)
    assert _price("clips") == pytest.approx(0.08 * _WORST_CASE_CLIP_SECONDS)


@pytest.mark.asyncio
async def test_a_completed_response_with_no_clip_is_a_failure_not_a_success(
    tmp_path: Path,
) -> None:
    frame_path = _frame(tmp_path)
    handler = VideoClipHandler(replicate_token="rep", xai_key="xai-key")
    _stub_transport(handler, tmp_path)

    async def xai_video_generate(**kwargs: Any) -> tuple[dict, dict]:
        return {"model": kwargs["model"]}, {"status": "done", "video": {}}

    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="",
            motion_prompt="Camera holds steady.",
            frame_image_path=frame_path,
            reference_images=[],
            suggested_duration=5,
            output_dir=tmp_path,
        )
    )

    assert result.success is False
    assert result.video_path is None
