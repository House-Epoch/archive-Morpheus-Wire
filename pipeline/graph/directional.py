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

import os
import re
from typing import Any


def scene_construction_mode() -> str:
    """Operating mode of the 3D scene-construction / previs layer.

    ``bypass`` — explicit degraded mode with the 3D layer off: no Tier-0 agents,
    single text-only frame-authoring round, no previs renders, no engine
    solve, no floorplan conditioning. Locations are served by the
    prompt-driven per-cardinal semantic view descriptions, and the
    deterministic ``cam_direction`` -> cardinal view / image selection in
    THIS module still applies (a pure text/dict lookup, no 3D dependency).

    ``full`` (DEFAULT) — the in-process 3D path: Tier-0 scene-construction agents,
    multi-round frame authoring grounded on previs renders, engine geometry
    solve, parser floorplan attach, and floorplan conditioning of location
    images. Set ``MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=bypass`` only when an
    intentionally degraded text-only run is acceptable.

    Canonical helper — phase2_node_rep, directional_bridge, the prompt
    assembler, and the parser all read the mode from here.
    """
    raw = (os.getenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE") or "full").strip().lower()
    if raw in {"bypass", "degraded", "degraded_text_only", "text_only"}:
        return "bypass"
    return "full"


def scene_construction_bypassed() -> bool:
    return scene_construction_mode() == "bypass"


def directional_engine_enabled() -> bool:
    """Whether the 3D geometry solver may overwrite authored frame values.

    The engine is the forward-looking 3D spatial build. It is NOT the default
    path: on an ordinary run the Story Atom graph already carries
    ``camera_facing_direction`` (six-dir, edged to the sub_location view) and
    per-cast blocking resolved from beat staging, and the solver would replace
    both with its own answer — two sources of truth for the same fact.

    Gated on the same switch as the rest of the spatial layer
    (``MORPHEUSWIRE_PREFERRED_SPATIAL``, default off), so a default run routes
    straight through to the Story Atom values.
    """
    if scene_construction_bypassed():
        return False
    try:
        from pipeline.spatial.preferred_path import preferred_spatial_enabled
    except Exception:  # noqa: BLE001 - never let the gate break a run
        return False
    try:
        return bool(preferred_spatial_enabled())
    except Exception:  # noqa: BLE001
        return False


def frame_blocking_reference_enabled() -> bool:
    """Whether the engine's camera-POV blocking render may be attached to frames.

    A standalone opt-in, independent of the spatial layer: it turns the 3D
    blocking guide back on without enabling the geometry solver's projection
    onto the graph. Kept here as the single reader so the render gate and the
    prompt assembler cannot drift apart.
    """
    return os.getenv(
        "MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "0"
    ).strip().lower() not in {"0", "false", "no", "off"}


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


# Horizontal cardinals that always map to a real directional location cell —
# north/east/south/west are the four cells of the 2x2 directional grid. (above/
# low have no cell of their own and resolve via the horizontal look-cardinal.)
# Ordered so a per-scene index fallback walks the compass instead of pinning
# every unauthored frame to one wall.
_FALLBACK_CARDINALS: tuple[str, ...] = ("north", "east", "south", "west")


def resolve_camera_facing(value: Any, fallback_index: int = 0) -> str:
    """Normalize an authored camera facing, NEVER returning empty.

    :func:`normalize_camera_facing` returns ``""`` for missing/unknown input —
    and an empty ``camera_facing`` is exactly what makes a frame *drop*: with no
    facing, :meth:`ReferenceImageCollector._resolve_location` has no cardinal to
    select and falls back to the root grid composite instead of the targeted
    sub-location direction cell. This wrapper closes that gap: when nothing is
    authored it returns a stable horizontal cardinal chosen by ``fallback_index``
    (the frame's sequence index), guaranteeing every frame resolves to a real
    direction cell. Mirrors ``phase2_node_rep._normalize_cam_direction``'s index
    fallback so the parse-time guarantee matches the Scene Stager's.

    The directional engine still wins when the frame carries a ``scene_intent``:
    the bridge overwrites this value with its deterministic solve (engine is the
    source of truth). This is purely the floor for frames the engine can't solve.
    """
    token = normalize_camera_facing(value)
    if token:
        return token
    return _FALLBACK_CARDINALS[fallback_index % len(_FALLBACK_CARDINALS)]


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
