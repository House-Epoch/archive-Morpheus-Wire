"""Build a deterministic world_construct from Morpheus graph locations.

Does **not** invent narrative or unrelated cities — only geometry implied by
the provided locations (+ optional floorplan_seed).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any, Optional

from directional_engine import worldgraph


def _clean_id(raw: Any, fallback: str = "node") -> str:
    s = str(raw or "").strip()
    out = []
    for ch in s:
        if ch.isalnum() or ch in ("_", "-"):
            out.append(ch)
        else:
            out.append("_")
    cleaned = "_".join(p for p in "".join(out).split("_") if p)
    return cleaned or fallback


def input_hash(graph: dict[str, Any], options: Optional[dict] = None) -> str:
    blob = json.dumps(
        {"graph": graph or {}, "options": options or {}},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def _default_room_env(label: str, seed: Optional[dict] = None) -> dict[str, Any]:
    seed = seed or {}
    gw = float(seed.get("grid_width") or seed.get("width") or 8)
    gd = float(seed.get("grid_depth") or seed.get("depth") or 8)
    structures = []
    for i, obj in enumerate(seed.get("objects") or []):
        if not isinstance(obj, dict):
            continue
        oid = _clean_id(obj.get("id") or f"obj_{i}")
        pos = obj.get("pos") or {"x": float(obj.get("x", 0)), "z": float(obj.get("z", 0))}
        structures.append({
            "id": oid,
            "pos": {"x": float(pos.get("x", 0)), "z": float(pos.get("z", 0))},
            "desc": str(obj.get("desc") or obj.get("name") or oid),
            "label": str(obj.get("label") or obj.get("name") or oid),
            "shape": str(obj.get("shape") or "box"),
            "size": obj.get("size") or {"w": 1.0, "d": 1.0, "h": 0.8},
            "landmark": bool(obj.get("landmark", True)),
        })
    # A default table if nothing supplied — pure spatial anchor, not narrative.
    if not structures:
        structures.append({
            "id": "table",
            "pos": {"x": 0, "z": 0},
            "desc": "a table",
            "label": "table",
            "shape": "low_box",
            "size": {"w": 1.4, "d": 0.9, "h": 0.4},
            "landmark": True,
            "color": "#7a5a3a",
        })
    walls = seed.get("walls")
    if not isinstance(walls, list):
        walls = [
            {"side": "north", "desc": f"{label} north wall",
             "openings": [{"type": "door", "offset": 0, "desc": "door"}]},
            {"side": "south", "desc": f"{label} south wall", "openings": []},
            {"side": "east", "desc": f"{label} east wall", "openings": []},
            {"side": "west", "desc": f"{label} west wall", "openings": []},
        ]
    return {
        "grid": {"width": gw, "depth": gd},
        "exterior": str(seed.get("exterior") or "street"),
        "walls": walls,
        "structures": structures,
    }


def _kind_is_room(kind_hint: Optional[str]) -> bool:
    k = str(kind_hint or "").lower()
    return k in ("room", "interior", "chamber")


def _kind_is_building(kind_hint: Optional[str]) -> bool:
    k = str(kind_hint or "").lower()
    return k in ("building", "structure", "exterior", "unknown", "")


def build_world_from_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """Return {world, construct_ref_map, unmapped_location_ids, catalog_summary}.

    ``world`` is a t2pv/1 worldgraph dict (inner, not wrapped).
    """
    graph = graph or {}
    world_meta = graph.get("world") or {}
    locations = list(graph.get("locations") or [])
    if not locations:
        raise ValueError("graph.locations must be non-empty")

    root_id = "world_root"
    title = str(
        world_meta.get("world_description")
        or world_meta.get("era")
        or "world"
    )[:80]
    nodes: dict[str, Any] = {}
    edges: list[dict[str, Any]] = []
    ref_map: dict[str, str] = {}
    unmapped: list[dict[str, str]] = []
    room_ids: list[str] = []

    # Layout: place top-level locations on a grid (deterministic spacing).
    top = [loc for loc in locations if not loc.get("parent_id")]
    if not top:
        top = locations

    spacing_m = 24.0
    cols = max(1, int(len(top) ** 0.5 + 0.999))
    block_w = max(40.0, cols * spacing_m + 20)
    block_d = max(40.0, ((len(top) + cols - 1) // cols) * spacing_m + 20)

    nodes[root_id] = {
        "id": root_id,
        "scale": "provenance",
        "kind": "map",
        "label": title,
        "frame": {"origin_uu": {"x": 0, "y": 0, "z": 0}, "rot_quarter": 0},
        "footprint": {"shape": "rect", "w": block_w, "d": block_d},
        "children": [],
        "features": [],
        "meta": {
            "source": "morpheus_graph",
            "era": world_meta.get("era"),
            "architecture_style": world_meta.get("architecture_style"),
            "style_tags": graph.get("style_tags") or [],
        },
    }

    used_ids: set[str] = {root_id}

    def unique(base: str) -> str:
        bid = _clean_id(base)
        if bid not in used_ids:
            used_ids.add(bid)
            return bid
        i = 2
        while f"{bid}_{i}" in used_ids:
            i += 1
        out = f"{bid}_{i}"
        used_ids.add(out)
        return out

    def place_building(loc: dict[str, Any], index: int) -> str:
        raw = str(loc.get("id") or f"loc_{index}")
        nid = unique(raw if raw.startswith("bld_") or raw.startswith("loc_")
                     else f"bld_{raw}")
        col = index % cols
        row = index // cols
        cx = (col - (cols - 1) / 2.0) * spacing_m
        cz = (row - 0.5) * spacing_m
        label = str(loc.get("label") or raw)
        # footprint from seed or default building
        seed = loc.get("floorplan_seed") if isinstance(loc.get("floorplan_seed"), dict) else {}
        w = float(seed.get("grid_width") or 12)
        d = float(seed.get("grid_depth") or 10)
        nodes[nid] = {
            "id": nid,
            "scale": "floorplan",
            "kind": "map",
            "label": label,
            "desc": str(loc.get("description") or ""),
            "frame": {
                "origin_uu": {
                    "x": int(round(cx * 1000)),
                    "y": 0,
                    "z": int(round(cz * 1000)),
                },
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": w, "d": d},
            "children": [],
            "meta": {"source_id": raw, "kind_hint": loc.get("kind_hint")},
        }
        nodes[root_id]["children"].append(nid)
        ref_map[raw] = f"node://{nid}"
        return nid

    def place_room(loc: dict[str, Any], parent_bld: str, index: int) -> str:
        raw = str(loc.get("id") or f"room_{index}")
        nid = unique(raw if raw.startswith("room_") else f"room_{raw}")
        label = str(loc.get("label") or raw)
        seed = loc.get("floorplan_seed") if isinstance(loc.get("floorplan_seed"), dict) else {}
        env = _default_room_env(label, seed)
        # offset rooms inside parent footprint
        ox = ((index % 2) - 0.5) * 4.0
        oz = ((index // 2) - 0.5) * 4.0
        nodes[nid] = {
            "id": nid,
            "scale": "room",
            "kind": "room",
            "label": label,
            "desc": str(loc.get("description") or ""),
            "frame": {
                "origin_uu": {
                    "x": int(round(ox * 1000)),
                    "y": 0,
                    "z": int(round(oz * 1000)),
                },
                "rot_quarter": 0,
            },
            "payload": {
                "env": env,
                "entities": [],
                "camera": {
                    "mode": "global",
                    "pos": {"x": 0, "z": float(env["grid"]["depth"]) / 2 - 0.5},
                    "facing": "north",
                },
            },
            "meta": {"source_id": raw, "kind_hint": loc.get("kind_hint")},
        }
        nodes[parent_bld].setdefault("children", []).append(nid)
        ref_map[raw] = nid  # room leaf id (act anchors use bare id)
        room_ids.append(nid)
        return nid

    # Index all locations by id for parent resolution
    by_id = {str(loc.get("id")): loc for loc in locations if loc.get("id")}

    # First pass: top-level buildings / rooms
    bld_for_loc: dict[str, str] = {}
    for i, loc in enumerate(top):
        lid = str(loc.get("id") or f"loc_{i}")
        subs = list(loc.get("sublocations") or [])
        if _kind_is_room(loc.get("kind_hint")) and not subs:
            # lone room: wrap in a synthetic building shell
            shell = unique(f"bld_{lid}")
            nodes[shell] = {
                "id": shell,
                "scale": "floorplan",
                "kind": "map",
                "label": str(loc.get("label") or lid),
                "frame": {
                    "origin_uu": {
                        "x": int(round(((i % cols) - (cols - 1) / 2.0) * spacing_m * 1000)),
                        "y": 0,
                        "z": int(round((i // cols) * spacing_m * 1000)),
                    },
                    "rot_quarter": 0,
                },
                "footprint": {"shape": "rect", "w": 10, "d": 8},
                "children": [],
                "meta": {"synthetic_shell": True, "source_id": lid},
            }
            nodes[root_id]["children"].append(shell)
            place_room(loc, shell, 0)
            bld_for_loc[lid] = shell
        else:
            bld = place_building(loc, i)
            bld_for_loc[lid] = bld
            if not subs and _kind_is_building(loc.get("kind_hint")):
                # building without rooms: still create one room from floorplan_seed
                place_room(
                    {
                        "id": f"{lid}_main",
                        "label": str(loc.get("label") or lid),
                        "kind_hint": "room",
                        "description": loc.get("description"),
                        "floorplan_seed": loc.get("floorplan_seed"),
                    },
                    bld,
                    0,
                )
                ref_map[lid] = ref_map.get(lid, f"node://{bld}")
            for j, sub in enumerate(subs):
                if not isinstance(sub, dict):
                    continue
                sid = str(sub.get("id") or f"{lid}_sub_{j}")
                place_room(sub, bld, j)
                # also map parent building
                if lid not in ref_map:
                    ref_map[lid] = f"node://{bld}"

    # Nested locations that declare parent_id but are not under sublocations
    for loc in locations:
        lid = str(loc.get("id") or "")
        if not lid or lid in ref_map:
            continue
        parent = str(loc.get("parent_id") or "")
        if parent and parent in bld_for_loc:
            place_room(loc, bld_for_loc[parent], len(nodes[bld_for_loc[parent]].get("children") or []))
        elif parent and parent in ref_map:
            # parent may be a building node ref
            pref = ref_map[parent]
            pid = pref.replace("node://", "") if pref.startswith("node://") else pref
            if pid in nodes and nodes[pid].get("scale") == "floorplan":
                place_room(loc, pid, len(nodes[pid].get("children") or []))
            else:
                unmapped.append({"id": lid, "reason": "parent_not_building"})
        else:
            unmapped.append({"id": lid, "reason": "orphaned_or_unplaced"})

    # Ensure every location id is either mapped or listed
    all_ids = set()
    for loc in locations:
        if loc.get("id"):
            all_ids.add(str(loc["id"]))
        for sub in loc.get("sublocations") or []:
            if isinstance(sub, dict) and sub.get("id"):
                all_ids.add(str(sub["id"]))
    for lid in sorted(all_ids):
        if lid not in ref_map and not any(u["id"] == lid for u in unmapped):
            unmapped.append({"id": lid, "reason": "not_emitted"})

    world = {
        "schema": "t2pv/1",
        "root": root_id,
        "nodes": nodes,
        "edges": edges,
        "meta": {
            "source": "morpheus_graph",
            "world_context": {
                k: world_meta.get(k)
                for k in (
                    "era", "culture", "architecture_style", "technology_level",
                    "principles", "biome", "climate",
                )
                if world_meta.get(k) is not None
            },
        },
    }
    built = worldgraph.build_world(world)
    return {
        "world": built,
        "construct_ref_map": ref_map,
        "unmapped_location_ids": unmapped,
        "catalog_summary": {
            "node_count": len(built.get("nodes") or {}),
            "room_ids": room_ids,
        },
    }


def build_scope_room(
    locations: list[dict[str, Any]],
    beat: dict[str, Any],
) -> dict[str, Any]:
    """Minimal single-room world for Gate A draft scope (no project pin)."""
    loc_id = beat.get("location_id")
    loc = None
    if loc_id:
        for L in locations:
            if str(L.get("id")) == str(loc_id):
                loc = L
                break
            for sub in L.get("sublocations") or []:
                if isinstance(sub, dict) and str(sub.get("id")) == str(loc_id):
                    loc = sub
                    break
    if loc is None and locations:
        loc = locations[0]
        for sub in loc.get("sublocations") or []:
            if isinstance(sub, dict):
                loc = sub
                break
    loc = loc or {"id": "loc_draft", "label": "Draft Room", "kind_hint": "room"}
    graph = {
        "world": {"era": "draft"},
        "locations": [
            {
                "id": str(loc.get("id") or "loc_draft"),
                "label": str(loc.get("label") or "Draft"),
                "kind_hint": "room",
                "description": loc.get("description"),
                "floorplan_seed": loc.get("floorplan_seed"),
            }
        ],
    }
    return build_world_from_graph(graph)
