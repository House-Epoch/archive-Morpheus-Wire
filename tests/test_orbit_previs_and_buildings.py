"""Orbit previs pack + media3d building masses."""

from __future__ import annotations

import os

import numpy as np
import pytest


def test_orbit_pack_has_nine_distinct_azimuths():
    from pipeline.spatial.orbit_grid import build_orbit_pack, orbit_cell_keys

    env = {
        "grid": {"width": 10.0, "depth": 8.0},
        "buildings": [
            {"id": "bld_a", "pos": {"x": 2.0, "z": -1.0}, "w": 6.0, "d": 5.0, "h": 4.0}
        ],
    }
    pack = build_orbit_pack(env, location_id="loc_test", construct_hash="a" * 64)
    assert pack["mode"] == "orbit_facing_3x3"
    assert len(pack["cells"]) == 9
    assert tuple(c["key"] for c in pack["cells"]) == orbit_cell_keys()
    eyes = [(c["eye"]["x"], c["eye"]["y"], c["eye"]["z"]) for c in pack["cells"]]
    # not all eyes identical
    assert len(set(eyes)) >= 6
    for c in pack["cells"]:
        assert c["camera_hash"].startswith("sha256:")


def test_media3d_renders_buildings_change_pixels():
    from pipeline.spatial.media3d.render import render_labeled_frame

    base_env = {
        "grid": {"width": 12.0, "depth": 12.0},
        "walls": [],
        "structures": [],
        "buildings": [],
        "paths": [],
    }
    cam = {"eye": {"x": 0.0, "y": 4.0, "z": 10.0}, "look": {"x": 0.0, "y": 1.0, "z": 0.0}, "fov_deg": 55}
    empty = render_labeled_frame(
        {"location_id": "x", "env": base_env},
        [],
        cam,
        width=160,
        height=90,
        conditioning=True,
        show_labels=False,
    )
    with_bld = render_labeled_frame(
        {
            "location_id": "x",
            "env": {
                **base_env,
                "buildings": [
                    {
                        "id": "bld_shop",
                        "label": "shop",
                        "pos": {"x": 0.0, "z": 0.0},
                        "w": 5.0,
                        "d": 4.0,
                        "h": 6.0,
                    }
                ],
            },
        },
        [],
        cam,
        width=160,
        height=90,
        conditioning=True,
        show_labels=False,
    )
    a = np.asarray(empty.convert("RGB"), dtype=np.int16)
    b = np.asarray(with_bld.convert("RGB"), dtype=np.int16)
    # building mass should change a non-trivial fraction of pixels
    diff = np.abs(a - b).sum()
    assert diff > 500, f"expected buildings to alter raster; diff={diff}"


def test_rough_orbit_grid_writes_png(tmp_path):
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS"] = "solid_lit"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT"] = "orbit"
    from pipeline.handlers.location_grid import render_rough_orbit_grid

    env = {
        "id": "loc_orbit",
        "grid": {"width": 8.0, "depth": 8.0},
        "walls": [
            {"side": "north", "desc": "n"},
            {"side": "south", "desc": "s"},
            {"side": "east", "desc": "e"},
            {"side": "west", "desc": "w"},
        ],
        "structures": [{"id": "table", "pos": {"x": 0, "z": 0}, "shape": "box"}],
        "buildings": [
            {"id": "bld_a", "label": "inn", "pos": {"x": 3, "z": -2}, "w": 4, "d": 3, "h": 5}
        ],
    }
    path = render_rough_orbit_grid(env, "loc_orbit", tmp_path, base_prompt="test room")
    assert path is not None
    assert path.is_file()
    assert path.stat().st_size > 1000


def test_location_previs_layout_default_matches_photo_spectrum():
    """Northstar: build-up and photo grid share one 3×3 angle set (spectrum)."""
    os.environ.pop("MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT", None)
    from pipeline.handlers.location_grid import location_previs_layout

    assert location_previs_layout() == "spectrum"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT"] = "orbit"
    assert location_previs_layout() == "orbit"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT"] = "match_photo"
    assert location_previs_layout() == "spectrum"


def test_spectrum_pack_orbits_not_static_south():
    """Photo-grid spectrum cameras must rotate — not all south-rim looking north."""
    from pipeline.spatial.spectrum_grid import build_spectrum_pack, spectrum_cell_keys

    env = {
        "grid": {"width": 10.0, "depth": 8.0},
        "buildings": [
            {"id": "bld_a", "pos": {"x": 1.0, "z": 0.0}, "w": 4.0, "d": 3.0, "h": 4.0}
        ],
    }
    pack = build_spectrum_pack(env, location_id="loc_spec")
    assert pack["mode"] == "shot_spectrum_orbiting_3x3"
    assert tuple(c["key"] for c in pack["cells"]) == spectrum_cell_keys()

    azimuths = [float(c["az_deg"]) for c in pack["cells"]]
    # At least six distinct compass facings around the ring
    assert len(set(round(a) for a in azimuths)) >= 6

    eyes = [(round(c["eye"]["x"], 3), round(c["eye"]["z"], 3)) for c in pack["cells"]]
    assert len(set(eyes)) >= 6, f"expected orbiting eyes, got {eyes}"

    # Legacy bug: every eye at x≈0, z>0 (south rim). Reject that pattern.
    xs = [c["eye"]["x"] for c in pack["cells"]]
    zs = [c["eye"]["z"] for c in pack["cells"]]
    assert max(xs) - min(xs) > 1.0
    assert max(zs) - min(zs) > 1.0

    # Scale still modulates FOV (wide > mid > close on top row)
    by_key = {c["key"]: c for c in pack["cells"]}
    assert by_key["wide_high"]["fov_deg"] > by_key["mid_high"]["fov_deg"]
    assert by_key["mid_high"]["fov_deg"] > by_key["close_high"]["fov_deg"]
    # Height still modulates eye Y
    assert by_key["wide_high"]["eye"]["y"] > by_key["wide_eye"]["eye"]["y"]
    assert by_key["wide_eye"]["eye"]["y"] > by_key["wide_low"]["eye"]["y"]


def test_spectrum_photo_prompt_requires_orbiting_angles():
    from pipeline.handlers.location_grid import build_spectrum_grid_prompt

    prompt = build_spectrum_grid_prompt(
        "steel office",
        prompt_density="slim",
        location_id="loc_a",
    )
    low = prompt.lower()
    assert "orbit" in low or "facing" in low
    assert "nw" in low or "northwest" in low
    assert "single static" in low or "same way" in low or "same wall" in low
