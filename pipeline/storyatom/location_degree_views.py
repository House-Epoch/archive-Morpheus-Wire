"""Story Atom degree views as the location-tour cells.

Story Atom authors a place as six 60° slices — ``rad_000``…``rad_300``
(camera in the middle, looking out) or ``orb_000``…``orb_300`` (camera
outside, looking in). That set *is* the tour. The old compass six-dir
(NW/N/NE/SW/S/SE) was the same 2×3 job with different names.

This module is the one place that:
- reads ``radial`` / ``orbital`` bags off a Story Atom node
- orders them onto the 2×3 grid
- builds camera-view rows the renderer already knows how to stamp
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from pipeline.graph.v5.models import CameraPose, LocationCameraView
from pipeline.spatial.location_contract import LocationViewSpec

DEGREE_BEARINGS: tuple[str, ...] = ("000", "060", "120", "180", "240", "300")
DEGREE_GRID_POSITIONS: tuple[tuple[int, int], ...] = (
    (0, 0),
    (1, 0),
    (2, 0),
    (0, 1),
    (1, 1),
    (2, 1),
)
DEGREE_CELL_SLOTS: tuple[str, ...] = (
    "top left",
    "top middle",
    "top right",
    "bottom left",
    "bottom center",
    "bottom right",
)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return "" if value in (None, [], {}) else str(value).strip()


def normalize_bearing(value: Any) -> str:
    token = _text(value)
    if token.startswith(("rad_", "orb_")):
        token = token.split("_", 1)[1]
    if token.isdigit():
        return f"{int(token):03d}"
    return token


def view_id_for(family: str, bearing: Any) -> str:
    prefix = "rad" if family == "radial" else "orb" if family == "orbital" else family
    return f"{prefix}_{normalize_bearing(bearing)}"


def bag_as_map(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        prose = _text(value)
        if not prose:
            continue
        bearing = normalize_bearing(key)
        if bearing:
            out[bearing] = prose
    return out


def primary_degree_family(row: dict[str, Any]) -> str:
    """Which wrap the 2×3 tour is drawn for.

    A place is supposed to be one wrap. When both bags have prose, interior
    wins (stand in the room and turn) unless the node is exterior-only.
    """
    radial = bag_as_map(row.get("radial"))
    orbital = bag_as_map(row.get("orbital"))
    if radial and orbital:
        if row.get("has_exterior") and not row.get("has_interior"):
            return "orbital"
        return "radial"
    if radial:
        return "radial"
    if orbital:
        return "orbital"
    return ""


def _wrap_family(row: dict[str, Any]) -> str:
    """Family implied by Story Atom's wrap option when bags are empty."""
    wrap = _text(row.get("wrap")).lower()
    if "orbital" in wrap:
        return "orbital"
    if "radial" in wrap or "six" in wrap:
        return "radial"
    return ""


def location_has_multiview(row: dict[str, Any]) -> bool:
    """True when this place authored a 2×3 wrap (bags, wrap option, or views)."""
    return bool(view_cells_for_row(row))


def _camera_view_cells(row: dict[str, Any], *, family: str = "") -> list[tuple[str, str]]:
    views = row.get("camera_views")
    if not isinstance(views, list):
        return []
    recovered: list[tuple[str, str]] = []
    for view in views:
        if isinstance(view, dict):
            key = _text(view.get("view_id"))
            prose = _text(view.get("label"))
        else:
            key = _text(getattr(view, "view_id", ""))
            prose = _text(getattr(view, "label", ""))
        if not is_degree_key(key):
            continue
        if family == "radial" and not key.startswith("rad_"):
            continue
        if family == "orbital" and not key.startswith("orb_"):
            continue
        recovered.append((key, prose or key))
    return recovered[:6]


def view_cells_for_row(row: dict[str, Any], *, family: str = "") -> list[tuple[str, str]]:
    """Degree cells to generate, split, and assign.

    Prefer authored radial/orbital bags. A wrap option without bags still
    means six views (rad_000… or orb_000…). Camera views already on the
    row recover the same keys after hydrate.
    """
    cells = degree_cells(row, family=family)
    if cells:
        return cells
    implied = primary_degree_family(row) or _wrap_family(row)
    if family and implied and family != implied:
        return []
    chosen = family or implied
    if chosen in {"radial", "orbital"} and implied:
        return [(view_id_for(chosen, bearing), "") for bearing in DEGREE_BEARINGS]
    return _camera_view_cells(row, family=family)


def degree_cells(row: dict[str, Any], *, family: str = "") -> list[tuple[str, str]]:
    """``(view_id, prose)`` in 2×3 row-major order for one wrap family."""
    chosen = family or primary_degree_family(row)
    if chosen not in {"radial", "orbital"}:
        return []
    bag = bag_as_map(row.get(chosen))
    if not bag:
        return []
    cells: list[tuple[str, str]] = []
    for bearing in DEGREE_BEARINGS:
        prose = bag.get(bearing) or ""
        if not prose:
            continue
        cells.append((view_id_for(chosen, bearing), prose))
    if cells:
        return cells
    # Unusual keys (not on the 60° ring) — keep authored order, cap at six.
    for bearing, prose in bag.items():
        cells.append((view_id_for(chosen, bearing), prose))
        if len(cells) == 6:
            break
    return cells


