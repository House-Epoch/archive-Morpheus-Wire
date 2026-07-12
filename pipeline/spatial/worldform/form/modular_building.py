"""Modular building assembly: levels, portal-mated rooms, open-space gaps.

Pure expand: building kit dict → worldgraph nodes + portal/adjacent edges.
Rooms sit on a module grid so mated doors share a wall edge.
"""

from __future__ import annotations

import copy
from typing import Any, Optional


class ModularBuildError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


# Opposite walls for portal pairing
_OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
_AXIS = {"north": "ns", "south": "ns", "east": "ew", "west": "ew"}
STOREY_M = 3.2
WALL_T_M = 0.15
CELL_PAD_M = 0.3  # extra gap between non-mated modules

# open_space.kind → core taxonomy kind_id (must exist in WorldTaxonomyRegistry).
# Fail closed on unknown kinds so emitters cannot invent free-form greenspace ids.
_OPEN_SPACE_KIND_TO_TAXONOMY: dict[str, str] = {
    "courtyard": "greenspace.courtyard",
    "yard": "greenspace.yard",
    "courtyard_garden": "greenspace.courtyard_garden",
    "plaza_garden": "greenspace.plaza_garden",
    "city_park": "greenspace.city_park",
    "nature_reserve": "greenspace.nature_reserve",
    "cemetery": "greenspace.cemetery",
}


def _open_space_kind_id(kind: Any) -> str:
    """Map modular open_space.kind to a core greenspace.* taxonomy id."""
    raw = str(kind or "courtyard").strip().lower()
    if raw in _OPEN_SPACE_KIND_TO_TAXONOMY:
        return _OPEN_SPACE_KIND_TO_TAXONOMY[raw]
    if raw.startswith("greenspace."):
        leaf = raw.split(".", 1)[1]
        if leaf in _OPEN_SPACE_KIND_TO_TAXONOMY:
            return _OPEN_SPACE_KIND_TO_TAXONOMY[leaf]
    allowed = ", ".join(sorted(_OPEN_SPACE_KIND_TO_TAXONOMY))
    raise ModularBuildError(
        "MCG-E-OPEN-001",
        f"unknown open_space kind {raw!r}; expected one of: {allowed}",
    )


def _m_to_uu(m: float) -> int:
    return int(round(float(m) * 1000))


def _room_dims_m(preset_id: str, scenes: dict[str, dict[str, Any]]) -> tuple[float, float, float]:
    scene = scenes.get(preset_id) or {}
    dims = scene.get("dimensions_mm") or [8000, 6000, 3000]
    return dims[0] / 1000.0, dims[1] / 1000.0, dims[2] / 1000.0


