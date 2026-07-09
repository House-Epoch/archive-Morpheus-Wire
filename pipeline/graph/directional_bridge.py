"""Bridge: LLM room-intent → deterministic directional engine.

Maps the LLM-authored room-intent (LocationNode.floorplan + FrameNode.scene_intent)
onto the directional engine's solve_frame(env, entities, camera) input, solves the
geometry, and exposes the per-entity projection onto the active FrameCastVisible
blocking fields. Optional/additive: returns None when no room-intent is authored,
so the legacy LLM screen-space path applies unchanged.

This module is the only place that couples the graph schema to the engine; the
engine package (pipeline/directional) stays graph-agnostic.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

_CARDINALS = frozenset({"north", "south", "east", "west"})


def stable_layer_enabled() -> bool:
    """Phase B: pin CLAIMED_PROPS to the floorplan stable layer (default ON).

    Set ``MORPHEUSWIRE_STABLE_LAYER=0`` to fall back to legacy per-frame prop
    placement (each frame re-positions its props) — the rollback path while the
    stable layer is being validated.
    """
    return os.getenv(
        "MORPHEUSWIRE_STABLE_LAYER", "1"
    ).strip().lower() not in {"0", "false", "no", "off"}


def _anchor_base(home: str) -> str:
    """The base token of an anchor expression — ``"go_board:n"`` -> ``"go_board"``."""
    return str(home or "").split(":", 1)[0].strip()


def _anchor_bases(env: Optional[Mapping[str, Any]]) -> set[str]:
    """Every name the engine's anchor registry can resolve: structure ids + mark
    ids (both stamped into ``env``) plus the bare cardinals. Used to fail a claimed
    prop's dangling ``home`` back to its host object instead of emitting an anchor
    the engine would silently resolve to room-center (0,0)."""
    bases: set[str] = set(_CARDINALS)
    for s in ((env or {}).get("structures") or []):
        sid = str((s or {}).get("id") or "").strip()
        if sid:
            bases.add(sid)
    for m in ((env or {}).get("marks") or []):
        mid = str((m or {}).get("id") or "").strip()
        if mid:
            bases.add(mid)
    return bases


def resolve_floorplan_location(graph: Any, location_id: str) -> Any:
    """Return the location whose ``floorplan`` should drive ``location_id``'s frames.

    Room-intent is authored at ROOT-location granularity (the floorplan +
    directional grid live on the root), but frames carry SUB-location ids
    (``loc_lu_xian_stage``). So a sub-location without its own floorplan resolves
    to its parent root's floorplan-bearing node — that is the room the engine
    solves against and whose cardinal grid variants the frame points at. Returns
    the location itself when it already owns a floorplan, the parent root when it
    doesn't, or the original (possibly floorplan-less) node as a last resort.
    Fail-safe: never raises.
    """
    try:
        subs = getattr(graph, "sublocations", {}) or {}
        locs = getattr(graph, "locations", {}) or {}
        loc = subs.get(location_id) or locs.get(location_id)
        if loc is not None and getattr(loc, "floorplan", None) is not None:
            return loc
        parent_id = str(getattr(loc, "parent_location_id", "") or "") if loc is not None else ""
        if parent_id:
            root = locs.get(parent_id)
            if root is not None and getattr(root, "floorplan", None) is not None:
                return root
        # Last resort: any root whose id is a prefix of the sub id (handles
        # sublocation ids like loc_lu_xian_stage -> loc_lu_xian when
        # parent_location_id was not stamped).
        if loc is None or getattr(loc, "floorplan", None) is None:
            for rid, rnode in sorted(locs.items(), key=lambda kv: len(kv[0]), reverse=True):
                if getattr(rnode, "floorplan", None) is not None and str(location_id).startswith(rid):
                    return rnode
        return loc
    except Exception:  # noqa: BLE001 - resolution must never break the run
        return None


def _half_extents(floorplan_or_env: Any) -> tuple[float, float]:
    """Return (half_width, half_depth) world half-extents for a floorplan or env.

    Accepts either a ``Floorplan`` model (grid_width/grid_depth attrs) or an
    already-built engine ``env`` dict ({"grid": {"width", "depth"}}).
    """
    if isinstance(floorplan_or_env, Mapping):
        grid = floorplan_or_env.get("grid") or {}
        return float(grid.get("width", 8.0)) / 2.0, float(grid.get("depth", 8.0)) / 2.0
    return (float(getattr(floorplan_or_env, "grid_width", 8.0)) / 2.0,
            float(getattr(floorplan_or_env, "grid_depth", 8.0)) / 2.0)


def _to_world_z(value: Any, half: float) -> float:
    """Map an authored NORMALIZED z (-1..1) to ENGINE world z — WITH the axis flip.

    The entire authoring layer (frame_contract_writer / set_designer prompts,
    the cold placer, the storyboard grounding renders) uses a map convention:
    +z = NORTH ("an object against the north wall sits at high +z"). The engine
    + 3D renderer + grid-cut layout use screen convention: NORTH = -z. This is
    the single conversion boundary; without the flip every authored camera and
    placement lands depth-MIRRORED (a 'shot from the south door' solves jammed
    against the north wall with the whole cast behind the lens — live evidence:
    directional_local_live_001 f_007). x needs no flip (+x = east on both sides).
    """
    return -_to_world(value, half)


def _to_world(value: Any, half: float) -> float:
    """Map an authored NORMALIZED coordinate (-1..1, 0,0=room center) to a world
    coordinate scaled by the room's half-extent.

    Every coordinate the room-intent pipeline authors — floorplan objects, cast
    placements, and the per-frame camera — is normalized to -1..1 (the cold
    item-placer clamps to this range and the agent prompts specify it). The
    engine + renderer, by contrast, work in WORLD units sized by the floorplan
    grid (and ``cardinal_camera`` already uses half-extents). Without this scale,
    an authored x=1.0 would land at 1 world-unit (near center of a 12-wide room)
    instead of the wall, collapsing all blocking toward the middle. ``±1`` now
    maps to the walls.
    """
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = 0.0
    return v * float(half)


# Rough footprint (world units: width, depth, height) per size keyword. Keeps the
# blocking render's object sizing legible without authoring exact dimensions.
_SIZE_DIMS: dict[str, tuple[float, float, float]] = {
    "small": (0.6, 0.6, 0.7),
    "medium": (1.1, 1.1, 1.2),
    "large": (1.8, 1.8, 1.8),
}


def _size_dims(size: Any) -> tuple[float, float, float]:
    return _SIZE_DIMS.get(str(size or "medium").strip().lower(), _SIZE_DIMS["medium"])


def _stamp_identity(entity: dict, registry: Optional[Mapping[str, Any]]) -> dict:
    """Attach ``color`` (hex) + ``label`` (name) onto one engine entity dict.

    Looks the entity's ``id`` up in the identity registry (the
    ``{node_id: {name, color: {hex}}}`` map from
    :mod:`pipeline.graph.color_index`) and stamps the hex color + display name so
    the directional renderer can color/label the shape by its named subject.

    Additive + fail-safe: no registry, no matching entry, or a malformed entry
    leaves the entity untouched and the renderer's hardcoded default applies.
    Never raises; never mutates ``registry``.
    """
    if not registry:
        return entity
    try:
        entry = registry.get(str(entity.get("id") or ""))
    except Exception:  # noqa: BLE001 - registry lookup must never break the run
        return entity
    if not isinstance(entry, Mapping):
        return entity
    color = entry.get("color")
    if isinstance(color, Mapping) and color.get("hex"):
        entity["color"] = str(color["hex"])
    if entry.get("name"):
        entity["label"] = str(entry["name"])
    return entity


def _opening_dict(opening: Any) -> dict:
    """Map one ``FloorplanOpening`` → an engine wall-opening dict.

    Preserves the authored ``type``/``offset``/``desc`` (the engine's
    ``wallOpenings`` reads each) instead of the prior hardcoded
    ``type="opening"``/``offset=0`` that stacked every opening at wall-center.
    Adds an ``elevation`` field — ``"lifted"`` for windows (they sit off the
    ground) else ``"floor"`` — so the renderer knows a window isn't at floor
    level. Fail-safe: any malformed field falls back to a floor-level passage."""
    otype = str(getattr(opening, "type", "") or "passage")
    try:
        offset = float(getattr(opening, "offset", 0.0) or 0.0)
    except (TypeError, ValueError):
        offset = 0.0
    elevation = "lifted" if otype == "window" else "floor"
    return {
        "type": otype,
        "desc": str(getattr(opening, "desc", "") or ""),
        "offset": offset,
        "elevation": elevation,
    }


def build_env_from_floorplan(
    floorplan: Any,
    location_id: str = "loc",
    *,
    registry: Optional[Mapping[str, Any]] = None,
) -> Optional[dict]:
    """Map a `Floorplan` (top-down room model) → engine ``env`` JSON.

    This is the floorplan half of :func:`build_engine_inputs`, exposed on its own
    so callers that only have a location (no per-frame scene_intent) — e.g. the
    Phase-2 location-grid rough render — can still build the deterministic
    directional ``env`` from the authored geometry. Returns None when no floorplan
    is authored so the legacy text-only path applies.
    """
    if not floorplan:
        return None
    # Clamp the room to a sane interior range so blocking renders stay CONSISTENT:
    # LLM floorplans range ~5x4 to 12x12, which makes fixed-size cast look cramped
    # in tiny rooms and lost in huge ones. Floor at 7m (cast not cramped), cap 16m.
    gw = min(16.0, max(7.0, float(getattr(floorplan, "grid_width", 8.0)) or 8.0))
    gd = min(16.0, max(7.0, float(getattr(floorplan, "grid_depth", 8.0)) or 8.0))
    half_w, half_d = gw / 2.0, gd / 2.0
    env: dict = {
        "id": str(location_id or "loc"),
        "grid": {"width": gw, "depth": gd},
        "walls": [
            {"side": w.side, "desc": w.desc,
             "kind": str(getattr(w, "kind", "") or "wall"),
             "height_m": float(getattr(w, "height_m", 0.0) or 0.0),
             "openings": [_opening_dict(o) for o in (w.openings or [])]}
            for w in (floorplan.walls or [])
        ],
        "structures": [
            _stamp_identity(_structure_from_object(o, half_w, half_d, floorplan), registry)
            for o in (floorplan.objects or [])
        ],
        # Stable-layer MARKS (Phase B): named points the engine's anchor registry
        # resolves to a fixed (x,z). They are NOT drawn meshes — they seed the
        # registry so a claimed prop's `home` mark resolves identically every shot.
        "marks": [
            {"id": m.mark_id,
             "pos": {"x": _to_world(m.x, half_w), "z": _to_world_z(m.z, half_d)},
             "desc": getattr(m, "desc", "") or ""}
            for m in (getattr(floorplan, "marks", None) or [])
        ],
    }
    # Authored wall height (meters; renderer default 2.4 when absent).
    wall_height = getattr(floorplan, "wall_height", None)
    try:
        if wall_height is not None and float(wall_height) > 0:
            env["wall_height"] = float(wall_height)
    except (TypeError, ValueError):
        pass
    # ZONES: adjacent stage areas at signed elevations (a lane below a balcony).
    # Authored in METERS as center offsets from stage center — they typically
    # sit OUTSIDE the wall shell, so the -1..1 normalized convention of in-room
    # placements does not apply.
    zones = []
    for zn in (getattr(floorplan, "zones", None) or []):
        try:
            zones.append({
                "id": str(getattr(zn, "zone_id", "") or "zone"),
                "x": float(getattr(zn, "x_m", 0.0) or 0.0),
                # Authoring convention is +z = NORTH; the engine renders screen
                # convention (north = -z). Same single-boundary flip the
                # normalized placements get in _to_world_z.
                "z": -float(getattr(zn, "z_m", 0.0) or 0.0),
                "width": float(getattr(zn, "width_m", 6.0) or 6.0),
                "depth": float(getattr(zn, "depth_m", 6.0) or 6.0),
                "elevation_m": float(getattr(zn, "elevation_m", 0.0) or 0.0),
                "desc": str(getattr(zn, "desc", "") or ""),
            })
        except (TypeError, ValueError):
            continue
    if zones:
        env["zones"] = zones

    def _zone_of(zid: str):
        zid = str(zid or "").strip()
        for zn in zones:
            if zn["id"] == zid:
                return zn
        return None

    def _pt(x: Any, z: Any, zn) -> dict:
        if zn is not None:
            zw2, zd2 = zn["width"] / 2.0, zn["depth"] / 2.0
            return {"x": zn["x"] + _to_world(x, zw2), "z": zn["z"] - _to_world(z, zd2)}
        return {"x": _to_world(x, half_w), "z": _to_world_z(z, half_d)}

    _TIER_H = {1: 0.35, 2: 0.75, 3: 1.1, 4: 1.8}
    barriers = []
    for b in (getattr(floorplan, "barriers", None) or []):
        zn = _zone_of(getattr(b, "zone", ""))
        try:
            h = float(getattr(b, "height_m", 0.0) or 0.0) or _TIER_H.get(int(getattr(b, "height_tier", 3) or 3), 1.1)
            barriers.append({
                "id": str(getattr(b, "barrier_id", "") or "barrier"),
                "kind": str(getattr(b, "kind", "") or "railing"),
                "p1": _pt(b.x1, b.z1, zn), "p2": _pt(b.x2, b.z2, zn),
                "height": h,
                "mount_y": float(getattr(b, "mount_y_m", 0.0) or 0.0),
                "elev": float(zn["elevation_m"]) if zn else 0.0,
                "desc": str(getattr(b, "desc", "") or ""),
            })
        except (TypeError, ValueError):
            continue
    if barriers:
        env["barriers"] = barriers

    paths = []
    for pth in (getattr(floorplan, "paths", None) or []):
        zn = _zone_of(getattr(pth, "zone", ""))
        try:
            pts = [_pt(m.x, m.z, zn) for m in (getattr(pth, "points", None) or [])]
            if len(pts) >= 2:
                paths.append({
                    "id": str(getattr(pth, "path_id", "") or "path"),
                    "kind": str(getattr(pth, "kind", "") or "street"),
                    "points": pts,
                    "width": float(getattr(pth, "width_m", 2.0) or 2.0),
                    "elev": float(zn["elevation_m"]) if zn else 0.0,
                })
        except (TypeError, ValueError):
            continue
    if paths:
        env["paths"] = paths

    buildings = []
    for bd in (getattr(floorplan, "buildings", None) or []):
        zn = _zone_of(getattr(bd, "zone", ""))
        try:
            buildings.append({
                "id": str(getattr(bd, "building_id", "") or "building"),
                "label": str(getattr(bd, "name", "") or getattr(bd, "building_id", "") or ""),
                "pos": _pt(bd.x, bd.z, zn),
                "w": float(getattr(bd, "w_m", 6.0) or 6.0),
                "d": float(getattr(bd, "d_m", 5.0) or 5.0),
                "h": float(getattr(bd, "h_m", 4.0) or 4.0),
                "yaw_deg": float(getattr(bd, "yaw_deg", 0.0) or 0.0),
                "facade": str(getattr(bd, "facade", "") or ""),
                "openings": [_opening_dict(o) for o in (getattr(bd, "openings", None) or [])],
                "elev": float(zn["elevation_m"]) if zn else 0.0,
            })
        except (TypeError, ValueError):
            continue
    if buildings:
        env["buildings"] = buildings

    stairs = []
    for st in (getattr(floorplan, "stairs", None) or []):
        zn = _zone_of(getattr(st, "zone", ""))
        try:
            stairs.append({
                "id": str(getattr(st, "stair_id", "") or "stair"),
                "kind": str(getattr(st, "kind", "") or "straight"),
                "p1": _pt(st.x1, st.z1, zn), "p2": _pt(st.x2, st.z2, zn),
                "width": float(getattr(st, "width_m", 1.2) or 1.2),
                "rise": float(getattr(st, "rise_m", 3.0) or 3.0),
                "curve_deg": float(getattr(st, "curve_deg", 0.0) or 0.0),
                "elev": float(zn["elevation_m"]) if zn else 0.0,
            })
        except (TypeError, ValueError):
            continue
    if stairs:
        env["stairs"] = stairs

    patches = []
    for pa in (getattr(floorplan, "floor_patches", None) or []):
        zn = _zone_of(getattr(pa, "zone", ""))
        try:
            patches.append({
                "id": str(getattr(pa, "patch_id", "") or "patch"),
                "pos": _pt(pa.x, pa.z, zn),
                "w": float(getattr(pa, "w_m", 2.0) or 2.0),
                "d": float(getattr(pa, "d_m", 2.0) or 2.0),
                "height": float(getattr(pa, "height_m", 0.0) or 0.0),
                "elev": float(zn["elevation_m"]) if zn else 0.0,
            })
        except (TypeError, ValueError):
            continue
    if patches:
        env["floor_patches"] = patches
    return env


def _structure_from_object(o: Any, half_w: float, half_d: float, floorplan: Any) -> dict:
    """One floorplan object -> engine structure: zone-aware position + real-
    meter dims overriding the size keyword. A zone object stands ON its zone
    (elevation stamped for the renderer)."""
    zone = None
    zid = str(getattr(o, "zone", "") or "").strip()
    if zid:
        for zn in (getattr(floorplan, "zones", None) or []):
            if str(getattr(zn, "zone_id", "") or "") == zid:
                zone = zn
                break
    if zone is not None:
        zw2 = float(getattr(zone, "width_m", 6.0) or 6.0) / 2.0
        zd2 = float(getattr(zone, "depth_m", 6.0) or 6.0) / 2.0
        pos = {"x": float(getattr(zone, "x_m", 0.0) or 0.0) + _to_world(o.x, zw2),
               "z": -float(getattr(zone, "z_m", 0.0) or 0.0) - _to_world(o.z, zd2)}
    else:
        pos = {"x": _to_world(o.x, half_w), "z": _to_world_z(o.z, half_d)}
    ent = _with_shape(
        {"id": o.object_id, "pos": pos,
         "desc": o.desc, "landmark": bool(o.landmark)},
        getattr(o, "shape", "") or "box", getattr(o, "size", "") or "medium",
        getattr(o, "height", None),
    )
    # Real-meter dims override the size keyword wholesale.
    try:
        w = float(getattr(o, "w_m", 0.0) or 0.0)
        d = float(getattr(o, "d_m", 0.0) or 0.0)
        h = float(getattr(o, "h_m", 0.0) or 0.0)
    except (TypeError, ValueError):
        w = d = h = 0.0
    if w > 0 or d > 0:
        # PROPORTION CLAMP: furniture may not dwarf its stage. Cap the
        # footprint at 45% of the stage's short side (60% for landmark
        # platforms/stages), preserving aspect — an over-authored 2.5m "go
        # table" in a 6m room scales back to plausible furniture.
        if zone is not None:
            short = min(float(getattr(zone, "width_m", 6.0) or 6.0),
                        float(getattr(zone, "depth_m", 6.0) or 6.0))
        else:
            short = 2.0 * min(half_w, half_d)
        cap = (0.60 if bool(getattr(o, "landmark", False)) else 0.45) * max(short, 1.0)
        biggest = max(w, d)
        if biggest > cap > 0:
            scale_f = cap / biggest
            w = w * scale_f if w > 0 else w
            d = d * scale_f if d > 0 else d
        size = dict(ent.get("size") or {})
        if w > 0:
            size["w"] = w
        if d > 0:
            size["d"] = d
        ent["size"] = size
    if h > 0:
        ent["height"] = h
    if zone is not None:
        ent["elev"] = float(getattr(zone, "elevation_m", 0.0) or 0.0)
    try:
        yaw = float(getattr(o, "yaw_deg", 0.0) or 0.0)
        if yaw:
            ent["yaw_deg"] = yaw
        mount = float(getattr(o, "mount_y_m", 0.0) or 0.0)
        if mount > 0:
            ent["mount_y"] = mount
    except (TypeError, ValueError):
        pass
    return ent


def _with_shape(entity: dict, shape: str, size: str, height: Any = None) -> dict:
    """Attach a logical ``shape`` + numeric ``size`` {w,d,h} (from a size keyword)
    so the renderer draws the object as its real form (a Go board = a low flat
    box) instead of a default person-capsule. An explicit authored ``height``
    (world units, Phase B) overrides the size-keyword height when > 0."""
    w, d, h = _size_dims(size)
    if height is not None:
        try:
            hv = float(height)
            if hv > 0:
                h = hv
        except (TypeError, ValueError):
            pass
    entity["shape"] = str(shape or "box")
    entity["size"] = {"w": w, "d": d, "h": h}
    entity["height"] = h
    return entity


def cardinal_camera(env: dict, facing: str, anchor: Optional[Mapping] = None) -> dict:
    """Build a global-mode camera that looks toward the named cardinal wall.

    The engine's global camera takes ``pos`` + ``facing`` (cardinal). To *see* the
    north wall the camera sits toward the opposite (south) edge of the grid and
    faces north, so the wall fills the frame. Used to render each panel of the
    rough directional location grid from a single shared floorplan.

    ``anchor`` (a SUB-location's authored normalized ``{x, z}`` position within the
    room, -1..1 with room-center origin) shifts the camera along the axis
    PERPENDICULAR to its facing so the wall-elevation view is laterally centered on
    the sub's spot — the retreat depth is unchanged. This is the only addition to
    the core wall-elevation logic; absent → room-centered exactly as before, so
    root-location grids are byte-for-byte unchanged.
    """
    face = str(facing or "north").lower()
    grid = (env or {}).get("grid") or {}
    half_w = float(grid.get("width", 8.0)) / 2.0
    half_d = float(grid.get("depth", 8.0)) / 2.0
    # Stand near the wall opposite the one we want to look at.
    back = 0.85  # fraction of the half-extent to retreat toward the far edge
    pos = {
        "north": {"x": 0.0, "z": half_d * back},
        "south": {"x": 0.0, "z": -half_d * back},
        "east": {"x": -half_w * back, "z": 0.0},
        "west": {"x": half_w * back, "z": 0.0},
    }.get(face, {"x": 0.0, "z": half_d * back})
    if anchor:
        # Sub-location lateral positioning: keep the retreat depth, slide the camera
        # along the lateral axis to the sub's authored spot (clamped to the room).
        if face in ("north", "south"):
            ax = _to_world(anchor.get("x", 0.0), half_w)
            pos = {"x": max(-half_w, min(half_w, ax)), "z": pos["z"]}
        else:
            # Anchor z is AUTHORED (+z=north convention) — flip into engine space.
            az = _to_world_z(anchor.get("z", 0.0), half_d)
            pos = {"x": pos["x"], "z": max(-half_d, min(half_d, az))}
    return {"mode": "global", "pos": pos, "facing": face}


# Minimum solve-camera distance (meters) per authored framing tier. A "medium"
# intent authored with dist 1.2 used to solve a macro camera whose subject
# measured ~145% of frame height — the previs and the SPATIAL GROUNDING text
# then both demanded an impossible composition. Close-ups legitimately want a
# large face, so they keep a small floor.
_FRAMING_TIER_MIN_DIST: dict[str, float] = {
    "close_up": 1.2,
    "extreme_close_up": 0.6,
    "medium_close": 1.8,
    "medium": 2.4,
    "medium_two_shot": 2.4,
    "medium_single": 2.4,
    "medium_wide": 3.2,
    "wide": 4.5,
    "extreme_wide": 7.0,
}
_DEFAULT_MIN_DIST = 2.2


def _framing_tier_min_dist(frame: Any) -> float:
    tier = str(getattr(frame, "framing_tier", "") or "").strip().lower()
    if not tier:
        # framing_tier is rarely persisted on the node; the authored tier rides
        # as the FIRST token of shot_description ("medium; eye_level; ...").
        shot = str(getattr(frame, "shot_description", "") or "")
        head = shot.split(";", 1)[0].strip().lower().replace(" ", "_")
        if head:
            tier = head
    if not tier:
        return _DEFAULT_MIN_DIST
    return _FRAMING_TIER_MIN_DIST.get(tier, _DEFAULT_MIN_DIST)


def build_engine_inputs(
    location: Any,
    frame: Any,
    *,
    registry: Optional[Mapping[str, Any]] = None,
) -> Optional[tuple[dict, list, dict]]:
    """Map (location.floorplan, frame.scene_intent) → engine (env, entities, camera).

    Returns None unless a floorplan, scene_intent, and camera are all present.

    When an identity ``registry`` is supplied, each engine entity (and every
    floorplan structure) is stamped with its ``color`` (hex) + ``label`` (name)
    so the directional renderer colors/labels the shape by its named subject.
    Additive + fail-safe: a missing registry leaves entities un-stamped and the
    renderer's hardcoded default applies.
    """
    from pipeline.graph.directional import scene_construction_bypassed

    if scene_construction_bypassed():
        # The 3D layer is bypassed (extracted to a microservice): even when a
        # floorplan/scene_intent leaked in from an older run or a Phase-1
        # sidecar, the engine must not solve — the legacy screen-space path
        # and the cardinal location-image grid are the staging reference.
        return None
    floorplan = getattr(location, "floorplan", None)
    intent = getattr(frame, "scene_intent", None)
    if not floorplan or not intent or not getattr(intent, "camera", None):
        return None

    env = build_env_from_floorplan(
        floorplan,
        str(getattr(location, "location_id", "") or "loc"),
        registry=registry,
    )
    # Authored placements + camera are NORMALIZED (-1..1); scale to world by the
    # same half-extents the floorplan structures + cardinal_camera use, so cast
    # and camera reach the walls instead of collapsing toward room center.
    half_w, half_d = _half_extents(env)

    # ── Stable layer (Phase B): pin CLAIMED props from the floorplan ──────────
    # A prop CLAIMED on a floorplan object is PINNED for the whole scene: its
    # position comes ONLY from the floorplan (literal home_x/home_z, a mark/anchor
    # `home`, or — default — the host object's coords), never from a per-frame
    # placement. Same floorplan -> identical coords in every shot, zero per-shot
    # input. Per-frame placements of a claimed prop are dropped below. Gated by
    # MORPHEUSWIRE_STABLE_LAYER so the legacy per-frame behavior is recoverable.
    claimed: dict[str, dict] = {}
    if stable_layer_enabled():
        known_bases = _anchor_bases(env)
        for o in (getattr(floorplan, "objects", None) or []):
            # Same conversion as the env structure stamp above — z is FLIPPED at
            # the authoring->engine boundary, so the pin lands ON its host object.
            host = {"x": _to_world(o.x, half_w), "z": _to_world_z(o.z, half_d)}
            for c in (getattr(o, "claimed_props", None) or []):
                pid = str(getattr(c, "prop_id", "") or "").strip()
                if not pid:
                    continue
                if pid.startswith("cast_"):
                    # claimed_props are for PROPS; a cast id here is author error.
                    # Ignore it so a cast member isn't pinned/dropped as a prop.
                    logger.debug("stable-layer: ignoring claim on cast id %s (props only)", pid)
                    continue
                ent: dict = {"id": pid, "kind": "prop"}
                home = str(getattr(c, "home", "") or "").strip()
                hx, hz = getattr(c, "home_x", None), getattr(c, "home_z", None)
                if (hx is None) != (hz is None):
                    # Only one of the literal pair authored — not a usable override;
                    # log so a half-authored literal doesn't silently fall through.
                    logger.debug(
                        "stable-layer: prop %s has a half-specified literal home "
                        "(home_x=%s, home_z=%s); ignoring it", pid, hx, hz,
                    )
                if hx is not None and hz is not None:
                    # Explicit literal override wins (authored z -> flipped engine z).
                    ent["pos"] = {"x": _to_world(hx, half_w), "z": _to_world_z(hz, half_d)}
                elif home and _anchor_base(home) in known_bases:
                    # A resolvable mark / "<object>:<side>" / cardinal anchor.
                    # Emit `anchor` and NOT `pos` (the engine prefers pos over anchor).
                    ent["anchor"] = home
                else:
                    if home:
                        logger.debug(
                            "stable-layer: prop %s home %r is unresolvable; pinning to "
                            "host object coords instead of a dangling anchor", pid, home,
                        )
                    # Empty home OR a dangling reference -> sit on the host object.
                    # Never emit a dangling anchor the engine silently centers at (0,0).
                    ent["pos"] = dict(host)
                ent = _with_shape(ent, getattr(c, "shape", "") or "low_box",
                                  getattr(c, "size", "") or "small")
                if pid in claimed:
                    logger.debug(
                        "stable-layer: prop %s claimed by more than one object; "
                        "last claim wins", pid,
                    )
                claimed[pid] = _stamp_identity(ent, registry)

    # Zone lookup for cross-level placements: an entity placed IN a zone (the
    # lane below the balcony) normalizes its (x,z) within THAT zone's rect and
    # inherits the zone's elevation when none is authored — a -1..1 placement
    # clamped to the stage could never physically reach the adjacent area.
    env_zones = {str(z.get("id") or ""): z for z in (env.get("zones") or [])}

    entities = []
    for p in (intent.placements or []):
        # A claimed prop is pinned by the stable layer; ignore any per-frame
        # placement that would otherwise re-position it.
        if str(p.entity_id) in claimed:
            continue
        kind = "cast" if str(p.entity_id).startswith("cast_") else "prop"
        zone = env_zones.get(str(getattr(p, "zone", "") or ""))
        if zone is None:
            # ZONE-SNAP fallback: an entity whose story elevation matches a
            # floorplan zone (±1m) stands IN that zone even when the contract
            # never named it — otherwise it floats below/above the room shell.
            try:
                _pe = float(getattr(p, "elevation_m", 0.0) or 0.0)
            except (TypeError, ValueError):
                _pe = 0.0
            if _pe:
                for _zn in env_zones.values():
                    if abs(float(_zn.get("elevation_m") or 0.0) - _pe) <= 1.0:
                        zone = _zn
                        break
        if zone:
            zw2 = float(zone.get("width") or 6.0) / 2.0
            zd2 = float(zone.get("depth") or 6.0) / 2.0
            pos = {"x": float(zone.get("x") or 0.0) + _to_world(p.x, zw2),
                   "z": float(zone.get("z") or 0.0) - _to_world(p.z, zd2)}
        else:
            pos = {"x": _to_world(p.x, half_w), "z": _to_world_z(p.z, half_d)}
        ent = {"id": p.entity_id, "kind": kind,
               "pos": pos,
               "facing": p.facing or "", "looking_at": p.looking_at or ""}
        # Pass the authored posture + surface through untouched (mirrors the
        # shape/size attachment below). No geometry here — the engine resolves
        # the render bucket + base_y from these. Fail-safe defaults keep an
        # unauthored entity rendering as a standing capsule on the floor.
        ent["posture"] = getattr(p, "posture", "") or "standing"
        ent["surface"] = getattr(p, "surface", "") or "floor"
        # Optional authored mannequin pose detail (arms / torso lean / head
        # turn). Only attach the keys actually authored so the renderer's
        # posture preset fills the rest.
        pose: dict = {}
        for src, dst in (("left_arm", "left_arm"), ("right_arm", "right_arm"),
                         ("left_leg", "left_leg"), ("right_leg", "right_leg"),
                         ("weight_on", "weight_on"),
                         ("torso_lean_deg", "torso_lean_deg"),
                         ("head_yaw_deg", "head_yaw_deg"),
                         ("head_pitch_deg", "head_pitch_deg")):
            val = getattr(p, src, None)
            if val is None or val == "":
                continue
            pose[dst] = val
        if pose:
            ent["pose"] = pose
        # Story elevation (floors/balconies, meters) — folds into engine base_y.
        # A zone placement inherits its zone's elevation when none is authored.
        try:
            ent["elevation"] = float(getattr(p, "elevation_m", 0.0) or 0.0)
        except (TypeError, ValueError):
            ent["elevation"] = 0.0
        if zone and not ent["elevation"]:
            ent["elevation"] = float(zone.get("elevation_m") or 0.0)
        # Props carry a logical shape so the renderer draws a real object, not a
        # person capsule (default low_box = a flat surface like a board/table).
        # Cast carry no shape -> the renderer's capsule (a standing figure).
        if kind == "prop":
            ent = _with_shape(ent, getattr(p, "shape", "") or "low_box",
                              getattr(p, "size", "") or "small")
        entities.append(_stamp_identity(ent, registry))

    # Append the pinned claimed props (same coords every shot, zero per-shot input).
    entities.extend(claimed.values())

    # CONVERSATION-SPREAD GUARD (mirror of the cold placer's boundary rule for
    # graphs already built): two same-level cast both authored AT the walls
    # (the normalized-units confusion) pull toward their midpoint to a 2.4m
    # spread — no camera inside the room can frame a wall-to-wall pair.
    cast_ents = [e for e in entities if e.get("kind") == "cast"
                 and not float(e.get("elevation") or 0.0)]
    if len(cast_ents) == 2:
        e1, e2 = cast_ents
        dx = e1["pos"]["x"] - e2["pos"]["x"]
        dz = e1["pos"]["z"] - e2["pos"]["z"]
        spread = (dx * dx + dz * dz) ** 0.5
        short = 2.0 * min(half_w, half_d)
        at_wall = all(
            abs(abs(e["pos"]["x"]) - half_w) < 0.15 * half_w
            or abs(abs(e["pos"]["z"]) - half_d) < 0.15 * half_d
            for e in cast_ents
        )
        if at_wall and spread > 0.7 * short and spread > 3.0:
            cx = (e1["pos"]["x"] + e2["pos"]["x"]) / 2.0
            cz = (e1["pos"]["z"] + e2["pos"]["z"]) / 2.0
            ux, uz = dx / spread, dz / spread
            for ent, sign in ((e1, 1.0), (e2, -1.0)):
                ent["pos"] = {"x": cx + sign * ux * 1.2, "z": cz + sign * uz * 1.2}

    cam = intent.camera
    if (cam.mode or "global") == "rig" and list(getattr(cam, "targets", []) or []):
        camera = {"mode": "rig",
                  "elevation_m": float(getattr(cam, "elevation_m", 0.0) or 0.0),
                  "targets": [str(t) for t in (cam.targets or [])],
                  }
        position = str(getattr(cam, "position", "") or "").strip()
        if position:
            camera["position"] = position
        # No position authored -> the engine AUTO-PLACES the rig (the legacy
        # x,z fields default to 0,0 and would park the rig at stage center
        # ON TOP of the action — never use them for rigs).
        pd = getattr(cam, "pos_dist", None)
        if pd is not None and str(pd) != "":
            try:
                camera["pos_dist"] = float(pd)
            except (TypeError, ValueError):
                pass
    elif (cam.mode or "global") == "focus":
        # Focus mode frames the `on` subject. The authored cardinal `facing` is
        # the BACKGROUND contract — the engine biases the orbit so the camera
        # looks toward that wall (the wall reads behind the subject), which is
        # what keys the frame's cardinal location cell. Engine precedence:
        # ots > cardinal facing > angle > front. Dropping `facing` here is what
        # collapsed every focus solve to north (angle defaults to "front" =
        # camera due south of the subject). dist is in WORLD units (engine
        # default 3 when 0/absent).
        camera = {"mode": "focus",
                  "elevation_m": float(getattr(cam, "elevation_m", 0.0) or 0.0),
                  "on": cam.on or "", "ots": cam.ots or "",
                  "facing": str(getattr(cam, "facing", "") or ""),
                  "angle": str(getattr(cam, "angle", "") or ""),
                  "dist": float(getattr(cam, "dist", 0.0) or 0.0),
                  "min_dist": _framing_tier_min_dist(frame),
                  "also": list(getattr(cam, "also", []) or [])}
        orbit = getattr(cam, "orbit_deg", None)
        if orbit is not None and str(orbit) != "":
            try:
                camera["orbit_deg"] = float(orbit)
            except (TypeError, ValueError):
                pass
    else:
        camera = {"mode": "global",
                  "elevation_m": float(getattr(cam, "elevation_m", 0.0) or 0.0),
                  "pos": {"x": _to_world(cam.x, half_w), "z": _to_world_z(cam.z, half_d)},
                  "facing": cam.facing or "north"}
        look_at = getattr(cam, "look_at", None)
        if look_at:
            camera["look_at"] = str(look_at)
    # camera_zone: the camera stands IN an adjacent zone (lane-level rig).
    # Literal x,z re-normalize within the zone rect; elevation defaults to the
    # zone's. Applies to rig + global positions (focus orbits own their pos).
    cz = env_zones.get(str(getattr(cam, "camera_zone", "") or ""))
    if cz:
        zw2 = float(cz.get("width") or 6.0) / 2.0
        zd2 = float(cz.get("depth") or 6.0) / 2.0
        zpos = {"x": float(cz.get("x") or 0.0) + _to_world(cam.x, zw2),
                "z": float(cz.get("z") or 0.0) - _to_world(cam.z, zd2)}
        if camera.get("mode") == "global":
            camera["pos"] = zpos
        elif camera.get("mode") == "rig" and not str(getattr(cam, "position", "") or "").strip():
            camera["position"] = zpos
        if not camera.get("elevation_m"):
            camera["elevation_m"] = float(cz.get("elevation_m") or 0.0)
    height_m = getattr(cam, "height_m", None)
    if height_m is not None and str(height_m) != "":
        try:
            h = float(height_m)
            if h > 0:
                camera["height_m"] = h
        except (TypeError, ValueError):
            pass
    return env, entities, camera


def _offscreen_cast_ids(solve: Optional[Mapping[str, Any]]) -> list[str]:
    """Cast entity ids the solve placed off-screen (behind camera / outside FOV)."""
    out: list[str] = []
    for e in ((solve or {}).get("entities") or []):
        if str(e.get("kind") or "cast") != "cast":
            continue
        if bool(e.get("off_screen")):
            out.append(str(e.get("id") or ""))
    return [eid for eid in out if eid]


def validate_and_correct_solve(
    env: dict,
    entities: list,
    camera: dict,
    solve: dict,
    provider: Any,
) -> tuple[dict, dict]:
    """Stage-2 double check: the previs must SHOW what the frame directs.

    Every placed cast member is expected in-frame (the contract writer placed
    them; an off-screen principal means the camera intent and the blocking
    disagree). When the solve leaves cast off-screen, deterministically correct
    the camera — widen a focus orbit to fit all cast (engine two-shot fit), or
    re-aim a global camera at the cast centroid — and re-solve once. Keeps the
    correction only if it strictly reduces the off-screen count.

    Returns ``(solve, camera)`` — possibly the corrected pair — and records the
    outcome on ``solve["previs_validation"]`` for observability either way.
    """
    cast_ids = [
        str(e.get("id") or "") for e in (entities or [])
        if str(e.get("kind") or "cast") == "cast" and e.get("id")
    ]
    # REQUIRED subjects: only the shot's DECLARED principals must be in frame.
    # A single-subject focus shot (no `also`) or an OTS legitimately excludes
    # other cast — that is cinematography, not a solve failure. Plain global
    # cameras (no look_at) are establishing masters: all cast required.
    mode = str(camera.get("mode") or "global")
    if mode == "rig":
        targets = [str(t) for t in (camera.get("targets") or [])]
        if str((solve.get("camera") or {}).get("fit_fallback") or "") == "primary_target":
            # The engine already degraded this rig to a clean primary-target
            # shot; only the primary is promised on-screen.
            targets = targets[:1]
        required = {t for t in targets if t.startswith("cast_")}
    elif mode == "focus" and camera.get("on"):
        required = {str(camera.get("on"))}
        required.update(str(a) for a in (camera.get("also") or []))
        if camera.get("ots"):
            required.add(str(camera.get("ots")))
    elif str(camera.get("look_at") or "").startswith("cast_"):
        required = {str(camera.get("look_at"))}
    else:
        required = set(cast_ids)

    offscreen = [eid for eid in _offscreen_cast_ids(solve) if eid in required]
    validation: dict[str, Any] = {
        "adjusted": False,
        "offscreen_before": list(offscreen),
        "offscreen_after": list(offscreen),
    }
    if not offscreen:
        solve["previs_validation"] = validation
        return solve, camera
    pts = [
        e.get("pos") or {}
        for e in (entities or [])
        if str(e.get("kind") or "cast") == "cast" and e.get("pos")
    ]
    if not pts:
        solve["previs_validation"] = validation
        return solve, camera
    cx = sum(float(p.get("x") or 0.0) for p in pts) / len(pts)
    cz = sum(float(p.get("z") or 0.0) for p in pts) / len(pts)

    # Engine screen convention: north = -z, south = +z.
    _CARD = {"north": (0.0, -1.0), "south": (0.0, 1.0),
             "east": (1.0, 0.0), "west": (-1.0, 0.0)}

    candidates: list[dict] = []
    if mode == "focus" and camera.get("on"):
        # Correction ladder: (a) widen the orbit (two steps); (b) re-orbit to
        # each cardinal angle — a pair spread wider than a small room can hold
        # LATERALLY still fits in DEPTH when shot along its own axis (the
        # narrow-balcony case). Never conscript extra cast into the shot; a
        # solo/OTS frame stays a solo/OTS frame.
        base = float(camera.get("dist") or 0.0) or 3.0
        declared_also = [eid for eid in sorted(required) if eid != str(camera.get("on"))]
        for widen in (1.3, 1.8):
            corrected = dict(camera)
            corrected["also"] = declared_also
            corrected["dist"] = base * widen
            candidates.append(corrected)
        for orbit in (90.0, 270.0, 0.0, 180.0):
            corrected = dict(camera)
            corrected["also"] = declared_also
            corrected["dist"] = base * 1.15
            corrected["orbit_deg"] = orbit
            corrected.pop("facing", None)
            candidates.append(corrected)
        # Terminal fallback: convert to an AUTO-POSITIONED RIG on the same
        # principals — rigs are exempt from the room clamp, so a cross-level
        # pair an in-room orbit can never hold resolves as a pulled-back
        # crane framing that fits everyone. Deterministic, last resort.
        rig = {"mode": "rig",
               "targets": [str(camera.get("on"))] + declared_also,
               "elevation_m": camera.get("elevation_m") or 0.0}
        if camera.get("facing") in ("north", "south", "east", "west"):
            rig["facing"] = camera.get("facing")
        if camera.get("height_m"):
            rig["height_m"] = camera.get("height_m")
        candidates.append(rig)
    elif mode == "rig":
        # A rig is a SELECTED position with auto-aim — the engine never moves
        # it. Off-screen targets are reported (targets_fit + previs_validation)
        # for the author/auditor; no deterministic correction.
        pass
    else:
        grid = (env or {}).get("grid") or {}
        retreat = max(
            2.5,
            0.45 * max(float(grid.get("width") or 8.0), float(grid.get("depth") or 8.0)),
        )
        facing = str(camera.get("facing") or "north").lower()
        # Reposition ladder: the authored facing FIRST (background contract),
        # then the other cardinals — a pair spread wider than the room can hold
        # laterally still fits in DEPTH when shot along its own axis.
        ordered = [facing] + [c for c in ("east", "west", "north", "south") if c != facing]
        for card in ordered:
            if card not in _CARD:
                continue
            vx, vz = _CARD[card]
            repositioned = dict(camera)
            repositioned["facing"] = card
            repositioned["pos"] = {"x": cx - vx * retreat, "z": cz - vz * retreat}
            candidates.append(repositioned)
        # Re-aim from the authored position toward the centroid.
        cam_pos = camera.get("pos") or {}
        dx = cx - float(cam_pos.get("x") or 0.0)
        dz = cz - float(cam_pos.get("z") or 0.0)
        reaimed = dict(camera)
        if abs(dx) >= abs(dz):
            reaimed["facing"] = "east" if dx >= 0 else "west"
        else:
            reaimed["facing"] = "south" if dz >= 0 else "north"
        candidates.append(reaimed)
        # Terminal fallback: auto-positioned rig on the required principals
        # (clamp-exempt — resolves as a pulled-back crane framing).
        rig = {"mode": "rig", "targets": sorted(required),
               "elevation_m": camera.get("elevation_m") or 0.0}
        if facing in _CARD:
            rig["facing"] = facing
        candidates.append(rig)

    # Evaluate the whole ladder and keep the BEST candidate (fewest required
    # principals off-screen; earlier rung wins ties) — first-improvement
    # acceptance let a partial widen shadow the terminal rig that fits all.
    best = None
    for corrected in candidates:
        try:
            resolved = provider.solve_frame(env, entities, corrected)
        except Exception:  # noqa: BLE001 - validation must never break the solve
            continue
        offscreen_after = [eid for eid in _offscreen_cast_ids(resolved) if eid in required]
        if best is None or len(offscreen_after) < len(best[0]):
            best = (offscreen_after, resolved, corrected)
        if not offscreen_after:
            break
    if best is not None and len(best[0]) < len(offscreen):
        offscreen_after, resolved, corrected = best
        validation["adjusted"] = True
        validation["offscreen_after"] = list(offscreen_after)
        resolved["previs_validation"] = validation
        return resolved, corrected

    solve["previs_validation"] = validation
    return solve, camera


def solve_frame_geometry(
    location: Any,
    frame: Any,
    provider: Any = None,
    *,
    registry: Optional[Mapping[str, Any]] = None,
) -> Optional[dict]:
    """Solve the frame's screen geometry from its room-intent. None → legacy path.

    An optional identity ``registry`` is threaded through so the solved entities
    carry ``color``/``label`` for the renderer. Fail-safe when ``registry`` is None.

    When ``MORPHEUSWIRE_SPATIAL_BACKEND`` is ``leaf_http`` or ``mapcog`` and
    MapCog is healthy, prefer ``POST /v1/leaf/solve``; soft-fail to in-process
    leaf on any error (G-H8).
    """
    inputs = build_engine_inputs(location, frame, registry=registry)
    if inputs is None:
        return None
    env, entities, camera = inputs

    # D2 leaf_http / mapcog: try remote leaf first
    try:
        from pipeline.spatial.backend import resolve_spatial_backend
        from pipeline.spatial.mapcog_client import MapCogClient, MapCogError, MapCogUnavailable

        backend = resolve_spatial_backend(probe=True)
        if backend.get("active") in {"leaf_http", "mapcog"} or (
            backend.get("requested") in {"leaf_http", "mapcog"} and not backend.get("softSkipped")
        ):
            # Only when requested remote and not soft-skipped to local leaf
            if backend.get("requested") in {"leaf_http", "mapcog"} and not backend.get(
                "softSkipped"
            ):
                client = MapCogClient()
                if client.configured() and client.health().ok:
                    try:
                        remote = client.leaf_solve(
                            {"env": env, "entities": entities, "camera": camera}
                        )
                        solve = remote.get("solve") if isinstance(remote, dict) else None
                        if isinstance(solve, dict) and solve.get("entities") is not None:
                            return solve
                        if isinstance(remote, dict) and remote.get("entities") is not None:
                            return remote
                    except (MapCogError, MapCogUnavailable) as exc:
                        logger.warning("MapCog leaf/solve soft-fail → local: %s", exc)
    except Exception as exc:  # noqa: BLE001 — never block local leaf
        logger.debug("spatial backend leaf_http path skipped: %s", exc)

    if provider is None:
        from pipeline.directional import DirectionalProvider
        provider = DirectionalProvider()
    solve = provider.solve_frame(env, entities, camera)
    try:
        solve, _camera = validate_and_correct_solve(env, entities, camera, solve, provider)
    except Exception:  # noqa: BLE001 - validation is additive, never breaking
        pass
    return solve


def blocking_by_entity(solve: dict) -> dict[str, dict]:
    """Project an engine solve onto {entity_id: FrameCastVisible blocking fields}."""
    from pipeline.directional import to_frame_cast_fields
    out: dict[str, dict] = {}
    for e in (solve or {}).get("entities", []) or []:
        eid = e.get("id")
        if eid:
            out[str(eid)] = to_frame_cast_fields(e)
    return out


def render_frame_blocking(
    graph: Any,
    frame_id: str,
    project_dir: Any,
    *,
    provider: Any = None,
    registry: Optional[Mapping[str, Any]] = None,
) -> dict[str, str]:
    """Render the per-frame CALCULATOR diagrams (top-down + camera POV) to disk.

    STEP 4 — the per-frame "medium" is the directional engine's deterministic
    blocking diagram, not the prior-frame ladder. When the frame carries a
    ``scene_intent`` and its location has a ``floorplan``, this builds the engine
    (env, entities, camera), solves the geometry, and renders two PNGs into the
    project::

        frames/blocking/{frame_id}_topdown.png   # global top-down schematic
        frames/blocking/{frame_id}_cam.png        # the frame's camera POV

    Each colored shape is stamped from the identity ``registry`` (cast vs object
    palette) so the downstream frame prompt's color key maps shape -> named
    subject. The top-down view is rendered from a global camera looking north so
    the whole room/blocking reads; the camera POV uses the frame's authored
    camera.

    Returns a ``{kind: abs_path_str}`` mapping for whichever views rendered
    (e.g. ``{"topdown": ..., "cam": ...}``); an empty dict when no room-intent is
    authored or rendering is unavailable. Fully additive + fail-safe: any missing
    input or render error returns ``{}`` and never breaks the run.
    """
    from pathlib import Path as _Path

    frame = getattr(graph, "frames", {}).get(frame_id) if graph is not None else None
    if frame is None or getattr(frame, "scene_intent", None) is None:
        return {}

    location_id = str(getattr(frame, "location_id", "") or "")
    location = resolve_floorplan_location(graph, location_id)
    if location is None or getattr(location, "floorplan", None) is None:
        return {}

    # RENDER DEDUP: the per-frame blocking diagram is requested ~13x per frame from
    # different call-sites, and each headless-Chromium capture is expensive + the
    # main source of the phase-5 memory churn. If this frame's views already exist
    # on disk from earlier in THIS run, reuse them. (The phase-5 driver clears
    # frames/blocking before a fresh run, so this never serves stale renders.)
    _bdir = _Path(project_dir) / "frames" / "blocking"
    _cam_p, _td_p = _bdir / f"{frame_id}_cam.png", _bdir / f"{frame_id}_topdown.png"
    try:
        if (_cam_p.exists() and _cam_p.stat().st_size > 1000
                and _td_p.exists() and _td_p.stat().st_size > 1000):
            return {"topdown": str(_td_p), "cam": str(_cam_p)}
    except Exception:  # noqa: BLE001 - cache check is best-effort
        pass

    try:
        inputs = build_engine_inputs(location, frame, registry=registry)
    except Exception:  # noqa: BLE001 - bridge build must never break the run
        inputs = None
    if inputs is None:
        return {}
    env, entities, camera = inputs

    if provider is None:
        try:
            from pipeline.directional import DirectionalProvider

            provider = DirectionalProvider()
        except Exception:  # noqa: BLE001 - engine unavailable -> legacy path
            return {}

    blocking_dir = _Path(project_dir) / "frames" / "blocking"
    try:
        blocking_dir.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        return {}

    # Stage-2 double check: render the CORRECTED camera when validation had to
    # adjust it, so the previs capture and the projected solve stay one truth.
    try:
        solve = provider.solve_frame(env, entities, camera)
        _solve, camera = validate_and_correct_solve(env, entities, camera, solve, provider)
    except Exception:  # noqa: BLE001 - validation is additive, never breaking
        pass

    out: dict[str, str] = {}
    # Renderer provenance per view: "capture" = the true 3D camera-POV render
    # (puppeteer + three), "svg" = the cairosvg-rasterized TOP-DOWN schematic
    # fallback. The renderer's own contract says the SVG is "NEVER sent to the
    # image model" — so the frame-prompt assembler must be able to tell the two
    # apart and attach ONLY a real POV capture as a generation reference. We
    # persist this next to the renders so the reader doesn't have to re-derive it.
    renderers: dict[str, str] = {}
    # Top-down: a global camera looking north shows the full room + all blocking.
    topdown_camera = cardinal_camera(env, "north")
    cam_views: tuple[tuple[str, dict], ...] = (
        ("topdown", topdown_camera),
        ("cam", camera),
    )
    for kind, cam in cam_views:
        out_path = blocking_dir / f"{frame_id}_{kind}.png"
        # ~2K capture for the cam POV (the img2img conditioning input the model
        # edits) so it carries fine detail; a lighter top-down for observability.
        _w, _h = (1920, 1080) if kind == "cam" else (1280, 720)
        try:
            provider.render_capture(  # type: ignore[attr-defined]
                env, entities, cam, str(out_path),
                # The cam POV conditions the image model: TEXT-FREE (the corner
                # color rubric is the only structured text). The top-down is
                # observability-only and keeps its labels.
                opts={"width": _w, "height": _h, "labels": kind == "topdown"},
            )
            if out_path.exists() and out_path.stat().st_size > 0:
                out[kind] = str(out_path)
                renderers[kind] = "capture"
                continue
        except Exception:  # noqa: BLE001 - fall through to SVG raster
            pass
        # Fallback: pure SVG schematic rasterized via cairosvg.
        try:
            import cairosvg

            res = provider.render_svg(env, entities, cam)  # type: ignore[attr-defined]
            svg = res.get("svg") if isinstance(res, dict) else None
            if svg:
                cairosvg.svg2png(
                    bytestring=svg.encode("utf-8"),
                    write_to=str(out_path),
                    output_width=_w, output_height=_h,
                )
                if out_path.exists() and out_path.stat().st_size > 0:
                    out[kind] = str(out_path)
                    renderers[kind] = "svg"
        except Exception:  # noqa: BLE001 - additive: skip this view
            pass

    if out:
        try:
            import json as _json

            (blocking_dir / f"{frame_id}.renderers.json").write_text(
                _json.dumps(renderers), encoding="utf-8"
            )
        except Exception:  # noqa: BLE001 - provenance sidecar is best-effort
            pass
        try:
            from observability.continuity_report import record_contact

            record_contact(
                "frame_blocking_render", source="engine",
                report_dir=blocking_dir.parent.parent / "logs",
                frame_id=str(frame_id), location_id=location_id,
                views=sorted(out.keys()),
                renderers=renderers,
            )
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass
    return out


def resolve_frame_pov_reference(
    graph: Any,
    frame_id: str,
    project_dir: Any,
    *,
    registry: Optional[Mapping[str, Any]] = None,
    capture_only: bool = True,
) -> Optional[str]:
    """Return the frame's camera-POV blocking render path, or None.

    This is the directional engine's render FROM the frame's camera pointing
    direction (``frames/blocking/{frame_id}_cam.png``) — the "camera view image"
    a frame should receive alongside its cardinal location reference. It renders
    on demand via :func:`render_frame_blocking`, then returns the ``cam`` path
    ONLY when it was produced by the true 3D capture renderer (puppeteer + three).
    The top-down SVG fallback is a schematic the renderer contract says must never
    reach the image model, so with ``capture_only`` (default) it is filtered out
    and ``None`` is returned. Fully fail-safe: returns ``None`` on any error.
    """
    from pathlib import Path as _Path

    try:
        rendered = render_frame_blocking(graph, frame_id, project_dir, registry=registry)
    except Exception:  # noqa: BLE001 - render must never break assembly
        rendered = {}

    # Fail closed: only the render THIS call produced is a valid reference for the
    # current graph. We deliberately do NOT fall back to an on-disk
    # ``{frame_id}_cam.png`` — a stale capture from a prior run (e.g. before the
    # frame lost ``scene_intent`` or changed its camera/location, or when the
    # current render fails) must never be attached as a live directional reference.
    cam_path = rendered.get("cam") if isinstance(rendered, dict) else None
    if not cam_path:
        return None

    if capture_only:
        # ``render_frame_blocking`` (re)writes ``{frame_id}.renderers.json`` every
        # time it emits output, so when ``cam_path`` is set the provenance sidecar
        # corresponds to THIS render attempt — not a previous one.
        renderer = "svg"
        try:
            import json as _json

            meta = _Path(project_dir) / "frames" / "blocking" / f"{frame_id}.renderers.json"
            if meta.exists():
                renderer = str(
                    _json.loads(meta.read_text(encoding="utf-8")).get("cam", "svg")
                )
        except Exception:  # noqa: BLE001 - missing/garbled provenance -> treat as svg
            renderer = "svg"
        if renderer != "capture":
            return None
    return cam_path



def spatial_grounding_lines(solve: Optional[Mapping[str, Any]]) -> list[str]:
    """Express the solve's spatial truth as imperative prompt lines.

    Brings back the distance/position/scale language the legacy free-text path
    carried — but DERIVED from the deterministic solve, so it can never
    contradict the floorplan, the blocking, or the previs render.
    """
    if not solve:
        return []
    lines: list[str] = []
    try:
        for ent in solve.get("entities") or []:
            if str(ent.get("kind") or "cast") != "cast" or ent.get("off_screen"):
                continue
            eid = str(ent.get("id") or "")
            dist = ent.get("distance_m")
            frac = ent.get("apparent_height_frac")
            elev = float(ent.get("elevation_m") or 0.0)
            vert = str(ent.get("vertical_screen") or "level")
            if dist is None or frac is None:
                continue
            size = (
                "LARGE in frame" if frac >= 0.55
                else "medium in frame" if frac >= 0.25
                else "SMALL in frame" if frac >= 0.10
                else "a tiny distant figure"
            )
            bits = [f"{eid}: {dist:g}m from camera — {size} (~{round(float(frac) * 100)}% of frame height)"]
            if abs(elev) >= 1.0:
                rel = "above" if elev > 0 else "below"
                bits.append(f"standing {abs(elev):.1f}m {rel} this location's floor level")
            if vert != "level":
                bits.append(f"placed {vert} in frame")
            lines.append("; ".join(bits) + ".")
        for pair in solve.get("spatial_pairs") or []:
            dist = pair.get("distance_m")
            vert = float(pair.get("vertical_m") or 0.0)
            a, b = str(pair.get("a") or ""), str(pair.get("b") or "")
            if dist is None or not a or not b:
                continue
            if vert >= 1.5:
                higher = str(pair.get("higher") or "")
                lower = b if higher == a else a
                lines.append(
                    f"{a} and {b} are {dist:g}m apart with {vert:g}m of VERTICAL separation — "
                    f"{higher} is far ABOVE {lower}; NEVER render them at the same height or "
                    "standing next to each other."
                )
            elif float(dist) >= 4.0:
                lines.append(
                    f"{a} and {b} are {dist:g}m apart — clearly separated; do NOT render them adjacent."
                )
        if lines:
            lines.insert(0, "Obey these solver-measured spatial facts exactly:")
    except Exception:  # noqa: BLE001 - grounding must never break assembly
        return []
    return lines


def apply_frame_geometry(
    graph: Any,
    frame_id: str,
    *,
    provider: Any = None,
    frame_override: Any = None,
) -> Optional[dict]:
    """Solve a frame's room-intent geometry and PROJECT it onto the graph.

    This is the STEP-5 wiring point: the single mechanical pass that makes the
    JSON room-intent (``location.floorplan`` + ``frame.scene_intent``) actually
    drive frame generation. When both are present it:

      1. resolves ``frame.camera_facing`` from the deterministic engine solve
         (recording ``CP_CAMERA_FACING`` with ``source=engine``), replacing any
         LLM-prose camera direction; and
      2. projects ``blocking_by_entity`` onto the matching ``FrameCastVisible``
         records' active blocking fields — ``position``/``depth``/
         ``head_facing``/``body_facing``/``eye_direction`` — recording one
         ``CP_BLOCKING`` (``source=engine``) per projected entity.

    Additive + fail-safe by contract:

      * Returns ``None`` (mutating nothing) when the frame carries no
        ``scene_intent``/``camera`` or the location has no ``floorplan`` — the
        legacy LLM screen-space path then applies unchanged.
      * The directional engine and the observability ledger are each wrapped so
        a failure in either NEVER breaks a pipeline run.

    Returns the engine solve dict (so callers can reuse it), or ``None``.
    """
    from pipeline.graph.directional import scene_construction_bypassed

    if scene_construction_bypassed():
        return None
    frame = getattr(graph, "frames", {}).get(frame_id) if graph is not None else None
    # The prompt assembler builds from prompt_node.frame — a STAGE-2 SNAPSHOT
    # distinct from the graph node. Projections must land on BOTH, or the
    # engine's solve (camera_facing, blocking, spatial grounding) silently
    # never reaches the prompt (it mutates only the graph node).
    targets = [t for t in {id(frame): frame, id(frame_override): frame_override}.values()
               if t is not None]
    if frame is None and frame_override is not None:
        frame = frame_override
    if frame is None:
        return None
    if getattr(frame, "scene_intent", None) is None and not any(
        getattr(t, "scene_intent", None) is not None for t in targets
    ):
        return None
    # Solve from whichever target carries the intent.
    for t in targets:
        if getattr(t, "scene_intent", None) is not None:
            frame = t
            break

    location_id = str(getattr(frame, "location_id", "") or "")
    location = resolve_floorplan_location(graph, location_id)
    if location is None or getattr(location, "floorplan", None) is None:
        return None

    try:
        solve = solve_frame_geometry(location, frame, provider=provider)
    except Exception:  # noqa: BLE001 - engine failure must not break the run
        solve = None
    if solve is None:
        return None

    from observability.continuity_report import (
        CP_BLOCKING,
        CP_CAMERA_FACING,
        SRC_ENGINE,
        record_contact,
    )

    project_id = str(getattr(getattr(graph, "project", None), "project_id", "") or "")

    # (1) camera_facing: engine is the source of truth when room-intent exists.
    engine_facing = str(solve.get("camera_facing", "") or "").strip()
    if engine_facing:
        for t in targets:
            t.camera_facing = engine_facing
        try:
            record_contact(
                CP_CAMERA_FACING,
                frame_id=str(frame_id),
                source=SRC_ENGINE,
                project_id=project_id,
                location_id=location_id,
                camera_facing=engine_facing,
            )
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass

    # (1b) spatial grounding: persist the solver-measured distance/elevation/
    # scale lines so prompt assembly can express them (and audits record them).
    try:
        grounding = spatial_grounding_lines(solve)
        for t in targets:
            t.spatial_grounding = grounding
    except Exception:  # noqa: BLE001 - grounding must never break the solve
        pass

    # (2) per-entity blocking: project the solve onto the matching cast records.
    blocking = blocking_by_entity(solve)
    projected_entities: set[str] = set()
    for target in targets:
        cast_visible_by_id = {
            str(getattr(item, "cast_id", "") or ""): item
            for item in (getattr(target, "cast_visible", []) or [])
            if str(getattr(item, "cast_id", "") or "")
        }
        for entity_id, fields in blocking.items():
            item = cast_visible_by_id.get(entity_id)
            if item is None:
                continue
            for field_name, value in fields.items():
                if value:
                    setattr(item, field_name, value)
            projected_entities.add(entity_id)
    # Observability: ONE CP_BLOCKING per projected entity (independent of how
    # many frame objects - graph node + prompt snapshot - received the fields).
    for entity_id in sorted(projected_entities):
        try:
            record_contact(
                CP_BLOCKING,
                frame_id=str(frame_id),
                source=SRC_ENGINE,
                project_id=project_id,
                location_id=location_id,
                entity_id=entity_id,
                **blocking.get(entity_id, {}),
            )
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass

    return solve


__all__ = [
    "build_env_from_floorplan",
    "cardinal_camera",
    "build_engine_inputs",
    "solve_frame_geometry",
    "blocking_by_entity",
    "render_frame_blocking",
    "apply_frame_geometry",
]