def degree_view_specs(cells: Sequence[tuple[str, str]]) -> tuple[LocationViewSpec, ...]:
    specs: list[LocationViewSpec] = []
    for index, (key, _prose) in enumerate(cells[:6]):
        col, row = DEGREE_GRID_POSITIONS[index]
        bearing = normalize_bearing(key)
        family = "radial" if key.startswith("rad_") else "orbital"
        specs.append(
            LocationViewSpec(
                key,
                f"{family.title()} {bearing}°",
                col,
                row,
                "wide",
                "eye",
                key,
            )
        )
    return tuple(specs)


def location_tour_grid_jobs(location: Any, *, is_sublocation: bool) -> list[tuple[str, str]]:
    """Which 2×3 tours to draw: interior, exterior, or both.

    Radial bags are the interior wrap; orbital bags are the exterior wrap.
    A place that authored both used to get only one job, so half the tour
    never drew. Roots without children still need a single tour so they are
    not just a 16:9 still.
    """
    views = list(getattr(location, "camera_views", None) or [])
    has_rad = any(str(getattr(view, "view_id", "") or "").startswith("rad_") for view in views)
    has_orb = any(str(getattr(view, "view_id", "") or "").startswith("orb_") for view in views)
    jobs: list[tuple[str, str]] = []
    if has_rad:
        jobs.append(("interior", "interior"))
    if has_orb:
        jobs.append(("exterior", "exterior"))
    if jobs:
        return jobs
    space = str(getattr(location, "space_kind", "") or "").strip().lower()
    if space not in {"interior", "exterior"}:
        space = "interior" if is_sublocation else "spatial_tour_2x3"
    if not is_sublocation and space == "interior":
        space = "spatial_tour_2x3"
    return [("", space)]


def camera_views_from_degree_bags(
    *,
    location_id: str,
    row: dict[str, Any],
    view_class: str = "environment",
) -> list[LocationCameraView]:
    """Every authored rad_/orb_ slice as a camera view, primary family first."""
    space = view_class if view_class in {"interior", "exterior", "environment"} else "environment"
    views: list[LocationCameraView] = []
    seen: set[str] = set()
    primary = primary_degree_family(row)
    families = [primary, "radial", "orbital"] if primary else ["radial", "orbital"]
    # Dedup while keeping primary-first order.
    ordered: list[str] = []
    for family in families:
        if family in {"radial", "orbital"} and family not in ordered:
            ordered.append(family)
    for family in ordered:
        for view_id, prose in degree_cells(row, family=family):
            if view_id in seen:
                continue
            seen.add(view_id)
            views.append(
                LocationCameraView(
                    view_id=view_id,
                    location_id=location_id,
                    view_class=space,
                    role=family,
                    camera=CameraPose(eye=(0.0, 1.6, 0.0), target=(0.0, 1.6, -1.0)),
                    label=prose,
                )
            )
    return views


def degree_cell_prompt_clause(cells: Sequence[tuple[str, str]]) -> str:
    """The 2×3 cell mandate, using authored degree prose instead of compass."""
    parts: list[str] = []
    for index, (view_id, prose) in enumerate(cells[:6]):
        slot = DEGREE_CELL_SLOTS[index]
        bearing = normalize_bearing(view_id)
        family = "radial" if view_id.startswith("rad_") else "orbital"
        sense = "from the centre looking out" if family == "radial" else "from outside looking in"
        parts.append(
            f"[{slot} cell: {family} {bearing}° ({sense}) — {prose}]"
        )
    return ", ".join(parts)


def cells_from_camera_views(location: Any) -> list[tuple[str, str]]:
    """Recover 2×3 cells from already-hydrated camera views."""
    views = list(getattr(location, "camera_views", None) or [])
    degree = [
        view
        for view in views
        if is_degree_key(getattr(view, "view_id", ""))
    ]
    if not degree:
        return []
    radial = [view for view in degree if str(view.view_id).startswith("rad_")]
    orbital = [view for view in degree if str(view.view_id).startswith("orb_")]
    space = str(getattr(location, "space_kind", "") or "").strip().lower()
    chosen = radial
    if space == "exterior" and orbital:
        chosen = orbital
    elif not radial:
        chosen = orbital
    by_bearing = {normalize_bearing(view.view_id): view for view in chosen}
    cells: list[tuple[str, str]] = []
    for bearing in DEGREE_BEARINGS:
        view = by_bearing.get(bearing)
        if view is None:
            continue
        cells.append((str(view.view_id), str(getattr(view, "label", "") or view.view_id)))
    if cells:
        return cells
    return [
        (str(view.view_id), str(getattr(view, "label", "") or view.view_id))
        for view in chosen[:6]
    ]


def is_degree_key(value: Any) -> bool:
    token = _text(value).lower()
    return token.startswith("rad_") or token.startswith("orb_")


def degree_keys_from(values: Iterable[Any]) -> tuple[str, ...]:
    return tuple(key for key in (_text(item) for item in values) if is_degree_key(key))


__all__ = [
    "DEGREE_BEARINGS",
    "DEGREE_CELL_SLOTS",
    "DEGREE_GRID_POSITIONS",
    "bag_as_map",
    "camera_views_from_degree_bags",
    "cells_from_camera_views",
    "degree_cell_prompt_clause",
    "degree_cells",
    "degree_keys_from",
    "degree_view_specs",
    "is_degree_key",
    "location_has_multiview",
    "normalize_bearing",
    "primary_degree_family",
    "view_cells_for_row",
    "view_id_for",
]
