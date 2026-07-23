# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Feasibility simulator — the law of acts.

It is to acts what :mod:`constraints` is to layouts: the LLM deliberates about
*what happens*; this module rules on whether it *can* happen. Four checks, all
pure and LLM-free:

  1. **Navigation** — the portal-continuity graph over a built worldgraph is
     the nav mesh. Every beat movement must have a path, and the path length
     divided by walking gait gives the minimum duration a beat must allow.
  2. **Occupancy** — two bodies may not fold onto the same spot.
  3. **Line of sight** — an integer raycast against room walls minus their
     door/window apertures. "Mei watches the vendors" is checkable.
  4. **Reach** — holds/touches is an arm-radius sphere test.

Doctrine (inherited from :mod:`scales`): ALL core math is exact integer µu —
``math.isqrt`` for distances, integer cross products for the raycast. Floats
appear only at the display edge (:func:`min_travel_s` seconds), produced by
``scales.round_half_up`` so every platform prints the same digits.

Honest simplifications, documented rather than hidden:

  * Nav nodes are worldgraph nodes (rooms, features, maps-with-children) plus
    one synthetic node per traversable room wall opening — NOT a fine mesh.
    Travel distances are therefore node-center to node-center estimates.
  * Wall geometry is each room's four axis-aligned grid walls at its world
    position (``rot_quarter`` is a 90° step, so rotated walls stay exact);
    interior structures do not block sight.
  * A door opening spans 900 µu and a window 1200 µu along its wall unless the
    opening declares a ``width`` (in metres). Windows pass light (line of
    sight) but are not traversable (no nav node).

Pure module: no I/O, no randomness, no clock. Deterministic ordering
throughout — identical inputs give byte-identical verdicts.
"""

from __future__ import annotations

import heapq
import math
from typing import Any, Optional

from . import act_instance, geometry, locomotion, worldgraph
from .scales import round_half_up, units_to_uu

# Edge relations that make a worldgraph edge traversable.
NAV_EDGE_RELS: tuple[str, ...] = ("portal", "road", "adjacent")

DEFAULT_DOOR_WIDTH_UU: int = 900      # a doorway's span along its wall
DEFAULT_WINDOW_WIDTH_UU: int = 1200   # a window's span along its wall
PERSON_RADIUS_UU: int = 300           # body radius for occupancy
AT_TOLERANCE_UU: int = 2000           # "at" assertion tolerance (2 m)
REACH_UU: int = 900                   # arm radius for holds/touches


# ---------------------------------------------------------------------------
# Integer geometry helpers.
# ---------------------------------------------------------------------------
def _dist3_uu(a: dict, b: dict) -> int:
    dx = int(a.get("x", 0)) - int(b.get("x", 0))
    dy = int(a.get("y", 0)) - int(b.get("y", 0))
    dz = int(a.get("z", 0)) - int(b.get("z", 0))
    return math.isqrt(dx * dx + dy * dy + dz * dz)


def _dist_xz_uu(a: dict, b: dict) -> int:
    dx = int(a.get("x", 0)) - int(b.get("x", 0))
    dz = int(a.get("z", 0)) - int(b.get("z", 0))
    return math.isqrt(dx * dx + dz * dz)


def _rot_xz(x: int, z: int, q: int) -> tuple[int, int]:
    """Quarter-turn an (x, z) µu vector — same convention as worldgraph."""
    q %= 4
    if q == 0:
        return x, z
    if q == 1:
        return -z, x
    if q == 2:
        return -x, -z
    return z, -x


def _cross(o: tuple, a: tuple, b: tuple) -> int:
    """Exact integer orientation of b around the ray o->a (XZ plane)."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(p: tuple, q: tuple, r: tuple) -> bool:
    """r (already collinear with p-q) lies within the p-q bounding box."""
    return (min(p[0], q[0]) <= r[0] <= max(p[0], q[0])
            and min(p[1], q[1]) <= r[1] <= max(p[1], q[1]))


def _segments_cross(p1: tuple, p2: tuple, p3: tuple, p4: tuple) -> bool:
    """Exact integer segment intersection (touching counts as crossing)."""
    d1 = _cross(p3, p4, p1)
    d2 = _cross(p3, p4, p2)
    d3 = _cross(p1, p2, p3)
    d4 = _cross(p1, p2, p4)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
       ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    if d1 == 0 and _on_segment(p3, p4, p1):
        return True
    if d2 == 0 and _on_segment(p3, p4, p2):
        return True
    if d3 == 0 and _on_segment(p1, p2, p3):
        return True
    if d4 == 0 and _on_segment(p1, p2, p4):
        return True
    return False


