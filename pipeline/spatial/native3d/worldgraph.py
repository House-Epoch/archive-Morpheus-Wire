# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""The multi-scale DAG map graph — the spine of the t2PV expansion.

A *world* is one connected graph of scope nodes spanning every scale from
galactic down to the single room. It serializes as plain dicts:

    {"world": {
        "schema": "t2pv/1",
        "root": "<node id>",
        "nodes": { "<id>": <node>, ... },   # id -> node dict
        "edges": [ <link>, ... ]            # cross-node / cross-scale links
    }}

Each node carries a *local frame* (``origin_uu`` in its parent's µu + a 90°-step
``rot_quarter``) and one of three kinds:

  * ``map``     — a region at some scale (footprint + features + child scopes),
  * ``room``    — the LEAF: ``payload`` is the existing ``{env,entities,camera}``
                  scene verbatim, solved/rendered by the unchanged engine, and
  * ``feature`` — a named point/area inside a map node (a landmark/zone/segment).

This module computes each node's exact integer world origin (a deterministic
parent cascade), validates a world, and resolves references. The reference
grammar generalizes the engine's existing anchor grammar without colliding with
it:

  * ``node://<id>``        — a node's world origin
  * ``<id>#<feature>``     — a feature node's world origin
  * ``<id>``               — a node by id
  * ``base:side:frac``     — DELEGATED unchanged to ``geometry.resolve_anchor``
                             against a room node's local registry, then lifted to
                             world µu. (The leaf grammar is reused, not reforked.)

Pure module: no I/O, no randomness, no clock. Every output-affecting traversal is
``sorted()`` so serialization is stable and the same world always normalizes to
byte-identical caches.
"""

from __future__ import annotations

import copy
from typing import Any, Optional

from . import geometry
from .scales import MUU_PER_WORLD_UNIT, units_to_uu
from .vocab import EDGE_REL_VOCAB, FOOTPRINT_SHAPES, NODE_KINDS, SCALE_INDEX, SCALE_LADDER

Vec3I = dict[str, int]  # {"x": int, "y": int, "z": int} in world µu

SCHEMA_TAG = "t2pv/1"


# ---------------------------------------------------------------------------
# Small helpers.
# ---------------------------------------------------------------------------
def _unwrap(d: dict[str, Any]) -> dict[str, Any]:
    """Accept ``{"world": {...}}`` or a bare world dict; return the inner world."""
    if not isinstance(d, dict):
        raise ValueError("world must be a dict")
    if "world" in d and isinstance(d["world"], dict):
        return d["world"]
    return d


def wrap(world: dict[str, Any]) -> dict[str, Any]:
    """Wrap an inner world dict back into the ``{"world": {...}}`` wire shape."""
    return {"world": world}


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _origin_of(node: dict[str, Any]) -> tuple[int, int, int]:
    fr = node.get("frame") or {}
    o = fr.get("origin_uu") or {}
    return _int(o.get("x")), _int(o.get("y")), _int(o.get("z"))


def _rot_of(node: dict[str, Any]) -> int:
    fr = node.get("frame") or {}
    return _int(fr.get("rot_quarter")) % 4


def _rotate_quarter(vec: tuple[int, int, int], q: int) -> tuple[int, int, int]:
    """Rotate an (x, y, z) µu vector by ``q`` * 90° about +y (exact integers).

    XZ convention (+x = east, +z = south): q=1 maps +x→+z (east→south),
    +z→-x (south→west). y is unchanged. Restricting to 90° steps keeps the world
    transform free of any ``sin``/``cos`` float drift.
    """
    x, y, z = vec
    q %= 4
    if q == 0:
        return x, y, z
    if q == 1:
        return -z, y, x
    if q == 2:
        return -x, y, -z
    return z, y, -x  # q == 3


def _node_ids(world: dict[str, Any]) -> list[str]:
    return sorted((world.get("nodes") or {}).keys())


def _structural_children(node: dict[str, Any]) -> list[str]:
    """Child ids that inherit this node's frame: scope children + features."""
    out: list[str] = []
    out.extend(str(c) for c in (node.get("children") or []))
    out.extend(str(f) for f in (node.get("features") or []))
    return out


def _child_parent_map(world: dict[str, Any]) -> dict[str, str]:
    """child id -> structural parent id (last writer wins; dups flagged in validate)."""
    nodes = world.get("nodes") or {}
    parent: dict[str, str] = {}
    for nid in sorted(nodes.keys()):
        for cid in _structural_children(nodes[nid]):
            parent[cid] = nid
    return parent


