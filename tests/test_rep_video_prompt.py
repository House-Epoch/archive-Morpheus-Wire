import asyncio

from graph import frame_prompt_refiner
from graph.frame_prompt_refiner import refine_rep_video_prompt
from video_prompt_projection import build_video_request_projection


def test_video_projection_prefers_rep_video_prompt():
    payload = build_video_request_projection({
        "frame_id": "f_001",
        "prompt": "GRAPH PROMPT:\nMove from the old deterministic prompt.",
        "rep_video_prompt": "Mei holds still in the current frame while rain taps softly outside.",
        "dialogue_line": "",
        "duration": 5,
    })

    assert payload["prompt_source"] == "rep_video_prompt"
    assert payload["motion_prompt"] == "Mei holds still in the current frame while rain taps softly outside."


def test_rep_video_prompt_skip_missing_image(tmp_path, monkeypatch):
    monkeypatch.setattr(frame_prompt_refiner, "XAI_API_KEY", "")
    result = asyncio.run(refine_rep_video_prompt(
        {
            "frame_id": "f_001",
            "input_image_path": "frames/composed/f_001.png",
            "prompt": "Generate a cinematic motion clip.",
        },
        tmp_path,
    ))

    assert result["refined_by"] == "skipped:no_image"
    assert result["rep_video_prompt_status"] == "skipped:no_image"
    assert "rep_video_prompt" not in result


def test_rep_video_prompt_skip_missing_api_key_with_image(tmp_path, monkeypatch):
    monkeypatch.setattr(frame_prompt_refiner, "XAI_API_KEY", "")
    image_path = tmp_path / "frames" / "composed" / "f_001.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"not a real png but enough for the preflight path check")

    result = asyncio.run(refine_rep_video_prompt(
        {
            "frame_id": "f_001",
            "input_image_path": "frames/composed/f_001.png",
            "prompt": "Generate a cinematic motion clip.",
        },
        tmp_path,
    ))

    assert result["refined_by"] == "skipped:no_api_key"
    assert result["rep_video_prompt_status"] == "skipped:no_api_key"
