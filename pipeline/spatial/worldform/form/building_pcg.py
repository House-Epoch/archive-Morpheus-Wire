"""Building relationship PCG laws (mapcog_v2).

Given modular room placements + portal mates, deterministically:
  * classify openings (internal vs entry/exit)
  * wrap outer hull with wall segments (enclose_from_relations)
  * fill mid-gap corridors as hall features when rooms are close but unmated
  * mark outer rooms for window spawn
  * suggest stair voids when multi-level open space exists without stairs

Pure data: no RNG. Outputs feature nodes + meta annotations for the mechanical
renderer / future mesh expanders.
"""

from __future__ import annotations

import copy
from typing import Any, Optional


# Hall fills gaps between this min and max (metres) when rooms are unmated.
HALL_GAP_MIN_M = 0.8
HALL_GAP_MAX_M = 3.8
# Outer envelope wall thickness (metres).
OUTER_WALL_T_M = 0.18
# Default outer wall height if room height unknown.
DEFAULT_WALL_H_M = 3.0


def _aabb(ox: float, oz: float, w: float, d: float) -> tuple[float, float, float, float]:
    return (ox - w / 2, oz - d / 2, ox + w / 2, oz + d / 2)


def _gap_axis(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> Optional[tuple[str, float, float, float, float]]:
    """If AABBs are separated on one axis and overlap on the other, return gap.

    Returns (axis, gap_m, mid_x, mid_z, span) or None.
    """
    ax0, az0, ax1, az1 = a
    bx0, bz0, bx1, bz1 = b
    # x-separated
    if ax1 < bx0:
        gap = bx0 - ax1
        oy0, oy1 = max(az0, bz0), min(az1, bz1)
        if gap >= HALL_GAP_MIN_M and gap <= HALL_GAP_MAX_M and oy1 > oy0:
            return ("x", gap, (ax1 + bx0) / 2, (oy0 + oy1) / 2, oy1 - oy0)
    if bx1 < ax0:
        gap = ax0 - bx1
        oy0, oy1 = max(az0, bz0), min(az1, bz1)
        if gap >= HALL_GAP_MIN_M and gap <= HALL_GAP_MAX_M and oy1 > oy0:
            return ("x", gap, (bx1 + ax0) / 2, (oy0 + oy1) / 2, oy1 - oy0)
    # z-separated
    if az1 < bz0:
        gap = bz0 - az1
        ox0, ox1 = max(ax0, bx0), min(ax1, bx1)
        if gap >= HALL_GAP_MIN_M and gap <= HALL_GAP_MAX_M and ox1 > ox0:
            return ("z", gap, (ox0 + ox1) / 2, (az1 + bz0) / 2, ox1 - ox0)
    if bz1 < az0:
        gap = az0 - bz1
        ox0, ox1 = max(ax0, bx0), min(ax1, bx1)
        if gap >= HALL_GAP_MIN_M and gap <= HALL_GAP_MAX_M and ox1 > ox0:
            return ("z", gap, (ox0 + ox1) / 2, (bz1 + az0) / 2, ox1 - ox0)
    return None


def _portal_pairs(edges: list[dict[str, Any]]) -> set[frozenset[str]]:
    out: set[frozenset[str]] = set()
    for e in edges:
        if str(e.get("rel") or "") != "portal":
            continue
        a, b = str(e.get("from") or ""), str(e.get("to") or "")
        if a and b:
            out.add(frozenset((a, b)))
    return out


def _outer_sides(
    room_aabb: tuple[float, float, float, float],
    env: tuple[float, float, float, float],
    tol: float = 0.35,
) -> list[str]:
    """Which room sides lie on the building envelope (outer walls)."""
    x0, z0, x1, z1 = room_aabb
    ex0, ez0, ex1, ez1 = env
    sides: list[str] = []
    if abs(z0 - ez0) <= tol:
        sides.append("north")  # -z is north in engine; treat envelope min-z
    if abs(z1 - ez1) <= tol:
        sides.append("south")
    if abs(x0 - ex0) <= tol:
        sides.append("west")
    if abs(x1 - ex1) <= tol:
        sides.append("east")
    return sides


def apply_building_pcg(
    *,
    building_id: str,
    building_label: str,
    nodes: dict[str, Any],
    edges: list[dict[str, Any]],
    rooms: list[dict[str, Any]],
    origins: dict[str, tuple[float, float]],
    scenes: dict[str, dict[str, Any]],
    min_x: float,
    max_x: float,
    min_z: float,
    max_z: float,
    cx_env: float,
    cz_env: float,
    floor_ids: list[str],
    room_dims_fn,
    m_to_uu_fn,
    building_origin_mm: tuple[int, int],
) -> dict[str, Any]:
    """Mutate nodes/edges with enclose / hall-gap / window / stair annotations.

    Returns summary stats for building meta.
    """
    env = (min_x, min_z, max_x, max_z)
    mated = _portal_pairs(edges)
    room_boxes: dict[str, tuple[float, float, float, float]] = {}
    room_floor: dict[str, str] = {}
    room_h: dict[str, float] = {}
    for r in rooms:
        rid = str(r["id"])
        w, d, h = room_dims_fn(str(r["preset"]), scenes)
        ox, oz = origins[rid]
        room_boxes[rid] = _aabb(ox, oz, w, d)
        room_floor[rid] = str(r.get("floor_id") or "L0")
        room_h[rid] = h

    # --- opening roles: portal mates = internal; other doors = entry/exit ---
    internal_doors: set[str] = set()
    for e in edges:
        if str(e.get("rel") or "") != "portal":
            continue
        meta = e.setdefault("meta", {})
        meta["opening_role"] = "internal"
        meta["pcg_law"] = "rel.opening_role"
        for key in ("from_door", "to_door"):
            if meta.get(key):
                internal_doors.add(str(meta[key]))

    for rid, node in list(nodes.items()):
        if node.get("kind") != "room" and node.get("scale") != "room":
            continue
        payload = node.get("payload") or {}
        envp = payload.get("env") or {}
        walls = envp.get("walls") or []
        outer = _outer_sides(room_boxes.get(rid, (0, 0, 0, 0)), env)
        changed = False
        for wl in walls:
            if not isinstance(wl, dict):
                continue
            side = str(wl.get("side") or "")
            openings = list(wl.get("openings") or [])
            for op in openings:
                if not isinstance(op, dict):
                    continue
                oid = str(op.get("id") or "")
                meta = dict(op.get("meta") or {})
                if oid in internal_doors or str(meta.get("role") or "") == "internal":
                    meta["opening_role"] = "internal"
                else:
                    role = str(meta.get("role") or op.get("role") or "entry")
                    if role in ("building_entry", "entry", "exit", "loading"):
                        meta["opening_role"] = role if role != "building_entry" else "entry"
                    else:
                        meta["opening_role"] = "entry" if side in outer else "internal"
                meta["pcg_law"] = "rel.opening_role"
                op["meta"] = meta
                changed = True
            # Outer walls without a window get a catalog window opening.
            if side in outer and not any(
                str(o.get("type") or "") == "window" for o in openings if isinstance(o, dict)
            ):
                openings.append({
                    "id": f"{rid}_outer_win_{side}",
                    "type": "window",
                    "offset": 0,
                    "label": f"{rid} {side} window",
                    "desc": f"PCG outer window on {side} of {rid}",
                    "meta": {
                        "semantic_owner": rid,
                        "opening_role": "window",
                        "pcg_law": "windows_on_outer_walls",
                        "geometry": "catalog_proxy",
                    },
                })
                changed = True
            wl["openings"] = openings
        if changed:
            envp = copy.deepcopy(envp)
            envp["walls"] = walls
            payload = copy.deepcopy(payload)
            payload["env"] = envp
            node["payload"] = payload
            meta = dict(node.get("meta") or {})
            meta["outer_sides"] = outer
            meta["pcg_laws"] = list(dict.fromkeys(
                list(meta.get("pcg_laws") or []) + ["windows_on_outer_walls", "opening_role"]
            ))
            node["meta"] = meta

    # --- hall-gap fill between unmated same-floor rooms ---
    hall_count = 0
    rids = sorted(room_boxes)
    for i, ra in enumerate(rids):
        for rb in rids[i + 1 :]:
            if room_floor.get(ra) != room_floor.get(rb):
                continue
            if frozenset((ra, rb)) in mated:
                continue
            g = _gap_axis(room_boxes[ra], room_boxes[rb])
            if not g:
                continue
            axis, gap, mx, mz, span = g
            hid = f"{building_id}_hall_{ra}_{rb}"
            if hid in nodes:
                continue
            # local building frame
            lx = mx - cx_env
            lz = mz - cz_env
            if axis == "x":
                fw, fd = gap, max(1.2, span)
            else:
                fw, fd = max(1.2, span), gap
            nodes[hid] = {
                "id": hid,
                "scale": "floorplan",
                "kind": "feature",
                "kind_id": "interior_space.corridor",
                "label": f"Hall {ra}–{rb}",
                "desc": (
                    f"PCG hall-gap fill between {ra} and {rb} "
                    f"(gap={gap:.2f}m; walls remain if closer than {HALL_GAP_MIN_M}m)"
                ),
                "frame": {
                    "origin_uu": {
                        "x": int(building_origin_mm[0]) + m_to_uu_fn(lx),
                        "y": 0,
                        "z": int(building_origin_mm[1]) + m_to_uu_fn(lz),
                    },
                    "rot_quarter": 0,
                },
                "footprint": {"shape": "rect", "w": fw, "d": fd},
                "meta": {
                    "pcg_law": "hall_fill_gaps",
                    "between": [ra, rb],
                    "gap_m": round(gap, 3),
                    "semantic_owner": building_id,
                    "semantic_kind": "hall",
                    "geometry": "catalog_proxy",
                    "floor_id": room_floor.get(ra),
                },
            }
            edges.append({
                "rel": "adjacent",
                "from": ra,
                "to": hid,
                "meta": {"pcg_law": "hall_fill_gaps"},
            })
            edges.append({
                "rel": "adjacent",
                "from": rb,
                "to": hid,
                "meta": {"pcg_law": "hall_fill_gaps"},
            })
            hall_count += 1

    # --- outer wall wrap (enclose_from_relations) ---
    bw = max(1.0, max_x - min_x)
    bd = max(1.0, max_z - min_z)
    wall_h = max((room_h.get(r, DEFAULT_WALL_H_M) for r in room_h), default=DEFAULT_WALL_H_M)
    # four envelope wall segments as feature nodes
    segments = [
        ("north", 0.0, -(bd / 2), bw, OUTER_WALL_T_M),
        ("south", 0.0, (bd / 2), bw, OUTER_WALL_T_M),
        ("west", -(bw / 2), 0.0, OUTER_WALL_T_M, bd),
        ("east", (bw / 2), 0.0, OUTER_WALL_T_M, bd),
    ]
    # entry openings punch: any room door with opening_role entry/exit on outer side
    entry_sides: set[str] = set()
    for rid, node in nodes.items():
        if node.get("kind") != "room" and node.get("scale") != "room":
            continue
        for side in (node.get("meta") or {}).get("outer_sides") or []:
            envp = ((node.get("payload") or {}).get("env") or {})
            for wl in envp.get("walls") or []:
                if str(wl.get("side") or "") != side:
                    continue
                for op in wl.get("openings") or []:
                    if not isinstance(op, dict):
                        continue
                    role = str((op.get("meta") or {}).get("opening_role") or "")
                    if role in ("entry", "exit", "loading") or str(op.get("type")) == "door":
                        if role != "internal":
                            entry_sides.add(side)

    enclose_ids: list[str] = []
    for side, lx, lz, fw, fd in segments:
        wid = f"{building_id}_outer_{side}"
        punched = side in entry_sides
        # True wall-mesh extrusion descriptor (consumed by render_world3d).
        # Footprint is the plan slab; extrusion uses wall_h_m + thickness.
        long_axis = "x" if fw >= fd else "z"
        length_m = max(fw, fd)
        thick_m = min(fw, fd) if min(fw, fd) > 0 else OUTER_WALL_T_M
        door_w = min(1.1, max(0.9, length_m * 0.12)) if punched else 0.0
        door_h = min(2.2, wall_h * 0.75) if punched else 0.0
        extrude = {
            "enabled": True,
            "shape": "wall_panel",
            "side": side,
            "length_m": round(length_m, 4),
            "thickness_m": round(thick_m, 4),
            "height_m": round(wall_h, 4),
            "long_axis": long_axis,
            "opening_punch": punched,
            "door_w_m": round(door_w, 4),
            "door_h_m": round(door_h, 4),
            # size for structure-style consumers: w,d plan; h up
            "size_m": {
                "w": round(fw, 4),
                "d": round(fd, 4),
                "h": round(wall_h, 4),
            },
        }
        nodes[wid] = {
            "id": wid,
            "scale": "floorplan",
            "kind": "feature",
            "kind_id": "structure.building_shell",
            "label": f"{building_label} outer {side}",
            "desc": (
                f"PCG outer wall wrap ({side}) for {building_id}; "
                f"extruded mesh h={wall_h:.2f}m"
                f"{'; entry/exit punch' if punched else ''}"
            ),
            "frame": {
                "origin_uu": {
                    "x": int(building_origin_mm[0]) + m_to_uu_fn(lx),
                    "y": 0,
                    "z": int(building_origin_mm[1]) + m_to_uu_fn(lz),
                },
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": fw, "d": fd},
            "meta": {
                "pcg_law": "enclose_from_relations",
                "side": side,
                "wall_h_m": wall_h,
                "opening_punch": punched,
                "semantic_owner": building_id,
                "semantic_kind": "outer_wall",
                "geometry": "wall_mesh_extrude",
                "mesh_extrude": extrude,
            },
        }
        enclose_ids.append(wid)
        edges.append({
            "rel": "contains",
            "from": building_id,
            "to": wid,
            "meta": {"pcg_law": "enclose_from_relations"},
        })

    # --- multi-level stair suggestion when open floor / multi storey ---
    stair_count = 0
    if len(floor_ids) >= 2:
        sid = f"{building_id}_pcg_stairs"
        nodes[sid] = {
            "id": sid,
            "scale": "floorplan",
            "kind": "feature",
            "kind_id": "path.stair",
            "label": f"{building_label} stairs",
            "desc": (
                f"PCG stair volume for multi-level {building_id} "
                f"(open floor / level stack law)"
            ),
            "frame": {
                "origin_uu": {
                    "x": int(building_origin_mm[0]),
                    "y": 0,
                    "z": int(building_origin_mm[1]),
                },
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": 1.4, "d": 3.0},
            "meta": {
                "pcg_law": "stair_in_open_or_stack",
                "levels": list(floor_ids),
                "semantic_owner": building_id,
                "semantic_kind": "stairs",
                "geometry": "catalog_proxy",
                "shape": "stairs",
            },
        }
        edges.append({
            "rel": "contains",
            "from": building_id,
            "to": sid,
            "meta": {"pcg_law": "stair_in_open_or_stack"},
        })
        stair_count = 1

    # Bathroom auto-spawn is performed earlier in modular assemble; here we
    # only report presence (spawned rooms already in ``rooms``).
    bath_presets = {"room.bathroom@1"}
    has_bath = any(
        str(r.get("preset") or "") in bath_presets
        or (
            bool((r.get("meta") or {}).get("pcg_spawned"))
            and "bath" in str(r.get("preset") or r.get("id") or "")
        )
        for r in rooms
    )
    auto_bath = any(
        bool((r.get("meta") or {}).get("pcg_law") == "auto_bathroom")
        for r in rooms
    )
    needs_bath = (not has_bath) and len(rooms) >= 4

    bld = nodes.get(building_id) or {}
    meta = dict(bld.get("meta") or {})
    laws = [
        "enclose_from_relations",
        "opening_role",
        "hall_fill_gaps",
        "windows_on_outer_walls",
        "stair_in_open_or_stack",
        "wall_mesh_extrude",
    ]
    if auto_bath:
        laws.append("auto_bathroom")
    meta["pcg"] = {
        "enclose_from_relations": True,
        "outer_walls": enclose_ids,
        "hall_gaps": hall_count,
        "stairs": stair_count,
        "needs_bathroom": needs_bath,
        "auto_bathroom_spawned": auto_bath,
        "entry_sides": sorted(entry_sides),
        "wall_mesh_extrude": True,
        "laws": laws,
    }
    feats = list(bld.get("features") or [])
    for wid in enclose_ids:
        if wid not in feats:
            feats.append(wid)
    bld["features"] = feats
    bld["meta"] = meta
    nodes[building_id] = bld

    return {
        "outer_walls": len(enclose_ids),
        "hall_gaps": hall_count,
        "stairs": stair_count,
        "needs_bathroom": needs_bath,
        "entry_sides": sorted(entry_sides),
    }
