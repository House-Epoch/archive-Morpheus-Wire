"""Resolve wardrobe/condition surface onto progress points mechanically.

Reads authored ``state_.applies`` and lane-aware state queries. A ScopedStore is
never unwrapped. Picture resolution retains every represented ``chr_`` and
merges their authored surfaces without choosing between conflicting states.
"""
from __future__ import annotations

from typing import Any

from storyatom.store.db import Node, Store
from storyatom.store.query import chr_ids_in_applies, states_for_chr

__all__ = ["surface_for_chr", "surface_for_frame", "surface_for_roots", "attach_surface_summary"]


def surface_for_chr(store: Store, chr_id: str, *, cast_id: str | None = None) -> dict[str, Any]:
    wardrobes = states_for_chr(store, chr_id, cast_id=cast_id, kind="wardrobe")
    untyped = [
        node for node in states_for_chr(store, chr_id, cast_id=cast_id, kind=None)
        if (node.fields or {}).get("kind") in (None, "", "wardrobe")
    ]
    by_cid = {node.cid: node for node in wardrobes}
    for node in untyped:
        by_cid.setdefault(node.cid, node)
    wardrobes = sorted(by_cid.values(), key=lambda node: node.cid)
    conditions = states_for_chr(store, chr_id, cast_id=cast_id, kind="condition")
    triggers = [
        node for node in store.nodes(prefix="state_trigger_")
        if (node.fields or {}).get("on") == chr_id
    ]

    def row(node: Node) -> dict[str, Any]:
        fields = dict(node.fields or {})
        return {
            "cid": node.cid,
            "cast_id": fields.get("cast_id"),
            "age_id": fields.get("age_id"),
            "kind": fields.get("kind") or "wardrobe",
            "name": fields.get("name"),
            "lane": fields.get("lane"),
            "applies": chr_ids_in_applies(fields),
            "wardrobe": fields.get("wardrobe"),
            "condition": fields.get("condition"),
            "dress_source": fields.get("dress_source"),
            "cause": fields.get("cause"),
            "carried": fields.get("carried"),
        }

    return {
        "chr_id": chr_id,
        "chr_ids": [chr_id],
        "wardrobe": [row(node) for node in wardrobes],
        "conditions": [row(node) for node in conditions],
        "triggers": [
            {
                "cid": node.cid,
                "on": (node.fields or {}).get("on"),
                "from": (node.fields or {}).get("from"),
                "to": (node.fields or {}).get("to"),
                "add_condition": (node.fields or {}).get("add_condition"),
            }
            for node in sorted(triggers, key=lambda item: item.cid)
        ],
        "by_chr": {},
    }


def _append_unique(rows: list[dict[str, Any]], row: dict[str, Any]) -> None:
    cid = row.get("cid")
    if cid and any(existing.get("cid") == cid for existing in rows):
        return
    if row not in rows:
        rows.append(row)


def _chr_ids_from_fields(
    store: Store,
    fields: dict[str, Any],
    seen: set[str] | None = None,
) -> list[str]:
    """Every authored chr_ reachable from picture/event fields, cycle-safe."""
    from storyatom import canon

    visited = set() if seen is None else seen
    found: list[str] = []

    def add(cid: str) -> None:
        if cid.startswith("chr_") and cid not in found:
            found.append(cid)

    for key in ("chr_id", "chr_ids", "source_events", "events", "chr_events"):
        value = fields.get(key)
        values = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            if isinstance(item, str) and item.startswith("chr_"):
                add(item)

    link = fields.get("of") or fields.get("evt_id")
    if isinstance(link, str) and link not in visited:
        visited.add(link)
        if link.startswith("chr_"):
            add(link)
        else:
            unit = store.node(link)
            if unit is not None:
                for cid in _chr_ids_from_fields(store, dict(unit.fields or {}), visited):
                    add(cid)
            parsed = canon.parse(link)
            owner = getattr(parsed, "owner_cid", None) if parsed is not None else None
            if isinstance(owner, str) and owner.startswith("beat_") and owner not in visited:
                visited.add(owner)
                beat = store.node(owner)
                if beat is not None:
                    for cid in _chr_ids_from_fields(store, dict(beat.fields or {}), visited):
                        add(cid)

    # Prose scanning is fallback only. When structural fields gave an answer,
    # unrelated chr_ mentions in summaries must not widen the picture surface.
    if not found:
        for _, text in _iter_field_strings(fields):
            for _, _, cid in canon.find_cids(text):
                if cid.startswith("chr_"):
                    add(cid)
    return found


