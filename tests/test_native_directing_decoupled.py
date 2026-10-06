"""Tests for Morpheus Wire Native Frame & Video Directing (Decoupled from Story Atom past Wave 3.5)."""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
import pytest

from pipeline.directing.story_context import (
    StoryContext,
    extract_story_context,
    load_story_context,
    update_reference_paths,
)
from pipeline.directing.visual_inspector import (
    FrameInspectionResult,
    VideoInspectionResult,
    VisualInspector,
)
from pipeline.directing.native_frame_director import (
    FrameDirectingReport,
    NativeFrameDirector,
)
from pipeline.directing.native_video_director import (
    NativeVideoDirector,
    VideoDirectingReport,
)
from pipeline.local_runner import LocalPipelineRunner


@pytest.fixture
def sample_project_dir() -> Path:
    """Fixture pointing to the verified local test project in scratch."""
    p = Path("scratch/test_local_proj").resolve()
    assert p.is_dir(), f"scratch/test_local_proj not found at {p}"
    return p


def test_story_context_extraction(sample_project_dir: Path):
    """Verify that Wave 3.5 story graph extracts clean context without Story Atom waves 4+."""
    ctx = extract_story_context(sample_project_dir)

    assert isinstance(ctx, StoryContext)
    assert ctx.name == "Test Cyberpunk"
    assert len(ctx.cast) >= 2
    assert "cast_kaien" in ctx.cast
    assert "cast_vera" in ctx.cast
    assert len(ctx.locations) >= 2
    assert "loc_neo_tokyo_alley" in ctx.locations
    assert len(ctx.props) >= 1
    assert "prop_handheld_terminal" in ctx.props
    assert len(ctx.events) == 15

    # Check event structure
    first_event = ctx.events[0]
    assert first_event["cid"] == "chr_0001"
    assert first_event["seq"] == 1
    assert "rain lashes" in first_event["line"]
    assert "loc_neo_tokyo_alley" in first_event["participants"]

    # Verify reference resolution to real assets
    kaien_ref = ctx.cast["cast_kaien"]["reference_image"]
    assert kaien_ref is not None
    assert (sample_project_dir / kaien_ref).is_file()

    alley_ref = ctx.locations["loc_neo_tokyo_alley"]["reference_image"]
    assert alley_ref is not None
    assert (sample_project_dir / alley_ref).is_file()

    prop_ref = ctx.props["prop_handheld_terminal"]["reference_image"]
    assert prop_ref is not None
    assert (sample_project_dir / prop_ref).is_file()

    # Verify cached file is written
    cache_file = sample_project_dir / "story_context.json"
    assert cache_file.is_file()
    loaded = load_story_context(sample_project_dir)
    assert len(loaded.events) == 15


def test_visual_inspector_frame_and_video(sample_project_dir: Path):
    """Verify visual inspection extracts continuity guidance and logs to JSON."""
    inspector = VisualInspector(sample_project_dir)
    frame_still = next((sample_project_dir / "frames" / "composed").glob("*.png"))
    assert frame_still.is_file()

    # Frame inspection
    frame_res = inspector.inspect_frame_still(
        cid="test_inspection_01",
        image_path=frame_still,
        context={
            "line": "rain lashes neon-lit pavement of the alley",
            "location_name": "the neon alleyway",
            "cast_names": ["Kaien", "Vera"],
        },
    )
    assert isinstance(frame_res, FrameInspectionResult)
    assert frame_res.cid == "test_inspection_01"
    assert len(frame_res.observation) > 10
    assert len(frame_res.continuity_guidance) > 10

    # Video inspection
    video_clip = next((sample_project_dir / "video" / "clips").glob("*.mp4"))
    assert video_clip.is_file()
    video_res = inspector.inspect_video_clip(
        cid="test_video_inspection_01",
        video_path=video_clip,
        context={"line": "Kaien steps out of the shadow", "motion_prompt": "Slow dolly push-in"},
    )
    assert isinstance(video_res, VideoInspectionResult)
    assert video_res.cid == "test_video_inspection_01"
    assert len(video_res.observation) > 10

    # Verify inspection JSON logs
    f_log = sample_project_dir / "frames" / "inspections.json"
    v_log = sample_project_dir / "video" / "inspections.json"
    assert f_log.is_file()
    assert v_log.is_file()


