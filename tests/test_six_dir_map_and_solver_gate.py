"""Six-direction screen->world mapping, and the directional engine opt-in gate."""

from __future__ import annotations

import pytest

from pipeline.graph.directional import directional_engine_enabled
from pipeline.graph.prompt_assembler.core import (
    SPATIAL_WORLD_MAP,
    _resolve_world_position,
)
from pipeline.spatial.location_contract import SIX_DIR_VIEW_KEYS


class TestSixDirectionWorldMap:
    def test_every_story_atom_direction_resolves(self):
        """The diagonals used to miss the table and silently return None."""
        for direction in SIX_DIR_VIEW_KEYS:
            assert direction in SPATIAL_WORLD_MAP, direction
            assert _resolve_world_position(direction, "frame_left_third") is not None
            assert _resolve_world_position(direction, "frame_right_third") is not None

    def test_legacy_cardinals_are_unchanged(self):
        """Purely additive: the 90-degree rows must keep their existing answers."""
        assert _resolve_world_position("north", "frame_left_third") == "west"
        assert _resolve_world_position("north", "frame_right_third") == "east"
        assert _resolve_world_position("east", "frame_left_third") == "north"
        assert _resolve_world_position("west", "frame_right_third") == "north"

    @pytest.mark.parametrize(
        "facing,left,right",
        [
            ("northeast", "north", "southeast"),
            ("southeast", "northeast", "south"),
            ("southwest", "south", "northwest"),
            ("northwest", "southwest", "north"),
        ],
    )
    def test_diagonals_follow_the_clockwise_rule(self, facing, left, right):
        """'right' is the next sector clockwise, 'left' the next counter-clockwise."""
        assert _resolve_world_position(facing, "frame_left_third") == left
        assert _resolve_world_position(facing, "frame_right_third") == right

    def test_behind_is_depth_into_frame_not_behind_camera(self):
        for direction in SIX_DIR_VIEW_KEYS:
            assert SPATIAL_WORLD_MAP[direction]["behind"] == direction

    def test_centre_has_no_world_side(self):
        assert _resolve_world_position("northeast", "frame_center") is None

    def test_camera_facing_prefix_is_still_stripped(self):
        assert _resolve_world_position("camera_facing_northeast", "frame_left_third") == "north"

    def test_unknown_direction_still_returns_none(self):
        assert _resolve_world_position("sideways", "frame_left_third") is None


class TestDirectionalEngineGate:
    def test_off_by_default(self, monkeypatch):
        """A default run must not re-solve what Story Atom already resolved."""
        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        assert directional_engine_enabled() is False

    def test_enabled_with_the_spatial_flag(self, monkeypatch):
        monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        assert directional_engine_enabled() is True

    def test_bypass_mode_wins_over_the_spatial_flag(self, monkeypatch):
        monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
        monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
        assert directional_engine_enabled() is False

    @pytest.mark.parametrize("value", ["0", "false", "no", "off"])
    def test_falsey_flag_values_keep_it_off(self, monkeypatch, value):
        monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", value)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        assert directional_engine_enabled() is False

    def test_solve_returns_none_when_gated_off(self, monkeypatch):
        """The root of every engine path short-circuits, so callers no-op."""
        from pipeline.graph.directional_bridge import solve_frame_geometry

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        called = {"build": False}

        import pipeline.graph.directional_bridge as bridge

        def _fail(*_a, **_k):
            called["build"] = True
            raise AssertionError("engine inputs must not be built when gated off")

        monkeypatch.setattr(bridge, "build_engine_inputs", _fail)
        assert solve_frame_geometry(object(), object()) is None
        assert called["build"] is False

    def test_apply_returns_none_when_gated_off(self, monkeypatch):
        """apply_frame_geometry is what overwrote camera_facing and blocking."""
        from pipeline.graph.directional_bridge import apply_frame_geometry

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        assert apply_frame_geometry(object(), "f_001") is None
