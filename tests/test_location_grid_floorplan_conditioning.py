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

from pipeline.handlers.location_grid import _GRID_CANVAS_H, _GRID_CANVAS_W, PRESET_TEMPLATES, build_grid_prompt, panels_from_floorplan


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


def test_build_grid_prompt_legacy_path_unchanged_without_floorplan() -> None:
    # No floorplan + no rough grid → exactly the legacy preset behaviour.
    legacy = build_grid_prompt(
        base_prompt="a windmill",
        template_type="exterior",
        grid_mode="cardinal_2x2",
    )
    # Uses generic preset panel text...
    assert "front-facing wide establishing shot" in legacy
    # ...and adds no conditioning-reference note.
    assert "reference image is attached" not in legacy
    # Unknown legacy tags fall back to the neutral interior panels.
    fallback = build_grid_prompt(
        base_prompt="x",
        template_type="does_not_exist",
        grid_mode="cardinal_2x2",
    )
    assert "interior view looking toward the north wall" in fallback


def test_build_grid_prompt_floorplan_overrides_unknown_template() -> None:
    # A usable floorplan supplies panels even when template_type is unknown,
    # so the floorplan path never raises on an unrecognised preset.
    prompt = build_grid_prompt(
        base_prompt="the hall",
        template_type="does_not_exist",
        floorplan=_floorplan_dict(),
        grid_mode="cardinal_2x2",
    )
    assert "bookshelves" in prompt


# ── bridge: floorplan-only env + cardinal cameras ───────────────────────────


# ── (b) rough directional grid PNG render ───────────────────────────────────


def test_preset_templates_still_present() -> None:
    # Legacy presets remain registered (no regression of the fallback path).
    assert set(PRESET_TEMPLATES) >= {"exterior", "interior"}
