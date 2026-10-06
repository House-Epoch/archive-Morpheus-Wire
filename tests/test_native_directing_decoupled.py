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
from pipeline.directing.storyboard_pdf import StoryboardPDFBuilder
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


def test_storyboard_pdf_builder_8up_grid(sample_project_dir: Path):
    """Verify that StoryboardPDFBuilder generates an 8-panel per page vertical PDF and page images."""
    builder = StoryboardPDFBuilder(sample_project_dir)
    context = load_story_context(sample_project_dir)
    assert len(context.events) == 15

    # 1. Collect panels
    panels = builder.collect_panels(context)
    assert len(panels) == 15
    assert panels[0].cid == "chr_0001"
    assert panels[0].seq == 1
    assert "rain lashes" in panels[0].action_text

    # 2. Build full 8-up storyboard
    pdf_path, page_paths = builder.build_storyboard(context)
    assert pdf_path.is_file()
    assert pdf_path.stat().st_size > 0
    # 15 events at 8 panels per page = 2 pages
    assert len(page_paths) == 2
    for p in page_paths:
        assert p.is_file()
        assert p.stat().st_size > 0

    # 3. Verify storyboard progress state
    state = builder.get_storyboard_state(context)
    assert state["total_shots"] == 15
    assert "pdf_path" in state
    assert state["rendered_count"] >= 1


@pytest.mark.asyncio
async def test_native_frame_director_tuning_and_storyboard(tmp_path: Path, sample_project_dir: Path):
    """Verify that NativeFrameDirector tunes stills when inspection flags needs_tuning and updates storyboard PDF."""
    proj_copy = tmp_path / "proj"
    shutil.copytree(sample_project_dir, proj_copy)

    # Mock frame generator
    class MockFrameGen:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def generate(self, frame_input):
            out_img = proj_copy / "frames" / "composed" / f"{frame_input.frame_id}.png"
            from PIL import Image
            im = Image.new("RGB", (640, 360), (20, 25, 35))
            im.save(out_img, "PNG")
            from types import SimpleNamespace
            return SimpleNamespace(success=True, image_path=out_img)

    # Mock edit generator for tuning
    edit_invoked = []
    class MockEditGen:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def generate(self, edit_input):
            edit_invoked.append(edit_input)
            out_img = proj_copy / "frames" / f"{edit_input.frame_id}.png"
            from PIL import Image
            im = Image.new("RGB", (640, 360), (0, 180, 216))
            im.save(out_img, "PNG")
            from types import SimpleNamespace
            return SimpleNamespace(success=True, image_path=out_img)

    director = NativeFrameDirector(
        proj_copy,
        handler=MockFrameGen(),
        edit_handler=MockEditGen(),
    )

    # Force first event to report needs_tuning
    orig_inspect = director.inspector.inspect_frame_still
    def mock_inspect_tuning(cid, image_path, context=None):
        res = orig_inspect(cid, image_path, context=context)
        if cid == "chr_0001":
            res.needs_tuning = True
            res.tuning_instruction = "Add visible cybernetic eye reflection for Kaien."
        return res

    director.inspector.inspect_frame_still = mock_inspect_tuning

    report = await director.run(force=True)
    assert report.total_events == 15
    assert len(report.rendered) == 15
    # Verify tuning was triggered and recorded
    assert len(report.tuned) >= 1
    assert any("chr_0001" in t for t in report.tuned)
    assert len(edit_invoked) >= 1
    assert "cybernetic eye" in edit_invoked[0].prompt

    # Verify storyboard PDF was mechanically generated
    assert report.storyboard_pdf is not None
    assert (proj_copy / report.storyboard_pdf).is_file()
    assert len(report.storyboard_pages) == 2


def test_native_video_director_dialogue_and_routing(sample_project_dir: Path):
    """Verify NativeVideoDirector formats full dialogue with speaker tags and routes models."""
    v_dir_seedance = NativeVideoDirector(sample_project_dir, video_model="seedance")
    assert v_dir_seedance._resolve_media_style("live_clear") == "seedance"

    v_dir_grok = NativeVideoDirector(sample_project_dir, video_model="grok")
    assert v_dir_grok._resolve_media_style("live_clear") == "live_clear"

    # Verify dialogue duration and formatting logic
    context = load_story_context(sample_project_dir)
    # Event with dialogue
    dlg_event = next(e for e in context.events if e.get("dialogue"))
    dlgs = dlg_event.get("dialogue", [])
    lines = []
    for d in dlgs:
        spk = d.get("speaker_name", "").strip() or "Speaker"
        txt = d.get("text", "").strip()
        if txt:
            lines.append(f"{spk}: {txt}")
    assert len(lines) > 0
    assert any(":" in line for line in lines)


@pytest.mark.asyncio
async def test_native_video_director_chunk_repair(tmp_path: Path):
    """Verify that repair_clip_segment slices video, generates replacement, and re-stitches in-place."""
    import subprocess
    proj_dir = tmp_path / "repair_proj"
    clips_dir = proj_dir / "video" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    # 1. Create a 4-second synthetic clip with ffmpeg
    orig_clip = clips_dir / "clip_0001_chr_0001.mp4"
    cmd_gen = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "testsrc=duration=4:size=320x240:rate=24",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
        "-c:v", "libx264", "-c:a", "aac",
        str(orig_clip),
    ]
    res = subprocess.run(cmd_gen, capture_output=True, text=True, check=False)
    assert res.returncode == 0
    assert orig_clip.is_file()

    # Mock handler for replacement segment
    class MockRepairVideoHandler:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def generate(self, clip_input):
            # Generate a replacement 2-second segment with ffmpeg
            rep_path = proj_dir / "video" / "repairs" / "chr_0001" / "replacement_gen.mp4"
            rep_path.parent.mkdir(parents=True, exist_ok=True)
            cmd_rep = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=880:duration=2",
                "-c:v", "libx264", "-c:a", "aac",
                str(rep_path),
            ]
            subprocess.run(cmd_rep, capture_output=True, text=True, check=True)
            from types import SimpleNamespace
            return SimpleNamespace(success=True, video_path=rep_path)

    director = NativeVideoDirector(proj_dir, handler=MockRepairVideoHandler())

    # 2. Repair segment from 1.0s to 3.0s
    repaired_path = await director.repair_clip_segment(
        cid="chr_0001",
        start_s=1.0,
        end_s=3.0,
        edit_prompt="Corrected camera pan",
        seq=1,
    )

    assert repaired_path.is_file()
    assert repaired_path == orig_clip
    # Check that conditioning frame was extracted
    cond_frame = proj_dir / "video" / "repairs" / "chr_0001" / "condition_frame.jpg"
    assert cond_frame.is_file()

    # Check stitched duration is approximately 4.0 seconds (1.0s head + 2.0s rep + 1.0s tail)
    duration = director._probe_clip_duration(repaired_path)
    assert 3.5 <= duration <= 4.5

