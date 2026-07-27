"""Six-direction screen->world mapping, and the directional engine opt-in gate."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.graph.directional import directional_engine_enabled
from pipeline.graph.prompt_assembler.core import (
    SIX_DIR_WORLD_MAP,
    SPATIAL_WORLD_MAP,
    _resolve_world_position,
)
from pipeline.spatial.location_contract import SIX_DIR_VIEW_KEYS


class TestSixDirectionWorldMap:
    def test_every_story_atom_direction_resolves(self):
        """The diagonals used to miss the table and silently return None."""
        for direction in SIX_DIR_VIEW_KEYS:
            assert direction in SIX_DIR_WORLD_MAP, direction
            assert _resolve_world_position(direction, "frame_left_third", six_dir=True)
            assert _resolve_world_position(direction, "frame_right_third", six_dir=True)

    def test_north_and_south_differ_between_the_two_vocabularies(self):
        """They belong to both, so one shared table cannot serve both."""
        assert _resolve_world_position("north", "frame_right_third") == "east"
        assert _resolve_world_position("north", "frame_right_third", six_dir=True) == "northeast"
        assert _resolve_world_position("south", "frame_right_third") == "west"
        assert _resolve_world_position("south", "frame_right_third", six_dir=True) == "southwest"

    def test_six_dir_table_is_a_closed_clockwise_ring(self):
        order = ("north", "northeast", "southeast", "south", "southwest", "northwest")
        for index, facing in enumerate(order):
            assert SIX_DIR_WORLD_MAP[facing]["right"] == order[(index + 1) % 6]
            assert SIX_DIR_WORLD_MAP[facing]["left"] == order[(index - 1) % 6]

    def test_diagonals_resolve_even_without_the_six_dir_flag(self):
        """A caller that forgets the flag still gets an answer, not None."""
        assert _resolve_world_position("northeast", "frame_right_third") == "southeast"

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
        assert _resolve_world_position(facing, "frame_left_third", six_dir=True) == left
        assert _resolve_world_position(facing, "frame_right_third", six_dir=True) == right

    def test_behind_is_depth_into_frame_not_behind_camera(self):
        for direction in SIX_DIR_VIEW_KEYS:
            assert SIX_DIR_WORLD_MAP[direction]["behind"] == direction
        for direction in SPATIAL_WORLD_MAP:
            assert SPATIAL_WORLD_MAP[direction]["behind"] == direction

    def test_centre_has_no_world_side(self):
        assert _resolve_world_position("northeast", "frame_center", six_dir=True) is None

    def test_camera_facing_prefix_is_still_stripped(self):
        assert (
            _resolve_world_position("camera_facing_northeast", "frame_left_third", six_dir=True)
            == "north"
        )

    def test_frame_vocabulary_is_detected_from_the_camera_edge(self):
        from pipeline.graph.prompt_assembler.core import _frame_uses_six_dir_facing

        legacy = SimpleNamespace(camera=SimpleNamespace(facing_view="", facing_direction=""))
        story_atom = SimpleNamespace(camera=SimpleNamespace(facing_view="north_view", facing_direction="north"))
        assert _frame_uses_six_dir_facing(legacy) is False
        assert _frame_uses_six_dir_facing(story_atom) is True
        assert _frame_uses_six_dir_facing(SimpleNamespace()) is False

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


class TestBlockingReferenceOptIn:
    """MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE is standalone, not a second flag."""

    def test_blocking_reference_flag_is_independent_of_the_spatial_flag(self, monkeypatch):
        from pipeline.graph.directional import (
            directional_engine_enabled,
            frame_blocking_reference_enabled,
        )

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
        assert frame_blocking_reference_enabled() is True
        # The solver stays off — only the POV render is re-enabled.
        assert directional_engine_enabled() is False

    def test_render_still_runs_on_the_standalone_opt_in(self, monkeypatch, tmp_path):
        """Gating the render on the spatial flag alone broke this documented path."""
        import pipeline.graph.directional_bridge as bridge

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")

        frame = SimpleNamespace(scene_intent=object(), location_id="loc_1")
        location = SimpleNamespace(floorplan=object())
        graph = SimpleNamespace(frames={"f_001": frame})
        monkeypatch.setattr(bridge, "resolve_floorplan_location", lambda *_a: location)

        reached = {"inputs": False}

        def _mark(*_a, **_k):
            reached["inputs"] = True
            return None

        monkeypatch.setattr(bridge, "build_engine_inputs", _mark)
        bridge.render_frame_blocking(graph, "f_001", str(tmp_path))
        assert reached["inputs"] is True

    def test_render_is_gated_when_neither_flag_is_set(self, monkeypatch, tmp_path):
        import pipeline.graph.directional_bridge as bridge

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)

        frame = SimpleNamespace(scene_intent=object(), location_id="loc_1")
        graph = SimpleNamespace(frames={"f_001": frame})
        monkeypatch.setattr(
            bridge, "resolve_floorplan_location", lambda *_a: SimpleNamespace(floorplan=object())
        )

        def _fail(*_a, **_k):
            raise AssertionError("engine inputs must not be built when gated off")

        monkeypatch.setattr(bridge, "build_engine_inputs", _fail)
        assert bridge.render_frame_blocking(graph, "f_001", str(tmp_path)) == {}

    def test_prompt_assembler_delegates_to_the_single_reader(self, monkeypatch):
        """One env reader, so the render gate and the assembler cannot drift."""
        from pipeline.graph.prompt_assembler.core import _frame_blocking_reference_enabled

        monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
        assert _frame_blocking_reference_enabled() is True
        monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "0")
        assert _frame_blocking_reference_enabled() is False


class TestNoSolverOnDefaultRuns:
    """Every 3D solve path stays off when spatial is off (grok review finding)."""

    def test_on_demand_native_grounding_is_gated(self, monkeypatch):
        from pipeline.graph.prompt_assembler.core import _directional_engine_on

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        assert _directional_engine_on() is False
        monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
        assert _directional_engine_on() is True

    def test_spatial_reference_flag_alone_does_not_start_the_engine(self, monkeypatch):
        """FRAME_SPATIAL_REFERENCE defaults ON, so it must not imply a solve."""
        from pipeline.graph.directional import directional_engine_enabled
        from pipeline.graph.prompt_assembler.core import _frame_spatial_reference_enabled

        monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
        monkeypatch.delenv("MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE", raising=False)
        assert _frame_spatial_reference_enabled() is True
        assert directional_engine_enabled() is False
