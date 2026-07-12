"""Shot-spectrum 3×3 photo-grid cameras — scale × height **with orbiting azimuth**.

Cell keys (row-major, contract-stable)::

    wide_high | mid_high | close_high
    wide_eye  | mid_eye  | close_eye
    wide_low  | mid_low  | close_low

Columns = scale (wide|mid|close → FOV + standoff).
Rows = height (high|eye|low → eye Y + pitch).
**Azimuth rotates per cell** so the nine plates cover the location instead of
all sitting on the south rim looking north.

Grid positions share the same compass facings as :mod:`pipeline.spatial.orbit_grid`
so an orbit skeleton → spectrum photo i2i transfer keeps direction per cell.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional

# Facing labels for prompts / chips (compass the camera looks toward).
SPECTRUM_CELL_SPECS: tuple[dict[str, Any], ...] = (
    # key, col, row, az_deg (look direction), scale, height
    {"key": "wide_high", "column": 0, "row": 0, "az_deg": 315.0, "scale": "wide", "height": "high", "facing": "nw"},
    {"key": "mid_high", "column": 1, "row": 0, "az_deg": 0.0, "scale": "mid", "height": "high", "facing": "n"},
    {"key": "close_high", "column": 2, "row": 0, "az_deg": 45.0, "scale": "close", "height": "high", "facing": "ne"},
    {"key": "wide_eye", "column": 0, "row": 1, "az_deg": 270.0, "scale": "wide", "height": "eye", "facing": "w"},
    # Center: north-facing hero (not birdseye — photo product is eye-level mid).
    {"key": "mid_eye", "column": 1, "row": 1, "az_deg": 0.0, "scale": "mid", "height": "eye", "facing": "n"},
    {"key": "close_eye", "column": 2, "row": 1, "az_deg": 90.0, "scale": "close", "height": "eye", "facing": "e"},
    {"key": "wide_low", "column": 0, "row": 2, "az_deg": 225.0, "scale": "wide", "height": "low", "facing": "sw"},
    {"key": "mid_low", "column": 1, "row": 2, "az_deg": 180.0, "scale": "mid", "height": "low", "facing": "s"},
    {"key": "close_low", "column": 2, "row": 2, "az_deg": 135.0, "scale": "close", "height": "low", "facing": "se"},
)

SPECTRUM_PANEL_ORDER: dict[str, tuple[int, int]] = {
    str(s["key"]): (int(s["column"]), int(s["row"])) for s in SPECTRUM_CELL_SPECS
}

# Optics: FOV + radial standoff as fraction of half-diagonal
SPECTRUM_SHOT_OPTICS: dict[str, dict[str, float]] = {
    "wide": {"fov": 72.0, "r_frac": 1.05},
    "mid": {"fov": 48.0, "r_frac": 0.78},
    "close": {"fov": 32.0, "r_frac": 0.48},
}
SPECTRUM_HEIGHT_Y: dict[str, float] = {
    "high": 2.15,
    "eye": 1.55,
    "low": 0.92,
}

_SPECS_BY_KEY: dict[str, dict[str, Any]] = {str(s["key"]): s for s in SPECTRUM_CELL_SPECS}


def spectrum_cell_keys() -> tuple[str, ...]:
    return tuple(str(s["key"]) for s in SPECTRUM_CELL_SPECS)


def spectrum_spec(key: str) -> dict[str, Any]:
    spec = _SPECS_BY_KEY.get(str(key or "").strip().lower())
    if spec is None:
        raise KeyError(f"unknown spectrum cell key: {key}")
    return spec


def spectrum_eye_look(
    env: Mapping[str, Any],
    *,
    key: str,
    focal: Optional[Mapping[str, float]] = None,
) -> dict[str, Any]:
    """Eye/look/fov for one spectrum photo cell — rotating azimuth + scale/height.

    Azimuth convention matches :func:`pipeline.spatial.orbit_grid.orbit_eye_look`:
    ``az_deg`` is the compass direction the camera looks (0=N, 90=E, …);
    eye sits on the opposite rim looking toward the focal anchor.
    """
    from pipeline.spatial.orbit_grid import _focal_anchor, _half_extents

    spec = spectrum_spec(key)
    scale = str(spec["scale"])
    height_key = str(spec["height"])
    optics = SPECTRUM_SHOT_OPTICS.get(scale) or SPECTRUM_SHOT_OPTICS["mid"]
    eye_y = float(SPECTRUM_HEIGHT_Y.get(height_key) or SPECTRUM_HEIGHT_Y["eye"])
    look_y = max(
        0.35,
        eye_y - (0.55 if height_key == "high" else (-0.25 if height_key == "low" else 0.15)),
    )

    look_base = _focal_anchor(env, focal)
    look = {
        "x": float(look_base["x"]),
        "y": look_y,
        "z": float(look_base["z"]),
    }
    half_w, half_d = _half_extents(env)
    half_diag = math.hypot(half_w, half_d)
    r = max(1.2, half_diag * float(optics["r_frac"]))

    az = float(spec["az_deg"])
    rad = math.radians(az)
    # Same placement as orbit: eye offset from look by (sin, cos) of az.
    # az=0 (N) → eye at +Z (south rim) looking north toward look.
    ex = float(look["x"]) + r * math.sin(rad)
    ez = float(look["z"]) + r * math.cos(rad)

    # Keep eye-level shots from flying outside the footprint when room is tight.
    if eye_y < 2.0:
        max_x = half_w * 0.95
        max_z = half_d * 0.95
        dx, dz = ex - look["x"], ez - look["z"]
        if abs(dx) > max_x or abs(dz) > max_z:
            scale_in = min(
                max_x / max(abs(dx), 1e-6),
                max_z / max(abs(dz), 1e-6),
            )
            ex = float(look["x"]) + dx * scale_in
            ez = float(look["z"]) + dz * scale_in

    eye = {"x": ex, "y": eye_y, "z": ez}
    fov = float(optics["fov"])
    return {
        "key": str(spec["key"]),
        "az_deg": az,
        "facing": str(spec["facing"]),
        "scale": scale,
        "height": height_key,
        "eye": eye,
        "look": look,
        "fov_deg": fov,
    }


def build_spectrum_pack(
    env: Mapping[str, Any],
    *,
    location_id: str = "",
    focal: Optional[Mapping[str, float]] = None,
) -> dict[str, Any]:
    """Nine spectrum cells as machine payload (no images)."""
    cells = []
    for spec in SPECTRUM_CELL_SPECS:
        cam = spectrum_eye_look(env, key=str(spec["key"]), focal=focal)
        cells.append(
            {
                "key": cam["key"],
                "az_deg": cam["az_deg"],
                "facing": cam["facing"],
                "scale": cam["scale"],
                "height": cam["height"],
                "column": int(spec["column"]),
                "row": int(spec["row"]),
                "eye": cam["eye"],
                "look": cam["look"],
                "fov_deg": cam["fov_deg"],
            }
        )
    return {
        "mode": "shot_spectrum_orbiting_3x3",
        "location_id": str(location_id or ""),
        "cells": cells,
    }


__all__ = [
    "SPECTRUM_CELL_SPECS",
    "SPECTRUM_PANEL_ORDER",
    "SPECTRUM_SHOT_OPTICS",
    "SPECTRUM_HEIGHT_Y",
    "build_spectrum_pack",
    "spectrum_cell_keys",
    "spectrum_eye_look",
    "spectrum_spec",
]