# ---------------------------------------------------------------------------
# Topological order (parent before child), deterministic.
# ---------------------------------------------------------------------------
def topo_order(world: dict[str, Any]) -> list[str]:
    """Parent-before-child order; ties and cycle remnants broken by id sort."""
    world = _unwrap(world)
    nodes = world.get("nodes") or {}
    indeg: dict[str, int] = {nid: 0 for nid in nodes}
    children: dict[str, list[str]] = {nid: [] for nid in nodes}
    for nid in sorted(nodes.keys()):
        for cid in _structural_children(nodes[nid]):
            if cid in nodes:
                indeg[cid] += 1
                children[nid].append(cid)
    ready = sorted(nid for nid, d in indeg.items() if d == 0)
    order: list[str] = []
    seen: set[str] = set()
    while ready:
        nid = ready.pop(0)
        if nid in seen:
            continue
        seen.add(nid)
        order.append(nid)
        newly: list[str] = []
        for cid in children.get(nid, []):
            indeg[cid] -= 1
            if indeg[cid] == 0:
                newly.append(cid)
        if newly:
            ready = sorted(set(ready) | set(newly))
    # Any leftover nodes participate in a cycle — append deterministically so
    # callers never hang; validate_world surfaces the cycle.
    for nid in sorted(nodes.keys()):
        if nid not in seen:
            order.append(nid)
    return order


# ---------------------------------------------------------------------------
# World-origin cascade (exact integer µu) + normalization.
# ---------------------------------------------------------------------------
def _compute_world(world: dict[str, Any]) -> dict[str, Any]:
    """Stamp every node with ``_world_uu``, ``_world_rot`` and ``_scale_index``.

    Mutates ``world`` in place and returns it. A node whose structural parent is
    absent (an orphan or the root) is anchored at its own frame origin.
    """
    nodes = world.get("nodes") or {}
    parent = _child_parent_map(world)
    for nid in topo_order(world):
        node = nodes[nid]
        ox, oy, oz = _origin_of(node)
        rq = _rot_of(node)
        pid = parent.get(nid)
        if pid is None or pid not in nodes or "_world_uu" not in nodes[pid]:
            node["_world_uu"] = {"x": ox, "y": oy, "z": oz}
            node["_world_rot"] = rq
        else:
            p = nodes[pid]
            pw, prot = p["_world_uu"], p["_world_rot"]
            rx, ry, rz = _rotate_quarter((ox, oy, oz), prot)
            node["_world_uu"] = {"x": pw["x"] + rx, "y": pw["y"] + ry, "z": pw["z"] + rz}
            node["_world_rot"] = (prot + rq) % 4
        node["_scale_index"] = SCALE_INDEX.get(str(node.get("scale")), -1)
    return world


def build_world(d: dict[str, Any]) -> dict[str, Any]:
    """Normalize a world: deep-copy, fill ids, compute world-µu caches. Pure.

    Returns the inner world dict (with ``_world_uu``/``_world_rot``/``_scale_index``
    on every node). Does not raise on soft problems — use :func:`validate_world`
    for those — but is robust to cycles and missing parents.
    """
    world = copy.deepcopy(_unwrap(d))
    world.setdefault("schema", SCHEMA_TAG)
    nodes = world.get("nodes")
    if not isinstance(nodes, dict):
        raise ValueError("world.nodes must be an object mapping id -> node")
    # Make each node's own id authoritative from its key.
    for nid in list(nodes.keys()):
        node = nodes[nid]
        if isinstance(node, dict):
            node.setdefault("id", nid)
    # Loading a world is also the default taxonomy normalization point.
    # `kind_id` remains optional in the wire contract; this stamps only the
    # deep-copied normalized world and leaves the caller's source untouched.
    try:
        stamp_kind_ids(world)
    except Exception:
        pass
    return _compute_world(world)


def world_origin_uu(world: dict[str, Any], node_id: str) -> Vec3I:
    """Exact integer world origin (µu) of a node. Normalizes on demand."""
    inner = _unwrap(world)
    nodes = inner.get("nodes") or {}
    if node_id not in nodes:
        raise ValueError(f"no such node: {node_id!r}")
    if "_world_uu" not in nodes[node_id]:
        inner = build_world(inner)
        nodes = inner["nodes"]
    return dict(nodes[node_id]["_world_uu"])


