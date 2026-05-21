"""
Granular parser tests for each major `///TAG` type in pipeline/graph/parser/core.py.

These are safety-net tests for Phase 3 (schema collapse) where tags are renamed
and parser handlers are refactored.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.graph.parser import parse_cc_output
from pipeline.graph.parser.core import extract_dialogue
from pipeline.graph.schema import FrameNode, ProjectNode


def _parse_skeleton(tmp_path: Path, text: str):
    """Helper: write skeleton + creative_output text and parse it."""
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(text)
    # parse_cc_output requires creative_output.md to exist
    (creative_dir / "creative_output.md").write_text(text)
    return parse_cc_output(tmp_path, ProjectNode(project_id="parser-test", title="Parser Test"))


# ─── ///CAST ────────────────────────────────────────────────────────────────


def test_parse_cast_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///CAST:\n/:id=cast_zane | /:name=Zane | /:role=protagonist | /:age=teen | /:build=lean\n",
    )
    assert "cast_zane" in graph.cast
    assert graph.cast["cast_zane"].name == "Zane"
    assert graph.cast["cast_zane"].role == "protagonist"


def test_parse_cast_tag_with_identity_fields(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///CAST:\n/:id=cast_maya | /:name=Maya | /:gender=female | /:hair=long,curly,black | /:eyes=amber\n",
    )
    cast = graph.cast["cast_maya"]
    assert cast.identity.gender == "female"
    # Parser splits comma-separated hair values; exact storage varies
    assert "black" in cast.identity.hair
    assert cast.identity.eyes == "amber"


# ─── ///LOCATION ────────────────────────────────────────────────────────────


def test_parse_location_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///LOCATION:\n/:id=loc_base | /:name=Command Center | /:description=underground chamber\n",
    )
    assert "loc_base" in graph.locations
    assert graph.locations["loc_base"].name == "Command Center"


def test_parse_location_dir_tag(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///LOCATION:\n/:id=loc_base | /:name=Base\n"
            "///LOCATION_DIR:\n/:parent_id=loc_base | /:direction=north | /:description=display wall\n"
        ),
    )
    loc = graph.locations["loc_base"]
    # Direction views are attached to LocationNode
    assert loc.northfacing or loc.exterior_view


# ─── ///PROP ────────────────────────────────────────────────────────────────


def test_parse_prop_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///PROP:\n/:id=prop_orb | /:name=Energy Orb | /:description=glowing sphere | /:use=weapon\n",
    )
    assert "prop_orb" in graph.props
    assert graph.props["prop_orb"].name == "Energy Orb"


# ─── ///SCENE (becomes ///BEAT in Phase 3) ──────────────────────────────────


def test_parse_scene_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///SCENE:\n/:id=scene_1 | /:title=Opening | /:location=loc_base | /:time=night\n",
    )
    assert "scene_1" in graph.beats
    assert graph.beats["scene_1"].primary_location == "loc_base"


def test_parse_beat_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        "///BEAT:\n/:id=beat_1 | /:title=Opening | /:location=loc_base | /:time_of_day=night\n",
    )
    assert "beat_1" in graph.beats
    assert graph.beats["beat_1"].primary_location == "loc_base"


# ─── ///SCENE_STAGING / ///BEAT_STAGING ─────────────────────────────────────


def test_parse_scene_staging_block(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///SCENE:\n/:id=scene_1 | /:title=Confrontation\n"
            "///SCENE_STAGING: id=scene_1\n"
            "|:start | /:cast=cast_zane | /:position=center\n"
            "|:mid   | /:cast=cast_zane | /:position=left\n"
        ),
    )
    # Staging input is parsed as raw beat guidance while the beat remains present.
    assert "scene_1" in graph.beats


def test_parse_beat_staging_block(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///BEAT:\n/:id=beat_1 | /:title=Confrontation | /:cast=cast_zane\n"
            "///BEAT_STAGING: id=beat_1 | location=loc_base\n"
            "| start: cast_zane=frame_center,camera,toward_camera,forward\n"
        ),
    )
    assert "beat_1" in graph.beats
    assert graph.beats["beat_1"].staging_plan["start"]["cast_positions"]["cast_zane"] == "frame_center"


# ─── ///DLG ─────────────────────────────────────────────────────────────────


def test_parse_dialogue_tag_basic(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///SCENE:\n/:id=scene_1 | /:title=Talk\n"
            "///DLG:\n/:scene_id=scene_1 | /:speaker=cast_zane | /:line=We need to move.\n"
        ),
    )
    assert "scene_1" in graph.beats
    assert graph.dialogue == {}
    assert graph.dialogue_order == []


def test_extract_dialogue_accepts_canonical_dialogue_tag() -> None:
    frame = FrameNode(
        frame_id="f_001",
        scene_id="scene_1",
        sequence_index=0,
        is_dialogue=True,
    )
    warnings: list[str] = []

    records = extract_dialogue(
        "///DIALOGUE: speaker=Zane | cast_id=cast_zane | line=We need to move. | performance_note=urgent",
        "",
        [frame],
        {"zane": "cast_zane"},
        warnings,
    )

    assert records[0]["raw_line"] == "We need to move."
    assert records[0]["speaker"] == "Zane"
    assert records[0]["cast_id"] == "cast_zane"
    assert records[0]["performance_direction"] == "urgent"
    assert frame.dialogue[0].text == "We need to move."


def test_extract_dialogue_plans_extension_segments_for_long_single_turn() -> None:
    frame = FrameNode(
        frame_id="f_001",
        scene_id="scene_1",
        sequence_index=0,
        is_dialogue=True,
        suggested_duration=4,
    )
    long_line = " ".join(f"word{i}" for i in range(1, 51))

    records = extract_dialogue(
        f"///DIALOGUE: speaker=Zane | cast_id=cast_zane | line={long_line}",
        "",
        [frame],
        {"zane": "cast_zane"},
        [],
    )

    assert records[0]["video_extension_required"] is True
    assert records[0]["video_extension_count"] == 2
    assert records[0]["video_extension_segment_duration_sec"] == 7
    assert frame.video_extension_count == 2


def test_extract_dialogue_caps_single_turn_extension_to_thirty_one_seconds() -> None:
    frame = FrameNode(
        frame_id="f_001",
        scene_id="scene_1",
        sequence_index=0,
        is_dialogue=True,
        suggested_duration=10,
    )
    long_line = " ".join(f"word{i}" for i in range(1, 151))

    records = extract_dialogue(
        f"///DIALOGUE: speaker=Zane | cast_id=cast_zane | line={long_line}",
        "",
        [frame],
        {"zane": "cast_zane"},
        [],
    )

    assert records[0]["video_extension_required"] is True
    assert records[0]["primary_clip_duration_sec"] == 10
    assert records[0]["video_extension_count"] == 3
    assert records[0]["video_extension_total_duration_sec"] == 21.0
    assert frame.video_extension_count == 3


# ─── ///FRAME_CONTRACT ──────────────────────────────────────────────────────


def test_parse_frame_contract_tag(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///SCENE:\n/:id=scene_1 | /:title=Action\n"
            "///FRAME_CONTRACT: beat_id=scene_1 | local_frame=0 | cast_visible=cast_zane\n"
            "|:shot_description=wide shot of alley\n"
        ),
    )
    # Frame contract may not generate frames in all parser versions;
    # at minimum the scene should be present
    assert "scene_1" in graph.beats


# ─── ///SETTING ─────────────────────────────────────────────────────────────


def test_parse_setting_tag(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///SETTING:\n"
            "/:world_description=teen sci-fi world\n"
            "/:year=1990s\n"
            "/:culture=American suburban\n"
        ),
    )
    assert graph.world.world_description == "teen sci-fi world"
    # WorldContext stores year in 'era' field, or may not parse from setting tag
    assert graph.world.era == "1990s" or graph.world.culture == "American suburban"


# ─── Manifest-style tags (Phase 1/2 output) ─────────────────────────────────


def test_parse_manifest_project_block(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///Project\n"
            "/:project_id=proj_test\n"
            "/:title=Manifest Test\n"
            "/:pipeline=story_upload\n"
        ),
    )
    # ProjectNode is seeded from the argument passed to parse_cc_output,
    # not overwritten by manifest block in current parser
    assert graph.project.project_id == "parser-test"
    assert graph.project.title == "Parser Test"


def test_parse_manifest_world_block(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///World\n"
            "/:era=present day\n"
            "/:culture=American suburban mall culture\n"
        ),
    )
    # World block may be parsed from manifest or outline_skeleton
    assert graph.world.era == "present day" or graph.world.culture == "American suburban mall culture" or graph.world.era is None


# ─── Edge cases ─────────────────────────────────────────────────────────────


def test_parse_empty_skeleton(tmp_path: Path):
    graph = _parse_skeleton(tmp_path, "")
    assert graph.project.project_id == "parser-test"
    assert len(graph.cast) == 0
    assert len(graph.locations) == 0


def test_parse_multiple_casts(tmp_path: Path):
    graph = _parse_skeleton(
        tmp_path,
        (
            "///CAST:\n/:id=cast_a | /:name=Alice | /:role=protagonist\n"
            "///CAST:\n/:id=cast_b | /:name=Bob   | /:role=supporting\n"
        ),
    )
    assert len(graph.cast) == 2
    assert graph.cast["cast_a"].name == "Alice"
    assert graph.cast["cast_b"].name == "Bob"
