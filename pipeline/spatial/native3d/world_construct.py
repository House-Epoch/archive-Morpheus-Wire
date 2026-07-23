# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""world_construct — the static, locked map an act instance is played on.

Naming the concept the pipeline already builds: a **world construct** is the
process + output of grounding a map and its locations as one deterministic
:mod:`worldgraph` DAG — walls, structures, terrain, roads, levels, features —
everything *locked in place* at exact integer µu. It is authored once (by the
mapcog orchestrator / worldview, or by hand) and thereafter treated as immutable
scenery that other layers build ON TOP of.

The connective tissue between a construct and an :mod:`act_instance` overlay is
the **catalog**: every locked item carries a stable ``id`` + human ``name`` +
world position, so an agent can see exactly what it may anchor dynamic items to
("put the cart one metre south-east of ``feat_well``", "stand Ann on
``tea_table``"). ``catalog()`` is that addressable index.

This module is a thin, pure surface over :mod:`worldgraph`; it adds no new
coordinate math. Rendering a construct is :func:`engine.render_world3d` /
``render_map``; acting on one is :mod:`act_instance` + ``engine.render_act``.
"""

from __future__ import annotations

from typing import Any, Optional

from . import scales, worldgraph

M_PER_UU = 1.0 / 1000.0


def build(world: dict[str, Any]) -> dict[str, Any]:
    """Normalize a construct: compute every node's exact world µu. Deterministic."""
    return worldgraph.build_world(worldgraph._unwrap(world))


def validate(world: dict[str, Any]) -> list[str]:
    """Structural problems with the construct (empty == a sound, locked map)."""
    return worldgraph.validate_world(world)


def _uu_m(uu: dict[str, int]) -> dict[str, float]:
    return {"x": round(uu["x"] * M_PER_UU, 3),
            "y": round(uu["y"] * M_PER_UU, 3),
            "z": round(uu["z"] * M_PER_UU, 3)}


def catalog(world: dict[str, Any]) -> dict[str, Any]:
    """Every addressable locked item an act instance can be anchored to.

    Returns ``{"root", "items": [...]}`` where each item is
    ``{ref, name, kind, scale, parent?, world_uu, world_m}``:

      * every node (map region / building / level / room / feature) — reference
        it as ``node://<id>`` (or a bare ``<id>``, or ``<parent>#<id>`` for a
        feature);
      * every room structure (furniture) — reference it with the anchor grammar
        ``<id>:side:frac`` (needs the room via ``in``) or by its world position.
    """
    inner = build(world)
    nodes = inner["nodes"]
    root = str(inner.get("root") or "")
    items: list[dict[str, Any]] = []

    for nid in sorted(nodes):
        node = nodes[nid]
        kind = str(node.get("kind") or "map")
        wuu = dict(node["_world_uu"])
        ref = f"{nid}" if kind == "feature" else f"node://{nid}"
        items.append({
            "ref": ref, "id": nid,
            "name": str(node.get("label") or nid),
            "kind": kind, "scale": str(node.get("scale") or ""),
            "world_uu": wuu, "world_m": _uu_m(wuu),
        })
        if kind != "room":
            continue
        # room structures become anchorable points at their world position
        rot = node.get("_world_rot", 0)
        env = (node.get("payload") or {}).get("env") or {}
        for s in (env.get("structures") or []):
            sid = str(s.get("id") or "")
            if not sid:
                continue
            pos = s.get("pos") or {"x": 0, "z": 0}
            lx = scales.units_to_uu(float(pos.get("x", 0)), "room")
            lz = scales.units_to_uu(float(pos.get("z", 0)), "room")
            rx, ry, rz = worldgraph._rotate_quarter((lx, 0, lz), rot)
            suu = {"x": wuu["x"] + rx, "y": wuu["y"] + ry, "z": wuu["z"] + rz}
            items.append({
                "ref": f"{sid}", "id": sid,
                "name": str(s.get("label") or sid),
                "kind": "structure", "scale": "room", "parent": nid,
                "world_uu": suu, "world_m": _uu_m(suu),
            })
    return {"root": root, "items": items}


def names(world: dict[str, Any]) -> list[str]:
    """Just the human names of everything locked in the construct (for prompts)."""
    return [it["name"] for it in catalog(world)["items"]]


def tool_spec() -> dict[str, Any]:
    """Agent tool: read the construct's catalog of anchorable named items."""
    return {
        "name": "world_construct_catalog",
        "description": (
            "List every locked item in a world_construct (map regions, buildings, "
            "levels, rooms, features, and room furniture) with its stable reference, "
            "name, kind and world position — the anchors an act_instance may place "
            "dynamic items (people/cameras/objects/routes) onto."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"world": {"type": "object",
                                     "description": "the world_construct graph"}},
            "required": ["world"],
        },
    }


__all__ = ["build", "validate", "catalog", "names", "tool_spec"]
