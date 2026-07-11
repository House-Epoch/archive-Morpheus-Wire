# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Deterministic directional engine — pure-Python geometry core.

A faithful port of Morpheus Wire's ``directional-engine.js``. One shared
top-down scene model anchors three things that are otherwise guessed
independently:

  1. the camera's cardinal facing (north/south/east/west/above/low),
  2. each cast/prop's on-screen placement (screen position, facing, depth,
     off-screen flag, top-down block token, world-facing vector), and
  3. the location's per-cardinal "what the camera sees" view text + landmarks.

Pure geometry — no rendering, no randomness, no I/O. Operates on plain dicts so
the JSON contract round-trips unchanged through the CLI and HTTP layers; the
typed :mod:`directional_engine.model` dataclasses serialize to/from these dicts.

World convention (top-down XZ plane, Y up):
    north = (0,-1)   south = (0,+1)   east = (+1,0)   west = (-1,0)
A camera with forward F has screen-right R = (-F.z, F.x), so a subject on the
viewer's right sits at +R. (Face north -> right = east; face east -> right =
south; etc.)
"""

from __future__ import annotations

import math
from typing import Any, Optional

from .vocab import (  # noqa: F401  (re-exported for parity with the JS module)
    CAM_DIRECTION_VOCAB,
    DEPTH_TOKENS,
    EYE_DIR_VOCAB,
    FACING_VOCAB,
    SCREEN_POS_VOCAB,
)

Vec = dict[str, float]  # {"x": float, "z": float}

CARDINAL_VEC: dict[str, Vec] = {
    "north": {"x": 0.0, "z": -1.0},
    "south": {"x": 0.0, "z": 1.0},
    "east": {"x": 1.0, "z": 0.0},
    "west": {"x": -1.0, "z": 0.0},
}

# Horizontal half-FOV. tan(half) sets the edge of frame in normalized units;
# 30 deg half (60 deg total) is a natural "normal" cinema lens.
HALF_FOV_RAD = (30.0 * math.pi) / 180.0
TAN_HALF_FOV = math.tan(HALF_FOV_RAD)
TAN_HALF_VFOV = TAN_HALF_FOV * (9 / 16)
HUMAN_HEIGHT_M = 1.7
EYE_HEIGHT_M = 1.6


# ---------------------------------------------------------------------------
# Vector helpers (XZ plane).
# ---------------------------------------------------------------------------
def sub(a: Vec, b: Vec) -> Vec:
    return {"x": a["x"] - b["x"], "z": a["z"] - b["z"]}


def add(a: Vec, b: Vec) -> Vec:
    return {"x": a["x"] + b["x"], "z": a["z"] + b["z"]}


def scale(a: Vec, s: float) -> Vec:
    return {"x": a["x"] * s, "z": a["z"] * s}


def dot(a: Vec, b: Vec) -> float:
    return a["x"] * b["x"] + a["z"] * b["z"]


def length(a: Vec) -> float:
    return math.hypot(a["x"], a["z"])


def norm(a: Vec) -> Vec:
    ln = length(a)
    if ln < 1e-9:
        return {"x": 0.0, "z": 0.0}
    return {"x": a["x"] / ln, "z": a["z"] / ln}


def right_of(f: Vec) -> Vec:
    """Screen-right for a given forward vector."""
    return {"x": -f["z"], "z": f["x"]}


def nearest_cardinal(vec: Vec) -> str:
    v = norm(vec)
    best = "north"
    best_dot = -math.inf
    for name, cv in CARDINAL_VEC.items():
        d = dot(v, cv)
        if d > best_dot:
            best_dot = d
            best = name
    return best


def _round(n: float) -> float:
    """JS ``Math.round(n*1000)/1000`` — round-half-up, not banker's rounding."""
    return math.floor(n * 1000 + 0.5) / 1000