# ---------------------------------------------------------------------------
# Worldgraph access helpers (kept local so this module leans only on the
# public worldgraph surface).
# ---------------------------------------------------------------------------
def _children_of(node: dict) -> list[str]:
    out = [str(c) for c in (node.get("children") or [])]
    out.extend(str(f) for f in (node.get("features") or []))
    return out


def _edge_endpoint(ref: Any, nodes: dict) -> Optional[str]:
    """Resolve an edges[] endpoint to a node id (anchor refs return None)."""
    raw = str(ref or "").strip()
    if raw.startswith("node://"):
        nid = raw[len("node://"):]
        return nid if nid in nodes else None
    if "#" in raw:
        feat = raw.split("#", 1)[1].strip()
        return feat if feat in nodes else None
    if ":" not in raw and raw in nodes:
        return raw
    return None


# ---------------------------------------------------------------------------
# Navigation graph.
# ---------------------------------------------------------------------------
def build_nav_graph(world: dict) -> dict:
    """Build the traversal graph over a built worldgraph.

    Nav nodes: every room, every feature, every map node with structural
    children, every node named by a portal/road/adjacent edge, plus one
    synthetic node per traversable room wall opening (doors, not windows),
    id'd ``<room>::<opening id>``. Edges: structural containment (parent to
    child), explicit worldgraph edges with rel in NAV_EDGE_RELS, and each
    room to its own openings. Every edge carries an exact integer
    ``length_uu`` (``math.isqrt`` of the squared world-µu deltas).
    """
    w = worldgraph.build_world(world)
    nodes = w.get("nodes") or {}

    nav_ids: set = set()
    for nid in sorted(nodes):
        node = nodes[nid]
        kind = str(node.get("kind") or "map")
        if kind in ("room", "feature") or (kind == "map" and _children_of(node)):
            nav_ids.add(nid)
    for e in (w.get("edges") or []):
        if str(e.get("rel") or "") in NAV_EDGE_RELS:
            for side in ("from", "to"):
                nid = _edge_endpoint(e.get(side), nodes)
                if nid is not None:
                    nav_ids.add(nid)

    out_nodes: dict[str, dict] = {}
    for nid in sorted(nav_ids):
        out_nodes[nid] = {"pos_uu": dict(nodes[nid]["_world_uu"])}

    # Synthetic nav nodes for traversable openings (doors; windows pass light,
    # not people).
    opening_pairs: list[tuple[str, str]] = []
    for rid in sorted(nav_ids):
        room = nodes[rid]
        if str(room.get("kind")) != "room":
            continue
        env = (room.get("payload") or {}).get("env") or {}
        wo, rot = room["_world_uu"], int(room.get("_world_rot", 0))
        for op in geometry.wall_openings(env):
            if str(op.get("type")) == "window":
                continue
            lx = units_to_uu(op["pos"]["x"], "room")
            lz = units_to_uu(op["pos"]["z"], "room")
            rx, rz = _rot_xz(lx, lz, rot)
            oid = f"{rid}::{op['id']}"
            out_nodes[oid] = {"pos_uu": {"x": wo["x"] + rx, "y": wo["y"], "z": wo["z"] + rz}}
            opening_pairs.append((rid, oid))

    edges: list[dict] = []
    seen: set = set()

    def _add(a: str, b: str, rel: str) -> None:
        key = (a, b) if a <= b else (b, a)
        if a == b or key in seen:
            return
        seen.add(key)
        length = _dist3_uu(out_nodes[a]["pos_uu"], out_nodes[b]["pos_uu"])
        edges.append({"a": key[0], "b": key[1], "rel": rel, "length_uu": length})

    for pid in sorted(nav_ids):
        for cid in _children_of(nodes[pid]):
            if cid in out_nodes:
                _add(pid, cid, "contains")
    for e in (w.get("edges") or []):
        rel = str(e.get("rel") or "")
        if rel not in NAV_EDGE_RELS:
            continue
        a = _edge_endpoint(e.get("from"), nodes)
        b = _edge_endpoint(e.get("to"), nodes)
        if a in out_nodes and b in out_nodes:
            _add(a, b, rel)
    for rid, oid in opening_pairs:
        _add(rid, oid, "portal")

    edges.sort(key=lambda e: (e["a"], e["b"], e["rel"]))
    adj: dict[str, list] = {nid: [] for nid in out_nodes}
    for e in edges:
        adj[e["a"]].append((e["b"], e["length_uu"]))
        adj[e["b"]].append((e["a"], e["length_uu"]))
    for nid in adj:
        adj[nid].sort()
    return {"nodes": out_nodes, "edges": edges, "adj": adj}


