from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from typing import Any

from pipeline.handlers.models import VideoClipInput
from pipeline.handlers.video_clip import (
    XAI_VIDEO_PROMPT_MAX_CHARS,
    VideoClipHandler,
    _slim_motion_prompt,
    _split_xai_video_prompt,
    video_prompt_sheet_overflow,
)
from pipeline.video_clip_preset import (
    VIDEO_CLIP_MECHANICAL_PREFIX,
    lead_with_video_clip_prefix,
)


def test_clip_preset_forbids_on_screen_text_and_survives_provider_truncation() -> None:
    """The no-text contract has to reach the provider as *text*, always.

    Two ways this silently stops working. The graph-v4 assembler's
    "NEGATIVE CONSTRAINTS" clause is stripped out of the prompt by
    ``_slim_motion_prompt`` and rendered onto prompt_sheet_video.png, so it
    often never reaches xAI as words at all. And a clip prompt over 4,096
    characters is split, with the tail moved to an overflow image. A rule
    living anywhere but the front of the prefix can end up in either bucket.

    Live evidence this matters: the Sinatra film's opening frame shipped with
    ``orb_000`` and a garbled location filename painted across it, inherited
    from labels burned into the location reference crops.
    """
    preset = VIDEO_CLIP_MECHANICAL_PREFIX.lower()
    for banned in ("timestamp", "label", "caption", "subtitle", "watermark"):
        assert banned in preset, f"preset no longer forbids {banned}"
    # The observed defect is inheritance from a labelled reference, not the
    # model inventing a caption unprompted.
    assert "never reproduce them" in preset

    # Budget: the prefix is boilerplate on every single clip request, and
    # every character it takes is a character of authored motion or dialogue
    # pushed onto an image the model reads less reliably.
    assert len(VIDEO_CLIP_MECHANICAL_PREFIX) < XAI_VIDEO_PROMPT_MAX_CHARS // 4

    # Overflow the contract and confirm the rule stays in the provider text.
    body = "Authored motion. " * 400
    full = lead_with_video_clip_prefix(body)
    assert len(full) > XAI_VIDEO_PROMPT_MAX_CHARS
    provider_prompt, overflow_prompt = _split_xai_video_prompt(full)
    assert overflow_prompt, "fixture must actually overflow to be meaningful"
    assert provider_prompt.startswith(VIDEO_CLIP_MECHANICAL_PREFIX)
    assert "timestamp" in provider_prompt.lower()
    assert "timestamp" not in overflow_prompt.lower()


def _capture_xai_calls(handler: VideoClipHandler, sink: list[dict]):
    """Stub the one API this lane calls, recording the request body.

    All video goes through xAI's reference-to-video endpoint, so the request
    these tests inspect is the native payload — `reference_images` as
    `[{"url": ...}]`, not Replicate's flat list of URIs.
    """

    async def xai_video_generate(**kwargs: Any) -> tuple[dict, dict]:
        payload = VideoClipHandler.xai_video_payload(
            model=kwargs["model"],
            prompt=kwargs["prompt"],
            reference_uris=kwargs["reference_uris"],
            duration=kwargs["duration"],
        )
        sink.append(payload)
        return payload, {
            "request_id": "req_1",
            "status": "done",
            "video": {"url": "https://example/video.mp4", "duration": kwargs["duration"]},
        }

    handler._xai_video_generate = xai_video_generate  # type: ignore[method-assign]


def test_video_prompt_sheet_overflow_is_exact_complement_of_slimming() -> None:
    prompt = (
        "Lead intent line.\n\n"
        'DIALOGUE:\n- Danny: "hold position."\n\n'
        "CAMERA:\nSlow push toward the window.\n\n"
        "MOTION:\n- Danny turns to the door.\n\n"
        "NEGATIVE CONSTRAINTS:\nNo subtitles or watermarks."
    )

    overflow = video_prompt_sheet_overflow(prompt)
    slim = _slim_motion_prompt(prompt)

    assert overflow == (
        "CAMERA:\nSlow push toward the window.\n\n"
        "NEGATIVE CONSTRAINTS:\nNo subtitles or watermarks."
    )
    # Every section the handler slims out of the text prompt survives on the
    # sheet; sections the text prompt keeps stay off it.
    assert "CAMERA:" not in slim and "NEGATIVE CONSTRAINTS:" not in slim
    assert "DIALOGUE:" in slim and "MOTION:" in slim
    assert "DIALOGUE:" not in overflow and "MOTION:" not in overflow


