"""Product frame_handler spatial-off preset (Morpheuswire.io.md)."""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.frame_prompt_preset import (
    FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION,
    frame_no_spatial_hidden_instruction,
    frame_still_hidden_instruction,
)
from pipeline.storyatom.frame_prompt import assemble_storyatom_shot_prompt


def test_frame_no_spatial_template_loads_product_mandates() -> None:
    text = frame_no_spatial_hidden_instruction()
    assert text.startswith("[get a new image existing in the world")
    assert "NEVER reproduce multi-panel grid layout from location refs" in text
    assert "canonical cast_state references" in text
    assert "canonical cast reference images are the sole appearance authority" in text
    assert "low confidence guidance" not in text
    # Module file and fallback constant stay aligned.
    assert text == FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION.strip() or text.startswith(
        FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION[:40]
    )


def test_storyatom_shot_prompt_uses_no_spatial_lead() -> None:
    frame = SimpleNamespace(
        image_prompt="Wide of the hangar doors opening",
        authored_camera=SimpleNamespace(
            angle="low angle",
            focus="doors",
            focal_length="35mm",
        ),
        time_of_day_note="dawn",
        atmosphere="Ground crew carts rattle past the hangar mouth.",
        cast_blocking=[
            SimpleNamespace(
                cast_id="cast_a",
                age_id="adult",
                state_id="flight_suit",
                action="watching",
                ground_depth="midground",
                facing="profile",
                pose="standing",
                appearance_note="",
                interaction_with=None,
            )
        ],
        prop_blocking=[],
        frame_id="f_001",
        source_event_id="ev_1",
        source_frame_id="",
        beat_id="b_1",
        scene_id="sc_1",
    )
    prompt = assemble_storyatom_shot_prompt(
        frame,
        media_style_prefix="anime cel-shaded film still",
        location_name="Hangar Bay",
        location_description="vast open hangar",
    cast_names={"cast_a": "Ava"},
    )
    assert prompt.startswith(frame_still_hidden_instruction())
    assert "anime cel-shaded film still" in prompt
    assert "Shot: Wide of the hangar doors opening" in prompt
    assert "Camera: low angle; doors; 35mm" in prompt
    assert "Atmosphere: Ground crew carts rattle past the hangar mouth." in prompt
    assert "cast_a" not in prompt
    assert "adult" not in prompt
    assert "flight_suit" not in prompt
    assert "Ava" not in prompt
    assert "Hangar Bay" not in prompt
    assert "NEVER reproduce multi-panel grid layout" in prompt
    # Old lead must not ship.
    assert "Generate a cinematic still of a" not in prompt
