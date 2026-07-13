"""Cast interaction rules: relations, pose/face, socket fit, non-collision.

Deterministic overlay law applied after base beat placement:

* **cast↔object** — sit/lean/stand_at sockets with posture + facing
* **cast↔cast** — talk/face_each_other/follow with mutual look + spacing
* **socket occupancy** — lateral offsets so two sitters do not stack
* **clearance** — simple disk non-collision among persons

Edges are plain dicts (graph-friendly)::

    {"rel": "interact", "type": "sit", "from": "host", "to": "tea_table",
     "socket": "seat"}
    {"rel": "interact", "type": "talk", "from": "host", "to": "guest"}
"""

from __future__ import annotations

import math
from typing import Any, Optional

_MUU = 1000

# ---------------------------------------------------------------------------
# Socket library (object-local metres: +z = "front" of furniture)
# ---------------------------------------------------------------------------
SOCKET_DEFS: dict[str, dict[str, Any]] = {
    "seat": {
        "offset_m": {"x": 0.0, "y": 0.42, "z": 0.0},
        "forward": {"x": 0.0, "z": 1.0},
        "posture": "sitting",
        "lateral_m": 0.45,       # multi-occupant stagger
        "clearance_m": 0.4,
    },
    "seat_left": {
        "offset_m": {"x": -0.45, "y": 0.42, "z": 0.05},
        "forward": {"x": 0.0, "z": 1.0},
        "posture": "sitting",
        "clearance_m": 0.4,
    },
    "seat_right": {
        "offset_m": {"x": 0.45, "y": 0.42, "z": 0.05},
        "forward": {"x": 0.0, "z": 1.0},
        "posture": "sitting",
        "clearance_m": 0.4,
    },
    "lean": {
        "offset_m": {"x": 0.0, "y": 0.0, "z": -0.35},
        "forward": {"x": 0.0, "z": 1.0},
        "posture": "leaning",
        "clearance_m": 0.35,
    },
    "stand_at": {
        "offset_m": {"x": 0.0, "y": 0.0, "z": 0.7},
        "forward": {"x": 0.0, "z": -1.0},  # face the object
        "posture": "standing",
        "clearance_m": 0.45,
    },
    "counter": {
        "offset_m": {"x": 0.0, "y": 0.0, "z": 0.55},
        "forward": {"x": 0.0, "z": -1.0},
        "posture": "standing",
        "clearance_m": 0.4,
    },
}

# kind_id / preset / label keywords → default socket
_KIND_SOCKET: list[tuple[str, str]] = [
    ("chair", "seat"),
    ("stool", "seat"),
    ("bench", "seat"),
    ("sofa", "seat"),
    ("seat", "seat"),
    ("table", "seat"),      # sit at table edge (refined by side anchors)
    ("desk", "stand_at"),
    ("counter", "counter"),
    ("shelf", "stand_at"),
    ("cabinet", "stand_at"),
    ("wall", "lean"),
    ("pillar", "lean"),
    ("lamp", "stand_at"),
]

# Interaction rule catalog (immutable keys; expand with versions)
INTERACT_RULES: dict[str, dict[str, Any]] = {
    "sit": {
        "domain": "cast_object",
        "socket": "seat",
        "posture": "sitting",
        "face": "socket_forward",
        "attach_type": "seat",
    },
    "lean": {
        "domain": "cast_object",
        "socket": "lean",
        "posture": "leaning",
        "face": "socket_forward",
        "attach_type": "lean",
    },
    "stand_at": {
        "domain": "cast_object",
        "socket": "stand_at",
        "posture": "standing",
        "face": "toward_target",
        "attach_type": "stand_at",
    },
    "talk": {
        "domain": "cast_cast",
        "posture": None,  # keep existing
        "face": "each_other",
        "min_distance_m": 0.9,
        "max_distance_m": 2.4,
    },
    "face": {
        "domain": "cast_cast",
        "face": "toward_target",
    },
    "argue": {
        "domain": "cast_cast",
        "posture": "standing",
        "face": "each_other",
        "min_distance_m": 1.0,
        "max_distance_m": 1.8,
    },
    "follow": {
        "domain": "cast_cast",
        "posture": "walking",
        "face": "toward_target",
        "offset_behind_m": 0.8,
    },
}


