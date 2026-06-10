import asyncio
import json

from pipeline.graph.prompt_assembler import refiner as frame_prompt_refiner
from pipeline.graph.prompt_assembler.refiner import (
    _parse_rep_video_response,
    refine_rep_video_prompt,
)
from pipeline.graph.materializer import materialize_manifest
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph
from pipeline.video_prompt_projection import build_video_request_projection


def test_parse_rep_video_response_extracts_duration():
    prompt_text = "A cinematic motion prompt describing the frame action.\n///DURATION: 7"
    text, duration = _parse_rep_video_response(prompt_text)
    assert duration == 7
    assert "///DURATION" not in text
    assert text == "A cinematic motion prompt describing the frame action."


def test_parse_rep_video_response_defaults_to_5_without_tag():
    prompt_text = "A cinematic motion prompt without any duration tag."
    text, duration = _parse_rep_video_response(prompt_text)
    assert duration == 5
    assert text == prompt_text


def test_parse_rep_video_response_clamps_duration_range():
    text_low, dur_low = _parse_rep_video_response("prompt text\n///DURATION: 0")
    assert dur_low == 1

    text_high, dur_high = _parse_rep_video_response("prompt text\n///DURATION: 15")
    assert dur_high == 10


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


def test_video_projection_uses_spoken_dialogue_without_delivery_metadata():
    payload = build_video_request_projection({
        "frame_id": "f_016",
        "prompt": (
            "DIALOGUE:\n"
            "- Madame Chou: \"A woman's words must be chosen, not many.\" | delivery low and exact\n\n"
            "CAMERA:\nHold the desk angle."
        ),
        "dialogue_present": True,
        "dialogue_line": "A woman's words must be chosen, not many.",
        "video_prompt_node": {
            "dialogue_text": "Madame Chou: \"A woman's words must be chosen, not many.\" | delivery: low and exact",
            "dialogue_turns": [
                {
                    "speaker_tag": "Madame Chou",
                    "text": "A woman's words must be chosen, not many.",
                    "tone_delivery": "low and exact",
                }
            ],
        },
        "duration": 6,
    })

    assert payload["dialogue_text"] == 'Madame Chou: "A woman\'s words must be chosen, not many."'
    assert "delivery" not in payload["dialogue_text"]
    assert "delivery low and exact" not in payload["motion_prompt"]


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


def test_materialize_manifest_projects_rep_video_prompt_over_existing_empty_runtime_field(tmp_path):
    graph = build_live_smoke_graph(tmp_path)
    graph.frames["f_002"].rep_video_prompt = (
        "REP prompt for Nova preserving the current frame image, exact dialogue, "
        "tone delivery, rooftop SFX, and adjacent-frame continuity."
    )

    manifest_path = tmp_path / "project_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["frames"] = [
        {
            "frameId": "f_002",
            "repVideoPrompt": "",
            "runtimeOnly": "preserve-me",
        }
    ]
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    materialize_manifest(graph, manifest_path)

    rematerialized = json.loads(manifest_path.read_text(encoding="utf-8"))
    frame = next(item for item in rematerialized["frames"] if item["frameId"] == "f_002")
    assert frame["repVideoPrompt"].startswith("REP prompt for Nova")
    assert frame["runtimeOnly"] == "preserve-me"


def test_video_projection_keeps_sfx_bullets_with_quotes():
    """O19 regression: `- SFX: metal "clang"` is sound design, not dialogue."""
    payload = build_video_request_projection({
        "frame_id": "f_020",
        "prompt": (
            "AUDIO:\n"
            "- SFX: metal \"clang\" as the gate slams\n"
            "- cast_mei: \"We have to go.\"\n"
            "- ambient rain on the awning\n\n"
            "CAMERA:\nHold the alley angle."
        ),
        "dialogue_present": True,
        "dialogue_line": "We have to go.",
        "duration": 5,
    })

    assert 'SFX: metal "clang" as the gate slams' in payload["motion_prompt"]
    assert "ambient rain on the awning" in payload["motion_prompt"]
    # The true dialogue bullet (speaker-colon-quote) is stripped.
    assert '"We have to go."' not in payload["motion_prompt"]


def test_video_projection_emits_real_scene_id_without_beat_shadowing():
    payload = build_video_request_projection({
        "frame_id": "f_021",
        "beat_id": "beat_07",
        "scene_id": "scene_03",
        "prompt": "Hold the frame.",
        "duration": 4,
    })

    assert payload["beat_id"] == "beat_07"
    assert payload["scene_id"] == "scene_03"


def test_video_projection_scene_and_beat_fallbacks_for_old_payloads():
    payload = build_video_request_projection({
        "frame_id": "f_022",
        "scene_id": "scene_05",
        "prompt": "Hold the frame.",
        "duration": 4,
    })

    assert payload["beat_id"] == "scene_05"
    assert payload["scene_id"] == "scene_05"
