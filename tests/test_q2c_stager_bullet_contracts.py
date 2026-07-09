"""Q2c: story bullets × stager N × FCW stager maps truth-pass."""

from __future__ import annotations

from pipeline.graph.phase2_node_rep import (
    _fcw_stager_maps_block,
    _fill_stage1_frame_maps,
    _stub_stager,
)
from pipeline.graph.stager_contracts import (
    FCW_REQUIRED_STAGER_MAP_LABELS,
    ensure_marker_count,
    fcw_fragment_has_stager_maps,
    fcw_stager_maps_fragment,
    marker_count_matches_bullets,
    normalize_stager_payload,
    seed_markers_from_bullets,
    stager_truth_pass,
    story_bullets_from_scene,
)


def _scene(**overrides):
    base = {
        "scene_id": "beat_01",
        "title": "Hide the ledger",
        "frame_count": 2,
        "cast_in_scene": ["cast_lin", "cast_inspector"],
        "prop_in_scene": ["prop_ledger"],
        "kind_hint": "action",
        "line": "Lin hides the ledger in the iron safe.",
        "has_dialogue": False,
        "cast_hint": ["cast_lin"],
        "prop_hint": ["prop_ledger"],
        "frame_blueprints": [
            {
                "local_frame": 1,
                "description": "",
                "cast_in_frame": ["cast_lin"],
                "prop_in_frame": ["prop_ledger"],
                "has_dialogue": False,
            },
            {
                "local_frame": 2,
                "description": "",
                "cast_in_frame": ["cast_lin"],
                "prop_in_frame": ["prop_ledger"],
                "has_dialogue": False,
            },
        ],
    }
    base.update(overrides)
    return base


def test_story_bullets_from_empty_shells_use_scene_atom() -> None:
    scene = _scene()
    bullets = story_bullets_from_scene(scene)
    assert len(bullets) == 1  # empty shell descriptions → scene atom
    assert "ledger" in bullets[0]["line"].lower()
    assert bullets[0]["kind_hint"] == "action"
    assert bullets[0]["cast_hint"] == ["cast_lin"]
    assert bullets[0]["prop_hint"] == ["prop_ledger"]


def test_story_bullets_from_rich_blueprints() -> None:
    scene = _scene(
        frame_blueprints=[
            {
                "local_frame": 1,
                "description": "Lin slides the ledger into the safe.",
                "cast_in_frame": ["cast_lin"],
                "prop_in_frame": ["prop_ledger"],
                "has_dialogue": False,
                "shot_type_tag": "action",
            },
            {
                "local_frame": 2,
                "description": "Lin locks the iron door.",
                "cast_in_frame": ["cast_lin"],
                "has_dialogue": False,
                "shot_type_tag": "action",
            },
        ]
    )
    bullets = story_bullets_from_scene(scene)
    assert len(bullets) == 2
    assert "slides" in bullets[0]["line"]
    assert marker_count_matches_bullets(
        [{"local_frame": 1}, {"local_frame": 2}],
        bullets,
        frame_count=2,
    )


def test_ensure_marker_count_pads_and_truncates() -> None:
    markers = ensure_marker_count(
        [{"local_frame": 1, "cam_direction": "east"}],
        3,
        scene=_scene(frame_count=3),
    )
    assert len(markers) == 3
    assert [m["local_frame"] for m in markers] == [1, 2, 3]
    assert len(ensure_marker_count(markers, 1)) == 1


def test_normalize_stager_enforces_n_and_maps() -> None:
    scene = _scene(frame_count=2)
    payload = normalize_stager_payload(
        {"scene_id": "beat_01", "markers": [{"local_frame": 1, "cast_in_frame": ["cast_lin"]}]},
        scene=scene,
        fill_maps=_fill_stage1_frame_maps,
    )
    assert len(payload["markers"]) == 2
    for marker in payload["markers"]:
        assert marker.get("cam_direction")
        assert isinstance(marker.get("looking_at_map"), dict)
        assert isinstance(marker.get("facing_towards_map"), dict)
        assert isinstance(marker.get("eye_direction_map"), dict)
        assert isinstance(marker.get("screen_position_map"), dict)
    assert payload.get("story_bullets")


def test_seed_markers_from_bullets_preserves_n() -> None:
    bullets = [
        {
            "local_index": 1,
            "kind_hint": "dialogue",
            "line": "Lin whispers a warning.",
            "cast_hint": ["cast_lin"],
            "has_dialogue": True,
        }
    ]
    markers = seed_markers_from_bullets(bullets, 3, scene=_scene(frame_count=3))
    assert len(markers) == 3
    assert all(m["has_dialogue"] for m in markers)
    assert all(m.get("description") for m in markers)


def test_fcw_fragment_requires_stager_map_labels() -> None:
    marker = {
        "cam_direction": "east",
        "looking_at_map": {"cast_lin": "scene"},
        "facing_towards_map": {"cast_lin": "forward"},
        "eye_direction_map": {"cast_lin": "forward"},
        "screen_position_map": {"cast_lin": "frame_center"},
        "has_dialogue": False,
        "description": "Lin hides the ledger.",
        "shot_type_tag": "action",
    }
    fragment = fcw_stager_maps_fragment(marker)
    assert fcw_fragment_has_stager_maps(fragment)
    for label in FCW_REQUIRED_STAGER_MAP_LABELS:
        assert label in fragment

    # Truth-pass fails if maps stripped
    stripped = "cast_in_frame: [cast_lin]\nhas_dialogue: false\n"
    assert not fcw_fragment_has_stager_maps(stripped)


def test_phase2_fcw_block_includes_maps() -> None:
    block = _fcw_stager_maps_block(
        {
            "cam_direction": "west",
            "looking_at_map": {"cast_lin": "cast_inspector"},
            "facing_towards_map": {"cast_lin": "profile_right"},
            "eye_direction_map": {"cast_lin": "at_target"},
            "screen_position_map": {"cast_lin": "frame_left_third"},
            "description": "facing the inspector",
        }
    )
    assert fcw_fragment_has_stager_maps(block)


def test_stub_stager_truth_pass_green() -> None:
    scene = _scene(frame_count=2)
    payload = _stub_stager(scene)
    fragment = fcw_stager_maps_fragment(payload["markers"][0])
    issues = stager_truth_pass(
        scene=scene,
        stager_payload=payload,
        fcw_prompt_fragment=fragment,
    )
    assert issues == [], issues
    assert len(payload["markers"]) == 2


def test_stager_truth_pass_flags_fcw_map_drop() -> None:
    scene = _scene(frame_count=1)
    payload = normalize_stager_payload(
        {"markers": [{"local_frame": 1, "cast_in_frame": ["cast_lin"], "cam_direction": "east"}]},
        scene=scene,
        fill_maps=_fill_stage1_frame_maps,
    )
    issues = stager_truth_pass(
        scene=scene,
        stager_payload=payload,
        fcw_prompt_fragment="no maps here",
    )
    assert any("FCW fragment missing" in i for i in issues)