# ---------------------------------------------------------------------------
# Reference resolution.
# ---------------------------------------------------------------------------
def _node_result(world: dict[str, Any], nid: str) -> dict[str, Any]:
    node = world["nodes"][nid]
    if "_world_uu" not in node:
        world = build_world(world)
        node = world["nodes"][nid]
    out = {
        "world_uu": dict(node["_world_uu"]),
        "scale": str(node.get("scale") or ""),
        "kind": str(node.get("kind") or "map"),
        "id": nid,
    }
    if node.get("kind_id"):
        out["kind_id"] = str(node["kind_id"])
    return out


def resolve_ref(ref: Any, world: dict[str, Any], here: Optional[str] = None) -> dict[str, Any]:
    """Resolve a reference to ``{world_uu, scale, kind, id}``.

    Grammar (checked in order):
      * ``node://<id>``    — that node's world origin
      * ``<id>#<feature>`` — a feature node's world origin
      * contains ``:``     — the leaf anchor grammar ``base:side:frac``, delegated
                             to :func:`geometry.resolve_anchor` against room ``here``
      * ``<id>``           — a node by id (if it exists)
      * otherwise          — the anchor grammar against room ``here``
    """
    inner = _unwrap(world)
    if not (inner.get("nodes") or {}):
        raise ValueError("empty world")
    if "_world_uu" not in next(iter(inner["nodes"].values()), {}):
        inner = build_world(inner)
    nodes = inner["nodes"]
    raw = str(ref or "").strip()
    if not raw:
        raise ValueError("empty reference")

    if raw.startswith("node://"):
        nid = raw[len("node://"):]
        if nid not in nodes:
            raise ValueError(f"node:// reference to unknown node: {nid!r}")
        return _node_result(inner, nid)

    if "#" in raw:
        base, feat = raw.split("#", 1)
        feat = feat.strip()
        if feat not in nodes:
            raise ValueError(f"feature reference to unknown node: {feat!r}")
        base = base.strip()
        if base and base in nodes and feat not in set(_structural_children(nodes[base])):
            # Not fatal — resolve anyway — but it is worth knowing the link is loose.
            pass
        return _node_result(inner, feat)

    if ":" not in raw and raw in nodes:
        return _node_result(inner, raw)

    # Anchor grammar against a room node's local registry (leaf reuse).
    return _resolve_anchor_in_room(raw, inner, here)


def _anchor_base(raw: str) -> str:
    """The structure/entity id at the head of an anchor ref (``base:side:frac``)."""
    return str(raw or "").split(":", 1)[0].strip()


def _locate_room_for_anchor(raw: str, nodes: dict[str, Any]) -> Optional[str]:
    """Find the room node whose env owns ``raw``'s base structure/entity.

    Structure ids are globally unique in a WORLDLOOM construct, so an anchor ref
    to a room-scoped structure identifies its room unambiguously even when the
    caller did not thread ``here``. Returns the single owning room id, or None if
    zero or (defensively) more than one room claims it.
    """
    base = _anchor_base(raw)
    if not base:
        return None
    hits: list[str] = []
    for nid in sorted(nodes):
        env = (nodes[nid].get("payload") or {}).get("env") or {}
        ids = {str(s.get("id")) for s in (env.get("structures") or [])}
        ids |= {str(e.get("id")) for e in (env.get("entities") or [])}
        if base in ids:
            hits.append(nid)
    return hits[0] if len(hits) == 1 else None


def _resolve_anchor_in_room(raw: str, world: dict[str, Any], here: Optional[str]) -> dict[str, Any]:
    nodes = world["nodes"]
    if not here or here not in nodes:
        here = _locate_room_for_anchor(raw, nodes)   # infer the frame if omitted
    if not here or here not in nodes:
        raise ValueError(
            f"reference {raw!r} needs a room context: pass here=<room node id>"
        )
    room = nodes[here]
    payload = room.get("payload") or {}
    env = payload.get("env") or {}
    ents = payload.get("entities") or []
    reg = geometry.build_anchor_registry(env, ents)
    reg.extent = geometry.grid_extent(env)
    local = geometry.resolve_anchor(raw, reg, {"x": 0.0, "z": 0.0})  # room world-units
    lx_uu = units_to_uu(local["x"], "room")
    lz_uu = units_to_uu(local["z"], "room")
    rot = room.get("_world_rot", 0)
    rx, ry, rz = _rotate_quarter((lx_uu, 0, lz_uu), rot)
    wo = room["_world_uu"]
    return {
        "world_uu": {"x": wo["x"] + rx, "y": wo["y"] + ry, "z": wo["z"] + rz},
        "scale": "room",
        "kind": "anchor",
        "id": raw,
    }


