from __future__ import annotations

from pathlib import Path

import pytest

# G-C4: uses BeatNode as scene container (v1 beat-as-scene).
pytestmark = pytest.mark.ontology_v1

from pipeline.graph.directional import (
    normalize_camera_facing,
    resolve_camera_facing,
    resolve_directional_view,
)
from pipeline.graph.parser.core import extract_frame_markers
from pipeline.graph.phase2_node_rep import _enforce_camera_movement
from pipeline.graph.prompt_assembler import assemble_image_prompt
from pipeline.graph.prompt_assembler.core import _resolve_world_position
from pipeline.graph.schema import BeatNode, FrameCastVisible, FrameNode
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def test_normalize_camera_facing_accepts_spellings() -> None:
    assert normalize_camera_facing("North") == "north"
    assert normalize_camera_facing("camera_facing_west") == "west"
    assert normalize_camera_facing("east_facing") == "east"
    assert normalize_camera_facing("above") == "above"
    assert normalize_camera_facing("low") == "low"
    assert normalize_camera_facing("sideways") == ""
    assert normalize_camera_facing("") == ""


def test_normalize_camera_facing_translates_legacy_aliases() -> None:
    # Aliases accepted by the Stage-2 cam normalizer must resolve here too,
    # otherwise legacy inputs lose camera orientation entirely.
    assert normalize_camera_facing("overhead") == "above"
    assert normalize_camera_facing("top") == "above"
    assert normalize_camera_facing("high") == "above"
    assert normalize_camera_facing("ground") == "low"
    assert normalize_camera_facing("floor") == "low"
    # Space-separated legacy phrase.
    assert normalize_camera_facing("camera facing west") == "west"


def test_resolve_directional_view_selects_matching_field() -> None:
    loc = {
        "northfacing": "the display wall",
        "southfacing": "the main floor",
        "eastfacing": "racks of servers",
        "westfacing": "the spiral stairs",
        "exterior_view": "the city skyline",
    }
    assert resolve_directional_view(loc, "north")["view_text"] == "the display wall"
    assert resolve_directional_view(loc, "south")["view_text"] == "the main floor"
    assert resolve_directional_view(loc, "east")["view_text"] == "racks of servers"
    assert resolve_directional_view(loc, "west")["view_text"] == "the spiral stairs"
    # overhead establishing borrows the exterior vista
    assert resolve_directional_view(loc, "above")["view_text"] == "the city skyline"
    # low has no cardinal wall — no view override
    low = resolve_directional_view(loc, "low")
    assert low["camera_facing"] == "low"
    assert low["view_text"] == ""


def test_resolve_world_position_combines_facing_and_screen_side() -> None:
    # Camera faces east -> a subject on frame-left stands on the world-north side.
    assert _resolve_world_position("east", "frame_left_third") == "north"
    assert _resolve_world_position("east", "frame_right_third") == "south"
    assert _resolve_world_position("north", "frame_left_third") == "west"
    # No facing or no screen side -> no anchor.
    assert _resolve_world_position("", "frame_left_third") is None
    assert _resolve_world_position("north", "frame_center") is None


def test_enforce_camera_movement_breaks_locked_camera() -> None:
    markers = [
        {"local_frame": 1, "cam_direction": "north"},
        {"local_frame": 2, "cam_direction": "north"},
        {"local_frame": 3, "cam_direction": "north"},
        {"local_frame": 4, "cam_direction": "north"},
        {"local_frame": 5, "cam_direction": "north"},
    ]
    adjusted = _enforce_camera_movement(markers)
    cams = [m["cam_direction"] for m in markers]
    # No two consecutive frames share a camera facing — the core guarantee.
    assert all(a != b for a, b in zip(cams, cams[1:])), cams
    assert adjusted > 0
    # First frame's intended angle is preserved.
    assert cams[0] == "north"


def test_enforce_camera_movement_leaves_varied_sequence_untouched() -> None:
    markers = [
        {"local_frame": 1, "cam_direction": "east"},
        {"local_frame": 2, "cam_direction": "north"},
        {"local_frame": 3, "cam_direction": "west"},
    ]
    adjusted = _enforce_camera_movement(markers)
    assert adjusted == 0
    assert [m["cam_direction"] for m in markers] == ["east", "north", "west"]


def test_enforce_camera_movement_clears_stale_screen_position_on_rotation() -> None:
    # A blueprint-derived marker carries an authored screen_position_map that
    # only resolves to the correct world cardinal under its original camera.
    # When the camera is rotated, that map must be dropped so world_position is
    # not silently inverted; camera-relative maps are left intact.
    markers = [
        {"local_frame": 1, "cam_direction": "north",
         "screen_position_map": {"cast_a": "frame_right_third"}},
        {"local_frame": 2, "cam_direction": "north",
         "screen_position_map": {"cast_a": "frame_right_third"},
         "facing_towards_map": {"cast_a": "forward"}},
    ]
    adjusted = _enforce_camera_movement(markers)
    assert adjusted == 1
    # Frame 1 was not rotated -> its authored screen position is preserved.
    assert markers[0]["screen_position_map"] == {"cast_a": "frame_right_third"}
    # Frame 2 was rotated -> stale screen position dropped, facing kept.
    assert markers[1]["cam_direction"] != "north"
    assert markers[1]["screen_position_map"] == {}
    assert markers[1]["facing_towards_map"] == {"cast_a": "forward"}


