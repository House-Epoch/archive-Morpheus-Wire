from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from pipeline.handlers.models import VideoClipInput
from pipeline.handlers.video_clip import VideoClipHandler


@pytest.mark.asyncio
async def test_video_clip_handler_quotes_dialogue_in_replicate_prompt(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)

    handler = VideoClipHandler(replicate_token="rep-token")
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def replicate_predict(model: str, pred_input: dict, *, extra_headers: dict | None = None) -> dict:
        pred_inputs.append(pred_input)
        return {"id": "pred_1", "status": "succeeded", "output": "https://example/video.mp4"}

    async def resolve_prediction(prediction: dict, *, extra_headers: dict | None = None) -> dict:
        return prediction

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._replicate_predict = replicate_predict  # type: ignore[method-assign]
    handler._resolve_prediction = resolve_prediction  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]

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
    assert pred_inputs[0]["prompt"].startswith('Danny: "We wait here."')
    assert "\n\nCamera holds steady." in pred_inputs[0]["prompt"]
    assert pred_inputs[0]["duration"] == 1

    audit_log = tmp_path / "logs" / "video_api_inputs" / "video_api_inputs.jsonl"
    audit_entry = json.loads(audit_log.read_text(encoding="utf-8").splitlines()[0])
    assert audit_entry["event"] == "replicate_r2v_prediction_input"
    assert audit_entry["payload"]["input"]["prompt"] == pred_inputs[0]["prompt"]
    assert audit_entry["payload"]["input"]["reference_images"][0]["kind"] == "data_uri"


@pytest.mark.asyncio
async def test_video_clip_handler_drops_duplicate_dialogue_sections_when_prefixing_dialogue(tmp_path: Path) -> None:
    frame_path = tmp_path / "frames" / "f_001.png"
    frame_path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 18), color=(10, 20, 30)).save(frame_path)

    handler = VideoClipHandler(replicate_token="rep-token")
    pred_inputs: list[dict] = []

    async def upload_many(paths: list[Path]) -> list[str]:
        return [f"data:image/png;base64,{path.name.encode().hex()}" for path in paths]

    async def replicate_predict(model: str, pred_input: dict, *, extra_headers: dict | None = None) -> dict:
        pred_inputs.append(pred_input)
        return {"id": "pred_1", "status": "succeeded", "output": "https://example/video.mp4"}

    async def resolve_prediction(prediction: dict, *, extra_headers: dict | None = None) -> dict:
        return prediction

    async def download_output(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return output_path

    handler.upload_many = upload_many  # type: ignore[method-assign]
    handler._replicate_predict = replicate_predict  # type: ignore[method-assign]
    handler._resolve_prediction = resolve_prediction  # type: ignore[method-assign]
    handler.download_output = download_output  # type: ignore[method-assign]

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
    assert prompt.startswith('Danny: "first short chunk."')
    assert "DIALOGUE:" not in prompt
    assert "entire remaining line" not in prompt
    assert "MOTION:\n- Camera holds steady." in prompt

    audit_log = tmp_path / "logs" / "video_api_inputs" / "video_api_inputs.jsonl"
    audit_entry = json.loads(audit_log.read_text(encoding="utf-8").splitlines()[-1])
    assert "DIALOGUE AUDIT:" not in audit_entry["payload"]["request_components"]["prompt_sheet_video_text"]
    assert "DIALOGUE AUDIT:" in audit_entry["payload"]["request_components"]["original_prompt_sheet_video_text"]