def test_video_prompt_sheet_overflow_empty_when_nothing_overflows() -> None:
    assert video_prompt_sheet_overflow("") == ""
    assert video_prompt_sheet_overflow("Plain motion intent with no sections.") == ""
    assert video_prompt_sheet_overflow('DIALOGUE:\n- "line."\n\nMOTION:\n- move.') == ""


@pytest.mark.asyncio
async def test_video_clip_handler_quotes_dialogue_in_the_video_prompt(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)

    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]
    _capture_xai_calls(handler, pred_inputs)

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="Danny: We wait here.",
            motion_prompt="Camera holds steady.",
            frame_image_path=frame_path,
            reference_images=[],
            suggested_duration=1,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert pred_inputs
    assert pred_inputs[0]["prompt"].startswith(VIDEO_CLIP_MECHANICAL_PREFIX)
    assert f'\n\nDanny: "We wait here."' in pred_inputs[0]["prompt"]
    assert pred_inputs[0]["prompt"].count(VIDEO_CLIP_MECHANICAL_PREFIX) == 1
    assert "\n\nCamera holds steady." in pred_inputs[0]["prompt"]
    assert pred_inputs[0]["duration"] == 1

    # One call, one audit entry: there is no second provider to fall through
    # to, so a clip that renders was rendered by exactly this request.
    audit_log = tmp_path / "logs" / "video_api_inputs" / "video_api_inputs.jsonl"
    entries = [
        json.loads(line)
        for line in audit_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [entry["event"] for entry in entries] == ["xai_r2v_request_input"]
    assert entries[0]["payload"]["provider"] == "xai"
    assert entries[0]["payload"]["endpoint"].endswith("/videos/generations")

    audit_entry = entries[-1]
    assert audit_entry["payload"]["input"]["prompt"] == pred_inputs[0]["prompt"]
    assert audit_entry["payload"]["input"]["reference_images"][0]["url"]["kind"] == "data_uri"
    assert result.model_used == "grok-imagine-video-1.5"
    assert result.resolution == "480p"


@pytest.mark.asyncio
async def test_video_clip_handler_sends_2k_prompt_overflow_png_last(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)

    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    uploaded_paths: list[Path] = []
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        uploaded_paths.extend(paths)
        with Image.open(paths[-1]) as overflow_image:
            assert paths[-1].name == "prompt.png"
            assert overflow_image.size == (2048, 2048)
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]
    _capture_xai_calls(handler, pred_inputs)

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="",
            motion_prompt="Motion: " + ("precise instruction " * 400),
            frame_image_path=frame_path,
            reference_images=[],
            suggested_duration=1,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert uploaded_paths[-1].name == "prompt.png"
    assert len(pred_inputs[0]["prompt"]) <= 4096
    assert pred_inputs[0]["reference_images"][-1]["url"].endswith(
        "70726f6d70742e706e67"
    )


