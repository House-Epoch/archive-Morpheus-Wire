"""Deterministic directional engine.

Single source of truth that anchors a frame's camera facing
(``cam_direction`` from the Scene Stager) to:

  * the location's matching directional view text
    (``northfacing`` / ``southfacing`` / ``eastfacing`` / ``westfacing`` /
    ``exterior_view`` on ``LocationNode`` / ``SubLocationNode``), and
  * world-space cardinal positions for on-screen subjects
    (via ``SPATIAL_WORLD_MAP`` consumers).

Stage 2 (Frame Contract Writer), Stage 5 (prompt assembler) and the
reference collector all call into this module so they select the SAME
view for a given camera facing instead of each guessing independently.
"""

from __future__ import annotations

import re
from typing import Any

# Horizontal cam_direction tokens map to an authored directional view
# field. "above" (overhead establishing) borrows the exterior vista; "low"
# is a vertical angle with no cardinal wall, so it resolves to no override
# and callers keep the base/establishing description.
CAM_DIRECTION_TO_VIEW_ATTR: dict[str, str] = {
    "north": "northfacing",
    "south": "southfacing",
    "east": "eastfacing",
    "west": "westfacing",
    "above": "exterior_view",
}

# Full Scene-Stager cam_direction vocabulary (must match
# ``phase2_node_rep.CAM_DIRECTION_VOCAB``).
CAMERA_FACING_TOKENS = frozenset(
    {"north", "south", "east", "west", "above", "low"}
)

# Non-canonical spellings accepted elsewhere (``phase2_node_rep`` cam
# normalization, Stage-1 blueprints). Kept in sync so a legacy alias still
# anchors a directional view instead of silently losing orientation.
_CAMERA_FACING_ALIASES = {
    "overhead": "above",
    "top": "above",
    "high": "above",
    "ground": "low",
    "floor": "low",
}


def normalize_camera_facing(value: Any) -> str:
    """Normalize an authored camera-facing value to a canonical token.

    Accepts e.g. ``"North"``, ``"camera_facing_west"``, ``"east_facing"``,
    ``"camera facing west"``, and aliases like ``"overhead"`` / ``"ground"``.
    Returns one of the ``CAMERA_FACING_TOKENS`` or ``""`` when unknown.
    """
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    prefix = "camera_facing_"
    if raw.startswith(prefix):
        raw = raw[len(prefix):]
    raw = raw.replace("facing", " ")
    for token in re.split(r"[\s_-]+", raw):
        token = _CAMERA_FACING_ALIASES.get(token, token)
        if token in CAMERA_FACING_TOKENS:
            return token
    return ""


def _view_field(location_like: Any, attr: str) -> str:
    if location_like is None or not attr:
        return ""
    if isinstance(location_like, dict):
        return str(location_like.get(attr) or "").strip()
    return str(getattr(location_like, attr, "") or "").strip()


def resolve_directional_view(location_like: Any, camera_facing: Any) -> dict[str, str]:
    """Resolve the location view that matches a camera facing.

    Args:
        location_like: a ``LocationNode`` / ``SubLocationNode`` (or a dict
            carrying ``northfacing`` / … / ``exterior_view`` keys).
        camera_facing: the frame's camera facing (any accepted spelling).

    Returns a dict with:
        ``camera_facing`` — normalized token (may be ``""``),
        ``view_attr``     — resolved location attribute (may be ``""``),
        ``view_text``     — the authored directional description (may be ``""``).
    """
    facing = normalize_camera_facing(camera_facing)
    attr = CAM_DIRECTION_TO_VIEW_ATTR.get(facing, "")
    view_text = _view_field(location_like, attr)
    return {"camera_facing": facing, "view_attr": attr, "view_text": view_text}
