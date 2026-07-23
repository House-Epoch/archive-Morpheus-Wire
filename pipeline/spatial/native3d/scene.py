# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Author and act out a scene inside a world room.

The world graph is the *stage*; a ``room`` node's ``payload`` (env + entities +
camera) is the *shot*. This module edits that payload — placing assets,
positioning them, aiming the camera — and sequences **beats** so an agent can
"act out a scene" instance-by-instance (the claymation-style manipulation the
vision calls for). A beat = per-entity overrides + an optional camera; each beat
is a complete, independently solvable/renderable world state.

.. note::
   This is the *room-scoped* acting surface: it mutates one room's cast/props.
   For acting a scene out ACROSS the whole map — named people/cameras/objects/
   routes placed anywhere (a street, a well, spanning buildings) as a separate
   overlay on a locked :mod:`world_construct` — use :mod:`act_instance` +
   ``engine.render_act`` instead. ``act_instance`` is the general successor;
   this module remains for in-room shot authoring.

Every function is a pure world transform: it deep-copies, edits the named room,
and returns the new ``{"world": ...}`` document. Determinism is preserved, and
because a beat is just another world it round-trips through ``world_open`` /
``render_world3d`` / the leaf solver unchanged. (When REP lands, editing a room
is exactly what invalidates that room's downstream dependents.)
"""

from __future__ import annotations

import copy
from typing import Any, Optional

from . import worldgraph


def _room_node(world: dict[str, Any], room_id: str) -> tuple[dict, dict]:
    inner = copy.deepcopy(worldgraph._unwrap(world))
    node = (inner.get("nodes") or {}).get(room_id)
    if node is None:
        raise ValueError(f"no such node: {room_id!r}")
    if str(node.get("kind")) != "room":
        raise ValueError(f"node {room_id!r} is not a room (kind={node.get('kind')!r})")
    node.setdefault("payload", {})
    return inner, node


def get_scene(world: dict[str, Any], room_id: str) -> dict[str, Any]:
    """Return the room's shot: ``{env, entities, camera}`` (a copy)."""
    _, node = _room_node(world, room_id)
    return copy.deepcopy(node.get("payload") or {})


def place_assets(world: dict[str, Any], room_id: str, assets: list[dict[str, Any]],
                 *, replace: bool = False) -> dict[str, Any]:
    """Add/overwrite entities (by id) in a room. ``replace`` clears the cast first."""
    inner, node = _room_node(world, room_id)
    payload = node["payload"]
    existing = [] if replace else list(payload.get("entities") or [])
    by_id: dict[str, dict] = {e["id"]: e for e in existing if e.get("id")}
    for a in assets:
        if not a.get("id"):
            raise ValueError("each asset needs an 'id'")
        by_id[a["id"]] = copy.deepcopy(a)
    payload["entities"] = list(by_id.values())
    return {"world": inner}


def remove(world: dict[str, Any], room_id: str, entity_ids: list[str]) -> dict[str, Any]:
    """Remove entities by id from a room."""
    inner, node = _room_node(world, room_id)
    drop = set(entity_ids)
    ents = node["payload"].get("entities") or []
    node["payload"]["entities"] = [e for e in ents if e.get("id") not in drop]
    return {"world": inner}


def set_camera(world: dict[str, Any], room_id: str, camera: dict[str, Any]) -> dict[str, Any]:
    """Set the room's shot camera (global / rig / focus)."""
    inner, node = _room_node(world, room_id)
    node["payload"]["camera"] = copy.deepcopy(camera or {})
    return {"world": inner}


def move(world: dict[str, Any], room_id: str,
         moves: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Merge per-entity overrides ``{entity_id: {pos|anchor|posture|facing|...}}``.

    A ``pos`` override clears any prior ``anchor`` (and vice-versa) so position is
    never ambiguous. Unknown entity ids are ignored.
    """
    inner, node = _room_node(world, room_id)
    ents = node["payload"].get("entities") or []
    index = {e.get("id"): e for e in ents}
    for eid, patch in (moves or {}).items():
        e = index.get(eid)
        if e is None:
            continue
        patch = dict(patch)
        if "pos" in patch:
            e.pop("anchor", None)
        if "anchor" in patch:
            e.pop("pos", None)
        e.update(patch)
    return {"world": inner}


def apply_beat(world: dict[str, Any], room_id: str, beat: dict[str, Any]) -> dict[str, Any]:
    """Apply one beat: optional ``place`` (assets), ``move`` (overrides), ``camera``.

    Returns the new world state for that beat (independently renderable).
    """
    w = world
    if beat.get("place"):
        w = place_assets(w, room_id, beat["place"], replace=bool(beat.get("replace")))
    if beat.get("move"):
        w = move(w, room_id, beat["move"])
    if beat.get("camera"):
        w = set_camera(w, room_id, beat["camera"])
    return w


def storyboard(world: dict[str, Any], room_id: str,
               beats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fold a list of beats into a list of cumulative world states (one per beat).

    Each beat builds on the previous, so positions/camera persist until changed —
    "acting out" a scene as a deterministic sequence of frames.
    """
    states: list[dict[str, Any]] = []
    w = world
    for beat in beats:
        w = apply_beat(w, room_id, beat)
        states.append(w)
    return states


__all__ = [
    "get_scene", "place_assets", "remove", "set_camera", "move",
    "apply_beat", "storyboard",
]
