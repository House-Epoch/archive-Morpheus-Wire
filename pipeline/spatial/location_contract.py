"""Versioned contract for location-grid artifacts and their view cells.

The image handler, graph/runtime projection, sidecar API, and Studio UI all use
this module's keys and layout.  Keeping the contract outside the image handler
prevents a media implementation detail from becoming the only source of truth
for persisted artifacts.

Northstar (docs/00-overview/Product Outline.md location_reference_handler):
  * Product photo tour is a **21:9 / 2×3 even-celled** grid.
  * Cell keys are Story Atom six-direction view slices used by
    ``frame.camera_facing_direction``:
      northwest | north | northeast
      southwest | south | southeast
  * Shot-spectrum 3×3 and cardinal 2×2 remain legacy modes only.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping


LOCATION_GRID_CONTRACT_VERSION = "1.1"
# Product default — docs/00-overview/Product Outline.md location_reference_handler.
SPATIAL_TOUR_2X3 = "spatial_tour_2x3"
PHOTO_TOUR_2X3 = SPATIAL_TOUR_2X3  # alias
SHOT_SPECTRUM_3X3 = "shot_spectrum_3x3"  # legacy
CARDINAL_2X2 = "cardinal_2x2"  # legacy
LOCATION_GRID_MODES = frozenset({SPATIAL_TOUR_2X3, SHOT_SPECTRUM_3X3, CARDINAL_2X2})

# Story Atom / frame.camera_facing_direction six-dir order (row-major 2×3).
SIX_DIR_VIEW_KEYS: tuple[str, ...] = (
    "northwest",
    "north",
    "northeast",
    "southwest",
    "south",
    "southeast",
)


@dataclass(frozen=True, slots=True)
class LocationViewSpec:
    """One addressable cell in a location-grid artifact."""

    key: str
    label: str
    column: int
    row: int
    shot_scale: str = ""
    elevation: str = ""
    cardinal: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Northstar 2×3 tour — even cells, 21:9 canvas. Keys match Story Atom
# ``*_view`` fields (without the ``_view`` suffix) for camera_facing_direction.
SPATIAL_TOUR_SPECS: tuple[LocationViewSpec, ...] = (
    LocationViewSpec("northwest", "Northwest", 0, 0, "wide", "eye", "northwest"),
    LocationViewSpec("north", "North", 1, 0, "wide", "eye", "north"),
    LocationViewSpec("northeast", "Northeast", 2, 0, "wide", "eye", "northeast"),
    LocationViewSpec("southwest", "Southwest", 0, 1, "wide", "eye", "southwest"),
    LocationViewSpec("south", "South", 1, 1, "close", "eye", "south"),
    LocationViewSpec("southeast", "Southeast", 2, 1, "wide", "eye", "southeast"),
)

# Legacy 3×3 shot spectrum (kept for older projects / provenance).
SHOT_SPECTRUM_SPECS: tuple[LocationViewSpec, ...] = (
    LocationViewSpec("wide_high", "Wide / High", 0, 0, "wide", "high"),
    LocationViewSpec("mid_high", "Mid / High", 1, 0, "mid", "high"),
    LocationViewSpec("close_high", "Close / High", 2, 0, "close", "high"),
    LocationViewSpec("wide_eye", "Wide / Eye", 0, 1, "wide", "eye"),
    LocationViewSpec("mid_eye", "Mid / Eye", 1, 1, "mid", "eye"),
    LocationViewSpec("close_eye", "Close / Eye", 2, 1, "close", "eye"),
    LocationViewSpec("wide_low", "Wide / Low", 0, 2, "wide", "low"),
    LocationViewSpec("mid_low", "Mid / Low", 1, 2, "mid", "low"),
    LocationViewSpec("close_low", "Close / Low", 2, 2, "close", "low"),
)

CARDINAL_SPECS: tuple[LocationViewSpec, ...] = (
    LocationViewSpec("north", "North", 0, 0, cardinal="north"),
    LocationViewSpec("east", "East", 1, 0, cardinal="east"),
    LocationViewSpec("west", "West", 0, 1, cardinal="west"),
    LocationViewSpec("south", "South", 1, 1, cardinal="south"),
)

_SPECS_BY_MODE: dict[str, tuple[LocationViewSpec, ...]] = {
    SPATIAL_TOUR_2X3: SPATIAL_TOUR_SPECS,
    SHOT_SPECTRUM_3X3: SHOT_SPECTRUM_SPECS,
    CARDINAL_2X2: CARDINAL_SPECS,
}


def normalize_location_grid_mode(value: Any, *, default: str = SPATIAL_TOUR_2X3) -> str:
    raw = str(value or "").strip().lower()
    if raw in {
        "spatial_tour",
        "2x3",
        "21:9",
        "photo_tour",
        "tour_2x3",
        "six_dir",
        "six_direction",
        SPATIAL_TOUR_2X3,
    }:
        return SPATIAL_TOUR_2X3
    if raw in {"cardinal", "2x2", "nesw", "directional", CARDINAL_2X2}:
        return CARDINAL_2X2
    if raw in {"spectrum", "shot_spectrum", "3x3", SHOT_SPECTRUM_3X3}:
        return SHOT_SPECTRUM_3X3
    return default if default in LOCATION_GRID_MODES else SPATIAL_TOUR_2X3


def location_view_specs(mode: Any) -> tuple[LocationViewSpec, ...]:
    return _SPECS_BY_MODE[normalize_location_grid_mode(mode)]


def location_view_keys(mode: Any) -> tuple[str, ...]:
    return tuple(spec.key for spec in location_view_specs(mode))


def location_grid_dimensions(mode: Any) -> tuple[int, int]:
    """Return (columns, rows)."""
    normalized = normalize_location_grid_mode(mode)
    if normalized == SHOT_SPECTRUM_3X3:
        return (3, 3)
    if normalized == SPATIAL_TOUR_2X3:
        return (3, 2)
    return (2, 2)


def infer_location_grid_mode(
    *,
    persisted_mode: Any = "",
    variant_keys: Iterable[Any] = (),
    legacy_default: str = SPATIAL_TOUR_2X3,
) -> str:
    """Infer mode without consulting process-global environment state.

    Persisted provenance wins. Otherwise six-dir / spectrum / cardinal cell
    keys provide a durable signal.
    """

    raw = str(persisted_mode or "").strip().lower()
    if raw in LOCATION_GRID_MODES or raw in {
        "cardinal",
        "2x2",
        "nesw",
        "directional",
        "spectrum",
        "shot_spectrum",
        "3x3",
        "spatial_tour",
        "photo_tour",
        "2x3",
        "21:9",
        "six_dir",
        "six_direction",
    }:
        return normalize_location_grid_mode(raw)

    keys = {str(key or "").strip().lower() for key in variant_keys}
    tour_keys = {spec.key for spec in SPATIAL_TOUR_SPECS}
    spectrum_keys = {spec.key for spec in SHOT_SPECTRUM_SPECS}
    cardinal_keys = {spec.key for spec in CARDINAL_SPECS}
    # Prefer six-dir tour when any northwest/northeast… keys are present.
    if keys & tour_keys:
        return SPATIAL_TOUR_2X3
    if keys & spectrum_keys:
        return SHOT_SPECTRUM_3X3
    if keys & cardinal_keys:
        return CARDINAL_2X2
    return normalize_location_grid_mode(legacy_default, default=SPATIAL_TOUR_2X3)


def location_grid_layout_payload(mode: Any) -> dict[str, Any]:
    normalized = normalize_location_grid_mode(mode)
    columns, rows = location_grid_dimensions(normalized)
    return {
        "mode": normalized,
        "columns": columns,
        "rows": rows,
        "aspectRatio": "21:9" if normalized == SPATIAL_TOUR_2X3 else "16:9",
        "cells": [spec.to_dict() for spec in location_view_specs(normalized)],
    }


def variant_keys_from_records(records: Mapping[str, Any] | None) -> tuple[str, ...]:
    if not isinstance(records, Mapping):
        return ()
    return tuple(str(key) for key in records)


__all__ = [
    "CARDINAL_2X2",
    "CARDINAL_SPECS",
    "LOCATION_GRID_CONTRACT_VERSION",
    "LOCATION_GRID_MODES",
    "LocationViewSpec",
    "PHOTO_TOUR_2X3",
    "SHOT_SPECTRUM_3X3",
    "SHOT_SPECTRUM_SPECS",
    "SIX_DIR_VIEW_KEYS",
    "SPATIAL_TOUR_2X3",
    "SPATIAL_TOUR_SPECS",
    "infer_location_grid_mode",
    "location_grid_dimensions",
    "location_grid_layout_payload",
    "location_view_keys",
    "location_view_specs",
    "normalize_location_grid_mode",
    "variant_keys_from_records",
]
