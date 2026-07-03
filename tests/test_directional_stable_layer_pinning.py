"""Phase B — PR 2: CLAIMED props are PINNED to the floorplan stable layer.

The structural fix for shot-to-shot positional drift: a prop CLAIMED on a
floorplan object derives its position ONLY from the floorplan (host-object coords,
a named mark, or a literal override) — never from a per-frame placement. So the
same prop lands at the SAME coordinates in every shot of a scene, with zero
per-shot input. These tests pin that invariant + the supporting behaviors:

  - the pinned engine entity is identical across frames with different cameras and
    different per-frame placements (node-independent — proves the engine INPUT is
    stable, which a deterministic engine turns into a stable solve);
  - a per-frame placement of a claimed prop is DROPPED (the stable layer wins);
  - a mark `home` emits an `anchor` (not a `pos`) so the engine resolves the mark;
  - a DANGLING `home` self-heals to the host object's coords (never a silent (0,0));
  - MORPHEUSWIRE_STABLE_LAYER=0 restores the legacy per-frame placement behavior;
  - end-to-end: a real engine solve yields IDENTICAL world coords across shots.
"""

from __future__ import annotations

import types

import pytest

from pipeline.graph.directional_bridge import build_engine_inputs
from pipeline.graph.schema_support import (
    CameraIntent,
    EntityPlacement,
    Floorplan,
    FloorplanClaimedProp,
    FloorplanMark,
    FloorplanObject,
    FrameSceneIntent,
)

# Normalized AUTHORED coords (+z = north). The bridge flips z at the authoring ->
# engine boundary (_to_world_z), so authored z=0.2 in an 8x6 room lands at engine
# world z = -(0.2 * 3.0) = -0.6.
_HOST_X, _HOST_Z = 0.0, 0.2          # normalized; in an 8x6 room -> world (0.0, -0.6)
_MARK_X, _MARK_Z = -0.5, 0.2          # -> world (-2.0, -0.6)


def _engine_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider

        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: BLE001
        return False


def _floorplan(*, home: str = "", home_x=None, home_z=None) -> Floorplan:
    """A go board claiming `prop_stones`, plus a `west_seat` mark to anchor to."""
    claim = FloorplanClaimedProp(
        prop_id="prop_stones", home=home, home_x=home_x, home_z=home_z,
        shape="low_box", size="small",
    )
    return Floorplan(
        grid_width=8.0,
        grid_depth=6.0,
        objects=[
            FloorplanObject(
                object_id="obj_go_board", name="go board", desc="a low go board",
                x=_HOST_X, z=_HOST_Z, landmark=True, shape="low_box", size="small",
                claimed_props=[claim],
            )
        ],
        marks=[FloorplanMark(mark_id="west_seat", x=_MARK_X, z=_MARK_Z, desc="seat")],
    )


def _location(fp: Floorplan):
    return types.SimpleNamespace(floorplan=fp, location_id="loc_pavilion")


def _frame(camera: CameraIntent, placements):
    return types.SimpleNamespace(
        scene_intent=FrameSceneIntent(placements=placements, camera=camera)
    )


def _entity(entities, eid):
    return next((e for e in entities if e.get("id") == eid), None)


def _assert_pos(pos, x, z):
    # _to_world multiplies normalized coords by half-extents -> floating point
    # (0.2 * 3.0 == 0.6000000000000001), so compare with tolerance.
    assert pos is not None and pos["x"] == pytest.approx(x) and pos["z"] == pytest.approx(z), \
        f"expected ~({x}, {z}), got {pos}"


# Three genuinely different shots — different cameras AND different cast blocking,
# none of them placing prop_stones.
def _shots():
    return [
        _frame(CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"),
               [EntityPlacement(entity_id="cast_a", x=-0.4, z=0.0, facing="north")]),
        _frame(CameraIntent(mode="focus", on="cast_a", ots="cast_b"),
               [EntityPlacement(entity_id="cast_a", x=0.6, z=0.3, facing="cast_b"),
                EntityPlacement(entity_id="cast_b", x=-0.6, z=-0.2, facing="cast_a")]),
        _frame(CameraIntent(mode="global", x=0.9, z=0.0, facing="east"),
               [EntityPlacement(entity_id="cast_b", x=0.2, z=0.5, facing="west")]),
    ]


# ── stable input: the pinned entity is identical across shots (no engine) ─────


