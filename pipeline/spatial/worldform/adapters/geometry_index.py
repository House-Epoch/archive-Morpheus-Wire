"""Build compact geometry_index + mesh_index from a compiled construct.

Symbols resolve to geometry nodes and/or mesh kinds. This module only indexes
pointers — never expands vertex buffers or full node payloads.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional


def _node_ref(node_id: str) -> str:
    nid = str(node_id or "").strip()
    if not nid:
        return ""
    if nid.startswith("node://"):
        return nid
    return f"node://{nid}"


def _anchor_ref(node_id: str, anchor: str) -> str:
    base = _node_ref(node_id)
    a = str(anchor or "").strip()
    if not base or not a:
        return base
    return f"{base}#{a}"


def _kind_of(node: Mapping[str, Any]) -> str:
    return str(node.get("kind") or node.get("type") or "").strip().lower()


def _payload(node: Mapping[str, Any]) -> dict[str, Any]:
    p = node.get("payload")
    return dict(p) if isinstance(p, Mapping) else {}


def build_geometry_index(construct: Mapping[str, Any] | None) -> dict[str, Any]:
    """Walk construct world nodes → root/leaf/buildings/rooms/anchors."""
    world = _unwrap_world(construct)
    nodes = world.get("nodes") if isinstance(world.get("nodes"), Mapping) else {}
    root = str(world.get("root") or "").strip()
    meta = world.get("meta") if isinstance(world.get("meta"), Mapping) else {}
    leaf = str(meta.get("detail_leaf_id") or "").strip()

    buildings: list[str] = []
    rooms: list[str] = []
    anchors: dict[str, str] = {}

    for nid, node in nodes.items():
        if not isinstance(node, Mapping):
            continue
        kind = _kind_of(node)
        ref = _node_ref(str(nid))
        if kind in {"building", "building_mass", "bld"} or str(nid).startswith("bld_"):
            buildings.append(ref)
        if kind == "room" or str(nid).startswith("room_"):
            rooms.append(ref)
            # structure / furniture anchors inside room payload
            payload = _payload(node)
            env = payload.get("env") if isinstance(payload.get("env"), Mapping) else {}
            for st in env.get("structures") or []:
                if not isinstance(st, Mapping):
                    continue
                sid = str(st.get("id") or "").strip()
                if sid:
                    anchors[sid] = _anchor_ref(str(nid), sid)
            # bare room id as fiducial
            short = str(nid).split("/")[-1]
            if short:
                anchors.setdefault(short, ref)

    if not leaf:
        # first room under root, else root
        for r in rooms:
            leaf = r.replace("node://", "")
            break
        if not leaf:
            leaf = root

    return {
        "root": _node_ref(root),
        "leaf": _node_ref(leaf),
        "buildings": buildings,
        "rooms": rooms,
        "anchors": anchors,
    }


def build_mesh_index(construct: Mapping[str, Any] | None) -> dict[str, Any]:
    """Index static / dynamic / mass mesh pointers from construct nodes."""
    world = _unwrap_world(construct)
    nodes = world.get("nodes") if isinstance(world.get("nodes"), Mapping) else {}
    statics: list[dict[str, str]] = []
    dynamics: list[dict[str, str]] = []
    masses: list[dict[str, str]] = []

    for nid, node in nodes.items():
        if not isinstance(node, Mapping):
            continue
        kind = _kind_of(node)
        ref = _node_ref(str(nid))
        payload = _payload(node)

        if kind in {"building", "building_mass"} or str(nid).startswith("bld_"):
            masses.append(
                {
                    "id": str(nid),
                    "mesh_kind": "building_mass",
                    "shape": "box",
                    "node": ref,
                }
            )

        if kind == "room":
            env = payload.get("env") if isinstance(payload.get("env"), Mapping) else {}
            for st in env.get("structures") or []:
                if not isinstance(st, Mapping):
                    continue
                sid = str(st.get("id") or "").strip() or f"st_{len(statics)}"
                shape = str(st.get("shape") or st.get("kind") or "box").strip()
                mesh_kind = str(st.get("kind") or st.get("type") or shape).strip()
                statics.append(
                    {
                        "id": sid,
                        "mesh_kind": mesh_kind,
                        "shape": shape,
                        "at": _anchor_ref(str(nid), sid),
                        "node": ref,
                    }
                )
            for ent in env.get("entities") or payload.get("entities") or []:
                if not isinstance(ent, Mapping):
                    continue
                eid = str(ent.get("id") or "").strip()
                if not eid:
                    continue
                if str(ent.get("kind") or "").lower() in {"cast", "actor", "person", "mannequin"} or eid.startswith(
                    ("cast_", "actor_")
                ):
                    dynamics.append(
                        {
                            "id": eid,
                            "mesh_kind": "mannequin",
                            "posture": str(ent.get("posture") or "standing"),
                            "at": ref,
                            "node": ref,
                        }
                    )

        # top-level actor nodes
        if kind in {"actor", "cast", "person", "mannequin"}:
            dynamics.append(
                {
                    "id": str(nid),
                    "mesh_kind": "mannequin",
                    "posture": str(payload.get("posture") or "standing"),
                    "node": ref,
                }
            )

    return {"statics": statics, "dynamics": dynamics, "masses": masses}


def build_symbol_bindings(
    plan: Mapping[str, Any] | None,
    *,
    geometry: Optional[Mapping[str, Any]] = None,
    meshes: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Map plan invocations to geometry and/or mesh ids they point to."""
    if not isinstance(plan, Mapping):
        return []
    geo = geometry or {}
    mesh = meshes or {}
    static_ids = [str(s.get("id")) for s in (mesh.get("statics") or []) if isinstance(s, Mapping)]
    dynamic_ids = [str(d.get("id")) for d in (mesh.get("dynamics") or []) if isinstance(d, Mapping)]
    mass_ids = [str(m.get("id")) for m in (mesh.get("masses") or []) if isinstance(m, Mapping)]
    anchors = geo.get("anchors") if isinstance(geo.get("anchors"), Mapping) else {}
    buildings = list(geo.get("buildings") or [])
    rooms = list(geo.get("rooms") or [])
    leaf = str(geo.get("leaf") or "")
    root = str(geo.get("root") or "")

    bindings: list[dict[str, Any]] = []

    def _add(symbol: str, family: str, geometry_ids: list[str], mesh_ids: list[str]) -> None:
        if not symbol:
            return
        bindings.append(
            {
                "symbol": symbol,
                "family": family,
                "geometry": [g for g in geometry_ids if g],
                "meshes": [m for m in mesh_ids if m],
            }
        )

    root_inv = plan.get("root") if isinstance(plan.get("root"), Mapping) else {}
    if root_inv:
        preset = str(root_inv.get("preset_id") or root_inv.get("id") or "")
        family = str(root_inv.get("family") or "scene")
        sym = f"@{preset}" if preset and not preset.startswith("@") else preset
        # scene plates → geometry graph; masses when buildings present
        g_ids = [root, leaf] + rooms[:4]
        m_ids = list(mass_ids[:8])
        _add(sym or "@", "scene", g_ids, m_ids)

    for inv in plan.get("statics") or []:
        if not isinstance(inv, Mapping):
            continue
        preset = str(inv.get("preset_id") or inv.get("id") or "")
        iid = str(inv.get("id") or preset)
        sym = f"+{preset}" if preset and not preset.startswith("+") else preset
        at = ""
        placement = inv.get("placement") if isinstance(inv.get("placement"), Mapping) else {}
        ref = str(placement.get("ref") or "")
        if ref and ref in anchors:
            at = str(anchors[ref])
        elif leaf:
            at = leaf
        matched = [s for s in static_ids if s == iid or s == preset]
        if not matched and static_ids:
            matched = [static_ids[min(len(bindings), len(static_ids) - 1)]]
        _add(sym or f"+{iid}", "static", [at] if at else [], matched)

    for inv in plan.get("actors") or []:
        if not isinstance(inv, Mapping):
            continue
        preset = str(inv.get("preset_id") or "person")
        iid = str(inv.get("id") or "")
        sym = f"&{iid or preset}"
        placement = inv.get("placement") if isinstance(inv.get("placement"), Mapping) else {}
        ref = str(placement.get("ref") or "")
        at = str(anchors.get(ref) or leaf or "")
        matched = [d for d in dynamic_ids if d == iid]
        if not matched and iid:
            matched = [iid]
        _add(sym, "actor", [at] if at else [], matched)

    cam = plan.get("camera") if isinstance(plan.get("camera"), Mapping) else None
    if cam:
        preset = str(cam.get("preset_id") or cam.get("id") or "f")
        target = str(cam.get("target") or "")
        sym = f"^{preset}"
        if target:
            sym = f"^{preset}>{target}"
        _add(sym, "camera", [leaf] if leaf else [], [])

    # buildings as geometry + mass mesh when present without explicit plan statics
    if buildings and not any(b.get("family") == "scene" for b in bindings):
        _add("@buildings", "scene", buildings, mass_ids)

    return bindings


def index_construct(
    construct: Mapping[str, Any] | None,
    plan: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return geometry_index, mesh_index, and symbol_bindings for a construct."""
    geo = build_geometry_index(construct)
    meshes = build_mesh_index(construct)
    bindings = build_symbol_bindings(plan, geometry=geo, meshes=meshes) if plan else []
    return {
        "geometry_index": geo,
        "mesh_index": meshes,
        "symbol_bindings": bindings,
    }


def _unwrap_world(construct: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(construct, Mapping):
        return {}
    if isinstance(construct.get("world"), Mapping) and "nodes" in construct["world"]:
        return dict(construct["world"])
    if "nodes" in construct:
        return dict(construct)
    # compile_text style: { "construct": { "world": ... } }
    inner = construct.get("construct")
    if isinstance(inner, Mapping):
        if isinstance(inner.get("world"), Mapping):
            return dict(inner["world"])
        if "nodes" in inner:
            return dict(inner)
    return {}


__all__ = [
    "build_geometry_index",
    "build_mesh_index",
    "build_symbol_bindings",
    "index_construct",
]
