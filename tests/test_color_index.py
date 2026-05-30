"""STEP 1(c) — entity identity / color registry determinism + distinctness.

Verifies pipeline/graph/color_index.py:
  * build_identity_registry is DETERMINISTIC (same inputs -> same colors),
  * assigns visually-distinct colors (no collision within a scene),
  * keeps the cast family and the object family separable,
  * honors `overrides` to pin a node to a named color (Mei->blue, Lin->crimson),
  * color_key_line produces the expected legend format.
"""

from __future__ import annotations

from pipeline.graph.color_index import (
    CAST_PALETTE,
    OBJECT_PALETTE,
    build_identity_registry,
    color_key_line,
)


def test_registry_is_deterministic() -> None:
    cast = ["cast_mei", "cast_lin", "cast_go"]
    props = ["prop_board", "prop_cup"]
    sets = ["obj_table"]
    a = build_identity_registry(cast, props, sets)
    b = build_identity_registry(cast, props, sets)
    assert a == b, "same inputs must yield the same registry"
    # Color is stable per node across calls.
    assert a["cast_mei"]["color"] == b["cast_mei"]["color"]


def test_colors_distinct_within_a_scene() -> None:
    cast = ["cast_mei", "cast_lin", "cast_go"]
    props = ["prop_board", "prop_cup"]
    sets = ["obj_table"]
    reg = build_identity_registry(cast, props, sets)
    hexes = [reg[n]["color"]["hex"] for n in reg]
    assert len(hexes) == len(set(hexes)), "no two entities share a color in a small scene"


def test_cast_and_object_families_distinct() -> None:
    cast = ["cast_mei", "cast_lin"]
    props = ["prop_board"]
    sets = ["obj_table"]
    reg = build_identity_registry(cast, props, sets)

    cast_colors = {reg["cast_mei"]["color"]["hex"], reg["cast_lin"]["color"]["hex"]}
    object_colors = {reg["prop_board"]["color"]["hex"], reg["obj_table"]["color"]["hex"]}
    # Cast draws from CAST_PALETTE; props/set_objects from OBJECT_PALETTE.
    cast_palette_hexes = {h for _, h in CAST_PALETTE}
    object_palette_hexes = {h for _, h in OBJECT_PALETTE}
    assert cast_colors <= cast_palette_hexes
    assert object_colors <= object_palette_hexes
    # The two families never overlap, so a cast shape can't be confused for a prop.
    assert cast_colors.isdisjoint(object_colors)


def test_types_are_tagged() -> None:
    reg = build_identity_registry(["cast_mei"], ["prop_board"], ["obj_table"])
    assert reg["cast_mei"]["type"] == "cast"
    assert reg["prop_board"]["type"] == "prop"
    assert reg["obj_table"]["type"] == "set_object"


def test_overrides_pin_named_colors() -> None:
    reg = build_identity_registry(
        ["cast_mei", "cast_lin", "cast_go"],
        ["prop_board"],
        names={"cast_mei": "Mei", "cast_lin": "Lin", "prop_board": "Go Board"},
        overrides={"cast_mei": "blue", "cast_lin": "crimson"},
    )
    assert reg["cast_mei"]["color"]["name"] == "blue"
    assert reg["cast_lin"]["color"]["name"] == "crimson"
    # The pinned colors match the palette hexes.
    cast_by_name = {n: h for n, h in CAST_PALETTE}
    assert reg["cast_mei"]["color"]["hex"] == cast_by_name["blue"]
    assert reg["cast_lin"]["color"]["hex"] == cast_by_name["crimson"]
    # Auto-assigned node still distinct from the pinned ones.
    auto = reg["cast_go"]["color"]["name"]
    assert auto not in {"blue", "crimson"}


def test_overrides_reserve_color_and_avoid_collision() -> None:
    """A pinned color is reserved so auto-assigned nodes never reuse it."""
    pinned = build_identity_registry(
        ["c1", "c2", "c3"], [], overrides={"c1": "gold"}
    )
    assert pinned["c1"]["color"]["name"] == "gold"
    # No other node steals the pinned color, and all colors stay distinct.
    names = [pinned[n]["color"]["name"] for n in ("c1", "c2", "c3")]
    assert names.count("gold") == 1
    assert len(set(names)) == 3
    # Deterministic: same inputs reproduce the same assignment.
    assert build_identity_registry(["c1", "c2", "c3"], [], overrides={"c1": "gold"}) == pinned


def test_unknown_override_color_falls_back_to_auto() -> None:
    reg = build_identity_registry(["c1"], [], overrides={"c1": "not_a_color"})
    # Unknown override name is ignored -> node auto-assigns from the palette.
    assert reg["c1"]["color"]["name"] in {n for n, _ in CAST_PALETTE}


def test_wraps_when_more_entities_than_palette() -> None:
    n = len(CAST_PALETTE) + 3
    ids = [f"c{i}" for i in range(n)]
    reg = build_identity_registry(ids, [])
    # Every entity gets a color (wrap with index % len(palette)).
    assert all("hex" in reg[i]["color"] for i in ids)
    # The (len+0)th wraps back to the first palette color.
    assert reg[ids[len(CAST_PALETTE)]]["color"] == reg[ids[0]]["color"]


def test_color_key_line_format() -> None:
    reg = build_identity_registry(
        ["cast_mei", "cast_lin"],
        ["prop_board"],
        names={"cast_mei": "Mei", "cast_lin": "Lin", "prop_board": "Go Board"},
        overrides={"cast_mei": "blue", "cast_lin": "crimson"},
    )
    line = color_key_line(reg, ["cast_mei", "cast_lin", "prop_board"])
    assert line.startswith(
        "Blocking color key (match each colored shape to the named subject): "
    )
    assert "Mei = blue" in line
    assert "Lin = crimson" in line
    assert "Go Board = sage" in line
    # Order follows visible_ids.
    assert line.index("Mei = blue") < line.index("Lin = crimson") < line.index("Go Board = sage")


def test_color_key_line_empty_when_nothing_visible() -> None:
    reg = build_identity_registry(["cast_mei"], [])
    assert color_key_line(reg, []) == ""
    # Visible ids that aren't registered are skipped entirely.
    assert color_key_line(reg, ["unknown_node"]) == ""
