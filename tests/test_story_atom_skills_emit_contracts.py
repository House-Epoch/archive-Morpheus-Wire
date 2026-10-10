"""Tests for Story Atom skills emit contracts, Morpheus functions, and chat dynamic execution."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from core.local_project import LocalProject
from mcp.morpheus_mcp_server import MorpheusMCPServer
from pipeline.llm.project_tools import (
    READ_TOOLS,
    WRITE_TOOLS,
    _MUTATING_PROJECT_TOOLS,
    make_project_tool_executor,
)
from pipeline.media.composite_prompt import (
    compile_30s_composite_prompts,
    format_cast_prompt_label,
    build_blocking_shot,
)
from pipeline.media.audio_sync import (
    register_master_audio,
    auto_slice_timeline_audio,
    probe_audio_file,
)
from pipeline.media.clip_edit import (
    inspect_video_for_touchpoint,
    plan_edit_segment,
    edit_node_clip,
)


@pytest.fixture
def story_project(tmp_path: Path) -> LocalProject:
    proj_dir = tmp_path / "emit_contract_project"
    proj = LocalProject.initialize(target_dir=proj_dir, name="Emit Contract Test")
    
    # Author Story Atom style onboarding config with cast, location, prop
    onboarding = {
        "projectScope": "film",
        "visualReferences": [
            {
                "id": "cast_ren",
                "path": "source_files/cast_ren.png",
                "label": "Ren",
                "type": "cast",
                "characterLabel": "Ren",
                "nameTagApplied": True,
                "labeledPath": "source_files/cast_ren.tag-ren.png",
            },
            {
                "id": "loc_lighthouse",
                "path": "source_files/loc_lighthouse.png",
                "label": "Old Lighthouse",
                "type": "location",
            },
            {
                "id": "prop_lantern",
                "path": "source_files/prop_lantern.png",
                "label": "Brass Lantern",
                "type": "prop",
            },
        ],
        "sourceFiles": [
            "source_files/cast_ren.png",
            "source_files/loc_lighthouse.png",
            "source_files/prop_lantern.png",
        ],
    }
    proj.config_path.write_text(json.dumps(onboarding, indent=2), encoding="utf-8")
    
    # Create fake plate files
    src_dir = proj.root / "source_files"
    src_dir.mkdir(parents=True, exist_ok=True)
    for ref in onboarding["visualReferences"]:
        (proj.root / ref["path"]).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        if "labeledPath" in ref:
            (proj.root / ref["labeledPath"]).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
            
    return proj


def test_tool_declarations_include_new_story_skills() -> None:
    read_names = {t["name"] for t in READ_TOOLS}
    write_names = {t["name"] for t in WRITE_TOOLS}
    
    assert "compile_30s_composite" in read_names
    assert "audio_sync_timeline" in write_names
    assert "surgical_video_edit" in write_names
    assert "ingest_dropbox_reference" in write_names
    
    assert "audio_sync_timeline" in _MUTATING_PROJECT_TOOLS
    assert "surgical_video_edit" in _MUTATING_PROJECT_TOOLS
    assert "ingest_dropbox_reference" in _MUTATING_PROJECT_TOOLS


def test_cast_emit_contract_and_prompt_formatting() -> None:
    # Story Atom cast_agent emits cast name and base identity description
    cast_name = "Elena Vance"
    label_suffix = format_cast_prompt_label(cast_name)
    assert "Elena Vance" in label_suffix
    assert "written in apostrophes, 'Elena Vance'" in label_suffix
    assert "top right corner" in label_suffix
    assert "white background label" in label_suffix


def test_blocking_shot_contract() -> None:
    shot = build_blocking_shot(
        scene_summary="Elena inspects the broken console",
        characters=[{"name": "Elena", "cid": "cast_elena"}],
        location="Control Room",
        props=["Plasma Torch"],
        aspect_ratio="16:9",
    )
    assert shot["kind"] == "storyboard_blocking"
    assert "Elena" in shot["prompt"]
    assert "Control Room" in shot["prompt"]
    assert "Plasma Torch" in shot["prompt"]
    assert shot["aspect_ratio"] == "16:9"


from media.ffmpeg_runner import run_ffmpeg


def _make_test_audio(path: Path, duration_sec: int = 5) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg([
        "-y",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration_sec}",
        "-c:a", "pcm_s16le",
        str(path),
    ])
    return path


def _make_test_mp4(path: Path, duration_sec: int = 5) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg([
        "-y",
        "-f", "lavfi",
        "-i", f"testsrc=duration={duration_sec}:size=320x240:rate=24",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration_sec}",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-c:a", "aac",
        str(path),
    ])
    return path


@pytest.mark.asyncio
async def test_mcp_audio_sync_timeline(story_project: LocalProject, tmp_path: Path) -> None:
    server = MorpheusMCPServer()
    audio_file = _make_test_audio(tmp_path / "theme.wav", duration_sec=10)
    
    res = await server._tool_audio_sync_timeline({
        "project_path_or_id": str(story_project.root),
        "audio_file_path": str(audio_file),
        "bpm": 120.0,
        "target_chunk_sec": 30.0,
    })
    
    assert res.get("status") == "synchronized"
    assert res.get("slices_count", 0) >= 1
    assert res["track"]["track_id"] == "A1"


@pytest.mark.asyncio
async def test_mcp_compile_30s_composite(story_project: LocalProject) -> None:
    server = MorpheusMCPServer()
    
    res = await server._tool_compile_30s_composite({
        "project_path_or_id": str(story_project.root),
        "target_block_sec": 30.0,
    })
    
    assert res.get("status") == "compiled"
    assert res.get("blocks_count", 0) >= 1
    blocks = res["blocks"]
    first = blocks[0]
    assert "block_id" in first
    assert "model" in first
    assert first["model"] == "seedance_2_5"
    assert "composite_prompt" in first
    assert "[00:00-" in first["composite_prompt"]


@pytest.mark.asyncio
async def test_mcp_surgical_video_edit(story_project: LocalProject, tmp_path: Path) -> None:
    server = MorpheusMCPServer()
    in_video = _make_test_mp4(tmp_path / "clip.mp4", duration_sec=6)
    out_video = tmp_path / "clip_edited.mp4"
    
    res = await server._tool_surgical_video_edit({
        "project_path_or_id": str(story_project.root),
        "video_path": str(in_video),
        "output_path": str(out_video),
        "edit_instruction": "Swap character to Commander Vane with leather jacket",
        "start_sec": 1.0,
        "end_sec": 3.0,
        "dry_run": True,
    })
    
    assert res.get("status") in {"edited", "planned"}
    result = res["result"]
    assert result["touchpoint"]["start_sec"] == 1.0
    assert result["cost_reduction_percent"] >= 40.0


def test_project_tool_executor_dispatches_skills(story_project: LocalProject, tmp_path: Path) -> None:
    executor = make_project_tool_executor(
        project_root=story_project.root,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    
    # 1. compile_30s_composite
    comp_res_str = executor("compile_30s_composite", json.dumps({"target_block_sec": 30.0}))
    comp_res = json.loads(comp_res_str)
    assert comp_res.get("status") == "compiled"
    assert comp_res.get("blocks_count", 0) >= 1
    
    # 2. audio_sync_timeline
    audio_file = _make_test_audio(tmp_path / "score.wav", duration_sec=10)
    audio_res_str = executor("audio_sync_timeline", json.dumps({
        "audio_file_path": str(audio_file),
        "bpm": 120.0,
        "target_chunk_sec": 30.0,
    }))
    audio_res = json.loads(audio_res_str)
    assert audio_res.get("status") == "synchronized"
    assert audio_res["track"]["track_id"] == "A1"
    
    # 3. surgical_video_edit (dry_run)
    dummy_video = _make_test_mp4(tmp_path / "shot.mp4", duration_sec=6)
    out_video = tmp_path / "shot_out.mp4"
    edit_res_str = executor("surgical_video_edit", json.dumps({
        "video_path": str(dummy_video),
        "output_path": str(out_video),
        "edit_instruction": "Elena wears silver spacesuit",
        "start_sec": 1.0,
        "end_sec": 2.5,
        "dry_run": True,
    }))
    edit_res = json.loads(edit_res_str)
    assert edit_res.get("status") in {"edited", "planned"}
    assert edit_res["result"]["cost_reduction_percent"] >= 40.0