def test_landmark_seed_text_reads_actual_landmark_fields() -> None:
    from pipeline.graph.phase2_node_rep import _landmark_seed_text
    from pipeline.graph.schema_support import LandmarkRecord

    lm = LandmarkRecord(tag="ticket_counter",
                        visual_description="brushed-steel counter, waist height")
    assert _landmark_seed_text(lm) == "ticket_counter: brushed-steel counter, waist height"
    # Falls back gracefully when only one field is present.
    assert _landmark_seed_text(LandmarkRecord(visual_description="cracked glass wall")) == "cracked glass wall"
    assert _landmark_seed_text(LandmarkRecord(tag="north_pillar")) == "north_pillar"
    # The old name/description lookup would have dropped this entirely.
    assert _landmark_seed_text(LandmarkRecord()) == ""


def test_parser_threads_cam_direction_into_structured_camera_facing() -> None:
    creative_text = "\n".join(
        [
            "///BEAT: id=scene_01 | location=loc_rooftop",
            "/// cast:cast_nova | cam:north | background_action:gulls wheel overhead",
            "Nova scans the skyline.",
        ]
    )
    scenes = {"scene_01": BeatNode(beat_id="scene_01", cast_present=["cast_nova"])}
    warnings: list[str] = []
    frames, _cast_states = extract_frame_markers(creative_text, scenes, {}, warnings)

    assert len(frames) == 1
    frame = frames[0]
    assert frame.camera_facing == "north"
    # The free-text "camera facing X" prefix is gone; structured field owns it.
    assert "camera facing" not in frame.background_visual_description.lower()
    assert "gulls wheel overhead" in frame.background_visual_description


def test_resolve_camera_facing_never_empty_falls_back_by_index() -> None:
    # Authored facings pass through normalize_camera_facing unchanged.
    assert resolve_camera_facing("North", 0) == "north"
    assert resolve_camera_facing("camera_facing_west", 3) == "west"
    # Missing/unknown facing NEVER returns "" — it walks the cardinal floor by
    # index so unauthored frames still resolve a real direction cell.
    assert resolve_camera_facing("", 0) == "north"
    assert resolve_camera_facing(None, 1) == "east"
    assert resolve_camera_facing("sideways", 2) == "south"
    assert resolve_camera_facing("", 3) == "west"
    assert resolve_camera_facing("", 4) == "north"  # wraps
    # Every result is a real horizontal cardinal (has a 2x2 grid cell).
    for i in range(8):
        assert resolve_camera_facing("", i) in {"north", "east", "south", "west"}


def test_parser_backfills_camera_facing_when_marker_omits_cam() -> None:
    # A frame marker with NO cam: field previously parsed to camera_facing=""
    # (the drop). The deterministic floor now stamps a real cardinal so the
    # frame resolves a direction cell instead of the root grid composite.
    creative_text = "\n".join(
        [
            "///BEAT: id=scene_01 | location=loc_rooftop",
            "/// cast:cast_nova | background_action:gulls wheel overhead",
            "Nova scans the skyline.",
        ]
    )
    scenes = {"scene_01": BeatNode(beat_id="scene_01", cast_present=["cast_nova"])}
    warnings: list[str] = []
    frames, _cast_states = extract_frame_markers(creative_text, scenes, {}, warnings)

    assert len(frames) == 1
    # sequence_index 0 -> first cardinal in the fallback walk.
    assert frames[0].camera_facing == "north"
    assert frames[0].camera_facing != ""


def test_legacy_nested_background_promotes_structured_camera_facing() -> None:
    frame = FrameNode.model_validate(
        {
            "frame_id": "frame_1",
            "scene_id": "beat_1",
            "sequence_index": 0,
            "background": {
                "visible_description": "metal corridor",
                "camera_facing": "West",
            },
        }
    )
    # Legacy nested background.camera_facing now drives the structured field
    # (normalized), so migrated snapshots feed the directional engine.
    assert frame.camera_facing == "west"
    assert "background" not in frame.model_dump()


def test_prompt_assembler_injects_directional_view_and_world_position(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    location = graph.locations["loc_rooftop"]
    location.eastfacing = "the surveillance district skyline dropping into haze"

    frame = graph.frames["f_001"]
    frame.camera_facing = "east"
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_left_third",
            depth="foreground",
            state="base",
        )
    ]

    prompt_text = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)["prompt"]

    assert "CAMERA FACING + LOCATION VIEW (locked)" in prompt_text
    assert "Camera faces east relative to scene geography." in prompt_text
    assert "surveillance district skyline dropping into haze" in prompt_text
    # east + frame-left -> world-north side (deterministic engine wired in).
    assert "world_position: north side" in prompt_text