# ---------------------------------------------------------------------------
# Dependency index (for REP, Phase 5) — built here so the graph owns it.
# ---------------------------------------------------------------------------
def _ref_node_id(ref: Any, nodes: dict[str, Any]) -> Optional[str]:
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


def build_dep_index(world: dict[str, Any]) -> dict[str, set]:
    """``node_id -> set(dependent node ids)``.

    B depends on A if (a) A is B's structural parent, or (b) B's link edge
    references A. Recomputing A means recomputing its dependents — the basis of
    the Ripple Effect Protocol.
    """
    inner = _unwrap(world)
    nodes = inner.get("nodes") or {}
    dep: dict[str, set] = {nid: set() for nid in nodes}
    for nid in sorted(nodes.keys()):
        for cid in _structural_children(nodes[nid]):
            if cid in nodes:
                dep[nid].add(cid)
    for e in (inner.get("edges") or []):
        src = str(e.get("from") or "")
        to_id = _ref_node_id(e.get("to"), nodes)
        if to_id and src in nodes:
            dep[to_id].add(src)
    return dep


# ---------------------------------------------------------------------------
# Validation.
# ---------------------------------------------------------------------------
def validate_world(d: dict[str, Any]) -> list[str]:
    """Return human-readable problems (empty == valid). Same style as Scene.validate."""
    problems: list[str] = []
    try:
        inner = _unwrap(d)
    except ValueError as exc:
        return [str(exc)]
    nodes = inner.get("nodes")
    if not isinstance(nodes, dict) or not nodes:
        return ["world.nodes must be a non-empty object mapping id -> node"]

    root = inner.get("root")
    if not root:
        problems.append("world.root is required")
    elif root not in nodes:
        problems.append(f"world.root {root!r} is not in nodes")

    parent = _child_parent_map(inner)
    # Detect a child claimed by more than one parent.
    seen_child: dict[str, str] = {}
    for nid in sorted(nodes.keys()):
        for cid in _structural_children(nodes[nid]):
            if cid in seen_child and seen_child[cid] != nid:
                problems.append(
                    f"node {cid!r} is a structural child of both {seen_child[cid]!r} and {nid!r}"
                )
            seen_child[cid] = nid

    for nid in sorted(nodes.keys()):
        node = nodes[nid]
        if not isinstance(node, dict):
            problems.append(f"node {nid!r} must be an object")
            continue
        if node.get("id") not in (None, nid):
            problems.append(f"node key {nid!r} != node.id {node.get('id')!r}")
        scale = str(node.get("scale") or "")
        if scale not in SCALE_INDEX:
            problems.append(f"node {nid!r}: unknown scale {scale!r} (expected one of {SCALE_LADDER})")
        kind = str(node.get("kind") or "map")
        if kind not in NODE_KINDS:
            problems.append(f"node {nid!r}: unknown kind {kind!r} (expected one of {NODE_KINDS})")
        # Frame integers.
        fr = node.get("frame") or {}
        o = fr.get("origin_uu") or {}
        for ax in ("x", "y", "z"):
            if ax in o and not isinstance(o[ax], int):
                problems.append(f"node {nid!r}: frame.origin_uu.{ax} must be an integer µu value")
        if "rot_quarter" in fr and fr["rot_quarter"] not in (0, 1, 2, 3):
            problems.append(f"node {nid!r}: frame.rot_quarter must be 0, 1, 2 or 3")
        # Footprint.
        fp = node.get("footprint")
        if fp is not None:
            if str(fp.get("shape") or "") not in FOOTPRINT_SHAPES:
                problems.append(f"node {nid!r}: footprint.shape must be one of {FOOTPRINT_SHAPES}")
        # Room payload.
        if kind == "room" and not (node.get("payload") or {}).get("env"):
            problems.append(f"room node {nid!r} requires a payload with an 'env'")
        if kind != "room" and node.get("payload"):
            problems.append(f"node {nid!r}: only kind=='room' nodes may carry a payload")
        # Dangling structural children.
        for cid in _structural_children(node):
            if cid not in nodes:
                problems.append(f"node {nid!r} references missing child/feature {cid!r}")
        # Child scope must be strictly finer; a feature must be same-or-finer.
        if scale in SCALE_INDEX:
            for cid in (node.get("children") or []):
                if cid in nodes and str(nodes[cid].get("scale")) in SCALE_INDEX:
                    if SCALE_INDEX[str(nodes[cid].get("scale"))] <= SCALE_INDEX[scale]:
                        problems.append(
                            f"child {cid!r} (scale {nodes[cid].get('scale')!r}) must be finer "
                            f"than parent {nid!r} (scale {scale!r})"
                        )
            for fid in (node.get("features") or []):
                if fid in nodes and str(nodes[fid].get("kind")) != "feature":
                    problems.append(f"features[] of {nid!r} must list kind=='feature' nodes; {fid!r} is not")

    # Edges.
    for i, e in enumerate(inner.get("edges") or []):
        if not isinstance(e, dict):
            problems.append(f"edge[{i}] must be an object")
            continue
        rel = str(e.get("rel") or "ref")
        if rel not in EDGE_REL_VOCAB:
            problems.append(f"edge[{i}]: rel {rel!r} must be one of {EDGE_REL_VOCAB}")
        for side in ("from", "to"):
            if _ref_node_id(e.get(side), nodes) is None and ":" not in str(e.get(side) or ""):
                problems.append(f"edge[{i}].{side} {e.get(side)!r} does not resolve to a node")

    # Cycle check: a node reachable from itself via children/features. Stranded
    # nodes (not reachable from root) are allowed — a world may carry detached
    # sub-trees — so we detect cycles directly rather than via reachability.
    for nid in sorted(nodes.keys()):
        if _has_cycle_from(inner, nid):
            problems.append(f"structural cycle detected involving node {nid!r}")
            break
    return problems


