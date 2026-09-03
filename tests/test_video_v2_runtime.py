"""Focused regressions for Story Atom video_generation.v2 execution."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom.adapter import STAGE_VIDEO_WAVES
from pipeline.storyatom.packages.clip_runtime import (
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
    _v2_transport_reference_paths,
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
                    "speaker_name": "Lyra",
                    "text": "Primary words only.",
                    "start_s": 1.0,
                    "end_s": 2.5,
                    "tone": "soft",
                    "line_delivery": "under breath",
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
                    "speaker_name": "Lyron",
                    "text": "Extension words only.",
                    "start_s": 11.0,
                    "end_s": 12.5,
                    "tone": "steady",
                    "line_delivery": "measured",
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


_PRIMARY_SPOKEN_LINE = (
    '1.00–2.50s: Lyra (cast_lyra; pitch=mid; timbre=clear; tone=warm; delivery=measured; '
    'line_tone=soft; line_delivery=under breath; performance=quietly): "Primary words only."'
)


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
    assert "Begin from OPENING_ANCHOR. During dlg_001 hold, then travel toward TERMINAL_ANCHOR." in motion
    assert _PRIMARY_SPOKEN_LINE in motion
    assert "[MOTION TIMELINE — STORY ATOM PRIMARY]" not in motion
    assert '"kind": "frame_hold"' not in motion
    spoken = next(line for line in motion.splitlines() if line.startswith("1.00–2.50s:"))
    assert "dlg_001" not in spoken
    assert "Extension words only." not in motion
    assert "cast_lyra: pitch mid" not in motion
    assert "[STORY ATOM VIDEO PACKAGE]" not in motion
    assert "[OPENING ANCHOR]" not in motion
    assert "[cast]" not in motion
    assert "register" not in motion.casefold()


def test_v2_runtime_spec_rejects_a_missing_primary_motion_direction() -> None:
    package = _package()
    package["motion"]["direction"] = None

    with pytest.raises(
        RuntimeError,
        match="v2 motion.direction must be the authored string from Story Atom",
    ):
        clip_runtime_spec(package)


def test_v2_primary_request_preserves_all_acting_performance_direction() -> None:
    package = _package()
    row = package["acting"]["dialogue"][0]
    row["pause_before_s"] = 0.4
    row["reaction_after_s"] = 1.25
    row["overlap_with"] = ["dlg_002"]

    prompt = clip_owned_prompt(package)

    assert "performance=quietly" in prompt
    assert "pause 0.4s before" in prompt
    assert "leave 1.25s silent reaction after" in prompt
    assert "overlap the concurrently scheduled line" in prompt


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
    assert "10.00s through 14.00s" in prompts[0]
    assert "[CONTINUATION WINDOW]" not in prompts[0]
    assert "[PROVIDER DURATION WINDOW]" not in prompts[0]
    assert "Keep going." in prompts[0]
    assert "Primary words only." not in prompts[0]


def test_v2_provider_prompt_is_timestamped_performance_and_light() -> None:
    package = _package()
    package["opening_anchor_context"]["order"] = 1
    package["opening_anchor_context"]["image_package"] = {
        "prompt": (
            "composition\n"
            "Lyra at the mark.\n"
            "position / staging\n"
            "staging=Faces rad_000 — console along the window wall.\n"
            "[cast] cast_lyra at age_lyra_adult · state_lyra_working\n"
            "register (aes)\n"
            "register=polished studio spectacle\n"
            "place\n"
            "control room · subloc_studio · radial · rad_000 · Console wall.\n"
            "light\n"
            "hour=night; light=Single overhead fixture on the console.\n"
            "palette_roles\n"
            "vis_warm_tobacco_brown on the console and walls\n"
        )
    }
    package["opening_anchor_context"]["authored_frame"]["light"] = (
        "Hard side light from the booth window."
    )
    package["motion"]["timeline"] = [
        {"kind": "frame_hold", "start_s": 0.0, "end_s": 2.0, "frame_ids": ["frame_001"]},
        {"kind": "reaction", "start_s": 2.0, "end_s": 5.5, "frame_ids": ["frame_001", "frame_002"]},
        {"kind": "frame_transition", "start_s": 5.5, "end_s": 8.0, "frame_ids": ["frame_002"]},
    ]

    prompt = clip_owned_prompt(package)

    assert "Begin from OPENING_ANCHOR. During dlg_001 hold, then travel toward TERMINAL_ANCHOR." in prompt
    assert "0.00–2.00s: frame hold" not in prompt
    assert "2.00–5.50s: reaction" not in prompt
    assert "5.50–8.00s: frame transition" not in prompt
    assert "[MOTION TIMELINE — STORY ATOM PRIMARY]" not in prompt
    assert '"kind": "frame_hold"' not in prompt
    assert '"start_s": 0.0' not in prompt
    assert _PRIMARY_SPOKEN_LINE in prompt
    assert "Light: Hard side light from the booth window." in prompt
    assert "hour=night" not in prompt
    assert "shadow=" not in prompt
    assert "Exact authored composition" not in prompt
    assert "Lyra at the mark." not in prompt
    assert "[cast]" not in prompt
    assert "polished studio spectacle" not in prompt
    assert "palette_roles" not in prompt
    assert "vis_warm_tobacco_brown" not in prompt
    assert "position / staging" not in prompt
    assert "staging=" not in prompt
    assert "register=" not in prompt
    assert "register (aes)" not in prompt
    assert not any(line.strip().casefold() == "place" for line in prompt.splitlines())
    assert "subloc_studio" not in prompt
    assert "frame_id=frame_001" not in prompt
    assert "REFERENCE PLAN" not in prompt
    assert '"start_s"' not in prompt


def test_v2_timestamped_direction_is_sent_as_the_prompt_body() -> None:
    package = _package()
    package["motion"]["direction"] = (
        "attribute-image-1\n"
        "0.00–2.00s: Medium shot in the control room. Lyra stands at the console, "
        "hands on the board, facing slightly toward camera. Soft practical overhead light.\n"
        "2.00–5.50s: She turns from the board as the spoken beat lands, weight settling. "
        "Camera holds the same medium frame.\n"
        "5.50–8.00s: Camera drifts toward the terminal-anchor framing. She reaches the mark.\n"
        "Overall style: Continuous live-action performance between the approved anchors. "
        "No on-screen text. Atmospheric room tone and expressed sfx only."
    )
    package["motion"]["timeline"] = [
        {"kind": "frame_hold", "start_s": 0.0, "end_s": 2.0, "frame_ids": ["frame_001"]},
        {"kind": "reaction", "start_s": 2.0, "end_s": 5.5},
        {"kind": "frame_transition", "start_s": 5.5, "end_s": 8.0, "frame_ids": ["frame_003"]},
    ]

    prompt = clip_owned_prompt(package)

    assert prompt.startswith("attribute-image-1")
    assert "0.00–2.00s: Medium shot in the control room." in prompt
    assert "2.00–5.50s: She turns from the board as the spoken beat lands" in prompt
    assert "Overall style: Continuous live-action" in prompt
    assert "0.00–2.00s: frame hold" not in prompt
    assert "Overall: Begin from OPENING_ANCHOR" not in prompt
    assert _PRIMARY_SPOKEN_LINE in prompt
    assert prompt.index("0.00–2.00s:") < prompt.index("1.00–2.50s:") < prompt.index("2.00–5.50s:")
    assert "dlg_001" not in prompt


def test_v2_mmss_clock_lines_are_timestamped_prose() -> None:
    package = _package()
    package["motion"]["direction"] = (
        "00:00-00:03s Abby walks through the door\n"
        "00:03-00:06s she sits"
    )
    package["motion"]["timeline"] = []

    prompt = clip_owned_prompt(package)

    assert "0.00–3.00s: Abby walks through the door" in prompt
    assert "0.00–6.00s: she sits" not in prompt
    assert "3.00–6.00s: she sits" in prompt
    assert "frame hold" not in prompt
    assert "[MOTION TIMELINE" not in prompt


def test_v2_timestamped_direction_is_sliced_for_overflow_windows() -> None:
    package = _package()
    package["duration_s"] = 14
    package["motion"]["direction"] = (
        "attribute-image-1\n"
        "0.00–10.00s: Hold the opening mark under the approved light.\n"
        "10.00–14.00s: Camera settles on the terminal-anchor framing.\n"
        "Overall style: Continuous live-action. No on-screen text."
    )
    package["motion"]["timeline"] = [
        {"kind": "frame_hold", "start_s": 0.0, "end_s": 10.0},
        {"kind": "frame_transition", "start_s": 10.0, "end_s": 14.0},
    ]

    primary_s, prompts, durations = _v2_primary_overflow_transport(package, 14)

    assert primary_s == 10
    assert durations == (4.0,)
    assert "attribute-image-1" not in prompts[0]
    assert "0.00–4.00s: Camera settles on the terminal-anchor framing." in prompts[0]
    assert "Hold the opening mark" not in prompts[0]
    assert "Overall style: Continuous live-action." in prompts[0]
    assert "Keep going." not in prompts[0]


def test_v2_provider_prompt_keeps_frame_light_to_one_short_clause() -> None:
    package = _package()
    package["opening_anchor_context"]["image_package"] = {
        "prompt": (
            "light\n"
            "hour=night; light=Single practical overhead fixture, harsh and "
            "directional from above; institutional fluorescent with warm "
            "tungsten spill on wood and console; no fill.; "
            "shadow=Hard short shadows beneath the console; "
            "temperature=Cool studio pallor; air=Cigarette haze; "
            "mood=Tense setup.\n"
        )
    }

    prompt = clip_owned_prompt(package)

    assert "Light: Single practical overhead fixture" in prompt
    assert "hour=night" not in prompt
    assert "shadow=" not in prompt
    assert "Cigarette haze" not in prompt
    assert "Tense setup" not in prompt
    light_line = next(line for line in prompt.splitlines() if line.startswith("Light:"))
    assert len(light_line) <= 80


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


def _write_rgb(path: Path, color: tuple[int, int, int]) -> Path:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), color).save(path)
    return path


def test_v2_transport_stitches_cast_plates_into_one_sheet(tmp_path: Path) -> None:
    frames = [
        _write_rgb(tmp_path / "frame_1.png", (10, 10, 10)),
        _write_rgb(tmp_path / "frame_2.png", (20, 20, 20)),
    ]
    casts = [
        _write_rgb(tmp_path / "cast_a.png", (200, 0, 0)),
        _write_rgb(tmp_path / "cast_b.png", (0, 200, 0)),
        _write_rgb(tmp_path / "cast_c.png", (0, 0, 200)),
    ]
    place = _write_rgb(tmp_path / "place.png", (80, 80, 80))
    rows = [
        {"role": "frame", "frame_id": "frame_1", "path": frames[0]},
        {"role": "frame", "frame_id": "frame_2", "path": frames[1]},
        {"role": "cast", "path": casts[0]},
        {"role": "cast", "path": casts[1]},
        {"role": "extra", "path": casts[2]},
        {"role": "place", "path": place},
    ]
    item = SimpleNamespace(
        identity="clip_scene_0004_0001",
        package={
            "clip_id": "clip_scene_0004_0001",
            "frames": [{"frame_id": "frame_1"}, {"frame_id": "frame_2"}],
        },
        bindings=SimpleNamespace(items=rows),
    )

    transported = _v2_transport_reference_paths(tmp_path, item)
    sheet = tmp_path / "video" / "ref_packs" / "clip_scene_0004_0001" / "cast_sheet.jpg"

    assert transported == [frames[0], frames[1], sheet, place]
    assert sheet.is_file()
    assert sheet.stat().st_size > 0
    assert _v2_ordered_reference_paths(tmp_path, item) == [
        frames[0],
        frames[1],
        casts[0],
        casts[1],
        casts[2],
        place,
    ]


def test_provider_prompt_collapses_cast_refs_onto_one_sheet_slot() -> None:
    package = _package()
    package["references"]["required"].extend(
        [
            {"reference_id": "state_lyra", "role": "cast_state", "required": True},
            {"reference_id": "state_lyron", "role": "cast_state", "required": True},
            {"reference_id": "loc_bridge", "role": "location_reference", "required": True},
        ]
    )

    block = v2_reference_order_block(package)

    assert "frames[0] -> image1: role=opening_anchor; reference_id=frame_001" in block
    assert "cast identity sheet -> image4:" in block
    assert "reference_id=state_lyra" in block
    assert "reference_id=state_lyron" in block
    assert "required[5] -> image5: role=location_reference; reference_id=loc_bridge" in block
    assert "required[3] -> image4: role=cast_state" not in block
