"""Resolve wardrobe/condition surface onto progress points mechanically.

Reads authored ``state_.applies`` and lane-aware state queries. A ScopedStore is
never unwrapped: one project's media branches may reuse canonical ids and the
view is the authority that chooses the current branch.
"""
from __future__ import annotations

from typing import Any

from storyatom.store.db import Node, Store
from storyatom.store.query import chr_ids_in_applies, states_for_chr

__all__ = ["surface_for_chr", "surface_for_frame", "surface_for_roots", "attach_surface_summary"]


def surface_for_chr(store: Store, chr_id: str, *, cast_id: str | None = None) -> dict[str, Any]:
    wardrobes = states_for_chr(store, chr_id, cast_id=cast_id, kind="wardrobe")
    untyped = [n for n in states_for_chr(store, chr_id, cast_id=cast_id, kind=None)
               if (n.fields or {}).get("kind") in (None, "", "wardrobe")]
    by_cid = {n.cid: n for n in wardrobes}
    for node in untyped: by_cid.setdefault(node.cid, node)
    wardrobes = sorted(by_cid.values(), key=lambda n: n.cid)
    conditions = states_for_chr(store, chr_id, cast_id=cast_id, kind="condition")
    triggers = [n for n in store.nodes(prefix="state_trigger_") if (n.fields or {}).get("on") == chr_id]

    def row(node: Node) -> dict[str, Any]:
        fields = dict(node.fields or {})
        return {
            "cid": node.cid, "cast_id": fields.get("cast_id"), "age_id": fields.get("age_id"),
            "kind": fields.get("kind") or "wardrobe", "name": fields.get("name"),
            "lane": fields.get("lane"), "applies": chr_ids_in_applies(fields),
            "wardrobe": fields.get("wardrobe"), "condition": fields.get("condition"),
            "dress_source": fields.get("dress_source"), "cause": fields.get("cause"),
            "carried": fields.get("carried"),
        }

    return {
        "chr_id": chr_id,
        "wardrobe": [row(n) for n in wardrobes],
        "conditions": [row(n) for n in conditions],
        "triggers": [{
            "cid": n.cid, "on": (n.fields or {}).get("on"), "from": (n.fields or {}).get("from"),
            "to": (n.fields or {}).get("to"), "add_condition": (n.fields or {}).get("add_condition"),
        } for n in sorted(triggers, key=lambda x: x.cid)],
    }


def _first_chr_from_fields(store: Store, fields: dict[str, Any]) -> str | None:
    from storyatom import canon

    for key in ("chr_id", "chr_ids", "source_events", "events", "chr_events"):
        value = fields.get(key)
        for item in value if isinstance(value, (list, tuple)) else [value]:
            if isinstance(item, str) and item.startswith("chr_"):
                return item
    of = fields.get("of") or fields.get("evt_id")
    if isinstance(of, str):
        if of.startswith("chr_"):
            return of
        unit = store.node(of)
        if unit is not None:
            nested = _first_chr_from_fields(store, dict(unit.fields or {}))
            if nested:
                return nested
        parsed = canon.parse(of)
        owner = getattr(parsed, "owner_cid", None) if parsed is not None else None
        if isinstance(owner, str) and owner.startswith("beat_"):
            beat = store.node(owner)
            if beat is not None:
                nested = _first_chr_from_fields(store, dict(beat.fields or {}))
                if nested:
                    return nested
    for _, text in _iter_field_strings(fields):
        for _, _, cid in canon.find_cids(text):
            if cid.startswith("chr_"):
                return cid
    return None


def surface_for_frame(store: Store, frame: Node) -> dict[str, Any]:
    """Resolve the authored surface covering this picture's represented event."""
    chr_id = _first_chr_from_fields(store, dict(frame.fields or {}))
    if not chr_id:
        return {"chr_id": None, "wardrobe": [], "conditions": [], "triggers": []}
    return surface_for_chr(store, chr_id)


def attach_surface_summary(store: Store) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for node in store.nodes(prefix="chr_"):
        surface = surface_for_chr(store, node.cid)
        if surface["wardrobe"] or surface["conditions"] or surface["triggers"]:
            out[node.cid] = surface
    return out


def surface_for_roots(store: Store, roots: list[str]) -> dict[str, Any]:
    by_chr: dict[str, Any] = {}; by_picture: dict[str, Any] = {}
    for root in roots:
        if not isinstance(root, str): continue
        if root.startswith("chr_"):
            by_chr[root] = surface_for_chr(store, root); continue
        node = store.node(root)
        if node is None:
            by_picture[root] = {"chr_id": None, "wardrobe": [], "conditions": [], "triggers": [], "missing": True}
            continue
        if root.startswith(("frame_", "panel_")):
            surface = surface_for_frame(store, node); by_picture[root] = surface
            chr_id = surface.get("chr_id")
            if isinstance(chr_id, str) and chr_id.startswith("chr_"):
                by_chr.setdefault(chr_id, surface_for_chr(store, chr_id))
            continue
        fields = dict(node.fields or {})
        for key in ("events", "source_events", "chr_events"):
            raw = fields.get(key)
            if not isinstance(raw, (list, tuple)): continue
            for item in raw:
                if isinstance(item, str) and item.startswith("chr_"):
                    by_chr[item] = surface_for_chr(store, item)
    return {"by_chr": by_chr, "by_picture": by_picture}


def _iter_field_strings(fields: dict) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    def walk(value: Any, path: str) -> None:
        if isinstance(value, str): rows.append((path, value))
        elif isinstance(value, dict):
            for key, item in value.items(): walk(item, f"{path}.{key}" if path else str(key))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value): walk(item, f"{path}[{index}]")
    walk(fields, ""); return rows
