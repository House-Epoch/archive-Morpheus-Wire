"""STEP 2 — Floorplan JSON → location-grid conditioning.

Proves the location-grid handler turns an LLM-authored top-down floorplan into
(a) per-cardinal panel descriptions derived from the matching wall.desc +
openings + landmarks, and (b) a rough directional grid PNG rendered from the
deterministic directional engine — while leaving the legacy generic
preset-template path intact when no floorplan is present.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.graph.directional_bridge import build_env_from_floorplan, cardinal_camera
from pipeline.graph.schema_support import Floorplan
from pipeline.handlers.location_grid import (
    _GRID_CANVAS_H,
    _GRID_CANVAS_W,
    PRESET_TEMPLATES,
    build_grid_prompt,
    panels_from_floorplan,
    render_rough_floorplan_grid,
)


def _floorplan_dict() -> dict:
    return {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "walls": [
            {"side": "north", "desc": "tall stained-glass window wall",
             "openings": ["rose window", "side door"]},
            {"side": "south", "desc": "stone fireplace and mantel", "openings": []},
            {"side": "east", "desc": "floor-to-ceiling bookshelves",
             "openings": ["archway to the hall"]},
            {"side": "west", "desc": "oak-panelled portrait wall",
             "openings": ["double doors"]},
        ],
        "objects": [
            {"object_id": "obj_table", "desc": "long banquet table",
             "x": 0.0, "z": 0.1, "landmark": True},
            {"object_id": "obj_rug", "desc": "patterned floor rug",
             "x": 0.0, "z": 0.0, "landmark": False},
        ],
    }


# ── (a) per-cardinal panels from the floorplan ──────────────────────────────


def test_panels_from_floorplan_uses_matching_wall_per_cardinal() -> None:
    panels = panels_from_floorplan(_floorplan_dict())
    assert panels is not None
    by_dir = {p.direction: p for p in panels}
    assert set(by_dir) == {"NORTH", "EAST", "WEST", "SOUTH"}

    # Each panel's view text is built from ITS wall, not generic preset text.
    assert "north wall" in by_dir["NORTH"].view_desc
    assert "stained-glass window wall" in by_dir["NORTH"].view_desc
    assert "rose window" in by_dir["NORTH"].view_desc          # openings carried
    assert "fireplace" in by_dir["SOUTH"].view_desc
    assert "bookshelves" in by_dir["EAST"].view_desc
    assert "archway to the hall" in by_dir["EAST"].view_desc
    assert "portrait wall" in by_dir["WEST"].view_desc

    # Landmark objects (only the landmark=True ones) are surfaced; non-landmark
    # rug is not pushed as a "Key landmark".
    assert "banquet table" in by_dir["NORTH"].view_desc
    assert "Key landmarks" in by_dir["SOUTH"].view_desc
    assert "floor rug" not in by_dir["NORTH"].view_desc

    # Fixed 2x2 layout / label corners preserved.
    assert by_dir["NORTH"].position == "Top-left"
    assert by_dir["SOUTH"].label_corner == "top-left inner corner"


def test_panels_from_floorplan_returns_none_when_empty() -> None:
    assert panels_from_floorplan(None) is None
    assert panels_from_floorplan({}) is None
    assert panels_from_floorplan({"grid_width": 8.0, "walls": [], "objects": []}) is None


# ── build_grid_prompt: floorplan-driven vs legacy preset ────────────────────


def test_build_grid_prompt_uses_floorplan_panels_and_conditioning_note() -> None:
    fp = _floorplan_dict()
    prompt = build_grid_prompt(
        base_prompt="the great hall",
        template_type="interior",
        floorplan=fp,
        rough_grid_path="/tmp/rough_location_loc_hall_grid.png",
    )
    # Floorplan wall text wins over the generic interior preset text.
    assert "stained-glass window wall" in prompt
    assert "rose window" in prompt
    # Generic preset filler is NOT used when a floorplan drives the panels.
    assert "ambient lighting from this vantage point" not in prompt
    # STRICT cell-preserving conditioning instruction added when a rough grid is
    # supplied: the attached image is the exact 2x2 grid SKELETON, the model must
    # RETURN a 2x2 PRESERVING the cell layout + bold separator bars + N/E/W/S
    # labels, and the panels are mechanically cut along those separator boundaries.
    assert "2x2 grid SKELETON" in prompt
    assert "PRESERVE" in prompt
    assert "separator" in prompt
    assert "mechanically cut" in prompt
    # The skeleton defines geometry only, not final art style.
    assert "defines the geometry, not the final art style" in prompt
    # The fixed N/E/W/S corner labels are still requested on the returned grid.
    assert "N/E/W/S corner label" in prompt


def test_build_grid_prompt_preset_path_uses_rotate_in_place_and_protections() -> None:
    # No floorplan + no rough grid → the preset path, now framed rotate-in-place
    # with the continuity protections (this is the continuity fix).
    preset = build_grid_prompt(base_prompt="a windmill", template_type="exterior")
    # Generic preset panel text is rotate-in-place ("looking <dir> across the
    # location"), not the old orbit "front/right/left/back wide shot".
    assert "looking north across the location" in preset
    assert "front-facing wide establishing shot" not in preset
    # Rotate-in-place framing + the three continuity protections are present.
    assert "rotating to face each compass direction" in preset
    assert "Whatever lies to the LEFT in the NORTH view is the WEST view" in preset
    assert "CONTINUITY PROTECTIONS" in preset
    assert "share the north-east corner" in preset or "north-east corner" in preset
    assert "One light, one moment" in preset
    # ...and adds no conditioning-reference note when no rough grid is supplied.
    assert "reference image is attached" not in preset
    assert "SKELETON" not in preset
    # Unknown template with no floorplan still raises (legacy contract).
    with pytest.raises(ValueError):
        build_grid_prompt(base_prompt="x", template_type="does_not_exist")


def test_build_grid_prompt_floorplan_overrides_unknown_template() -> None:
    # A usable floorplan supplies panels even when template_type is unknown,
    # so the floorplan path never raises on an unrecognised preset.
    prompt = build_grid_prompt(
        base_prompt="the hall",
        template_type="does_not_exist",
        floorplan=_floorplan_dict(),
    )
    assert "bookshelves" in prompt


# ── bridge: floorplan-only env + cardinal cameras ───────────────────────────


def test_build_env_from_floorplan_maps_geometry() -> None:
    env = build_env_from_floorplan(Floorplan(**_floorplan_dict()), "loc_hall")
    assert env is not None
    assert env["id"] == "loc_hall"
    assert env["grid"] == {"width": 8.0, "depth": 6.0}
    assert {w["side"] for w in env["walls"]} == {"north", "south", "east", "west"}
    north = next(w for w in env["walls"] if w["side"] == "north")
    assert [o["desc"] for o in north["openings"]] == ["rose window", "side door"]
    assert {s["id"] for s in env["structures"]} == {"obj_table", "obj_rug"}
    assert build_env_from_floorplan(None, "loc_hall") is None


def test_cardinal_camera_places_camera_opposite_target_wall() -> None:
    env = build_env_from_floorplan(Floorplan(**_floorplan_dict()), "loc_hall")
    # Looking at the north wall → stand toward the +z (south) edge, face north.
    cam_n = cardinal_camera(env, "north")
    assert cam_n["mode"] == "global" and cam_n["facing"] == "north"
    assert cam_n["pos"]["z"] > 0
    cam_s = cardinal_camera(env, "south")
    assert cam_s["pos"]["z"] < 0 and cam_s["facing"] == "south"
    cam_e = cardinal_camera(env, "east")
    assert cam_e["pos"]["x"] < 0 and cam_e["facing"] == "east"
    cam_w = cardinal_camera(env, "west")
    assert cam_w["pos"]["x"] > 0 and cam_w["facing"] == "west"


def test_cardinal_camera_anchor_shifts_perpendicular_axis() -> None:
    """A SUB-location anchor shifts the cardinal camera along the axis PERPENDICULAR
    to its facing toward the sub's spot, leaving the wall-elevation retreat depth
    unchanged. north/south slide pos.x; east/west slide pos.z. anchor absent →
    byte-for-byte identical to the room-centered root camera."""
    env = build_env_from_floorplan(Floorplan(**_floorplan_dict()), "loc_hall")
    # grid 8x6 → half_w=4.0, half_d=3.0. _to_world(0.6, 4.0)=2.4 (within ±half_w).
    anchor = {"x": 0.6, "z": 0.0}

    base_n = cardinal_camera(env, "north")
    cam_n = cardinal_camera(env, "north", anchor)
    # facing north → lateral axis is x: pos.x shifts toward +x to the anchor,
    # retreat depth (pos.z) is unchanged.
    assert cam_n["pos"]["x"] == pytest.approx(2.4)
    assert cam_n["pos"]["x"] > base_n["pos"]["x"]
    assert cam_n["pos"]["z"] == pytest.approx(base_n["pos"]["z"])

    base_s = cardinal_camera(env, "south")
    cam_s = cardinal_camera(env, "south", anchor)
    assert cam_s["pos"]["x"] == pytest.approx(2.4)
    assert cam_s["pos"]["z"] == pytest.approx(base_s["pos"]["z"])

    # facing east/west → lateral axis is z: pos.z shifts, retreat (pos.x) unchanged.
    # Anchor z is AUTHORED (+z = north): z=0.5 means north of center, which in
    # ENGINE space (north = -z) is z = -1.5 (_to_world_z(0.5, half_d=3.0)).
    z_anchor = {"x": 0.0, "z": 0.5}
    base_e = cardinal_camera(env, "east")
    cam_e = cardinal_camera(env, "east", z_anchor)
    assert cam_e["pos"]["z"] == pytest.approx(-1.5)
    assert cam_e["pos"]["x"] == pytest.approx(base_e["pos"]["x"])
    base_w = cardinal_camera(env, "west")
    cam_w = cardinal_camera(env, "west", z_anchor)
    assert cam_w["pos"]["z"] == pytest.approx(-1.5)
    assert cam_w["pos"]["x"] == pytest.approx(base_w["pos"]["x"])


def test_cardinal_camera_anchor_clamped_to_room() -> None:
    """An out-of-range anchor is clamped to the room half-extent (never escapes
    the walls)."""
    env = build_env_from_floorplan(Floorplan(**_floorplan_dict()), "loc_hall")
    # x=5.0 normalized → _to_world(5.0, half_w=4.0)=20.0, clamped to +half_w=4.0.
    cam = cardinal_camera(env, "north", {"x": 5.0, "z": 0.0})
    assert cam["pos"]["x"] == pytest.approx(4.0)
    cam_neg = cardinal_camera(env, "north", {"x": -5.0, "z": 0.0})
    assert cam_neg["pos"]["x"] == pytest.approx(-4.0)


def test_cardinal_camera_no_anchor_identical_to_before() -> None:
    """anchor=None must be byte-for-byte identical to the room-centered camera, so
    root-location grids are unchanged by the sub-location addition."""
    env = build_env_from_floorplan(Floorplan(**_floorplan_dict()), "loc_hall")
    for facing in ("north", "east", "west", "south"):
        assert cardinal_camera(env, facing) == cardinal_camera(env, facing, None)


# ── (b) rough directional grid PNG render ───────────────────────────────────


def test_render_rough_floorplan_grid_writes_named_png(tmp_path: Path) -> None:
    out = render_rough_floorplan_grid(_floorplan_dict(), "loc_hall", tmp_path)
    # Engine render (3D capture, else SVG raster, else placeholder) must always
    # yield a 2x2 PNG at the documented path — never break the run.
    assert out is not None
    assert out.name == "rough_location_loc_hall_grid.png"
    assert out.parent == tmp_path / "locations"
    assert out.exists() and out.stat().st_size > 0
    from PIL import Image

    with Image.open(out) as im:
        # Four cells stitched onto the canonical high-res 16:9 canvas with bold
        # separator bands (single source of truth: the _GRID_* constants).
        assert im.size == (_GRID_CANVAS_W, _GRID_CANVAS_H)
        assert im.size == (1536, 864)


def test_render_rough_floorplan_grid_none_without_floorplan(tmp_path: Path) -> None:
    assert render_rough_floorplan_grid(None, "loc_hall", tmp_path) is None
    assert render_rough_floorplan_grid({}, "loc_hall", tmp_path) is None
    assert render_rough_floorplan_grid(
        {"walls": [], "objects": []}, "loc_hall", tmp_path
    ) is None
    # No locations/ dir or stray PNG created on the no-floorplan path.
    assert not (tmp_path / "locations").exists()


def test_render_rough_floorplan_grid_failsafe_on_engine_error(tmp_path: Path) -> None:
    # A provider that raises must NOT propagate; placeholder panels keep the
    # render alive (additive + fail-safe contract).
    class _Boom:
        def render_capture(self, *a, **k):
            raise RuntimeError("no node")

        def render_svg(self, *a, **k):
            raise RuntimeError("no node")

    out = render_rough_floorplan_grid(
        _floorplan_dict(), "loc_hall", tmp_path, provider=_Boom()
    )
    assert out is not None and out.exists()
    from PIL import Image

    with Image.open(out) as im:
        assert im.size == (_GRID_CANVAS_W, _GRID_CANVAS_H)
        assert im.size == (1536, 864)


def test_preset_templates_still_present() -> None:
    # Legacy presets remain registered (no regression of the fallback path).
    assert set(PRESET_TEMPLATES) >= {"exterior", "interior"}