def _door_index(doors: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for d in doors:
        did = str(d.get("id") or "")
        if not did:
            raise ModularBuildError("MCG-E-PORTAL-002", "door missing id")
        if did in out:
            raise ModularBuildError("MCG-E-PORTAL-003", f"duplicate door id {did!r}")
        out[did] = d
    return out


def _collect_rooms(bld: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten floors→units→rooms with floor/unit ids attached."""
    rows: list[dict[str, Any]] = []
    floors = bld.get("floors")
    if not floors:
        # legacy flat rooms → single ground level
        for r in bld.get("rooms") or []:
            rows.append({
                **r,
                "floor_id": "L0",
                "y_m": 0.0,
                "unit_id": "unit_0",
            })
        return rows
    for fi, fl in enumerate(floors):
        fid = str(fl.get("id") or f"L{fi}")
        y_m = float(fl.get("y_m") if fl.get("y_m") is not None else fi * STOREY_M)
        units = fl.get("units")
        if not units:
            # rooms directly under floor
            for r in fl.get("rooms") or []:
                rows.append({**r, "floor_id": fid, "y_m": y_m, "unit_id": f"{fid}_u0"})
            continue
        for ui, unit in enumerate(units):
            uid = str(unit.get("id") or f"{fid}_u{ui}")
            for r in unit.get("rooms") or []:
                rows.append({**r, "floor_id": fid, "y_m": y_m, "unit_id": uid})
    return rows


def _validate_portals(rooms: list[dict[str, Any]]) -> list[tuple[str, str, str, str]]:
    """Return list of (room_a, door_a, room_b, door_b) mutual mates."""
    by_id = {str(r["id"]): r for r in rooms}
    pairs: list[tuple[str, str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for r in rooms:
        rid = str(r["id"])
        doors = _door_index(list(r.get("doors") or []))
        for did, d in doors.items():
            role = str(d.get("role") or "internal")
            if role != "internal":
                continue
            mate = str(d.get("mates") or "")
            if not mate or "." not in mate:
                raise ModularBuildError(
                    "MCG-E-PORTAL-001",
                    f"internal door {rid}.{did} needs mates as room_id.door_id",
                )
            m_room, m_door = mate.split(".", 1)
            if m_room not in by_id:
                raise ModularBuildError(
                    "MCG-E-PORTAL-001", f"mate room {m_room!r} unknown for {rid}.{did}"
                )
            other_doors = _door_index(list(by_id[m_room].get("doors") or []))
            if m_door not in other_doors:
                raise ModularBuildError(
                    "MCG-E-PORTAL-001", f"mate door {mate!r} missing"
                )
            back = str(other_doors[m_door].get("mates") or "")
            if back != f"{rid}.{did}":
                raise ModularBuildError(
                    "MCG-E-PORTAL-001",
                    f"portal not mutual: {rid}.{did} → {mate} but reverse is {back!r}",
                )
            wall_a = str(d.get("wall") or "")
            wall_b = str(other_doors[m_door].get("wall") or "")
            if _OPPOSITE.get(wall_a) != wall_b:
                raise ModularBuildError(
                    "MCG-E-PORTAL-004",
                    f"walls not opposite for {rid}.{did} ({wall_a}) vs {mate} ({wall_b})",
                )
            key = tuple(sorted([(rid, did), (m_room, m_door)]))
            if key in seen:
                continue
            seen.add(key)
            pairs.append((rid, did, m_room, m_door))
    return pairs


def _place_on_grid(
    rooms: list[dict[str, Any]],
    scenes: dict[str, dict[str, Any]],
    *,
    cell_pad_m: float = CELL_PAD_M,
) -> dict[str, tuple[float, float]]:
    """Assign local building-frame origins (metres) from grid u,v or origin_mm."""
    # Per-floor max cell sizes
    floor_rooms: dict[str, list[dict[str, Any]]] = {}
    for r in rooms:
        floor_rooms.setdefault(str(r["floor_id"]), []).append(r)

    origins: dict[str, tuple[float, float]] = {}
    for fid, rlist in floor_rooms.items():
        # cell pitch from max room dims on this floor
        max_w = max(_room_dims_m(str(r["preset"]), scenes)[0] for r in rlist)
        max_d = max(_room_dims_m(str(r["preset"]), scenes)[1] for r in rlist)
        pitch_u = max_w + WALL_T_M + cell_pad_m
        pitch_v = max_d + WALL_T_M + cell_pad_m
        for r in rlist:
            rid = str(r["id"])
            if r.get("origin_mm") is not None and r.get("grid") is None:
                om = r["origin_mm"]
                origins[rid] = (om[0] / 1000.0, om[1] / 1000.0)
                continue
            g = r.get("grid") or {}
            u = int(g.get("u", 0))
            v = int(g.get("v", 0))
            origins[rid] = (u * pitch_u, v * pitch_v)
    return origins


def assemble_building(
    bld: dict[str, Any],
    *,
    scenes: dict[str, dict[str, Any]],
    building_origin_mm: list[int],
    building_id: str,
    building_label: str,
    kind_id: str = "building.residence",
    size_mm: Optional[list[int]] = None,
    room_payload_fn,
    seed: int = 0,
) -> dict[str, Any]:
    """Assemble one modular building into nodes + edges + occupied aabb.

    ``room_payload_fn(preset_id, room_id) -> payload dict`` builds leaf payloads.
    """
    rooms = _collect_rooms(bld)
    if not rooms:
        # massing-only shell
        size = size_mm or [12000, 10000]
        bw, bd = size[0] / 1000.0, size[1] / 1000.0
        ox, oz = building_origin_mm[0] / 1000.0, building_origin_mm[1] / 1000.0
        node = {
            "id": building_id,
            "scale": "floorplan",
            "kind": "map",
            "kind_id": kind_id,
            "label": building_label,
            "frame": {
                "origin_uu": {
                    "x": int(building_origin_mm[0]),
                    "y": 0,
                    "z": int(building_origin_mm[1]),
                },
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": bw, "d": bd},
            "children": [],
        }
        return {
            "nodes": {building_id: node},
            "edges": [],
            "occupied": [(ox - bw / 2, oz - bd / 2, ox + bw / 2, oz + bd / 2)],
            "portals": 0,
            "levels": 0,
        }

    # portal validation only when any doors declared
    has_doors = any(r.get("doors") for r in rooms)
    pairs = _validate_portals(rooms) if has_doors else []
    origins = _place_on_grid(rooms, scenes)

    # floors present
    floor_ids: list[str] = []
    floor_y: dict[str, float] = {}
    for r in rooms:
        fid = str(r["floor_id"])
        if fid not in floor_y:
            floor_ids.append(fid)
            floor_y[fid] = float(r["y_m"])

    nodes: dict[str, Any] = {}
    edges: list[dict[str, Any]] = []

    # building envelope from room placements
    min_x = min_z = 1e9
    max_x = max_z = -1e9
    for r in rooms:
        rid = str(r["id"])
        w, d, _h = _room_dims_m(str(r["preset"]), scenes)
        ox, oz = origins[rid]
        min_x = min(min_x, ox - w / 2)
        max_x = max(max_x, ox + w / 2)
        min_z = min(min_z, oz - d / 2)
        max_z = max(max_z, oz + d / 2)

    # open_space expands envelope and occupied without rooms
    open_spaces = list(bld.get("open_space") or [])
    open_occupied: list[tuple[float, float, float, float]] = []
    for os_ in open_spaces:
        # grid cells or explicit rect_m
        if os_.get("rect_m"):
            x0, z0, x1, z1 = os_["rect_m"]
            open_occupied.append((float(x0), float(z0), float(x1), float(z1)))
            min_x = min(min_x, float(x0))
            max_x = max(max_x, float(x1))
            min_z = min(min_z, float(z0))
            max_z = max(max_z, float(z1))
        for cell in os_.get("grid_cells") or []:
            # approximate cell size from room pitch on L0
            pitch = 8.0
            u, v = int(cell[0]), int(cell[1])
            x0, z0 = u * pitch - 4, v * pitch - 4
            x1, z1 = u * pitch + 4, v * pitch + 4
            open_occupied.append((x0, z0, x1, z1))
            min_x = min(min_x, x0)
            max_x = max(max_x, x1)
            min_z = min(min_z, z0)
            max_z = max(max_z, z1)
        # adjacency edges to linked units (soft)
        # soft links recorded after feature node exists (below)

    pad = 1.0
    bw = max(6.0, (max_x - min_x) + pad)
    bd = max(6.0, (max_z - min_z) + pad)
    if size_mm:
        bw = max(bw, size_mm[0] / 1000.0)
        bd = max(bd, size_mm[1] / 1000.0)

    bld_node: dict[str, Any] = {
        "id": building_id,
        "scale": "floorplan",
        "kind": "map",
        "kind_id": kind_id,
        "label": building_label,
        "frame": {
            "origin_uu": {
                "x": int(building_origin_mm[0]),
                "y": 0,
                "z": int(building_origin_mm[1]),
            },
            "rot_quarter": 0,
        },
        "footprint": {"shape": "rect", "w": bw, "d": bd},
        "children": [],
        "meta": {"modular": True, "levels": len(floor_ids), "portals": len(pairs)},
    }

    level_child_ids: list[str] = []
    rooms_by_floor: dict[str, list[dict[str, Any]]] = {}
    for r in rooms:
        rooms_by_floor.setdefault(str(r["floor_id"]), []).append(r)

    for fid in floor_ids:
        lid = f"{building_id}_{fid}"
        level_child_ids.append(lid)
        y_uu = _m_to_uu(floor_y[fid])
        room_ids: list[str] = []
        for r in rooms_by_floor[fid]:
            rid = str(r["id"])
            preset = str(r["preset"])
            w, d, h = _room_dims_m(preset, scenes)
            ox, oz = origins[rid]
            # center room in local building frame relative to envelope center
            lx = ox - (min_x + max_x) / 2
            lz = oz - (min_z + max_z) / 2
            payload = room_payload_fn(preset, rid)
            # inject declared doors into wall openings
            if r.get("doors") and payload.get("env"):
                payload = copy.deepcopy(payload)
                env = payload["env"]
                walls = {str(wl.get("side")): wl for wl in (env.get("walls") or [])}
                for d in r.get("doors") or []:
                    side = str(d.get("wall") or "south")
                    wl = walls.get(side)
                    if not wl:
                        continue
                    openings = list(wl.get("openings") or [])
                    openings.append({
                        "id": str(d.get("id")),
                        "type": "door",
                        "offset": float(d.get("offset") or 0),
                        "desc": str(d.get("label") or d.get("role") or "door"),
                    })
                    wl["openings"] = openings
                env["walls"] = list(walls.values()) if walls else env.get("walls")
            nodes[rid] = {
                "id": rid,
                "scale": "room",
                "kind": "room",
                "kind_id": "interior_space.room",
                "label": (scenes.get(preset) or {}).get("label") or rid,
                "frame": {
                    "origin_uu": {
                        "x": _m_to_uu(lx),
                        "y": 0,
                        "z": _m_to_uu(lz),
                    },
                    "rot_quarter": 0,
                },
                "footprint": {"shape": "rect", "w": w, "d": d},
                "payload": payload,
                "meta": {
                    "unit_id": r.get("unit_id"),
                    "floor_id": fid,
                    "modular": True,
                },
            }
            room_ids.append(rid)
        nodes[lid] = {
            "id": lid,
            "scale": "building_level",
            "kind": "map",
            "kind_id": "interior_space.level",
            "label": f"{building_label} {fid}",
            "frame": {
                "origin_uu": {"x": 0, "y": y_uu, "z": 0},
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": bw, "d": bd},
            "children": room_ids,
            "meta": {"floor_id": fid, "y_m": floor_y[fid]},
        }

    bld_node["children"] = level_child_ids
    nodes[building_id] = bld_node

    for ra, da, rb, db in pairs:
        # Graph edges must address real nodes; door ids live in meta.
        edges.append({
            "rel": "portal",
            "from": ra,
            "to": rb,
            "meta": {"kind": "internal_door", "from_door": da, "to_door": db},
        })

    # open space features as children of building (feature nodes)
    for os_ in open_spaces:
        oid = str(os_.get("id") or "open")
        fid = f"{building_id}_{oid}"
        # place at average of grid cells or rect center
        if os_.get("rect_m"):
            x0, z0, x1, z1 = os_["rect_m"]
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            fw, fd = abs(x1 - x0), abs(z1 - z0)
        else:
            cells = os_.get("grid_cells") or [[0, 0]]
            pitch = 8.0
            cx = sum(c[0] for c in cells) / len(cells) * pitch
            cz = sum(c[1] for c in cells) / len(cells) * pitch
            fw = fd = 8.0 * max(1, len(cells) ** 0.5)
        lx = cx - (min_x + max_x) / 2
        lz = cz - (min_z + max_z) / 2
        nodes[fid] = {
            "id": fid,
            "scale": "floorplan",
            "kind": "feature",
            "kind_id": _open_space_kind_id(os_.get("kind")),
            "label": str(os_.get("label") or oid),
            "frame": {
                "origin_uu": {
                    "x": int(building_origin_mm[0]) + _m_to_uu(lx),
                    "y": 0,
                    "z": int(building_origin_mm[1]) + _m_to_uu(lz),
                },
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": fw, "d": fd},
            "meta": {"open_space": True, "gap_m": os_.get("gap_m")},
        }
        # feature as building feature list
        feats = list(bld_node.get("features") or [])
        feats.append(fid)
        bld_node["features"] = feats
        for link in os_.get("links") or []:
            edges.append({
                "rel": "adjacent",
                "from": building_id,
                "to": fid,
                "meta": {"open_space": oid, "link": link},
            })

    box_ox = building_origin_mm[0] / 1000.0
    box_oz = building_origin_mm[1] / 1000.0
    # Envelope center matches room/feature local-frame offset (lx/lz above).
    cx_env = (min_x + max_x) / 2.0
    cz_env = (min_z + max_z) / 2.0
    occupied = [(
        box_ox - bw / 2, box_oz - bd / 2,
        box_ox + bw / 2, box_oz + bd / 2,
    )]
    for a in open_occupied:
        occupied.append((
            box_ox + a[0] - cx_env, box_oz + a[1] - cz_env,
            box_ox + a[2] - cx_env, box_oz + a[3] - cz_env,
        ))

    return {
        "nodes": nodes,
        "edges": edges,
        "occupied": occupied,
        "portals": len(pairs),
        "levels": len(floor_ids),
    }
