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


def test_location_previs_layout_default_matches_six_view_tour():
    """Northstar: build-up and photo grid share the 21:9 six-view tour."""
    os.environ.pop("MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT", None)
    from pipeline.handlers.location_grid import location_previs_layout

    assert location_previs_layout() == "tour"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT"] = "orbit"
    assert location_previs_layout() == "orbit"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT"] = "match_photo"
    assert location_previs_layout() == "tour"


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