@pytest.mark.asyncio
async def test_video_clip_handler_drops_duplicate_dialogue_sections_when_prefixing_dialogue(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)

    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]
    _capture_xai_calls(handler, pred_inputs)

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="Danny: first short chunk.",
            motion_prompt=(
                "Generate a cinematic motion clip with native audio.\n\n"
                "DIALOGUE:\n"
                "- Native spoken dialogue is required.\n"
                "- Danny: \"first short chunk plus the entire remaining line\"\n\n"
                "MOTION:\n"
                "- Camera holds steady."
            ),
            prompt_sheet_video_text=(
                "DIALOGUE AUDIT:\n"
                "f_001: speaker_id Danny; \"first short chunk plus the entire remaining line\"\n\n"
                "REFERENCE FRAME USE:\n"
                "Use the frame."
            ),
            frame_image_path=frame_path,
            reference_images=[],
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    prompt = pred_inputs[0]["prompt"]
    assert prompt.startswith(VIDEO_CLIP_MECHANICAL_PREFIX)
    assert f'\n\nDanny: "first short chunk."' in prompt
    assert "DIALOGUE:" not in prompt
    assert "entire remaining line" not in prompt
    assert "MOTION:\n- Camera holds steady." in prompt

    audit_log = tmp_path / "logs" / "video_api_inputs" / "video_api_inputs.jsonl"
    audit_entry = json.loads(audit_log.read_text(encoding="utf-8").splitlines()[-1])
    assert "DIALOGUE AUDIT:" not in audit_entry["payload"]["request_components"]["prompt_sheet_video_text"]
    assert "DIALOGUE AUDIT:" in audit_entry["payload"]["request_components"]["original_prompt_sheet_video_text"]


@pytest.mark.asyncio
async def test_video_clip_handler_keeps_cast_prop_and_location_identity_refs(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)
    ref_paths = [
        tmp_path / "cast" / "variants" / "cast_nova_alert.png",
        tmp_path / "props" / "variants" / "prop_signal_pager_lit.png",
        tmp_path / "locations" / "primary" / "loc_rooftop_antenna_bay.png",
        tmp_path / "cast" / "composites" / "cast_nova_ref.png",
    ]
    for index, path in enumerate(ref_paths):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), color=(20 + index, 30, 40)).save(path)

    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    normalized_sources: list[str] = []
    uploaded_paths: list[Path] = []
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        uploaded_paths.extend(paths)
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    def normalize_ref(source: Path, output_dir: Path, frame_id: str, slot: str) -> Path:
        normalized_sources.append(source.relative_to(tmp_path).as_posix())
        out = output_dir / "video" / "ref_packs" / frame_id / f"{slot}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 18), color=(50, 60, 70)).save(out)
        return out

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]
    handler._normalize_reference_to_16x9 = normalize_ref  # type: ignore[method-assign]
    _capture_xai_calls(handler, pred_inputs)

    result = await handler.generate(
        VideoClipInput(
            frame_id="f_001",
            dialogue_text="",
            motion_prompt="Camera holds steady.",
            frame_image_path=frame_path,
            reference_images=ref_paths,
            suggested_duration=1,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert len(uploaded_paths) == 5
    assert normalized_sources == [
        "cast/variants/cast_nova_alert.png",
        "props/variants/prop_signal_pager_lit.png",
        "locations/primary/loc_rooftop_antenna_bay.png",
        "cast/composites/cast_nova_ref.png",
    ]


@pytest.mark.asyncio
async def test_video_clip_handler_supports_storyatom_text_only_video(tmp_path: Path) -> None:
    handler = VideoClipHandler(replicate_token="rep-token", xai_key="xai-key")
    pred_inputs: list[dict] = []
    upload_called = False

    async def upload_many(paths: list[Path]) -> list[str]:
        nonlocal upload_called
        upload_called = True
        return []

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]
    _capture_xai_calls(handler, pred_inputs)

    result = await handler.generate(
        VideoClipInput(
            frame_id="clip_text_only",
            dialogue_text="",
            motion_prompt="A florist opens the shop in soft morning light.",
            frame_image_path=None,
            reference_images=[],
            authoritative_reference_plan=True,
            suggested_duration=4,
            output_dir=tmp_path,
        )
    )

    assert result.success is True
    assert upload_called is False
    assert pred_inputs == [{
        "model": "grok-imagine-video-1.5",
        "prompt": (
            f"{VIDEO_CLIP_MECHANICAL_PREFIX}\n\n"
            "A florist opens the shop in soft morning light."
        ),
        "duration": 4,
        "aspect_ratio": "16:9",
        "resolution": "480p",
    }]