def find_path(nav: dict, src: str, dst: str) -> Optional[dict]:
    """Deterministic integer Dijkstra over the nav graph.

    Ties break by node id (the heap orders on ``(dist, id)`` and relaxation
    only improves on strictly shorter distance), so identical inputs always
    give the identical path. Returns ``{"nodes": [...], "length_uu": int}``
    or None when no path exists.
    """
    nodes = nav.get("nodes") or {}
    if src not in nodes or dst not in nodes:
        return None
    if src == dst:
        return {"nodes": [src], "length_uu": 0}
    adj = nav.get("adj") or {}
    dist: dict[str, int] = {src: 0}
    prev: dict[str, str] = {}
    done: set = set()
    heap: list[tuple[int, str]] = [(0, src)]
    while heap:
        d, nid = heapq.heappop(heap)
        if nid in done:
            continue
        done.add(nid)
        if nid == dst:
            break
        for nb, wgt in adj.get(nid, []):
            nd = d + wgt
            if nb not in dist or nd < dist[nb]:
                dist[nb] = nd
                prev[nb] = nid
                heapq.heappush(heap, (nd, nb))
    if dst not in done:
        return None
    path = [dst]
    while path[-1] != src:
        path.append(prev[path[-1]])
    path.reverse()
    return {"nodes": path, "length_uu": dist[dst]}


def min_travel_s(length_uu: int, gait_mps: float = 1.3) -> float:
    """Minimum seconds to walk a path — DISPLAY EDGE (the module's one float).

    ``seconds = (length_uu / 1000) / gait_mps``, rounded half-up to 1 place.
    """
    if gait_mps <= 0:
        raise ValueError("gait_mps must be positive")
    return round_half_up((length_uu / 1000.0) / gait_mps, 1)


# ---------------------------------------------------------------------------
# Occupancy.
# ---------------------------------------------------------------------------
def _item_pos(item: dict) -> Optional[dict]:
    return item.get("pos") or item.get("world_uu")


def _occupancy_pairs(items_by_id: dict, radius_uu: int) -> list[tuple[str, str, int]]:
    persons: list[tuple[str, dict, dict]] = []
    for iid in sorted(items_by_id):
        it = items_by_id[iid] or {}
        if str(it.get("kind")) != "person":
            continue
        pos = _item_pos(it)
        if pos is not None:
            persons.append((iid, pos, it))
    out: list[tuple[str, str, int]] = []
    for i in range(len(persons)):
        for j in range(i + 1, len(persons)):
            ai = persons[i][2].get("attachment") or {}
            aj = persons[j][2].get("attachment") or {}
            if ai.get("target") and ai.get("target") == aj.get("target") \
                    and ai.get("type") in ("inside", "container", "enter",
                                            "driving", "passenger"):
                continue
            d = _dist_xz_uu(persons[i][1], persons[j][1])
            if d < 2 * radius_uu:
                out.append((persons[i][0], persons[j][0], d))
    return out


def _item_capacity(item: dict) -> Optional[int]:
    if item.get("capacity") is not None:
        try:
            return max(0, int(item["capacity"]))
        except (TypeError, ValueError):
            pass
    kind = str(item.get("kind") or "")
    kid = str(item.get("kind_id") or "")
    if kind == "furniture":
        return 1
    if kind == "vehicle" or kid.startswith(("vehicle.", "ground_vehicle.",
                                            "water_vehicle.",
                                            "air_vehicle.")):
        try:
            from .world_vocab import WorldTaxonomyRegistry
            reg = WorldTaxonomyRegistry.core()
            spec = reg.get_spec(kid)
            props = reg.effective(spec, "typical_properties") or {}
            return int(props.get("capacity") or 1)
        except Exception:
            return 1
    return None


def _capacity_violations(items_by_id: dict) -> list[tuple[str, int, int]]:
    out: list[tuple[str, int, int]] = []
    for iid in sorted(items_by_id):
        item = items_by_id[iid] or {}
        occupants = item.get("occupants") or []
        cap = _item_capacity(item)
        if cap is not None and len(occupants) > cap:
            out.append((iid, len(occupants), cap))
    return out


