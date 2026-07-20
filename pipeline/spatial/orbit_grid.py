"""Orbit-facing 3×3 camera pack (legacy / experimental).

Northstar default is **shot-spectrum** for both build-up and photo grid
(:mod:`pipeline.spatial.spectrum_grid`). This orbit pack remains available via
``MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT=orbit`` when you want a direction-ring
skeleton with a birdseye center cell.

Machine-stable cell keys (row-major)::

    nw_high | n_eye  | ne_high
    w_eye   | top    | e_eye
    sw_mid  | s_eye  | se_mid
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping, Optional

ORBIT_FACING_3X3 = "orbit_facing_3x3"

# key, column, row, azimuth_deg (0=north/+Z look convention via eye opposite),
# eye height m, radius fraction of half-diagonal, fov
ORBIT_CELL_SPECS: tuple[dict[str, Any], ...] = (
    {"key": "nw_high", "column": 0, "row": 0, "az_deg": 315.0, "y_m": 3.15, "r_frac": 1.12, "fov": 48.0},
    {"key": "n_eye", "column": 1, "row": 0, "az_deg": 0.0, "y_m": 1.55, "r_frac": 0.92, "fov": 55.0},
    {"key": "ne_high", "column": 2, "row": 0, "az_deg": 45.0, "y_m": 3.15, "r_frac": 1.12, "fov": 48.0},
    {"key": "w_eye", "column": 0, "row": 1, "az_deg": 270.0, "y_m": 1.55, "r_frac": 0.92, "fov": 55.0},
    {"key": "top", "column": 1, "row": 1, "az_deg": 0.0, "y_m": 0.0, "r_frac": 0.0, "fov": 42.0, "shot": "birdseye"},
    {"key": "e_eye", "column": 2, "row": 1, "az_deg": 90.0, "y_m": 1.55, "r_frac": 0.92, "fov": 55.0},
    {"key": "sw_mid", "column": 0, "row": 2, "az_deg": 225.0, "y_m": 2.35, "r_frac": 1.00, "fov": 52.0},
    {"key": "s_eye", "column": 1, "row": 2, "az_deg": 180.0, "y_m": 1.55, "r_frac": 0.92, "fov": 55.0},
    {"key": "se_mid", "column": 2, "row": 2, "az_deg": 135.0, "y_m": 2.35, "r_frac": 1.00, "fov": 52.0},
)

ORBIT_PANEL_ORDER: dict[str, tuple[int, int]] = {
    str(spec["key"]): (int(spec["column"]), int(spec["row"])) for spec in ORBIT_CELL_SPECS
}


def orbit_cell_keys() -> tuple[str, ...]:
    return tuple(str(spec["key"]) for spec in ORBIT_CELL_SPECS)


def _camera_hash(eye: Mapping[str, float], look: Mapping[str, float], fov: float) -> str:
    payload = json.dumps(
        {"eye": dict(eye), "look": dict(look), "fov": float(fov)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _half_extents(env: Mapping[str, Any]) -> tuple[float, float]:
    grid = env.get("grid") if isinstance(env.get("grid"), Mapping) else {}
    w = float((grid or {}).get("width") or 8.0)
    d = float((grid or {}).get("depth") or 8.0)
    # Expand extents when buildings sit outside room shell
    for bd in env.get("buildings") or []:
        if not isinstance(bd, Mapping):
            continue
        pos = bd.get("pos") if isinstance(bd.get("pos"), Mapping) else {}
        bw = float(bd.get("w") or 6.0) * 0.5
        bd_d = float(bd.get("d") or 5.0) * 0.5
        cx = abs(float(pos.get("x") or 0.0)) + bw
        cz = abs(float(pos.get("z") or 0.0)) + bd_d
        w = max(w, cx * 2.2)
        d = max(d, cz * 2.2)
    return max(1.0, w * 0.5), max(1.0, d * 0.5)


def _focal_anchor(env: Mapping[str, Any], focal: Optional[Mapping[str, float]] = None) -> dict[str, float]:
    if isinstance(focal, Mapping) and all(k in focal for k in ("x", "y", "z")):
        return {
            "x": float(focal["x"]),
            "y": float(focal["y"]),
            "z": float(focal["z"]),
        }
    # Prefer first building center when exterior massing present
    buildings = env.get("buildings") or []
    if buildings and isinstance(buildings[0], Mapping):
        pos = buildings[0].get("pos") if isinstance(buildings[0].get("pos"), Mapping) else {}
        h = float(buildings[0].get("h") or 4.0)
        return {
            "x": float(pos.get("x") or 0.0),
            "y": max(1.0, h * 0.35),
            "z": float(pos.get("z") or 0.0),
        }
    return {"x": 0.0, "y": 1.05, "z": 0.0}


def orbit_eye_look(
    env: Mapping[str, Any],
    *,
    key: str,
    focal: Optional[Mapping[str, float]] = None,
) -> dict[str, Any]:
    """Return eye/look/fov for one orbit cell key."""
    spec = next((s for s in ORBIT_CELL_SPECS if s["key"] == key), None)
    if spec is None:
        raise KeyError(f"unknown orbit cell key: {key}")
    look = _focal_anchor(env, focal)
    half_w, half_d = _half_extents(env)
    half_diag = math.hypot(half_w, half_d)

    if spec.get("shot") == "birdseye":
        eye = {
            "x": float(look["x"]),
            "y": max(6.0, half_diag * 1.6),
            "z": float(look["z"]) + half_d * 0.05,
        }
        look = {**look, "y": 0.0}
        fov = float(spec["fov"])
        return {
            "key": key,
            "az_deg": float(spec["az_deg"]),
            "eye": eye,
            "look": look,
            "fov_deg": fov,
            "camera_hash": _camera_hash(eye, look, fov),
        }

    r = max(1.5, half_diag * float(spec["r_frac"]))
    rad = math.radians(float(spec["az_deg"]))
    # az 0 → eye south of look looking north (media3d south rim style for az=180)
    # Map: az_deg is viewing direction from focal toward camera (compass from look to eye).
    # eye sits opposite the facing direction so the camera looks toward that facing.
    # Facing north (0): eye at +Z (south of center if +Z is south in engine — media3d
    # spectrum used +Z as stand-off looking toward -Z). Keep same convention as
    # MapCog default_cameras: +x east, +z south → az 0 (N) eye at +z.
    ex = float(look["x"]) + r * math.sin(rad)
    ez = float(look["z"]) + r * math.cos(rad)
    y_m = float(spec["y_m"])
    # keep eye-level shots slightly inside footprint when possible
    max_x = half_w * 0.95
    max_z = half_d * 0.95
    if y_m < 2.0 and (abs(ex - look["x"]) > max_x or abs(ez - look["z"]) > max_z):
        scale = min(
            max_x / max(abs(ex - look["x"]), 1e-6),
            max_z / max(abs(ez - look["z"]), 1e-6),
        )
        ex = float(look["x"]) + (ex - look["x"]) * scale
        ez = float(look["z"]) + (ez - look["z"]) * scale
    eye = {"x": ex, "y": y_m, "z": ez}
    fov = float(spec["fov"])
    return {
        "key": key,
        "az_deg": float(spec["az_deg"]),
        "eye": eye,
        "look": look,
        "fov_deg": fov,
        "camera_hash": _camera_hash(eye, look, fov),
    }


def build_orbit_pack(
    env: Mapping[str, Any],
    *,
    location_id: str = "",
    construct_hash: str = "",
    focal: Optional[Mapping[str, float]] = None,
) -> dict[str, Any]:
    """Nine orbit cells as cut machine payload (no images)."""
    cells = []
    for spec in ORBIT_CELL_SPECS:
        cam = orbit_eye_look(env, key=str(spec["key"]), focal=focal)
        cells.append(
            {
                "key": cam["key"],
                "az_deg": cam["az_deg"],
                "column": int(spec["column"]),
                "row": int(spec["row"]),
                "eye": cam["eye"],
                "look": cam["look"],
                "fov_deg": cam["fov_deg"],
                "camera_hash": cam["camera_hash"],
            }
        )
    ch = str(construct_hash or "").strip()
    if ch and not ch.startswith("sha256:"):
        ch = f"sha256:{ch}"
    return {
        "mode": ORBIT_FACING_3X3,
        "location_id": str(location_id or ""),
        "construct_hash": ch,
        "focal_anchor": _focal_anchor(env, focal),
        "shared_camera": {
            "eye_height_m": 1.55,
            "pitch_deg": 0.0,
            "fov_deg": 55.0,
            "lens_mm": 35.0,
        },
        "cells": cells,
    }


__all__ = [
    "ORBIT_CELL_SPECS",
    "ORBIT_FACING_3X3",
    "ORBIT_PANEL_ORDER",
    "build_orbit_pack",
    "orbit_cell_keys",
    "orbit_eye_look",
]
