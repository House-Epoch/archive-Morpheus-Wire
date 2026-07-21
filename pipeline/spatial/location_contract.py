"""Versioned contract for location-grid artifacts and their view cells.

The image handler, graph/runtime projection, sidecar API, and Studio UI all use
this module's keys and layout.  Keeping the contract outside the image handler
prevents a media implementation detail from becoming the only source of truth
for persisted artifacts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping


LOCATION_GRID_CONTRACT_VERSION = "1.0"
SHOT_SPECTRUM_3X3 = "shot_spectrum_3x3"
CARDINAL_2X2 = "cardinal_2x2"
SPATIAL_TOUR_2X3 = "spatial_tour_2x3"
LOCATION_GRID_MODES = frozenset({SHOT_SPECTRUM_3X3, CARDINAL_2X2, SPATIAL_TOUR_2X3})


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

SPATIAL_TOUR_SPECS: tuple[LocationViewSpec, ...] = (
    LocationViewSpec("north_wide", "North / Wide", 0, 0, "wide", "eye", "north"),
    LocationViewSpec("south", "South", 1, 0, cardinal="south"),
    LocationViewSpec("west", "West", 2, 0, cardinal="west"),
    LocationViewSpec("east", "East", 0, 1, cardinal="east"),
    LocationViewSpec("birds_eye", "Birds-eye", 1, 1, "wide", "high"),
    LocationViewSpec("establishing_wide", "Establishing / Wide", 2, 1, "wide", "eye"),
)

_SPECS_BY_MODE: dict[str, tuple[LocationViewSpec, ...]] = {
    SHOT_SPECTRUM_3X3: SHOT_SPECTRUM_SPECS,
    CARDINAL_2X2: CARDINAL_SPECS,
    SPATIAL_TOUR_2X3: SPATIAL_TOUR_SPECS,
}


def normalize_location_grid_mode(value: Any, *, default: str = SHOT_SPECTRUM_3X3) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"cardinal", "2x2", "nesw", "directional", CARDINAL_2X2}:
        return CARDINAL_2X2
    if raw in {"spectrum", "shot_spectrum", "3x3", SHOT_SPECTRUM_3X3}:
        return SHOT_SPECTRUM_3X3
    if raw in {"spatial_tour", "2x3", "21:9", SPATIAL_TOUR_2X3}:
        return SPATIAL_TOUR_2X3
    return default if default in LOCATION_GRID_MODES else SHOT_SPECTRUM_3X3


def location_view_specs(mode: Any) -> tuple[LocationViewSpec, ...]:
    return _SPECS_BY_MODE[normalize_location_grid_mode(mode)]


def location_view_keys(mode: Any) -> tuple[str, ...]:
    return tuple(spec.key for spec in location_view_specs(mode))


def location_grid_dimensions(mode: Any) -> tuple[int, int]:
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
    legacy_default: str = CARDINAL_2X2,
) -> str:
    """Infer mode without consulting process-global environment state.

    Persisted provenance wins.  Otherwise spectrum/cardinal cell keys provide a
    durable signal.  Artifacts with neither signal predate the spectrum rollout,
    so they remain cardinal instead of being reinterpreted by today's default.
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
        "2x3",
        "21:9",
    }:
        return normalize_location_grid_mode(raw)

    keys = {str(key or "").strip().lower() for key in variant_keys}
    spectrum_keys = {spec.key for spec in SHOT_SPECTRUM_SPECS}
    cardinal_keys = {spec.key for spec in CARDINAL_SPECS}
    if keys & spectrum_keys:
        return SHOT_SPECTRUM_3X3
    if keys & cardinal_keys:
        return CARDINAL_2X2
    return normalize_location_grid_mode(legacy_default, default=CARDINAL_2X2)


def location_grid_layout_payload(mode: Any) -> dict[str, Any]:
    normalized = normalize_location_grid_mode(mode)
    columns, rows = location_grid_dimensions(normalized)
    return {
        "mode": normalized,
        "columns": columns,
        "rows": rows,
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
    "SHOT_SPECTRUM_3X3",
    "SHOT_SPECTRUM_SPECS",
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