def check_occupancy(items_by_id: dict, *, radius_uu: int = PERSON_RADIUS_UU) -> list[str]:
    """Violation strings for any two person items whose bodies overlap.

    ``items_by_id`` maps item id to a resolved beat item state (accepts either
    a ``pos`` or ``world_uu`` position key). Cameras/objects/routes are
    ignored; the test is XZ distance < 2×radius.
    """
    return [
        f"persons {a!r} and {b!r} overlap: {d} uu apart < {2 * radius_uu} uu"
        for a, b, d in _occupancy_pairs(items_by_id, radius_uu)
    ]


# ---------------------------------------------------------------------------
# Line of sight (integer segment-vs-wall in the XZ plane).
# ---------------------------------------------------------------------------
def _opening_width_uu(op: dict) -> int:
    w = op.get("width")
    if w is not None:
        try:
            return max(0, units_to_uu(float(w), "room"))
        except (TypeError, ValueError):
            pass
    return DEFAULT_WINDOW_WIDTH_UU if str(op.get("type")) == "window" else DEFAULT_DOOR_WIDTH_UU


def _solid_runs(lo: int, hi: int, gaps: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Subtract sorted gap intervals from [lo, hi]; exact integer arithmetic."""
    runs: list[tuple[int, int]] = []
    cur = lo
    for g0, g1 in sorted(gaps):
        g0, g1 = max(g0, lo), min(g1, hi)
        if g1 <= cur:
            continue
        if g0 > cur:
            runs.append((cur, g0))
        cur = max(cur, g1)
    if cur < hi:
        runs.append((cur, hi))
    return runs


def _wall_segments_local(env: dict, extra_openings: Optional[list] = None) -> list:
    """A room's four grid walls as solid sub-segments in LOCAL room µu.

    Each opening (env walls' + any extra aperture ``{"side", "offset",
    "type"?, "width"?}``) punches a gap of its width, centered at
    ``offset × half-extent`` along its wall.
    """
    ext = geometry.grid_extent(env)
    hw = units_to_uu(ext["halfW"], "room")
    hd = units_to_uu(ext["halfD"], "room")
    half_m = {"north": ext["halfW"], "south": ext["halfW"],
              "east": ext["halfD"], "west": ext["halfD"]}

    gaps: dict[str, list[tuple[int, int]]] = {"north": [], "south": [], "east": [], "west": []}
    declared: list[tuple[str, dict]] = []
    for wall in (env.get("walls") or []):
        side = str(wall.get("side") or "").lower()
        for op in (wall.get("openings") or []):
            declared.append((side, op))
    for ap in (extra_openings or []):
        declared.append((str(ap.get("side") or "").lower(), ap))
    for side, op in declared:
        if side not in gaps:
            continue
        try:
            offset = float(op.get("offset", 0.0))
        except (TypeError, ValueError):
            offset = 0.0
        center = units_to_uu(offset * half_m[side], "room")
        width = _opening_width_uu(op)
        w2 = width // 2
        gaps[side].append((center - w2, center + (width - w2)))

    segs: list = []
    #        side     fixed-axis value  span    orientation
    plan = (("north", -hd, hw, "x"), ("south", hd, hw, "x"),
            ("east", hw, hd, "z"), ("west", -hw, hd, "z"))
    for side, fixed, half, axis in plan:
        for a, b in _solid_runs(-half, half, gaps[side]):
            if axis == "x":
                segs.append(((a, fixed), (b, fixed)))
            else:
                segs.append(((fixed, a), (fixed, b)))
    return segs


def _room_wall_segments_world(room: dict, extra_openings: Optional[list]) -> list:
    env = (room.get("payload") or {}).get("env") or {}
    rot = int(room.get("_world_rot", 0)) % 4
    wo = room["_world_uu"]
    out: list = []
    for (x1, z1), (x2, z2) in _wall_segments_local(env, extra_openings):
        ax, az = _rot_xz(x1, z1, rot)
        bx, bz = _rot_xz(x2, z2, rot)
        out.append(((wo["x"] + ax, wo["z"] + az), (wo["x"] + bx, wo["z"] + bz)))
    return out


def line_of_sight(world: dict, a_uu: dict, b_uu: dict, *,
                  apertures: Optional[list] = None) -> bool:
    """True when the a→b segment crosses no wall outside an opening gap.

    Walls are each room's four axis-aligned grid walls at its world position
    (90°-step rotations keep them exact); door/window openings — plus any
    extra ``apertures`` ``[{"room", "side", "offset", "width"?}]`` — are
    subtracted as gaps. The test runs in the XZ plane with exact integer
    cross products; touching a wall endpoint counts as blocked.
    """
    w = worldgraph.build_world(world)
    a = (int(a_uu.get("x", 0)), int(a_uu.get("z", 0)))
    b = (int(b_uu.get("x", 0)), int(b_uu.get("z", 0)))
    if a == b:
        return True
    ap_by_room: dict[str, list] = {}
    for ap in (apertures or []):
        ap_by_room.setdefault(str(ap.get("room") or ""), []).append(ap)
    nodes = w.get("nodes") or {}
    for nid in sorted(nodes):
        node = nodes[nid]
        if str(node.get("kind")) != "room":
            continue
        for s0, s1 in _room_wall_segments_world(node, ap_by_room.get(nid)):
            if _segments_cross(a, b, s0, s1):
                return False
    return True


def check_reach(a_uu: dict, b_uu: dict, *, reach_uu: int = REACH_UU) -> bool:
    """holds/touches: exact 3D integer distance within arm radius."""
    return _dist3_uu(a_uu, b_uu) <= reach_uu


# ---------------------------------------------------------------------------
# The composite verdict.
# ---------------------------------------------------------------------------
def _nearest_nav(nav: dict, pos: dict) -> Optional[tuple[str, int]]:
    """(nav node id, distance) closest to a world-µu point; id breaks ties."""
    best: Optional[tuple[int, str]] = None
    for nid in sorted(nav.get("nodes") or {}):
        d = _dist3_uu(pos, nav["nodes"][nid]["pos_uu"])
        if best is None or (d, nid) < best:
            best = (d, nid)
    return (best[1], best[0]) if best is not None else None


def _eval_assert(entry: Any, world: dict, items_by_id: dict) -> dict:
    parts = list(entry) if isinstance(entry, (list, tuple)) else [entry]

    def fail(detail: str) -> dict:
        return {"assert": parts, "ok": False, "detail": detail}

    if len(parts) != 3:
        return fail("assert must be [op, item_id, target]")
    op, iid, target = str(parts[0]), str(parts[1]), parts[2]
    item = items_by_id.get(iid)
    if item is None or _item_pos(item) is None:
        return fail(f"item {iid!r} is not placed in this beat")
    a = _item_pos(item)
    try:
        if isinstance(target, str) and target in items_by_id \
                and _item_pos(items_by_id[target]) is not None:
            b = _item_pos(items_by_id[target])
        else:
            b = act_instance.resolve_point(target, world)
    except ValueError as exc:
        return fail(f"target {target!r} did not resolve: {exc}")
    if op == "sees":
        ok = line_of_sight(world, a, b)
        state = "a clear line of sight" if ok else "a wall in the way"
        return {"assert": parts, "ok": ok,
                "detail": f"{iid!r} -> {target!r}: {state}"}
    if op == "at":
        d = _dist_xz_uu(a, b)
        return {"assert": parts, "ok": d <= AT_TOLERANCE_UU,
                "detail": f"{iid!r} is {d} uu from {target!r} (tolerance {AT_TOLERANCE_UU} uu)"}
    if op == "holds":
        d = _dist3_uu(a, b)
        return {"assert": parts, "ok": d <= REACH_UU,
                "detail": f"{iid!r} is {d} uu from {target!r} (reach {REACH_UU} uu)"}
    return fail(f"unknown assert op {op!r} (one of sees/at/holds)")


def verify_act(world: dict, act_doc: dict, *, gait_mps: float = 1.3,
               default_interval_s: float = 5.0) -> dict:
    """Run every feasibility check over every folded beat of an act.

    Per beat: (a) every person whose position changed must have a nav path
    between the nav nodes nearest its old and new positions, walkable within
    the beat's ``duration_s`` (else ``default_interval_s``); (b) no two
    persons may overlap; (c) each ``asserts`` entry (``sees``/``at``/
    ``holds``) is evaluated against the resolved world-µu states.

    Returns ``{"feasible", "beats": [{"id", "violations", "asserts"}],
    "violations_total"}``. Feasible means zero violations AND every assertion
    holds. Violations are ``{"kind", "beat", "item", "detail", ...}`` dicts
    (``too_fast`` also carries ``required_s``/``available_s``/``path``).
    Fully deterministic: items, pairs and nav ties are id-sorted.
    """
    w = worldgraph.build_world(world)
    nav = build_nav_graph(w)
    states = act_instance.resolve(act_doc, w)
    act = act_doc.get("act_instance") if isinstance(act_doc, dict) and "act_instance" in act_doc else act_doc
    raw_beats = (act or {}).get("beats") or []

    beats_out: list[dict] = []
    total = 0
    asserts_ok = True
    prev_items: dict[str, dict] = {}
    for bi, resolved in enumerate(states):
        beat_id = resolved["id"]
        raw = raw_beats[bi] if bi < len(raw_beats) else {}
        items_by_id = {i["id"]: i for i in resolved["items"]}
        violations: list[dict] = []

        try:
            available_s = float(raw.get("duration_s") or default_interval_s)
        except (TypeError, ValueError):
            available_s = float(default_interval_s)

        # (a) movement feasibility for every person/vehicle that moved.
        for iid in sorted(items_by_id):
            item = items_by_id[iid]
            if str(item.get("kind")) not in ("person", "vehicle"):
                continue
            if item.get("attachment") and str(item.get("kind")) == "person":
                continue
            new = item.get("world_uu")
            old = (prev_items.get(iid) or {}).get("world_uu")
            if not new or not old or new == old:
                continue
            movement = item.get("movement") or {}
            path_uu = item.get("path_uu") or []
            if path_uu:
                walk_uu = locomotion.path_length_uu(path_uu)
                path_nodes = list(movement.get("path_refs") or [])
            else:
                src = _nearest_nav(nav, old)
                dst = _nearest_nav(nav, new)
                path = find_path(nav, src[0], dst[0]) if src and dst else None
                if path is None:
                    violations.append({
                        "kind": "no_path", "beat": beat_id, "item": iid,
                        "detail": (f"{iid!r} moved but no nav path exists between "
                                   f"{src[0] if src else '?'!r} and {dst[0] if dst else '?'!r}"),
                    })
                    continue
                walk_uu = src[1] + path["length_uu"] + dst[1]
                path_nodes = list(path["nodes"])
            try:
                speed = float(movement.get("speed_mps") or (
                    gait_mps if str(item.get("kind")) == "person"
                    else locomotion.default_speed_mps(
                        str(item.get("kind")), item.get("kind_id"),
                        item.get("posture"))))
            except (TypeError, ValueError):
                speed = gait_mps
            required_s = min_travel_s(walk_uu, speed)
            if required_s > available_s:
                via = " -> ".join(str(p) for p in path_nodes)
                violations.append({
                    "kind": "too_fast", "beat": beat_id, "item": iid,
                    "required_s": required_s, "available_s": available_s,
                    "path": path_nodes,
                    "detail": (f"{iid!r} needs {required_s} s to travel {walk_uu} uu "
                               f"via {via} but the beat allows {available_s} s"),
                })
            for tv in locomotion.terrain_violations(w, item):
                violations.append({"beat": beat_id, **tv})

        # (b) occupancy.
        for a, b, d in _occupancy_pairs(items_by_id, PERSON_RADIUS_UU):
            violations.append({
                "kind": "occupancy", "beat": beat_id, "item": a,
                "detail": (f"persons {a!r} and {b!r} overlap: {d} uu apart "
                           f"< {2 * PERSON_RADIUS_UU} uu"),
            })
        for container, n, cap in _capacity_violations(items_by_id):
            violations.append({
                "kind": "capacity", "beat": beat_id, "item": container,
                "detail": (f"{container!r} has {n} occupants but capacity "
                           f"is {cap}"),
            })

        # (c) assertions.
        assert_results = [
            _eval_assert(entry, w, items_by_id) for entry in (raw.get("asserts") or [])
        ]
        if any(not r["ok"] for r in assert_results):
            asserts_ok = False

        total += len(violations)
        beats_out.append({"id": beat_id, "violations": violations,
                          "asserts": assert_results})
        prev_items = items_by_id

    return {"feasible": total == 0 and asserts_ok,
            "beats": beats_out,
            "violations_total": total}


__all__ = [
    "NAV_EDGE_RELS",
    "build_nav_graph",
    "find_path",
    "min_travel_s",
    "check_occupancy",
    "line_of_sight",
    "check_reach",
    "verify_act",
]
