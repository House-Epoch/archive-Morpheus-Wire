"""Single-frame SA prompt assembly (product frame_handler, not six-camera)."""

from __future__ import annotations

from pipeline.graph.v5.models import (
    FrameAuthoredCamera,
    FrameCastBlocking,
    FrameNode,
    FramePropBlocking,
)
from pipeline.frame_prompt_preset import frame_still_hidden_instruction
from pipeline.storyatom.frame_prompt import (
    assemble_frame_packet_sheet,
    assemble_storyatom_shot_prompt,
)


def _frame() -> FrameNode:
    return FrameNode(
        frame_id="frame_beat_scene_1_01_evt_1",
        beat_id="beat_scene_1_01",
        scene_id="scene_1",
        image_prompt="Lila turns from the desk as Marco enters with rain on his jacket.",
        authored_camera=FrameAuthoredCamera(
            angle="eye-level, slightly low",
            focus="soft on Lila, sharp on Marco",
            focal_length="35mm equivalent",
        ),
        cast_blocking=[
            FrameCastBlocking(
                cast_id="cast_1",
                age_id="age_1",
                state_id="state_1",
                action="turns from desk",
                ground_depth="midground",
                facing="toward door",
                pose="standing",
                appearance_note="olive coat",
            )
        ],
        prop_blocking=[
            FramePropBlocking(prop_id="prop_1", state_id="state_2", note="compass in hand")
        ],
        time_of_day_note="dusk",
        atmosphere="Rain against the window; distant harbor horns.",
    )


def test_assemble_storyatom_shot_prompt_contains_only_authored_shot_direction() -> None:
    text = assemble_storyatom_shot_prompt(
        _frame(),
        media_style_prefix="live action cinematic",
        location_name="Pier office",
        location_description="rain-streaked window",
        cast_names={"cast_1": "Lila Chen"},
        prop_names={"prop_1": "Brass compass"},
    )
    # The prompt leads with the active hidden instruction, then the media style
    # prefix, then the frame slice -- the "[hidden instruction]{media_style}
    # {frame slice}" shape assemble_storyatom_shot_prompt documents. This used
    # to assert the literal "cinematic still" from the retired N1F instruction;
    # 321b2ae swapped that for the frame_handler lead and updated the classic
    # assembler's tests but not this one.
    assert text.startswith(frame_still_hidden_instruction())
    assert "live action cinematic" in text
    assert "Lila turns from the desk" in text
    assert "eye-level" in text
    assert "dusk" in text
    assert "Atmosphere: Rain against the window; distant harbor horns." in text
    assert "olive coat" not in text
    assert "cast_1" not in text
    assert "state_1" not in text
    assert "prop_1" not in text
    assert "Pier office" not in text
    assert "rain-streaked window" not in text


def test_frame_packet_sheet_is_compact_and_structured() -> None:
    sheet = assemble_frame_packet_sheet(
        _frame(),
        cast_names={"cast_1": "Lila Chen"},
        prop_names={"prop_1": "Brass compass"},
    )
    assert "FRAME frame_beat_scene_1_01_evt_1" in sheet
    assert "ANGLE: eye-level" in sheet
    assert "TOD: dusk" in sheet
    assert "ATMOSPHERE: Rain against the window; distant harbor horns." in sheet
    assert "CAST Lila Chen" in sheet
    assert "PROP Brass compass" in sheet
    assert "age=age_1" not in sheet
    assert "state=state_1" not in sheet
    assert "olive coat" not in sheet