def default_socket_for_target(item: Optional[dict[str, Any]] = None,
                              *, kind_id: str = "", preset: str = "",
                              label: str = "", name: str = "") -> str:
    text = " ".join([
        kind_id or str((item or {}).get("kind_id") or ""),
        preset or str((item or {}).get("preset") or ""),
        label or str((item or {}).get("label") or (item or {}).get("name") or ""),
        name,
    ]).lower()
    for key, sock in _KIND_SOCKET:
        if key in text:
            return sock
    return "stand_at"


def _norm2(x: float, z: float) -> tuple[float, float]:
    m = math.hypot(x, z) or 1.0
    return x / m, z / m


def _uu(x: float = 0, y: float = 0, z: float = 0) -> dict[str, int]:
    return {"x": int(round(x * _MUU)), "y": int(round(y * _MUU)), "z": int(round(z * _MUU))}


def _get_pos(item: dict[str, Any]) -> Optional[dict[str, int]]:
    p = item.get("world_uu")
    if isinstance(p, dict) and "x" in p and "z" in p:
        return {"x": int(p["x"]), "y": int(p.get("y", 0)), "z": int(p["z"])}
    return None


def resolve_structure_anchor(world: dict[str, Any], ref: str,
                             here: Optional[str] = None) -> Optional[dict[str, int]]:
    """Resolve construct structure/feature id to world µu."""
    try:
        from . import act_instance as ai
        return ai.resolve_point(ref, world, here=here)
    except Exception:
        try:
            from . import worldgraph
            pt = worldgraph.resolve_ref(ref, world)
            if isinstance(pt, dict) and "x" in pt:
                return {"x": int(pt["x"]), "y": int(pt.get("y", 0)), "z": int(pt["z"])}
        except Exception:
            return None
    return None


def _target_pose(items_by_id: dict[str, dict], world: dict[str, Any],
                 target_id: str, here: Optional[str]) -> Optional[dict[str, int]]:
    if target_id in items_by_id:
        return _get_pos(items_by_id[target_id])
    return resolve_structure_anchor(world, target_id, here=here)


def _socket_world_uu(
    target_uu: dict[str, int],
    socket_name: str,
    *,
    occupant_index: int = 0,
    occupant_count: int = 1,
) -> tuple[dict[str, int], dict[str, float], str]:
    """Return (world_uu, facing_vec xz, posture) for a socket fit."""
    sock = SOCKET_DEFS.get(socket_name) or SOCKET_DEFS["stand_at"]
    off = sock["offset_m"]
    lat = float(sock.get("lateral_m") or 0.0)
    # multi-occupant: spread along local +X
    if occupant_count > 1 and lat > 0:
        # center the group: indices 0..n-1 → offsets around 0
        mid = (occupant_count - 1) / 2.0
        off_x = (occupant_index - mid) * lat
    else:
        off_x = float(off.get("x", 0))
    wx = target_uu["x"] + int(round(off_x * _MUU))
    wy = target_uu.get("y", 0) + int(round(float(off.get("y", 0)) * _MUU))
    wz = target_uu["z"] + int(round(float(off.get("z", 0)) * _MUU))
    fwd = sock.get("forward") or {"x": 0.0, "z": 1.0}
    fx, fz = _norm2(float(fwd.get("x", 0)), float(fwd.get("z", 1)))
    return {"x": wx, "y": wy, "z": wz}, {"x": fx, "z": fz}, str(sock.get("posture") or "standing")


def _push_apart(a: dict[str, int], b: dict[str, int],
                min_m: float) -> tuple[dict[str, int], dict[str, int]]:
    """Nudge two persons apart if closer than min_m (deterministic bisect)."""
    dx = (a["x"] - b["x"]) / _MUU
    dz = (a["z"] - b["z"]) / _MUU
    dist = math.hypot(dx, dz)
    if dist >= min_m or dist < 1e-6:
        # if coincident, push along +x
        if dist < 1e-6:
            half = min_m / 2
            return (
                {"x": a["x"] + int(half * _MUU), "y": a.get("y", 0), "z": a["z"]},
                {"x": b["x"] - int(half * _MUU), "y": b.get("y", 0), "z": b["z"]},
            )
        return a, b
    nx, nz = dx / dist, dz / dist
    need = (min_m - dist) / 2
    return (
        {"x": a["x"] + int(nx * need * _MUU), "y": a.get("y", 0), "z": a["z"] + int(nz * need * _MUU)},
        {"x": b["x"] - int(nx * need * _MUU), "y": b.get("y", 0), "z": b["z"] - int(nz * need * _MUU)},
    )


