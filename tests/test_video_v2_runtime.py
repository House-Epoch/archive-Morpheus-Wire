"""Focused regressions for Story Atom video_generation.v2 execution."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom.adapter import STAGE_VIDEO_WAVES
from pipeline.storyatom.packages.clip_runtime import (
    VIDEO_V2_PROVIDER_PRESET,
    acting_timeline_block,
    clip_owned_prompt,
    clip_runtime_spec,
    overlay_clip_plan_row,
    v2_reference_order_block,
)
from pipeline.storyatom.packages.clip_transport import provider_primary_duration_s
from pipeline.storyatom.packages.execute import (
    _v2_extension_transport,
    _v2_ordered_reference_paths,
    _v2_primary_overflow_transport,
    _v2_reference_inputs,
)


def _package() -> dict:
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_scene_0001_0001",
        "clip_id": "clip_scene_0001_0001",
        "container_id": "scene_0001",
        "frames_consumed": ["frame_001", "frame_002", "frame_003"],
        "frames": [
            {"frame_id": "frame_001", "role": "opening_anchor", "order": 1},
            {"frame_id": "frame_002", "role": "intermediate_anchor", "order": 2},
            {"frame_id": "frame_003", "role": "terminal_anchor", "order": 3},
        ],
        "opening_anchor_context": {
            "frame_id": "frame_001",
            "role": "opening_anchor",
            "authored_frame": {"composition": "Lyra begins at the authored mark."},
        },
        "duration_s": 8,
        "voices": [
            {"cast_id": "cast_lyra", "age_id": "age_lyra_adult", "pitch": "mid", "timbre": "clear", "tone": "warm", "delivery": "measured"},
            {"cast_id": "cast_lyron", "age_id": "age_lyron_adult", "pitch": "low", "timbre": "dry", "tone": "steady", "delivery": "restrained"},
        ],
        "acting": {
            "dialogue": [
                {
                    "dialogue_id": "dlg_001",
                    "speaker_id": "cast_lyra",
                    "text": "Primary words only.",
                    "start_s": 1.0,
                    "end_s": 2.5,
                    "delivery": "quietly",
                }
            ]
        },
        "motion": {
            "direction": "Begin from OPENING_ANCHOR. During dlg_001 hold, then travel toward TERMINAL_ANCHOR.",
            "timeline": [],
        },
        "extension": {
            "required": True,
            "budget_s": 14,
            "dialogue": [
                {
                    "dialogue_id": "dlg_002",
                    "speaker_id": "cast_lyron",
                    "text": "Extension words only.",
                    "start_s": 11.0,
                    "end_s": 12.5,
                    "delivery": "gently",
                }
            ],
            "motion_direction": "Continue the same performance without replaying the primary beat.",
            "timeline": [],
        },
        "references": {
            "required": [
                {"reference_id": "frame_001", "role": "opening_anchor", "required": True},
                {"reference_id": "frame_002", "role": "intermediate_anchor", "required": True},
                {"reference_id": "frame_003", "role": "terminal_anchor", "required": True},
            ],
            "optional": [],
        },
        "provider_ready": True,
    }


def test_video_stage_is_three_ordered_authoring_waves() -> None:
    assert STAGE_VIDEO_WAVES == ("9", "10", "11")


def test_v2_primary_request_contains_primary_dialogue_only() -> None:
    package = _package()
    spec = clip_runtime_spec(package)
    assert spec.is_v2
    assert "Primary words only." in spec.primary_dialogue
    assert "Extension words only." not in spec.primary_dialogue
    assert "Extension words only." in spec.extension_dialogue
    assert set(spec.dialogue_ids) == {"dlg_001", "dlg_002"}
    assert {card["cast_id"] for card in spec.voices} == {"cast_lyra", "cast_lyron"}

    motion = clip_owned_prompt(package)
    assert VIDEO_V2_PROVIDER_PRESET in motion
    assert "dlg_001" in motion
    assert "Primary words only." not in motion
    assert "Extension words only." not in motion
    assert "cast_lyra: pitch mid" in motion


def test_v2_runtime_accepts_story_atom_primary_durations_above_one_grok_request() -> None:
    package = _package()
    package["duration_s"] = 14
    spec = clip_runtime_spec(package)
    assert spec.duration_s == 14
    package["duration_s"] = 16
    with pytest.raises(RuntimeError, match="outside Story Atom window 2..15"):
        clip_runtime_spec(package)


def test_v2_primary_overflow_is_transported_not_rejected() -> None:
    assert provider_primary_duration_s(10) == (10, 0)
    assert provider_primary_duration_s(12) == (10, 2)
    assert provider_primary_duration_s(14) == (10, 4)
    assert provider_primary_duration_s(11) == (9, 2)

    package = _package()
    package["duration_s"] = 14
    package["acting"]["dialogue"].append(
        {
            "dialogue_id": "dlg_overflow",
            "speaker_id": "cast_lyra",
            "text": "Keep going.",
            "start_s": 11.0,
            "end_s": 12.5,
            "delivery": "quietly",
        }
    )
    primary_s, prompts, durations = _v2_primary_overflow_transport(package, 14)
    assert primary_s == 10
    assert durations == (4.0,)
    assert len(prompts) == 1
    assert "[PROVIDER DURATION WINDOW]" in prompts[0]
    assert "[CONTINUATION WINDOW]" not in prompts[0]
    assert "t=10.00s through t=14.00s" in prompts[0]
    assert "Keep going." in prompts[0]
    assert "Primary words only." not in prompts[0]


def test_v2_opening_anchor_uses_exact_renderer_text_once() -> None:
    package = _package()
    package["opening_anchor_context"]["order"] = 1
    package["opening_anchor_context"]["image_package"] = {
        "prompt": "Exact authored composition, light, location, and cast binding."
    }
    package["opening_anchor_context"]["authored_frame"]["light"] = (
        "A duplicate structured light field that must not also be serialized."
    )

    prompt = clip_owned_prompt(package)

    assert prompt.count(
        "Exact authored composition, light, location, and cast binding."
    ) == 1
    assert "frame_id=frame_001" in prompt
    assert "role=opening_anchor" in prompt
    assert "order=1" in prompt
    assert "duplicate structured light field" not in prompt


def test_provider_prompt_spells_story_atom_anchor_roles_into_exact_reference_slots() -> None:
    block = v2_reference_order_block(_package())
    assert "frames[0] -> image1: role=opening_anchor; reference_id=frame_001" in block
    assert "frames[1] -> image2: role=intermediate_anchor; reference_id=frame_002" in block
    assert "frames[2] -> image3: role=terminal_anchor; reference_id=frame_003" in block


def test_v2_runtime_rejects_frame_order_disagreement_instead_of_replanning() -> None:
    package = _package()
    package["frames_consumed"] = ["frame_001", "frame_003", "frame_002"]
    with pytest.raises(RuntimeError, match="frames_consumed"):
        clip_runtime_spec(package)


def test_v2_runtime_rejects_missing_story_atom_voice_card_instead_of_looking_it_up() -> None:
    package = _package()
    package["voices"] = [package["voices"][0]]
    with pytest.raises(RuntimeError, match="missing Story Atom voice card"):
        clip_runtime_spec(package)


def test_v2_runtime_does_not_fallback_from_missing_clip_id_to_package_id() -> None:
    package = _package()
    package.pop("clip_id")
    with pytest.raises(RuntimeError, match="clip_id"):
        clip_runtime_spec(package)


def test_v2_reference_role_is_never_synthesized_as_generic_anchor() -> None:
    package = _package()
    package["frames"][1].pop("role")
    with pytest.raises(RuntimeError, match=r"frames\[1\]\.role"):
        v2_reference_order_block(package)


def test_v2_acting_timestamps_are_not_string_coerced() -> None:
    package = _package()
    package["acting"]["dialogue"][0]["start_s"] = "1.0"
    with pytest.raises(RuntimeError, match="start_s"):
        acting_timeline_block(package)


def test_v2_package_never_uses_legacy_graph_overlay() -> None:
    package = _package()
    poisoned_legacy_row = {
        "timeline": [{"kind": "dialogue", "text": "WRONG"}],
        "voices": [{"cast_id": "cast_wrong"}],
        "frames_consumed": ["frame_wrong"],
    }
    assert overlay_clip_plan_row(package, poisoned_legacy_row) is package


def test_multi_call_extension_without_authored_motion_windows_fails_closed() -> None:
    with pytest.raises(RuntimeError, match="no authored extension.timeline"):
        _v2_extension_transport(_package(), 14)


def test_mechanical_reference_order_is_preserved_after_opening_slot() -> None:
    opening = Path("opening.png")
    middle = Path("middle.png")
    terminal = Path("terminal.png")
    state = Path("state.png")
    location = Path("location.png")

    refs, owned = _v2_reference_inputs(
        [opening, middle, terminal],
        [opening, middle, terminal, state, location],
    )
    assert refs == [middle, terminal, state, location]
    assert owned == [middle, terminal]


def test_provider_images_are_frames_then_cast_extras_crowds_then_props_then_places(
    tmp_path: Path,
) -> None:
    names = (
        "frame_1",
        "frame_2",
        "frame_3",
        "cast",
        "extra",
        "crowd",
        "prop",
        "place",
    )
    paths = {name: tmp_path / f"{name}.png" for name in names}
    for path in paths.values():
        path.write_bytes(b"image")
    rows = [
        {"role": "place", "path": paths["place"]},
        {"role": "frame", "frame_id": "frame_3", "path": paths["frame_3"]},
        {"role": "prop", "path": paths["prop"]},
        {"role": "crowd", "path": paths["crowd"]},
        {"role": "frame", "frame_id": "frame_1", "path": paths["frame_1"]},
        {"role": "extra", "path": paths["extra"]},
        {"role": "cast", "path": paths["cast"]},
        {"role": "frame", "frame_id": "frame_2", "path": paths["frame_2"]},
    ]
    item = SimpleNamespace(
        package={
            "frames": [
                {"frame_id": "frame_1"},
                {"frame_id": "frame_2"},
                {"frame_id": "frame_3"},
            ]
        },
        bindings=SimpleNamespace(items=rows),
    )

    ordered = _v2_ordered_reference_paths(tmp_path, item)

    assert ordered == [
        paths["frame_1"],
        paths["frame_2"],
        paths["frame_3"],
        paths["crowd"],
        paths["extra"],
        paths["cast"],
        paths["prop"],
        paths["place"],
    ]


def test_opening_anchor_must_be_in_exact_reference_plan() -> None:
    with pytest.raises(RuntimeError, match="does not contain its opening anchor"):
        _v2_reference_inputs([Path("opening.png")], [Path("cast.png")])