def _num(value: Any, default: float = 0.0) -> float:
    """JS ``Number(x) || default`` — non-numeric/NaN/0 falls back to default."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(v) or v == 0.0:
        return default
    return v


# ---------------------------------------------------------------------------
# Anchor registry — maps anchor names to world positions.
#
# Anchor grammar:
#   "<baseId>"            center of a structure / opening / entity
#   "<baseId>:<n|s|e|w>"  one cardinal step off that base (toward that wall)
#   raw {x, z}            literal coordinate (passed straight through)
# baseId may name a structure, a wall opening, or another entity.
# ---------------------------------------------------------------------------
def grid_extent(env: dict[str, Any]) -> dict[str, float]:
    g = (env or {}).get("grid") or {}
    width = _num(g.get("width"), 10.0)
    depth = _num(g.get("depth"), 10.0)
    return {"width": width, "depth": depth, "halfW": width / 2, "halfD": depth / 2}


def wall_openings(env: dict[str, Any]) -> list[dict[str, Any]]:
    """Return [{id, side, type, desc, pos}] for every opening on every wall."""
    ext = grid_extent(env)
    half_w, half_d = ext["halfW"], ext["halfD"]
    out: list[dict[str, Any]] = []
    for wall in (env.get("walls") or []):
        side = str(wall.get("side") or "").lower()
        openings = wall.get("openings") or []
        for i, op in enumerate(openings):
            offset = _num(op.get("offset"), 0.0)  # -1..1 along the wall
            if side == "north":
                pos = {"x": offset * half_w, "z": -half_d}
            elif side == "south":
                pos = {"x": offset * half_w, "z": half_d}
            elif side == "east":
                pos = {"x": half_w, "z": offset * half_d}
            elif side == "west":
                pos = {"x": -half_w, "z": offset * half_d}
            else:
                pos = {"x": 0.0, "z": 0.0}
            oid = op.get("id") or f"{side}_{op.get('type') or 'opening'}_{i}"
            out.append({
                "id": oid, "side": side, "type": op.get("type") or "opening",
                "desc": op.get("desc") or "", "pos": pos,
                # carry render hints through unchanged (elevation, etc.)
                "offset": offset, "elevation": op.get("elevation") or "",
            })
    return out


class AnchorRegistry:
    """Name -> world-position lookup (the proto node-graph for map data)."""

    def __init__(self, margin: float = 0.9) -> None:
        self.reg: dict[str, Vec] = {}
        self.margin = margin
        self.extent: dict[str, float] = {"halfW": 5.0, "halfD": 5.0}

    def has(self, key: str) -> bool:
        return key in self.reg

    def get(self, key: str) -> Optional[Vec]:
        return self.reg.get(key)

    def set(self, key: str, pos: Vec) -> None:
        self.reg[key] = pos


def build_anchor_registry(env: dict[str, Any], entities: list[dict[str, Any]]) -> AnchorRegistry:
    reg = AnchorRegistry(margin=0.9)
    # Structures.
    for s in (env.get("structures") or []):
        if not s.get("id"):
            continue
        pos = s.get("pos") or {"x": 0.0, "z": 0.0}
        reg.set(s["id"], {"x": _num(pos.get("x"), 0.0), "z": _num(pos.get("z"), 0.0)})
    # Stable-layer named marks are anchors without renderable geometry.
    for mark in (env.get("marks") or []):
        if not mark or not mark.get("id"):
            continue
        pos = mark.get("pos") or {"x": 0.0, "z": 0.0}
        reg.set(
            str(mark["id"]),
            {"x": _num(pos.get("x"), 0.0), "z": _num(pos.get("z"), 0.0)},
        )
    # Wall openings.
    for op in wall_openings(env):
        reg.set(op["id"], op["pos"])
    # Entities (so anchors can be cast/prop-relative, e.g. focus targets).
    for e in (entities or []):
        if e and e.get("id") and e.get("pos"):
            p = e["pos"]
            reg.set(e["id"], {"x": _num(p.get("x"), 0.0), "z": _num(p.get("z"), 0.0)})
    return reg


def resolve_anchor(name: Any, registry: AnchorRegistry, fallback: Optional[Vec] = None) -> Vec:
    if isinstance(name, dict) and "x" in name and "z" in name:
        return {"x": _num(name.get("x"), 0.0), "z": _num(name.get("z"), 0.0)}
    raw = str(name or "").strip()
    if not raw:
        return fallback or {"x": 0.0, "z": 0.0}

    # Grammar: "base", "base:side", or "base:side:frac" (frac = world-unit step).
    parts = raw.split(":")
    base = parts[0]
    side = parts[1] if len(parts) > 1 else ""
    frac = parts[2] if len(parts) > 2 else ""
    pos = registry.get(base)
    if pos is None:
        if base in CARDINAL_VEC:
            # Bare cardinal used as a position seed.
            pos = scale(CARDINAL_VEC[base], registry.margin)
        else:
            # Unknown base (e.g. a room/location id) — anchor to room center so a
            # ":side" step still resolves (used by rig-camera `position`).
            pos = dict(fallback) if fallback else {"x": 0.0, "z": 0.0}
    if side:
        card = {"n": "north", "s": "south", "e": "east", "w": "west"}.get(side[0])
        if card:
            step = registry.margin
            if frac:
                try:
                    step = float(frac)
                except (TypeError, ValueError):
                    step = registry.margin
            pos = add(pos, scale(CARDINAL_VEC[card], step))
    return {"x": pos["x"], "z": pos["z"]}


# ---------------------------------------------------------------------------
# Camera resolution.
#   {mode:"global", pos:<anchor|xz>, facing:"north"|...}
#   {mode:"focus",  on:<entityId>, angle:"front"|"back"|"left"|"right",
#                   dist:<units>, ots:<entityId?>}
# Returns {pos, forward, right, facingCardinal, vertical:"level"|"above"|"low"}
# ---------------------------------------------------------------------------
def resolve_camera(camera: dict[str, Any], registry: AnchorRegistry,
                   entity_pos: dict[str, Vec]) -> dict[str, Any]:
    cam = camera or {}
    facing_raw = cam.get("facing")
    vertical = "above" if facing_raw == "above" else "low" if facing_raw == "low" else "level"
    height_m = cam.get("height_m")
    try:
        height_m = float(height_m) if height_m is not None else None
    except (TypeError, ValueError):
        height_m = None

    # Rig mode: camera at a named `position` anchor, looking along `facing`, eye
    # at `height_m`, framing `targets`. (A position-anchored global shot.)
    if cam.get("mode") == "rig":
        targets = [str(item) for item in (cam.get("targets") or []) if str(item)]
        points = [entity_pos[item] for item in targets if item in entity_pos]
        if points:
            target = {
                "x": sum(point["x"] for point in points) / len(points),
                "z": sum(point["z"] for point in points) / len(points),
            }
        else:
            target = {"x": 0.0, "z": 0.0}
        facing = str(cam.get("facing") or "north").lower()
        if facing in CARDINAL_VEC:
            card = facing
        elif facing in ("above", "low"):
            card = str(cam.get("lookCardinal") or "north")
        else:
            card = "north"
        position_spec = cam.get("position")
        if position_spec:
            pos = resolve_anchor(position_spec, registry, {"x": 0.0, "z": 0.0})
            toward = sub(target, pos)
            forward = norm(toward) if abs(toward["x"]) + abs(toward["z"]) > 1e-9 else CARDINAL_VEC[card]
            card = nearest_cardinal(forward)
        else:
            # Auto-position the rig opposite its declared look direction and
            # auto-aim at the target centroid. Multi-target spread widens the
            # pullback without discarding the authored facing.
            spread = 0.0
            for point in points:
                spread = max(spread, length(sub(point, target)))
            dist = max(_num(cam.get("pos_dist"), 3.0), 2.2 * spread)
            forward = CARDINAL_VEC[card]
            pos = sub(target, scale(forward, dist))
        return {
            "pos": pos, "forward": forward, "right": right_of(forward),
            "facingCardinal": card, "vertical": vertical,
            "height_m": height_m, "targets": targets,
        }

    if cam.get("mode") == "focus" and cam.get("on"):
        primary = entity_pos.get(cam["on"]) or {"x": 0.0, "z": 0.0}
        target_ids = [str(cam["on"])] + [str(item) for item in (cam.get("also") or [])]
        target_points = [entity_pos[item] for item in target_ids if item in entity_pos]
        target = {
            "x": sum(point["x"] for point in target_points) / len(target_points),
            "z": sum(point["z"] for point in target_points) / len(target_points),
        } if target_points else primary
        facing = str(cam.get("facing") or "").lower()
        ots = cam.get("ots")
        if cam.get("position_authored") and cam.get("pos"):
            # Exact authored focus-camera position: auto-aim at the declared
            # subject/group without replacing the camera coordinate with an
            # orbit heuristic.
            pos = resolve_anchor(cam.get("pos"), registry, {"x": 0.0, "z": 0.0})
        elif ots and entity_pos.get(ots):
            # Over-the-shoulder: camera behind the shoulder subject, looking back
            # at the focal subject (shoulder reads as a foreground occlusion).
            shoulder = entity_pos[ots]
            behind = norm(sub(shoulder, primary))
            gap = _num(cam.get("dist"), 1.2)
            pos = add(shoulder, scale(behind, gap))
            target = primary
        elif cam.get("orbit_deg") is not None:
            try:
                radians = math.radians(float(cam.get("orbit_deg")))
            except (TypeError, ValueError):
                radians = 0.0
            dist = _num(cam.get("dist"), 3.0)
            spread = max((length(sub(point, target)) for point in target_points), default=0.0)
            dist = max(dist, 2.2 * spread)
            pos = add(target, {"x": math.sin(radians) * dist, "z": math.cos(radians) * dist})
        elif facing in CARDINAL_VEC:
            # Cardinal `facing` on a focus camera = "the camera looks toward this
            # wall": camera sits opposite the subject, that wall reads as the
            # background. Keys the per-frame cardinal location cell. Takes
            # precedence over `angle`.
            dist = _num(cam.get("dist"), 3.0)
            spread = max((length(sub(point, target)) for point in target_points), default=0.0)
            dist = max(dist, 2.2 * spread)
            pos = sub(target, scale(CARDINAL_VEC[facing], dist))
        else:
            angle = str(cam.get("angle") or "front").lower()
            k = 0.70710678  # 1/sqrt(2)
            angle_vec = {
                "front": {"x": 0, "z": 1}, "back": {"x": 0, "z": -1},
                "left": {"x": -1, "z": 0}, "right": {"x": 1, "z": 0},
                "front-right": {"x": k, "z": k}, "front-left": {"x": -k, "z": k},
                "back-right": {"x": k, "z": -k}, "back-left": {"x": -k, "z": -k},
            }
            v = angle_vec.get(angle, angle_vec["front"])
            dist = _num(cam.get("dist"), 3.0)
            spread = max((length(sub(point, target)) for point in target_points), default=0.0)
            dist = max(dist, 2.2 * spread)
            pos = add(target, scale(v, dist))
        forward = norm(sub(target, pos))
        also = [cam["on"]] + list(cam.get("also") or [])
        return {
            "pos": pos, "forward": forward, "right": right_of(forward),
            "facingCardinal": nearest_cardinal(forward), "vertical": vertical,
            "height_m": height_m, "targets": also, "aimAt": target,
        }

    # Global mode.
    pos = resolve_anchor(cam.get("pos"), registry, {"x": 0.0, "z": 0.0})
    facing = str(cam.get("facing") or "north").lower()
    if facing in CARDINAL_VEC:
        card = facing
    elif facing in ("above", "low"):
        card = str(cam.get("lookCardinal") or "north")
    else:
        card = "north"
    look_at = cam.get("look_at")
    if look_at:
        target = resolve_anchor(look_at, registry, pos)
        delta = sub(target, pos)
        if abs(delta["x"]) + abs(delta["z"]) > 1e-9:
            forward = norm(delta)
            card = nearest_cardinal(forward)
        else:
            forward = CARDINAL_VEC[card]
    else:
        forward = CARDINAL_VEC[card]
    return {
        "pos": pos, "forward": forward, "right": right_of(forward),
        "facingCardinal": card, "vertical": vertical,
        "height_m": height_m, "targets": [],
    }


# ---------------------------------------------------------------------------
# Vertical base resolution from an entity's `surface`.
#   "floor"/empty/unknown      -> 0
#   a STRUCTURE id             -> that structure's TOP (its `height`, default 0.5)
#   a WALL ("north".. / "<side>_wall") -> a lifted wall-cling value (default 1.2)
# Additive + fail-safe: never raises; unknown surface -> 0.
# ---------------------------------------------------------------------------
DEFAULT_STRUCTURE_HEIGHT = 0.5
DEFAULT_WALL_CLING_Y = 1.2
WALL_SIDES = frozenset({"north", "south", "east", "west"})


def resolve_surface_base_y(env: dict[str, Any], surface: Any) -> float:
    raw = ("" if surface is None else str(surface)).strip().lower()
    if not raw or raw == "floor":
        return 0.0

    # Wall-cling: a bare cardinal or "<side>_wall".
    side = raw[:-len("_wall")] if raw.endswith("_wall") else raw
    if side in WALL_SIDES:
        for wall in ((env or {}).get("walls") or []):
            if str(wall.get("side") or "").lower() == side:
                h = wall.get("height")
                try:
                    hv = float(h)
                    if math.isfinite(hv) and hv > 0:
                        return hv / 2
                except (TypeError, ValueError):
                    pass
                break
        return DEFAULT_WALL_CLING_Y

    # Structure top: match against the raw (case-preserving) surface id.
    raw_id = ("" if surface is None else str(surface)).strip()
    for s in ((env or {}).get("structures") or []):
        if s and s.get("id") == raw_id:
            try:
                hv = float(s.get("height"))
                return hv if math.isfinite(hv) and hv > 0 else DEFAULT_STRUCTURE_HEIGHT
            except (TypeError, ValueError):
                return DEFAULT_STRUCTURE_HEIGHT

    return 0.0  # unknown surface — fail safe to floor.


# ---------------------------------------------------------------------------
# Per-entity solve.
# ---------------------------------------------------------------------------
def screen_bucket(x_norm: float) -> str:
    if x_norm < -0.6:
        return "frame_left_third"
    if x_norm < -0.2:
        return "frame_left_quarter"
    if x_norm <= 0.2:
        return "frame_center"
    if x_norm <= 0.6:
        return "frame_right_quarter"
    return "frame_right_third"


def depth_bucket(fwd_dist: float, scene_scale: float) -> str:
    ratio = fwd_dist / max(scene_scale, 1e-6)
    if ratio < 0.33:
        return "foreground"
    if ratio < 0.7:
        return "midground"
    return "background"


def facing_bucket(heading_rad: float) -> str:
    """Facing relative to camera. heading 0 = toward camera, +-pi = away,
    +pi/2 = viewer's right, -pi/2 = viewer's left."""
    a = heading_rad
    deg = (abs(a) * 180) / math.pi
    if deg <= 22.5:
        return "forward"
    if deg >= 157.5:
        return "backward"
    side = "right" if a >= 0 else "left"
    if deg <= 67.5:
        return f"three_quarter_{side}"
    return f"profile_{side}"


def solve_entity(entity: dict[str, Any], cam: dict[str, Any], scene_scale: float,
                 registry: AnchorRegistry, env: dict[str, Any]) -> dict[str, Any]:
    if entity.get("pos"):
        p = entity["pos"]
        pos = {"x": _num(p.get("x"), 0.0), "z": _num(p.get("z"), 0.0)}
    else:
        pos = resolve_anchor(entity.get("anchor"), registry, {"x": 0.0, "z": 0.0})

    d = sub(pos, cam["pos"])
    fwd_dist = dot(d, cam["forward"])
    rt = dot(d, cam["right"])

    off_screen = False
    x_norm = 0.0
    if fwd_dist <= 1e-6:
        off_screen = True  # behind the camera
        screen_position = "off_screen"
    else:
        x_norm = (rt / fwd_dist) / TAN_HALF_FOV
        if abs(x_norm) > 1.0:
            off_screen = True
            screen_position = "off_screen"
        else:
            screen_position = screen_bucket(x_norm)

    depth = "off_screen" if off_screen else depth_bucket(fwd_dist, scene_scale)

    # Entity facing -> a world vector, then relative to the camera.
    facing_vec: Optional[Vec] = None
    f = entity.get("facing")
    fl = str(f).lower() if f is not None else ""
    if f and fl in CARDINAL_VEC:
        facing_vec = CARDINAL_VEC[fl]
    elif f == "camera":
        facing_vec = norm(sub(cam["pos"], pos))
    elif f and registry.has(str(f)):
        facing_vec = norm(sub(registry.get(str(f)), pos))  # face a target
    elif entity.get("facingVec"):
        facing_vec = norm(entity["facingVec"])

    # Screen-space facing tokens carry no world direction — but `looking_at` does.
    # Deterministic fallback: you FACE what you LOOK AT; 'forward' = toward camera.
    if not facing_vec or length(facing_vec) <= 1e-6:
        look = entity.get("looking_at")
        if look == "camera" or fl in ("forward", "at_camera"):
            facing_vec = norm(sub(cam["pos"], pos))
        elif look and registry.has(str(look)):
            facing_vec = norm(sub(registry.get(str(look)), pos))

    head_facing = "forward"
    body_facing = "forward"
    if facing_vec and length(facing_vec) > 1e-6:
        face_fwd = dot(facing_vec, cam["forward"])
        face_rt = dot(facing_vec, cam["right"])
        # heading 0 = toward camera (facingVec opposite to camera forward).
        heading = math.atan2(face_rt, -face_fwd)
        body_facing = facing_bucket(heading)
        head_facing = body_facing

    # Eye direction: looking_at a target / camera / nothing.
    eye_direction = "forward"
    look = entity.get("looking_at")
    if look == "camera":
        eye_direction = "at_camera"
    elif look and (registry.has(str(look)) or look == "scene"):
        eye_direction = "forward" if look == "scene" else "at_target"
    elif facing_vec:
        eye_direction = "at_camera" if head_facing == "forward" else "forward"

    # Top-down block token: discrete grid cell (column x row), camera-independent.
    half_w = registry.extent.get("halfW", 5.0)
    half_d = registry.extent.get("halfD", 5.0)
    col = max(0, min(3, math.floor(((pos["x"] + half_w) / (2 * half_w)) * 4)))
    row = max(0, min(3, math.floor(((pos["z"] + half_d) / (2 * half_d)) * 4)))
    position_block_token = f"col{col}_row{row}"

    solved: dict[str, Any] = {
        "id": entity.get("id"),
        "kind": entity.get("kind") or "cast",
        "world_pos": {"x": _round(pos["x"]), "z": _round(pos["z"])},
        "screen_position": screen_position,
        "position_block_token": position_block_token,
        "depth": depth,
        "head_facing": head_facing,
        "body_facing": body_facing,
        "eye_direction": eye_direction,
        "off_screen": off_screen,
        "screen_x_norm": _round(x_norm),
        "forward_distance": _round(fwd_dist),
    }
    # World-space facing vector for the RENDERER (head/body buckets are
    # camera-relative and useless for drawing which way a figure points).
    if facing_vec and length(facing_vec) > 1e-6:
        solved["world_facing"] = {"x": _round(facing_vec["x"]), "z": _round(facing_vec["z"])}
    # Pass-through identity / form stamps (additive, absent unless stamped).
    if entity.get("color") is not None:
        solved["color"] = entity["color"]
    if entity.get("label") is not None:
        solved["label"] = entity["label"]
    if entity.get("shape") is not None:
        solved["shape"] = entity["shape"]
    if entity.get("size") is not None:
        solved["size"] = entity["size"]
    if isinstance(entity.get("pose"), dict):
        solved["pose"] = entity["pose"]
    # Posture + vertical base (sitting lands ON the table top, wall-cling on the
    # wall plane). Fail-safe defaults: standing on the floor (base_y 0).
    solved["posture"] = entity.get("posture") or "standing"
    solved["surface"] = entity.get("surface") or "floor"
    elevation = _num(entity.get("elevation"), 0.0)
    base_y = resolve_surface_base_y(env, solved["surface"]) + elevation
    solved["base_y"] = _round(base_y)
    solved["elevation_m"] = _round(base_y)

    cam_eye_y = _num(cam.get("eyeY"), EYE_HEIGHT_M)
    center_y = base_y + HUMAN_HEIGHT_M / 2
    dy = center_y - cam_eye_y
    distance_3d = math.sqrt(fwd_dist * fwd_dist + rt * rt + dy * dy)
    solved["distance_m"] = _round(distance_3d)
    if fwd_dist > 1e-6:
        solved["apparent_height_frac"] = _round(
            min(
                1.5,
                HUMAN_HEIGHT_M
                / max(1e-6, 2 * distance_3d * TAN_HALF_VFOV),
            )
        )
        posture_eye_y = {
            "sitting": 1.0,
            "seated": 1.0,
            "crouching": 1.0,
            "kneeling": 1.0,
            "lying": 0.3,
            "falling": 0.3,
        }.get(str(solved["posture"]).lower(), EYE_HEIGHT_M)
        eye_ref_y = base_y + posture_eye_y
        y_norm = ((eye_ref_y - cam_eye_y) / fwd_dist) / TAN_HALF_VFOV
        solved["vertical_screen"] = (
            "high" if y_norm > 0.25 else "low" if y_norm < -0.25 else "level"
        )
    else:
        solved["apparent_height_frac"] = 1.5
        solved["vertical_screen"] = "level"
    return solved


# ---------------------------------------------------------------------------
# Frame solve (public).
# ---------------------------------------------------------------------------
def solve_frame(env: dict[str, Any], entities: list[dict[str, Any]],
                camera: dict[str, Any]) -> dict[str, Any]:
    env = env or {}
    ents = entities or []
    registry = build_anchor_registry(env, ents)
    registry.extent = grid_extent(env)

    # Resolve every entity's world position first (needed for focus camera +
    # target-facing).
    entity_pos: dict[str, Vec] = {}
    for e in ents:
        if e.get("pos"):
            p = e["pos"]
            pp = {"x": _num(p.get("x"), 0.0), "z": _num(p.get("z"), 0.0)}
        else:
            pp = resolve_anchor(e.get("anchor"), registry, {"x": 0.0, "z": 0.0})
        entity_pos[e["id"]] = pp
        registry.set(e["id"], pp)  # make entities resolvable as anchors/targets

    cam = resolve_camera(camera or {}, registry, entity_pos)
    camera_elevation = _num((camera or {}).get("elevation_m"), 0.0)
    camera_height = (
        _num((camera or {}).get("height_m"), EYE_HEIGHT_M)
        if (camera or {}).get("height_m") is not None
        else EYE_HEIGHT_M
    )
    cam["eyeY"] = camera_elevation + camera_height

    # Keep the camera INSIDE the room. A focus camera placed `dist` from a subject
    # near a wall can land BEYOND it — the wall then occludes everything. Clamp to
    # just inside the grid bounds and re-aim at the focus target.
    ext = grid_extent(env)
    mx = max(0.1, ext["halfW"] - 0.3)
    mz = max(0.1, ext["halfD"] - 0.3)
    cx = max(-mx, min(mx, cam["pos"]["x"]))
    cz = max(-mz, min(mz, cam["pos"]["z"]))
    if (
        (camera or {}).get("mode") != "rig"
        and not (camera or {}).get("position_authored")
        and (cx != cam["pos"]["x"] or cz != cam["pos"]["z"])
    ):
        target = cam.get("aimAt") if (camera or {}).get("mode") == "focus" else None
        if target:
            # Slide along the original look ray until it re-enters the room.
            # Axis-clamping distinct orbits into the same corner collapses
            # authored camera angles and subject-facing buckets.
            ray = norm(sub(cam["pos"], target))
            tmax = length(sub(cam["pos"], target))
            if ray["x"] > 1e-9:
                tmax = min(tmax, (mx - target["x"]) / ray["x"])
            elif ray["x"] < -1e-9:
                tmax = min(tmax, (-mx - target["x"]) / ray["x"])
            if ray["z"] > 1e-9:
                tmax = min(tmax, (mz - target["z"]) / ray["z"])
            elif ray["z"] < -1e-9:
                tmax = min(tmax, (-mz - target["z"]) / ray["z"])
            tmax = max(0.05, tmax)
            cam["pos"] = add(target, scale(ray, tmax))
            cam["forward"] = norm(sub(target, cam["pos"]))
            cam["right"] = right_of(cam["forward"])
            cam["facingCardinal"] = nearest_cardinal(cam["forward"])
        else:
            cam["pos"] = {"x": cx, "z": cz}

    scene_scale = max(ext["width"], ext["depth"])
    solved = [solve_entity(e, cam, scene_scale, registry, env) for e in ents]

    spatial_pairs: list[dict[str, Any]] = []
    cast_solved = [item for item in solved if str(item.get("kind") or "cast") == "cast"]
    for index, first in enumerate(cast_solved):
        for second in cast_solved[index + 1:]:
            dx = _num((first.get("world_pos") or {}).get("x"), 0.0) - _num(
                (second.get("world_pos") or {}).get("x"), 0.0
            )
            dz = _num((first.get("world_pos") or {}).get("z"), 0.0) - _num(
                (second.get("world_pos") or {}).get("z"), 0.0
            )
            dy = _num(first.get("base_y"), 0.0) - _num(second.get("base_y"), 0.0)
            spatial_pairs.append({
                "a": first.get("id"),
                "b": second.get("id"),
                "distance_m": _round(math.sqrt(dx * dx + dz * dz + dy * dy)),
                "lateral_m": _round(math.sqrt(dx * dx + dz * dz)),
                "vertical_m": _round(abs(dy)),
                "higher": first.get("id") if dy > 0.5 else second.get("id") if dy < -0.5 else "",
            })

    camera_out: dict[str, Any] = {
        "pos": {"x": _round(cam["pos"]["x"]), "z": _round(cam["pos"]["z"])},
        "forward": {"x": _round(cam["forward"]["x"]), "z": _round(cam["forward"]["z"])},
        "cardinal": cam["facingCardinal"],
        "vertical": cam["vertical"],
        "mode": str((camera or {}).get("mode") or "global"),
        "elevation_m": _round(camera_elevation),
        "eye_y": _round(cam["eyeY"]),
        "position_authored": bool((camera or {}).get("position_authored")),
    }
    if cam.get("height_m") is not None:
        camera_out["height_m"] = cam["height_m"]
    if (camera or {}).get("elevation_m") is not None:
        camera_out["elevation_m"] = _num((camera or {}).get("elevation_m"), 0.0)
    if cam.get("targets"):
        camera_out["targets"] = cam["targets"]

    return {
        "camera_facing": cam["facingCardinal"] if cam["vertical"] == "level" else cam["vertical"],
        "camera": camera_out,
        "entities": solved,
        "spatial_pairs": spatial_pairs,
        "visible_features": visible_features(env, cam),
    }


# ---------------------------------------------------------------------------
# "What the camera sees": structures/openings within the forward half-space
# and roughly inside the horizontal FOV.
# ---------------------------------------------------------------------------
def visible_features(env: dict[str, Any], cam: dict[str, Any]) -> list[dict[str, Any]]:
    feats: list[dict[str, Any]] = []
    consider: list[dict[str, Any]] = []
    for s in (env.get("structures") or []):
        if s.get("id") and s.get("pos"):
            consider.append({"id": s["id"], "desc": s.get("desc") or s["id"], "pos": s["pos"]})
    for op in wall_openings(env):
        consider.append({"id": op["id"], "desc": op["desc"] or f"{op['type']} on {op['side']} wall", "pos": op["pos"]})
    # The wall the camera faces is always "behind/at" the far side — include it.
    for wall in (env.get("walls") or []):
        side = str(wall.get("side") or "").lower()
        if side == cam["facingCardinal"] and wall.get("desc"):
            feats.append({"id": f"{side}_wall", "desc": wall["desc"], "where": "ahead"})
    for c in consider:
        d = sub(c["pos"], cam["pos"])
        fwd = dot(d, cam["forward"])
        if fwd <= 0:
            continue  # behind camera
        rt = dot(d, cam["right"])
        x_norm = (rt / fwd) / TAN_HALF_FOV
        if abs(x_norm) > 1.4:
            continue  # generous edge for context
        feats.append({
            "id": c["id"], "desc": c["desc"],
            "where": "left" if x_norm < -0.33 else "right" if x_norm > 0.33 else "center",
        })
    return feats


# ---------------------------------------------------------------------------
# Location view derivation (public).
# Per cardinal wall: the wall description + any opening/structure toward it.
# ---------------------------------------------------------------------------
def derive_location_views(env: dict[str, Any]) -> dict[str, Any]:
    env = env or {}
    ext = grid_extent(env)
    half_w, half_d = ext["halfW"], ext["halfD"]
    wall_by_side: dict[str, Any] = {}
    for wall in (env.get("walls") or []):
        wall_by_side[str(wall.get("side") or "").lower()] = wall
    openings = wall_openings(env)

    def view_for(side: str) -> str:
        parts: list[str] = []
        wall = wall_by_side.get(side)
        if wall and wall.get("desc"):
            parts.append(wall["desc"])
        for op in openings:
            if op["side"] == side and op["desc"]:
                parts.append(op["desc"])
        for s in (env.get("structures") or []):
            if not s.get("pos") or not s.get("desc"):
                continue
            p = s["pos"]
            toward = {
                "north": p.get("z", 0) < -half_d * 0.15,
                "south": p.get("z", 0) > half_d * 0.15,
                "east": p.get("x", 0) > half_w * 0.15,
                "west": p.get("x", 0) < -half_w * 0.15,
            }[side]
            if toward:
                parts.append(s["desc"])
        return "; ".join(parts)

    views = {
        "northfacing": view_for("north"),
        "southfacing": view_for("south"),
        "eastfacing": view_for("east"),
        "westfacing": view_for("west"),
    }

    # Exterior view: prefer explicit env.exterior, else describe through the
    # largest opening (window/arch).
    exterior_view = env.get("exterior") or ""
    if not exterior_view:
        windowish = next((o for o in openings if o["type"] in ("window", "arch")), None)
        if windowish and windowish["desc"]:
            exterior_view = f"through {windowish['desc']}"

    # Landmarks: prominent named structures with their cardinal placement.
    landmarks = []
    for s in (env.get("structures") or []):
        if s.get("id") and (s.get("landmark") or s.get("desc")):
            p = s.get("pos") or {"x": 0, "z": 0}
            px, pz = p.get("x", 0), p.get("z", 0)
            if abs(px) > abs(pz):
                side = "east" if px >= 0 else "west"
            else:
                side = "south" if pz >= 0 else "north"
            landmarks.append({"id": s["id"], "description": s.get("desc") or s["id"], "side": side})

    return {**views, "exterior_view": exterior_view, "landmarks": landmarks}


__all__ = [
    "CARDINAL_VEC", "HALF_FOV_RAD", "TAN_HALF_FOV",
    "solve_frame", "solve_entity", "derive_location_views",
    "build_anchor_registry", "resolve_anchor", "resolve_camera",
    "visible_features", "grid_extent", "wall_openings", "nearest_cardinal",
    "screen_bucket", "facing_bucket", "depth_bucket", "resolve_surface_base_y",
    "AnchorRegistry",
]