# ---------------------------------------------------------------------------
# World-vocab integration (optional kind_id). Structural `kind` (map/room/
# feature) is untouched; `kind_id` is the ELEMENT type from world_vocab
# (building.tea_house, utility.well, ...). Everything here is additive and
# soft: absent kind_id is fully legal, violations are repairable dicts, and
# validate_world's error contract is unchanged.
# ---------------------------------------------------------------------------

# Which vocab categories a node may resolve into, by what the node IS —
# a map node at floorplan scale is a building, a feature is street-level
# furniture/geography. Tried in order; first non-custom hit wins, so a
# block named "lantern" can never land on prop.lamp.
_MAP_SCALE_CATS: dict[str, tuple[str, ...]] = {
    "galactic": ("biome_region",), "solar_system": ("biome_region",),
    "global": ("biome_region", "landform"),
    "continental": ("biome_region", "landform"),
    "country": ("biome_region", "landform", "settlement"),
    "regional": ("biome_region", "landform", "settlement"),
    "city": ("settlement",),
    "provenance": ("settlement", "greenspace", "building", "fortification"),
    "floorplan": ("building", "fortification", "greenspace"),
    "building_level": ("interior_space",),
    "room": ("interior_space",),
}
_FEATURE_CATS: tuple[str, ...] = (
    "utility", "waterway", "waterbody", "greenspace", "path", "boundary",
    "planting", "vegetation", "vehicle", "furniture", "prop", "landform")
_STRUCTURE_CATS: tuple[str, ...] = (
    "furniture", "vehicle", "prop", "planting", "utility")


def _resolve_first(reg, texts: list, cats: tuple) -> Optional[str]:
    """First non-custom resolution of any candidate text in any allowed
    category (candidate order outranks category order)."""
    for t in texts:
        if not t:
            continue
        for cat in cats:
            hit = reg.resolve(str(t), category=cat)
            if hit["method"] != "custom":
                return str(hit["id"])
    return None


def _id_texts(nid: str) -> list[str]:
    """Candidate phrases hidden in a node id: 'bld_teahouse' -> ['teahouse',
    'bld teahouse']. The prefix-stripped form goes first — it is the name."""
    parts = str(nid).split("_")
    out = []
    if len(parts) > 1:
        out.append(" ".join(parts[1:]))
    out.append(" ".join(parts))
    return out


