"""Resolve wardrobe/condition surface onto a progress point (lane-aware walk).

Mechanical only: reads `state_.applies` (and cause fallback), filters by lane,
never invents dress. Used by package/report and available to serving packs later.
"""

from __future__ import annotations

from typing import Any

from storyatom.store.db import Node, Store
from storyatom.store.query import chr_ids_in_applies, states_for_chr

__all__ = [
    "surface_for_chr",
    "surface_for_frame",
    "surface_for_roots",
    "attach_surface_summary",
]


def surface_for_chr(
    store: Store,
    chr_id: str,
    *,
    cast_id: str | None = None,
) -> dict[str, Any]:
    """Wardrobe bases + condition overlays covering this progress point.

    Returns a dict keyed for pack consumers:
      wardrobe: list[{cid, name, cast_id, age_id, wardrobe, condition, …}]
      conditions: same shape for kind=condition
      triggers: state_trigger_ nodes with on=chr_id
    """
    wardrobes = states_for_chr(store, chr_id, cast_id=cast_id, kind="wardrobe")
    # states without kind default to wardrobe inside states_for_chr when kind=
    # wardrobe; also collect untyped as wardrobe via kind=None filter twice:
    untyped = [
        n
        for n in states_for_chr(store, chr_id, cast_id=cast_id, kind=None)
        if (n.fields or {}).get("kind") in (None, "", "wardrobe")
    ]
    # merge untyped into wardrobes by cid
    by_cid = {n.cid: n for n in wardrobes}
    for n in untyped:
        by_cid.setdefault(n.cid, n)
    wardrobes = sorted(by_cid.values(), key=lambda n: n.cid)

    conditions = states_for_chr(store, chr_id, cast_id=cast_id, kind="condition")
    triggers = [
        n
        for n in store.nodes(prefix="state_trigger_")
        if (n.fields or {}).get("on") == chr_id
    ]

    def _row(node: Node) -> dict[str, Any]:
        f = dict(node.fields or {})
        return {
            "cid": node.cid,
            "cast_id": f.get("cast_id"),
            "age_id": f.get("age_id"),
            "kind": f.get("kind") or "wardrobe",
            "name": f.get("name"),
            "lane": f.get("lane"),
            "applies": chr_ids_in_applies(f),
            "wardrobe": f.get("wardrobe"),
            "condition": f.get("condition"),
            "dress_source": f.get("dress_source"),
            "cause": f.get("cause"),
            "carried": f.get("carried"),
        }

    return {
        "chr_id": chr_id,
        "wardrobe": [_row(n) for n in wardrobes],
        "conditions": [_row(n) for n in conditions],
        "triggers": [
            {
                "cid": n.cid,
                "on": (n.fields or {}).get("on"),
                "from": (n.fields or {}).get("from"),
                "to": (n.fields or {}).get("to"),
                "add_condition": (n.fields or {}).get("add_condition"),
            }
            for n in sorted(triggers, key=lambda x: x.cid)
        ],
    }


def surface_for_frame(store: Store, frame: Node) -> dict[str, Any]:
    """Resolve surface for a frame via of/evt → beat → source_events → chr_.

    Prefer explicit `of` / `evt_id` / `chr_id`. For film frames, walk
    evt → owner beat → source_events[] so wardrobe applies even when the
    event itself does not list chr_ ids.
    """
    base = getattr(store, "base", store)
    fields = frame.fields or {}
    of = fields.get("of") or fields.get("evt_id") or fields.get("chr_id")
    if not isinstance(of, str):
        return {"chr_id": None, "wardrobe": [], "conditions": [], "triggers": []}

    if of.startswith("chr_"):
        return surface_for_chr(base, of)

    unit = base.node(of)
    if unit is None:
        return {"chr_id": of, "wardrobe": [], "conditions": [], "triggers": []}

    uf = unit.fields or {}
    for key in ("source_events", "events", "chr_events"):
        raw = uf.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, str) and item.startswith("chr_"):
                    return surface_for_chr(base, item)

    # Film: evt owner is beat_… — pull source_events from the beat
    from storyatom import canon

    parsed = canon.parse(of)
    owner = getattr(parsed, "owner_cid", None) if parsed is not None else None
    if isinstance(owner, str) and owner.startswith("beat_"):
        beat = base.node(owner)
        if beat is not None:
            bf = beat.fields or {}
            for key in ("source_events", "events"):
                raw = bf.get(key)
                if isinstance(raw, (list, tuple)):
                    for item in raw:
                        if isinstance(item, str) and item.startswith("chr_"):
                            return surface_for_chr(base, item)

    for _, text in _iter_field_strings(uf):
        for _, _, cid in canon.find_cids(text):
            if cid.startswith("chr_"):
                return surface_for_chr(base, cid)

    return {"chr_id": of, "wardrobe": [], "conditions": [], "triggers": []}


def attach_surface_summary(store: Store) -> dict[str, Any]:
    """Project-level surface index: every chr_ with wardrobe/conditions covering it."""
    out: dict[str, Any] = {}
    for node in store.nodes(prefix="chr_"):
        surface = surface_for_chr(store, node.cid)
        if surface["wardrobe"] or surface["conditions"] or surface["triggers"]:
            out[node.cid] = surface
    return out


def surface_for_roots(store: Store, roots: list[str]) -> dict[str, Any]:
    """Surface slice for a serving pack: resolve each root that is a picture or chr.

    Used by report and by future `assemble(..., task=image_render|wardrobe_continuity)`.
    Does not invent dress; empty lists mean no surface declared.
    """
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
                "chr_id": None,
                "wardrobe": [],
                "conditions": [],
                "triggers": [],
                "missing": True,
            }
            continue
        if root.startswith(("frame_", "panel_")):
            surface = surface_for_frame(store, node)
            by_picture[root] = surface
            chr_id = surface.get("chr_id")
            if isinstance(chr_id, str) and chr_id.startswith("chr_"):
                by_chr.setdefault(chr_id, surface_for_chr(store, chr_id))
            continue
        # scene / beat bags: collect source_events / events
        fields = node.fields or {}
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
            for k, v in value.items():
                walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(value, (list, tuple)):
            for i, v in enumerate(value):
                walk(v, f"{path}[{i}]")

    walk(fields, "")
    return rows
