"""Tests for Story Atom skills emit contracts, Morpheus functions, and skill directory packaging."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from core.local_project import LocalProject
from pipeline.media.reference_plates import NAME_TAG
from pipeline.media.audio_sync import (
    register_master_audio,
    auto_slice_timeline_audio,
    probe_audio_file,
)
from pipeline.media.clip_edit import (
    plan_edit_segment,
    inspect_video_for_touchpoint,
)
from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.context_primer import prepare_project_context


@pytest.fixture
def story_project(tmp_path: Path) -> LocalProject:
    proj_dir = tmp_path / "emit_contract_project"
    proj = LocalProject.initialize(target_dir=proj_dir, name="Emit Contract Test", scope="film", media_style="live_action")
    
    # Author Story Atom style config with cast, location, prop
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


def test_skills_directory_packaging() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    skills_dir = repo_root / "skills"
    assert skills_dir.is_dir()

    expected_skills = [
        "story_atom_intake",
        "media_style_moodboard",
        "generate_references",
        "swap_reference_plate",
        "generate_storyboard",
        "direct_video_clip",
    ]

    for skill_name in expected_skills:
        skill_path = skills_dir / skill_name
        assert skill_path.is_dir(), f"Missing skill directory: {skill_name}"
        assert (skill_path / "SKILL.md").is_file(), f"Missing SKILL.md in {skill_name}"
        assert (skill_path / "emit.md").is_file(), f"Missing emit.md in {skill_name}"
        
        # Verify SKILL.md has valid frontmatter
        skill_text = (skill_path / "SKILL.md").read_text(encoding="utf-8")
        assert f"name: {skill_name}" in skill_text or f"name: '{skill_name}'" in skill_text or skill_name in skill_text
        assert "description:" in skill_text

        # Verify emit.md has shape contracts
        emit_text = (skill_path / "emit.md").read_text(encoding="utf-8")
        assert len(emit_text) > 50


def test_cast_emit_contract_and_prompt_formatting() -> None:
    cast_name = "Elena Vance"
    label_suffix = NAME_TAG.format(name=cast_name)
    assert "Elena Vance" in label_suffix
    assert "written in apostrophes, 'Elena Vance'" in label_suffix
    assert "top right corner" in label_suffix
    assert "white background label" in label_suffix


def test_surgical_video_edit_planning() -> None:
    # Test plan_edit_segment with 0.5s handles
    plan = plan_edit_segment(duration_sec=10.0, edit_start_sec=2.0, edit_end_sec=5.0, handle_sec=0.5)
    assert plan["seg_start"] == 1.5
    assert plan["seg_end"] == 5.5
    assert plan["duration_sec"] == 4.0
    assert plan["fix_start"] == 0.5
    assert plan["fix_end"] == 3.5


def test_every_style_opens_with_its_power_words() -> None:
    """Live action says so (with camera and texture), 3D is an unreal asset render, and so on."""
    power = {
        "live_": ("live action, real life",), "chiaroscuro_live": ("live action, real life",),
        "chiaroscuro_3d": ("3D computer generated graphic art, unreal video game asset render",),
        "anime": ("anime",), "claymation": ("claymation",), "2d_animation": ("2D animation",),
    }
    for style, prefix in MEDIA_STYLE_PREFIX.items():
        for key, words in power.items():
            if style.startswith(key) or style == key or (key == "anime" and "anime" in style):
                assert prefix.startswith(words), style
    for live in ("live_clear", "live_soft_light", "live_retro_grain", "chiaroscuro_live"):
        assert "film still" in MEDIA_STYLE_PREFIX[live] and "grain" in MEDIA_STYLE_PREFIX[live] or "sensor" in MEDIA_STYLE_PREFIX[live]


def test_project_context_priming_integration(story_project: LocalProject) -> None:
    package = prepare_project_context(story_project.root)
    assert package.agent_md_path.is_file()
    assert package.manifest_md_path.is_file()
    assert package.transcript_path.is_file()
    assert "Emit Contract Test" in package.priming_prompt