def surface_for_frame(store: Store, frame: Node) -> dict[str, Any]:
    """Merge authored surface for every event this picture represents."""
    chr_ids = _chr_ids_from_fields(store, dict(frame.fields or {}))
    if not chr_ids:
        return {
            "chr_id": None,
            "chr_ids": [],
            "wardrobe": [],
            "conditions": [],
            "triggers": [],
            "by_chr": {},
            "conflicts": [],
        }

    wardrobe: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []
    triggers: list[dict[str, Any]] = []
    by_chr: dict[str, Any] = {}
    for chr_id in chr_ids:
        current = surface_for_chr(store, chr_id)
        by_chr[chr_id] = current
        for row in current["wardrobe"]:
            _append_unique(wardrobe, row)
        for row in current["conditions"]:
            _append_unique(conditions, row)
        for row in current["triggers"]:
            _append_unique(triggers, row)

    states_by_cast: dict[str, set[str]] = {}
    for row in wardrobe:
        cast_id = str(row.get("cast_id") or "")
        state_id = str(row.get("cid") or "")
        if cast_id and state_id:
            states_by_cast.setdefault(cast_id, set()).add(state_id)
    conflicts = [
        {"cast_id": cast_id, "state_ids": sorted(state_ids)}
        for cast_id, state_ids in sorted(states_by_cast.items())
        if len(state_ids) > 1
    ]

    return {
        "chr_id": chr_ids[0],
        "chr_ids": chr_ids,
        "wardrobe": wardrobe,
        "conditions": conditions,
        "triggers": triggers,
        "by_chr": by_chr,
        "conflicts": conflicts,
    }


def attach_surface_summary(store: Store) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for node in store.nodes(prefix="chr_"):
        surface = surface_for_chr(store, node.cid)
        if surface["wardrobe"] or surface["conditions"] or surface["triggers"]:
            out[node.cid] = surface
    return out


def surface_for_roots(store: Store, roots: list[str]) -> dict[str, Any]:
    by_chr: dict[str, Any] = {}
    by_picture: dict[str, Any] = {}
    for root in roots:
        if not isinstance(root, str):
            continue
        if root.startswith("chr_"):
            by_chr[root] = surface_for_chr(store, root)
            continue
        node = store.node(root)
        if node is None:
            by_picture[root] = {
                "chr_id": None, "chr_ids": [], "wardrobe": [], "conditions": [],
                "triggers": [], "by_chr": {}, "conflicts": [], "missing": True,
            }
            continue
        if root.startswith(("frame_", "panel_")):
            surface = surface_for_frame(store, node)
            by_picture[root] = surface
            for chr_id in surface.get("chr_ids") or []:
                by_chr.setdefault(chr_id, surface_for_chr(store, chr_id))
            continue
        fields = dict(node.fields or {})
        for key in ("events", "source_events", "chr_events"):
            raw = fields.get(key)
            if not isinstance(raw, (list, tuple)):
                continue
            for item in raw:
                if isinstance(item, str) and item.startswith("chr_"):
                    by_chr[item] = surface_for_chr(store, item)
    return {"by_chr": by_chr, "by_picture": by_picture}


def _iter_field_strings(fields: dict) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, str):
            rows.append((path, value))
        elif isinstance(value, dict):
            for key, item in value.items():
                walk(item, f"{path}.{key}" if path else str(key))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")

    walk(fields, "")
    return rows