def test_claimed_prop_pinned_entity_identical_across_shots(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan(home="")  # sit on the host object
    pins = []
    for frame in _shots():
        _env, entities, _cam = build_engine_inputs(_location(fp), frame)
        prop = _entity(entities, "prop_stones")
        assert prop is not None, "claimed prop must be injected even with no placement"
        pins.append(prop)
    first = pins[0]
    for other in pins[1:]:
        assert other == first, "pinned prop entity must be byte-identical across shots"
    # host coords: normalized (0.0, 0.2) in an 8x6 room -> world (0.0, -0.6) (z flipped)
    _assert_pos(first["pos"], 0.0, -0.6)
    assert "anchor" not in first


def test_per_frame_placement_of_claimed_prop_is_dropped(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan(home="")
    # A shot that DOES try to place prop_stones somewhere far from its home.
    frame = _frame(
        CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"),
        [EntityPlacement(entity_id="cast_a", x=-0.4, z=0.0, facing="north"),
         EntityPlacement(entity_id="prop_stones", x=0.9, z=-0.9, shape="box", size="large")],
    )
    _env, entities, _cam = build_engine_inputs(_location(fp), frame)
    stones = [e for e in entities if e.get("id") == "prop_stones"]
    assert len(stones) == 1, "exactly one prop_stones — the per-frame placement is dropped"
    _assert_pos(stones[0]["pos"], 0.0, -0.6)  # pinned to host, not the placement coord


def test_mark_home_emits_anchor_not_pos(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan(home="west_seat")
    env, entities, _cam = build_engine_inputs(_location(fp), _shots()[0])
    prop = _entity(entities, "prop_stones")
    assert prop["anchor"] == "west_seat", "a resolvable mark home emits an anchor"
    assert "pos" not in prop, "must NOT also emit pos (pos shadows anchor in the engine)"
    assert any(m["id"] == "west_seat" for m in env["marks"]), "mark seeded into env registry"


def test_literal_home_override_wins(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan(home="west_seat", home_x=0.5, home_z=-0.5)  # literal beats the mark
    _env, entities, _cam = build_engine_inputs(_location(fp), _shots()[0])
    prop = _entity(entities, "prop_stones")
    _assert_pos(prop["pos"], 2.0, 1.5)  # (0.5*4, -(-0.5*3)) — z flipped
    assert "anchor" not in prop


def test_dangling_home_self_heals_to_host(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan(home="ghost_mark_that_does_not_exist")
    _env, entities, _cam = build_engine_inputs(_location(fp), _shots()[0])
    prop = _entity(entities, "prop_stones")
    # A dangling anchor would make the engine silently center the prop at (0,0);
    # instead we fall back to the host object's coords.
    assert "anchor" not in prop, "must not emit a dangling anchor"
    _assert_pos(prop["pos"], 0.0, -0.6)  # self-healed to host coords


def test_claim_on_cast_id_is_ignored(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    # claimed_props are for PROPS; an author-error claim on a cast id must NOT pin
    # the cast member as a prop or drop its real placement.
    fp = Floorplan(
        grid_width=8.0, grid_depth=6.0,
        objects=[FloorplanObject(
            object_id="obj_go_board", name="go board", desc="board",
            x=_HOST_X, z=_HOST_Z, landmark=True, shape="low_box", size="small",
            claimed_props=[FloorplanClaimedProp(prop_id="cast_a")],
        )],
    )
    frame = _frame(CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"),
                   [EntityPlacement(entity_id="cast_a", x=0.5, z=0.5, facing="north")])
    _env, entities, _cam = build_engine_inputs(_location(fp), frame)
    cast = [e for e in entities if e.get("id") == "cast_a"]
    assert len(cast) == 1, "cast_a present exactly once"
    assert cast[0]["kind"] == "cast", "cast_a stays a CAST from its placement, not pinned as a prop"
    _assert_pos(cast[0]["pos"], 2.0, -1.5)  # honors the placement (0.5*4, -(0.5*3)), not host


def test_gate_off_restores_legacy_per_frame_placement(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_STABLE_LAYER", "0")
    fp = _floorplan(home="")
    # With the gate OFF, a per-frame placement of a claimed prop is HONORED, and no
    # pinned entity is injected.
    frame = _frame(
        CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"),
        [EntityPlacement(entity_id="prop_stones", x=0.9, z=-0.9, shape="box", size="large")],
    )
    _env, entities, _cam = build_engine_inputs(_location(fp), frame)
    stones = [e for e in entities if e.get("id") == "prop_stones"]
    assert len(stones) == 1
    _assert_pos(stones[0]["pos"], 3.6, 2.7)  # legacy: placement wins (0.9*4, -(-0.9*3))
    # And with no placement at all, nothing is injected (claimed layer ignored).
    bare = _frame(CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"), [])
    _e2, ents2, _c2 = build_engine_inputs(_location(fp), bare)
    assert _entity(ents2, "prop_stones") is None


# ── end-to-end: a real engine solve yields identical world coords every shot ──


@pytest.mark.skipif(not _engine_available(), reason="directional engine (node) unavailable")
@pytest.mark.parametrize("home,expected", [("", {"x": 0.0, "z": -0.6}),
                                           ("west_seat", {"x": -2.0, "z": -0.6})])
def test_claimed_prop_solves_to_identical_world_pos_across_shots(home, expected, monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    from pipeline.directional import DirectionalProvider

    provider = DirectionalProvider()
    fp = _floorplan(home=home)
    solved_positions = []
    for frame in _shots():
        env, entities, camera = build_engine_inputs(_location(fp), frame)
        solve = provider.solve_frame(env, entities, camera)
        prop = _entity(solve.get("entities", []), "prop_stones")
        assert prop is not None
        solved_positions.append(prop.get("world_pos"))
    assert all(p == solved_positions[0] for p in solved_positions), \
        f"prop_stones must solve to identical world_pos every shot; got {solved_positions}"
    assert solved_positions[0] == expected