def stamp_kind_ids(d: dict[str, Any], *, registry=None,
                   overwrite: bool = False) -> dict[str, Any]:
    """Stamp an optional ``kind_id`` on every node (and on room-payload
    structures/entities) by resolving desc/label/name/id text against the
    world vocab. Mutates ``d``; returns ``{"stamped": {id: kind_id},
    "unresolved": [ids]}``. Deterministic, no LLM: a node that doesn't
    resolve is left un-stamped (honest), never guessed."""
    from .world_vocab import WorldTaxonomyRegistry
    reg = registry or WorldTaxonomyRegistry.core()
    inner = _unwrap(d)
    nodes = inner.get("nodes") or {}
    stamped: dict[str, str] = {}
    unresolved: list[str] = []

    for nid in sorted(nodes):
        node = nodes[nid]
        if not isinstance(node, dict):
            continue
        kind = str(node.get("kind") or "map")
        if node.get("kind_id") and not overwrite:
            stamped[nid] = str(node["kind_id"])
        else:
            texts = [node.get("desc"), node.get("label"),
                     node.get("name")] + _id_texts(nid)
            if kind == "feature":
                cats = _FEATURE_CATS
            elif kind == "room":
                cats = ("interior_space",)
            else:
                cats = _MAP_SCALE_CATS.get(str(node.get("scale") or ""), ())
            kid = _resolve_first(reg, texts, cats)
            if kid is None and kind == "room":
                kid = "interior_space.room"      # a room node IS a room
            if kid is not None:
                node["kind_id"] = kid
                stamped[nid] = kid
            else:
                unresolved.append(nid)

        # Room payloads: structures are props/plantings/utilities; entities
        # (cast) are characters unless their text says finer.
        env = (node.get("payload") or {}).get("env") or {}
        for st in (env.get("structures") or []):
            if st.get("kind_id") and not overwrite:
                continue
            kid = _resolve_first(
                reg,
                [st.get("kind"), st.get("desc"), st.get("label"),
                 st.get("name"), st.get("preset")] + _id_texts(
                     str(st.get("id") or "")),
                _STRUCTURE_CATS)
            if kid is not None:
                st["kind_id"] = kid
                stamped[f"{nid}#{st.get('id')}"] = kid
        for e in ((node.get("payload") or {}).get("entities") or []):
            if e.get("kind_id") and not overwrite:
                continue
            kid = _resolve_first(reg, [e.get("desc"), e.get("name")],
                                 ("character",)) or "character.human"
            e["kind_id"] = kid
            stamped[f"{nid}#{e.get('id')}"] = kid
    return {"stamped": stamped, "unresolved": unresolved}


def kind_violations(d: dict[str, Any], *, registry=None) -> list[dict[str, Any]]:
    """Soft world-vocab check over stamped nodes: unknown kind_ids and
    parent/child element-containment mismatches, every violation
    ``repairable: True``. Deliberately SEPARATE from validate_world —
    vocab issues never fail a world."""
    from .world_vocab import WorldTaxonomyRegistry
    reg = registry or WorldTaxonomyRegistry.core()
    inner = _unwrap(d)
    nodes = inner.get("nodes") or {}
    parent = _child_parent_map(inner)
    elements = []
    for nid in sorted(nodes):
        kid = (nodes[nid] or {}).get("kind_id")
        if not kid:
            continue
        el: dict[str, Any] = {"id": nid, "type": str(kid)}
        # containment is judged against the NEAREST TYPED ancestor — an
        # un-stamped structural rung (a floor between building and room)
        # must not blind the check
        pid, hops = parent.get(nid), 0
        while pid is not None and hops < 32:
            pkid = (nodes.get(pid) or {}).get("kind_id")
            if pkid:
                el["parent_type"] = str(pkid)
                break
            pid, hops = parent.get(pid), hops + 1
        elements.append(el)
    return reg.validate_world_elements(elements)


def _has_cycle_from(world: dict[str, Any], start: str) -> bool:
    nodes = world.get("nodes") or {}
    stack = [(start, frozenset([start]))]
    while stack:
        nid, path = stack.pop()
        for cid in _structural_children(nodes.get(nid, {})):
            if cid not in nodes:
                continue
            if cid in path:
                return True
            stack.append((cid, path | {cid}))
    return False


__all__ = [
    "Vec3I",
    "SCHEMA_TAG",
    "wrap",
    "build_world",
    "validate_world",
    "world_origin_uu",
    "resolve_ref",
    "topo_order",
    "build_dep_index",
    "stamp_kind_ids",
    "kind_violations",
]
