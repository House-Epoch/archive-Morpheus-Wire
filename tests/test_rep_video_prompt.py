import asyncio
import json

from pipeline.graph.prompt_assembler import refiner as frame_prompt_refiner
from pipeline.graph.prompt_assembler.refiner import refine_rep_video_prompt
from pipeline.graph.materializer import materialize_manifest
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph
from pipeline.video_prompt_projection import build_video_request_projection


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
