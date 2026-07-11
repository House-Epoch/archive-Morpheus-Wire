"""Cardinal vs shot-spectrum coverage key classification (ENGINE_COMPLETENESS).

Cardinal identity references (N/E/S/W) are distinct from 3×3 coverage cells
(scale × camera_height). Legacy graphs store both in ``direction_variants``;
dual-read resolves the correct bag without inventing orphan maps.
"""

from __future__ import annotations

from typing import Any, Iterable, Literal, Mapping, MutableMapping

KeyClass = Literal["cardinal", "coverage", "unknown"]

CARDINAL_KEYS: frozenset[str] = frozenset(
    {
        "north",
        "east",
        "south",
        "west",
        "northfacing",
        "eastfacing",
        "southfacing",
        "westfacing",
        "exterior_view",
        "exterior",
    }
)

# wide|mid|close × high|eye|low (and common aliases)
_COVERAGE_SCALES = ("wide", "mid", "close", "medium")
_COVERAGE_HEIGHTS = ("high", "eye", "low", "low_angle", "high_angle")


def classify_location_variant_key(key: str) -> KeyClass:
    raw = str(key or "").strip().lower().replace("-", "_")
    if not raw:
        return "unknown"
    if raw in CARDINAL_KEYS:
        return "cardinal"
    # spectrum keys: scale_height or height_scale
    parts = [p for p in raw.split("_") if p]
    if len(parts) >= 2:
        a, b = parts[0], parts[1]
        if (a in _COVERAGE_SCALES and b in _COVERAGE_HEIGHTS) or (
            a in _COVERAGE_HEIGHTS and b in _COVERAGE_SCALES
        ):
            return "coverage"
    if raw in {
        "wide_high",
        "wide_eye",
        "wide_low",
        "mid_high",
        "mid_eye",
        "mid_low",
        "close_high",
        "close_eye",
        "close_low",
        "medium_eye",
        "medium_high",
        "medium_low",
    }:
        return "coverage"
    return "unknown"


def normalize_cardinal_key(key: str) -> str:
    raw = str(key or "").strip().lower().replace("-", "_")
    mapping = {
        "northfacing": "north",
        "eastfacing": "east",
        "southfacing": "south",
        "westfacing": "west",
        "exterior_view": "exterior",
    }
    return mapping.get(raw, raw)


def split_direction_variants(
    direction_variants: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Split a legacy map into (cardinal, coverage, unknown) dicts."""
    cardinal: dict[str, Any] = {}
    coverage: dict[str, Any] = {}
    unknown: dict[str, Any] = {}
    if not isinstance(direction_variants, Mapping):
        return cardinal, coverage, unknown
    for key, value in direction_variants.items():
        kind = classify_location_variant_key(str(key))
        if kind == "cardinal":
            cardinal[normalize_cardinal_key(str(key))] = value
        elif kind == "coverage":
            coverage[str(key).strip().lower().replace("-", "_")] = value
        else:
            # Leave unknown keys in place for dual-read — do not invent orphan field.
            unknown[str(key)] = value
    return cardinal, coverage, unknown


def dual_read_location_views(node: Any) -> dict[str, Any]:
    """Resolve media-bearing views with dual-read order.

    Order (per design):
      1. ``coverage_views`` / ``cardinal_views`` first-class fields when present
      2. legacy ``direction_variants`` keys (classified)
      3. empty (caller falls back to text facings)

    Returns a dict with keys ``cardinal``, ``coverage``, ``legacy_unknown``.
    """
    cardinal: dict[str, Any] = {}
    coverage: dict[str, Any] = {}
    unknown: dict[str, Any] = {}

    cv = getattr(node, "cardinal_views", None)
    if isinstance(cv, Mapping) and cv:
        for k, v in cv.items():
            cardinal[normalize_cardinal_key(str(k))] = v
    cov = getattr(node, "coverage_views", None)
    if isinstance(cov, Mapping) and cov:
        for k, v in cov.items():
            coverage[str(k).strip().lower().replace("-", "_")] = v

    legacy = getattr(node, "direction_variants", None) or {}
    leg_c, leg_cov, leg_u = split_direction_variants(legacy)
    for k, v in leg_c.items():
        cardinal.setdefault(k, v)
    for k, v in leg_cov.items():
        coverage.setdefault(k, v)
    unknown.update(leg_u)

    return {
        "cardinal": cardinal,
        "coverage": coverage,
        "legacy_unknown": unknown,
    }


def dual_write_location_variant(
    node: Any,
    view_key: str,
    variant: Any,
    *,
    legacy_mirror: bool = True,
) -> None:
    """Write into the correct bag; optionally mirror into ``direction_variants``."""
    kind = classify_location_variant_key(view_key)
    key = str(view_key).strip()
    if kind == "cardinal":
        bag = getattr(node, "cardinal_views", None)
        if bag is None or not isinstance(bag, MutableMapping):
            # pydantic models: set attribute if field exists
            if hasattr(node, "cardinal_views"):
                if not isinstance(getattr(node, "cardinal_views"), dict):
                    node.cardinal_views = {}
                bag = node.cardinal_views
            else:
                bag = None
        if isinstance(bag, dict):
            bag[normalize_cardinal_key(key)] = variant
    elif kind == "coverage":
        bag = getattr(node, "coverage_views", None)
        if hasattr(node, "coverage_views"):
            if not isinstance(getattr(node, "coverage_views"), dict):
                node.coverage_views = {}
            bag = node.coverage_views
        if isinstance(bag, dict):
            bag[key.lower().replace("-", "_")] = variant

    if legacy_mirror and hasattr(node, "direction_variants"):
        dv = node.direction_variants
        if not isinstance(dv, dict):
            node.direction_variants = {}
            dv = node.direction_variants
        norm = (
            normalize_cardinal_key(key)
            if kind == "cardinal"
            else key.lower().replace("-", "_")
        )
        dv[norm] = variant


def legacy_mirror_enabled() -> bool:
    import os

    raw = (os.getenv("MORPHEUSWIRE_LOCATION_VARIANT_LEGACY_MIRROR") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


__all__ = [
    "CARDINAL_KEYS",
    "KeyClass",
    "classify_location_variant_key",
    "dual_read_location_views",
    "dual_write_location_variant",
    "legacy_mirror_enabled",
    "normalize_cardinal_key",
    "split_direction_variants",
]