@pytest.mark.asyncio
async def test_native_frame_director_inspection_loop(sample_project_dir: Path):
    """Verify that NativeFrameDirector selects ingredients and feeds inspection memory to the next still."""
    prompts_received: List[str] = []
    refs_received: List[List[Path]] = []

    class MockFrameHandler:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def generate(self, frame_input):
            prompts_received.append(frame_input.prompt)
            refs_received.append(frame_input.reference_images)
            # Create a dummy image
            out_img = sample_project_dir / "frames" / "composed" / f"{frame_input.frame_id}.png"
            if not out_img.is_file():
                out_img.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR...")
            from types import SimpleNamespace
            return SimpleNamespace(success=True, image_path=out_img)

    director = NativeFrameDirector(sample_project_dir, handler=MockFrameHandler())
    context = load_story_context(sample_project_dir)

    # Test prompt synthesis for event 1 (initial)
    prompt1 = director._synthesize_frame_prompt(context.events[0], context, prior_inspection=None)
    assert "Scene event: rain lashes neon-lit pavement of the alley." in prompt1
    assert "the neon alleyway" in prompt1

    # Test prompt synthesis for event 2 with prior inspection memory
    mock_inspection = FrameInspectionResult(
        cid="chr_0001",
        image_path="frames/composed/chr_0001.png",
        observation="Wide eye-level shot with cyan rim light from upper left, rain falling diagonally, wet asphalt reflections.",
        continuity_guidance="Cyan rim light from upper left, wet asphalt reflections, dark shadows on right wall.",
    )
    prompt2 = director._synthesize_frame_prompt(context.events[1], context, prior_inspection=mock_inspection)

    assert "Scene event: Kaien steps out of the shadow into the rain." in prompt2
    assert "Visual continuity with preceding still: Cyan rim light from upper left" in prompt2
    assert "Maintain consistent lighting key" in prompt2

    # Verify ingredient selection for event 3 (Vera + Kaien + alley + terminal)
    event3 = context.events[2]
    ingredients = director._select_ingredients(event3, context)
    assert len(ingredients) >= 3
    ingredient_names = [p.name for p in ingredients]
    assert any("kaien" in name for name in ingredient_names)
    assert any("vera" in name for name in ingredient_names)
    assert any("alley" in name for name in ingredient_names)


@pytest.mark.asyncio
async def test_native_video_director_motion_loop(sample_project_dir: Path):
    """Verify that NativeVideoDirector conditions on frame stills and feeds motion continuity memory."""
    motion_prompts_received: List[str] = []

    class MockVideoHandler:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def generate(self, clip_input):
            motion_prompts_received.append(clip_input.motion_prompt)
            from types import SimpleNamespace
            out_clip = sample_project_dir / "video" / "clips" / f"{clip_input.frame_id}.mp4"
            return SimpleNamespace(success=True, video_path=out_clip)

    director = NativeVideoDirector(sample_project_dir, handler=MockVideoHandler())
    context = load_story_context(sample_project_dir)

    # Event 1 motion prompt (initial)
    m_prompt1 = director._synthesize_motion_prompt(context.events[0], context, prior_inspection=None)
    assert "Cinematic camera:" in m_prompt1
    assert "Subject movement: rain lashes neon-lit pavement of the alley." in m_prompt1

    # Event 2 motion prompt with prior video inspection memory
    mock_video_inspection = VideoInspectionResult(
        cid="chr_0001",
        video_path="video/clips/chr_0001.mp4",
        observation="Camera slowly drifted forward at chest-height into the rain; puddles reflecting neon.",
        continuity_guidance="Camera momentum drifting forward at chest-height; maintain walking velocity.",
    )
    m_prompt2 = director._synthesize_motion_prompt(context.events[1], context, prior_inspection=mock_video_inspection)
    assert "Motion continuity from previous shot: Camera momentum drifting forward at chest-height" in m_prompt2
    assert "Ensure smooth visual pacing" in m_prompt2


def test_local_runner_decoupled_stages(sample_project_dir: Path):
    """Verify that LocalPipelineRunner bypasses Story Atom waves 4-11 and runs native directing."""
    runner = LocalPipelineRunner(sample_project_dir)

    # Stage 3 (Scenes) and Stage 4 (Shots) are bypassed
    r_scenes = runner.run_stage_scenes()
    assert r_scenes["ok"] is True
    assert r_scenes["bypassed"] is True

    r_shots = runner.run_stage_shots()
    assert r_shots["ok"] is True
    assert r_shots["bypassed"] is True
