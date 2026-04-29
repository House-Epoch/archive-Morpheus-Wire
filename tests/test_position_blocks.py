from __future__ import annotations

from types import SimpleNamespace

from graph.position_blocks import CastPositionBlock, LocationPositionBlock, PropPositionBlock


def test_cast_position_block_token() -> None:
    cast_node = SimpleNamespace(cast_id="cast_mei")
    cast_state = SimpleNamespace(
        cast_id="cast_mei",
        active_state_tag="injured",
        screen_position="frame_right",
        facing_direction="profile_left",
        eye_direction="downward",
        looking_at="prop_letter",
    )

    token = CastPositionBlock.build_token(cast_node, cast_state)

    assert token == "///castmei_injured_variant-injured_frame-right_face-profile-left_head-turned-downward_looking-at-prop-letter"


def test_prop_position_block_token() -> None:
    prop_node = SimpleNamespace(name="Sealed Letter")
    prop_state = SimpleNamespace(
        prop_id="prop_letter",
        screen_position="frame_center",
        holder_cast_id="cast_mei",
        condition="open",
        spatial_position="in_hand",
    )

    token = PropPositionBlock.build_token(prop_node, prop_state)

    assert token == "///prop-sealed-letter_frame-center_to-cast-cast-mei_open-in-hand"


def test_location_position_block_token() -> None:
    location_node = SimpleNamespace(
        name="Old Library",
        directions={"east": {"key_features": ["Large bookshelf"]}},
    )
    location_state = SimpleNamespace(
        location_id="loc_library",
        condition_modifiers=["populated with students"],
    )

    token = LocationPositionBlock.build_token(location_node, location_state, "east")

    assert token == "///location-old-library_East-View_large-bookshelf_populated-with-students"
