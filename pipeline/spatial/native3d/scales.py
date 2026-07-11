# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Canonical integer scale system for the multi-scale map graph.

The whole graph shares ONE integer base unit, the **micro-unit (µu)**, equal to
one millimetre. The existing room engine's "world unit" is one metre by
convention, so ``1 room-world-unit == 1000 µu`` exactly — this is the pin that
keeps the leaf solver untouched (it never sees µu; only :mod:`worldgraph`
converts between a room's local world-units and global µu).

Why integers? Distances span eleven orders of magnitude (a tea-table leg to a
light-year). Doing that arithmetic in floats accumulates last-ULP error that
differs per platform; doing it in Python's arbitrary-precision integers is
**bit-exact everywhere**. Floats appear only at the display edge, produced by a
single ``round_half_up`` helper that matches the engine's existing rounding rule
(:func:`directional_engine.geometry._round`).

Pure module: no I/O, no randomness, no clock.
"""

from __future__ import annotations

import math
from fractions import Fraction

from .vocab import SCALE_INDEX, SCALE_LADDER

# 1 room world-unit (≈ 1 metre) == 1000 µu (µu == 1 millimetre). PINS THE LEAF.
MUU_PER_WORLD_UNIT: int = 1000

# How many µu one *display unit* of each scale spans (all exact integers).
#   room/building_level/floorplan/provenance : 1 unit = 1 m       = 1e3 µu
#   city                                     : 1 unit = 1 km      = 1e6 µu
#   regional                                 : 1 unit = 10 km     = 1e7 µu
#   country                                  : 1 unit = 100 km    = 1e8 µu
#   continental/global                       : 1 unit = 1000 km   = 1e9 µu
#   solar_system                             : 1 unit = 1 AU
#   galactic                                 : 1 unit = 1 light-year
_AU_UU: int = 149_597_870_700_000           # 1 AU in mm (1.495978707e11 m × 1000)
_LY_UU: int = 9_460_730_472_580_800_000     # 1 light-year in mm

SCALE_UNIT_UU: dict[str, int] = {
    "room":           1_000,
    "building_level": 1_000,
    "floorplan":      1_000,
    "provenance":     1_000,
    "city":           1_000_000,
    "regional":       10_000_000,
    "country":        100_000_000,
    "continental":    1_000_000_000,
    "global":         1_000_000_000,
    "solar_system":   _AU_UU,
    "galactic":       _LY_UU,
}

# Human-readable unit label per scale (for display / labels only).
SCALE_UNIT_LABEL: dict[str, str] = {
    "room":           "wu",
    "building_level": "wu",
    "floorplan":      "m",
    "provenance":     "m",
    "city":           "km",
    "regional":       "km",
    "country":        "km",
    "continental":    "km",
    "global":         "km",
    "solar_system":   "AU",
    "galactic":       "ly",
}

# The display value of one unit, expressed in SCALE_UNIT_LABEL's unit (so a
# caller can say "10 km" not "10000000 µu"). regional's unit_uu is 10 km, so its
# display step is 10 of the "km" label, etc.
SCALE_UNIT_PER_LABEL: dict[str, float] = {
    "room": 1.0, "building_level": 1.0, "floorplan": 1.0, "provenance": 1.0,
    "city": 1.0, "regional": 10.0, "country": 100.0, "continental": 1000.0,
    "global": 1000.0, "solar_system": 1.0, "galactic": 1.0,
}


def scale_index(scale: str) -> int:
    """Ladder index of a scale (galactic=0 … room=10). Raises on unknown."""
    try:
        return SCALE_INDEX[scale]
    except KeyError:
        raise ValueError(f"unknown scale {scale!r}; expected one of {SCALE_LADDER}") from None


def unit_uu(scale: str) -> int:
    """µu spanned by one display unit of ``scale``. Raises on unknown."""
    try:
        return SCALE_UNIT_UU[scale]
    except KeyError:
        raise ValueError(f"unknown scale {scale!r}; expected one of {SCALE_LADDER}") from None


def round_half_up(x: float, places: int = 3) -> float:
    """Round half *up*, matching ``geometry._round`` (``floor(x*10^p + 0.5)/10^p``).

    Banker's rounding (Python's ``round``) would diverge from the JS-ported leaf;
    this keeps every display value consistent with the existing engine.
    """
    f = 10 ** places
    return math.floor(x * f + 0.5) / f


def units_to_uu(value: float, scale: str) -> int:
    """Convert a display value at ``scale`` into integer µu (round-half-up).

    Uses exact rational arithmetic, NOT float: ``unit_uu`` reaches ~9.46e18 µu
    (a light-year), far past float64's 2**53 exact-integer ceiling, so
    ``value * unit_uu + 0.5`` in float would corrupt the low digits. ``Fraction``
    keeps every conversion bit-exact and platform-independent.
    """
    # Fraction(value) captures the exact binary value of a float input; for ints
    # it is exact. Round-half-up == floor(q + 1/2).
    q = Fraction(value) * unit_uu(scale) + Fraction(1, 2)
    return math.floor(q)


def uu_to_units(uu: int, scale: str, places: int = 3) -> float:
    """Project integer µu back to a display value at ``scale`` (a float; display only)."""
    return round_half_up(uu / unit_uu(scale), places)


def uu_to_label(uu: int, scale: str, places: int = 3) -> float:
    """Project µu to the SCALE_UNIT_LABEL unit (e.g. µu -> km for 'regional')."""
    return round_half_up(uu / unit_uu(scale) * SCALE_UNIT_PER_LABEL.get(scale, 1.0), places)


def isqrt_uu(squared: int) -> int:
    """Integer square root of a non-negative µu² value — bit-exact everywhere."""
    if squared < 0:
        raise ValueError("isqrt_uu requires a non-negative argument")
    return math.isqrt(squared)


# ---------------------------------------------------------------------------
# Zoom-aware measurement display (DISPLAY ONLY — the integer µu above stays the
# source of truth; these helpers never feed back into graph math).
#
# A *declared zoom level* (a scale) picks a starting measurement unit. A
# threshold band [low, high) then transitions a length to the next finer/coarser
# unit as a FLOAT when it crosses the threshold — so "0.04 km at city zoom" reads
# as "40 m" and "1500 m" reads as "1.5 km", while the ladder's non-uniform gap
# (km -> AU) is respected: a value only promotes to a coarser unit if it still
# reads as >= the threshold there (5000 km stays "5000 km", not "0.0000334 AU").
# ---------------------------------------------------------------------------

# Distinct measurement units along the magnitude ladder, FINE -> COARSE, with how
# many µu one of each spans. (`wu` is the room engine's world-unit == one metre.)
MEASURE_UNITS: tuple[tuple[str, int], ...] = (
    ("mm", 1),
    ("cm", 10),
    ("m", 1_000),
    ("km", 1_000_000),
    ("AU", _AU_UU),
    ("ly", _LY_UU),
)
_UNIT_INDEX: dict[str, int] = {label: i for i, (label, _) in enumerate(MEASURE_UNITS)}

# The measurement unit a given zoom scale starts in.
SCALE_START_UNIT: dict[str, str] = {
    "room": "m", "building_level": "m", "floorplan": "m", "provenance": "m",
    "city": "km", "regional": "km", "country": "km", "continental": "km", "global": "km",
    "solar_system": "AU", "galactic": "ly",
}


def measure_unit_uu(unit: str) -> int:
    """µu spanned by one of a measurement unit (e.g. ``'km'`` -> 1_000_000)."""
    try:
        return MEASURE_UNITS[_UNIT_INDEX[unit]][1]
    except KeyError:
        raise ValueError(f"unknown measurement unit {unit!r}; expected one of {list(_UNIT_INDEX)}") from None


def format_length(uu: int, zoom: str | None = None, *,
                  low: float = 1.0, high: float = 1000.0, places: int = 3) -> dict:
    """Render an integer µu length as a zoom-aware ``{value, unit, uu}`` (float value).

    ``zoom`` is the declared zoom scale; its ``SCALE_START_UNIT`` is the starting
    unit. The length then transitions across the unit ladder:

      * while the value is ``>= high`` it promotes to the next COARSER unit — but
        only if it still reads as ``>= low`` there (otherwise it stays put,
        honoring the ladder's non-uniform km->AU->ly gaps);
      * while the value is ``< low`` it demotes to the next FINER unit.

    Pure + deterministic: the only float is the final rounded display value.
    """
    if low <= 0 or high <= low:
        raise ValueError("require 0 < low < high")
    start = SCALE_START_UNIT.get(zoom or "", "m")
    idx = _UNIT_INDEX[start]
    value = uu / MEASURE_UNITS[idx][1]
    # Promote to coarser units while the number is large (gap-guarded).
    while value >= high and idx < len(MEASURE_UNITS) - 1:
        nxt = uu / MEASURE_UNITS[idx + 1][1]
        if abs(nxt) < low:
            break  # the next unit is too coarse for this magnitude — stay here.
        idx += 1
        value = nxt
    # Demote to finer units while the number is small.
    while abs(value) < low and idx > 0:
        idx -= 1
        value = uu / MEASURE_UNITS[idx][1]
    return {"value": round_half_up(value, places), "unit": MEASURE_UNITS[idx][0], "uu": int(uu)}


def auto_length(uu: int, *, low: float = 1.0, places: int = 3) -> dict:
    """Magnitude-only length display: the coarsest unit whose value is ``>= low``.

    Oscillation-free across the whole ladder; ignores zoom. Useful when there is
    no declared zoom level (e.g. a raw cross-scale distance readout).
    """
    idx = 0
    for i, (_, per) in enumerate(MEASURE_UNITS):
        if abs(uu) / per >= low:
            idx = i
        else:
            break
    return {"value": round_half_up(uu / MEASURE_UNITS[idx][1], places),
            "unit": MEASURE_UNITS[idx][0], "uu": int(uu)}


__all__ = [
    "MUU_PER_WORLD_UNIT",
    "SCALE_UNIT_UU",
    "SCALE_UNIT_LABEL",
    "SCALE_UNIT_PER_LABEL",
    "MEASURE_UNITS",
    "SCALE_START_UNIT",
    "scale_index",
    "unit_uu",
    "round_half_up",
    "units_to_uu",
    "uu_to_units",
    "uu_to_label",
    "isqrt_uu",
    "measure_unit_uu",
    "format_length",
    "auto_length",
]