def normalize_relations(
    relations: list[dict[str, Any]] | None,
    *,
    beat_place: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Normalize beat relations / interact edges to a flat list."""
    out: list[dict[str, Any]] = []
    for rel in relations or []:
        if not isinstance(rel, dict):
            continue
        typ = str(rel.get("type") or rel.get("interact") or rel.get("kind") or "").lower()
        if not typ and str(rel.get("rel") or "").lower() == "interact":
            typ = str(rel.get("action") or "face").lower()
        src = str(rel.get("from") or rel.get("a") or rel.get("subject") or "").strip()
        dst = str(rel.get("to") or rel.get("b") or rel.get("object") or rel.get("target") or "").strip()
        if not typ or not src or not dst:
            continue
        row = {
            "type": typ,
            "from": src,
            "to": dst,
            "socket": rel.get("socket"),
            "posture": rel.get("posture"),
            "face": rel.get("face"),
        }
        out.append(row)
    # place patches may embed interact: {type, target, socket}
    for iid, patch in (beat_place or {}).items():
        if not isinstance(patch, dict):
            continue
        inter = patch.get("interact") or patch.get("interaction")
        if isinstance(inter, dict):
            typ = str(inter.get("type") or "sit").lower()
            dst = str(inter.get("to") or inter.get("target") or "").strip()
            if dst:
                out.append({
                    "type": typ, "from": str(iid), "to": dst,
                    "socket": inter.get("socket"),
                    "posture": inter.get("posture") or patch.get("posture"),
                    "face": inter.get("face"),
                })
        # shorthand: sit: tea_table
        for key in ("sit", "lean", "stand_at"):
            if key in patch and patch[key]:
                out.append({
                    "type": key, "from": str(iid), "to": str(patch[key]),
                    "socket": patch.get("socket"),
                    "posture": patch.get("posture"),
                    "face": patch.get("face"),
                })
    # de-dupe identical edges
    seen: set[tuple[str, str, str, str]] = set()
    uniq: list[dict[str, Any]] = []
    for row in out:
        key = (
            str(row.get("type")),
            str(row.get("from")),
            str(row.get("to")),
            str(row.get("socket") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        uniq.append(row)
    return uniq


def apply_interactions(
    items: list[dict[str, Any]],
    relations: list[dict[str, Any]],
    world: dict[str, Any],
    *,
    here: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Mutate resolved items in place; return interaction edge records."""
    by_id = {str(it["id"]): it for it in items}
    edges: list[dict[str, Any]] = []

    # Group sit/lean occupants per (target, socket) for lateral stagger
    object_occupants: dict[tuple[str, str], list[str]] = {}
    for rel in relations:
        rule = INTERACT_RULES.get(rel["type"])
        if not rule or rule.get("domain") != "cast_object":
            continue
        tgt_item = by_id.get(rel["to"])
        sock_key = str(
            rel.get("socket") or rule.get("socket")
            or default_socket_for_target(tgt_item, name=rel["to"])
        )
        object_occupants.setdefault((rel["to"], sock_key), []).append(rel["from"])

    # --- cast ↔ object ---
    for rel in relations:
        rule = INTERACT_RULES.get(rel["type"])
        if not rule or rule.get("domain") != "cast_object":
            continue
        subj = by_id.get(rel["from"])
        if not subj or subj.get("kind") != "person":
            continue
        target_uu = _target_pose(by_id, world, rel["to"], here or subj.get("in"))
        if not target_uu:
            continue
        # infer socket from target item metadata when present
        tgt_item = by_id.get(rel["to"])
        sock = str(rel.get("socket") or rule.get("socket")
                   or default_socket_for_target(tgt_item, name=rel["to"]))
        occ_list = object_occupants.get((rel["to"], sock)) or [rel["from"]]
        idx = occ_list.index(rel["from"]) if rel["from"] in occ_list else 0
        world_uu, facing, posture = _socket_world_uu(
            target_uu, sock, occupant_index=idx, occupant_count=len(occ_list),
        )
        if rel.get("posture"):
            posture = str(rel["posture"])
        elif rule.get("posture"):
            posture = str(rule["posture"])
        face_mode = str(rel.get("face") or rule.get("face") or "socket_forward")
        subj["world_uu"] = world_uu
        subj["posture"] = posture
        subj["socket"] = sock
        subj["attachment"] = {
            "target": rel["to"], "type": rule.get("attach_type") or sock,
        }
        if face_mode == "toward_target":
            dx = (target_uu["x"] - world_uu["x"]) / _MUU
            dz = (target_uu["z"] - world_uu["z"]) / _MUU
            fx, fz = _norm2(dx, dz)
            subj["facing_vec"] = {"x": fx, "z": fz}
            subj["look_uu"] = dict(target_uu)
        else:
            subj["facing_vec"] = facing
        edges.append({
            "rel": "interact", "type": rel["type"],
            "from": rel["from"], "to": rel["to"],
            "socket": sock, "posture": posture,
        })

    # --- cast ↔ cast ---
    for rel in relations:
        rule = INTERACT_RULES.get(rel["type"])
        if not rule or rule.get("domain") != "cast_cast":
            continue
        a = by_id.get(rel["from"])
        b = by_id.get(rel["to"])
        if not a or not b:
            continue
        if a.get("kind") != "person" or b.get("kind") != "person":
            continue
        pa, pb = _get_pos(a), _get_pos(b)
        if not pa or not pb:
            continue
        face_mode = str(rel.get("face") or rule.get("face") or "each_other")
        if rel.get("posture") or rule.get("posture"):
            post = str(rel.get("posture") or rule["posture"])
            a["posture"] = post
            b["posture"] = post
        if face_mode == "each_other":
            dx = (pb["x"] - pa["x"]) / _MUU
            dz = (pb["z"] - pa["z"]) / _MUU
            fx, fz = _norm2(dx, dz)
            a["facing_vec"] = {"x": fx, "z": fz}
            a["look_uu"] = dict(pb)
            b["facing_vec"] = {"x": -fx, "z": -fz}
            b["look_uu"] = dict(pa)
            # optional spacing
            min_d = float(rule.get("min_distance_m") or 0)
            if min_d > 0:
                na, nb = _push_apart(pa, pb, min_d)
                a["world_uu"], b["world_uu"] = na, nb
        elif face_mode == "toward_target":
            dx = (pb["x"] - pa["x"]) / _MUU
            dz = (pb["z"] - pa["z"]) / _MUU
            fx, fz = _norm2(dx, dz)
            a["facing_vec"] = {"x": fx, "z": fz}
            a["look_uu"] = dict(pb)
        if rel["type"] == "follow":
            behind = float(rule.get("offset_behind_m") or 0.8)
            dx = (pb["x"] - pa["x"]) / _MUU
            dz = (pb["z"] - pa["z"]) / _MUU
            fx, fz = _norm2(dx, dz)
            a["world_uu"] = {
                "x": pb["x"] - int(fx * behind * _MUU),
                "y": pb.get("y", 0),
                "z": pb["z"] - int(fz * behind * _MUU),
            }
            a["facing_vec"] = {"x": fx, "z": fz}
            a["look_uu"] = dict(pb)
            a["posture"] = a.get("posture") or "walking"
        edges.append({
            "rel": "interact", "type": rel["type"],
            "from": rel["from"], "to": rel["to"],
            "face": face_mode,
        })

    # --- person non-collision pass (disk clearance) ---
    persons = [it for it in items if it.get("kind") == "person" and _get_pos(it)]
    for i in range(len(persons)):
        for j in range(i + 1, len(persons)):
            a, b = persons[i], persons[j]
            pa, pb = _get_pos(a), _get_pos(b)
            if not pa or not pb:
                continue
            clear = 0.55
            # seated people need less horizontal clearance
            if str(a.get("posture")) == "sitting" and str(b.get("posture")) == "sitting":
                clear = 0.4
            na, nb = _push_apart(pa, pb, clear)
            a["world_uu"], b["world_uu"] = na, nb

    return edges


def catalog() -> dict[str, Any]:
    """Public contract for agents / primers."""
    return {
        "sockets": sorted(SOCKET_DEFS),
        "rules": {
            k: {
                "domain": v.get("domain"),
                "posture": v.get("posture"),
                "face": v.get("face"),
                "socket": v.get("socket"),
            }
            for k, v in sorted(INTERACT_RULES.items())
        },
    }


__all__ = [
    "SOCKET_DEFS", "INTERACT_RULES", "default_socket_for_target",
    "normalize_relations", "apply_interactions", "catalog",
]
