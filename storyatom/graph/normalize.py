"""Normalize ids, entity slots, and location optionals; collect integrity remarks."""

from __future__ import annotations

import re
from typing import Any


_PLACEHOLDERS = {"unknown", "n/a", "none", "tbd", "unspecified", "null", "?"}


def pad3(n: int) -> str:
    return f"{n:03d}"


def scene_id(number: int) -> str:
    return f"scene_{pad3(number)}"


def beat_id(parent_scene_id: str, order: int) -> str:
    return f"beat_{parent_scene_id}_{pad3(order)}"


def event_id(parent_beat_id: str, index: int) -> str:
    return f"evt_{parent_beat_id}_{pad3(index)}"


def frame_id(event_id_str: str, index: int = 1) -> str:
    return f"frame_{event_id_str}_{pad3(index)}"


def is_cast_id(value: str | None) -> bool:
    if not value:
        return False
    return str(value).startswith("cast_")


def is_prop_id(value: str | None) -> bool:
    if not value:
        return False
    return str(value).startswith("prop_")


def normalize_scene_ids(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for i, sc in enumerate(scenes, start=1):
        s = dict(sc)
        s["number"] = int(s.get("number") or i)
        s["id"] = scene_id(s["number"])
        out.append(s)
    return out


def _clean_present(present: list[Any], remarks: list[dict[str, Any]], path: str) -> tuple[list[dict], list[str]]:
    """Split cast present vs mis-slotted props."""
    cast_present: list[dict[str, Any]] = []
    props_found: list[str] = []
    for j, entry in enumerate(present or []):
        if not isinstance(entry, dict):
            remarks.append(
                {
                    "code": "present_non_object",
                    "path": f"{path}[{j}]",
                    "message": "entities.present entry must be an object",
                    "severity": "error",
                }
            )
            continue
        cid = entry.get("cast_id") or entry.get("id")
        if is_prop_id(str(cid) if cid else ""):
            props_found.append(str(cid))
            remarks.append(
                {
                    "code": "prop_in_cast_slot",
                    "path": f"{path}[{j}].cast_id",
                    "message": f"Prop id {cid} was listed in cast present; moved to props_present",
                    "severity": "warning",
                    "value": cid,
                }
            )
            continue
        if cid and not is_cast_id(str(cid)):
            remarks.append(
                {
                    "code": "non_cast_in_cast_slot",
                    "path": f"{path}[{j}].cast_id",
                    "message": f"Non-cast id in cast slot: {cid}",
                    "severity": "warning",
                    "value": cid,
                }
            )
            continue
        cleaned = dict(entry)
        if cid:
            cleaned["cast_id"] = cid
        cast_present.append(cleaned)
    return cast_present, props_found


def normalize_beats_for_scene(
    parent_scene_id: str,
    beats_doc: dict[str, Any],
    remarks: list[dict[str, Any]] | None = None,
    id_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Force unique beat/event ids under one scene; clean prop-in-cast.

    id_map (optional) is updated with old_id → new_id for beats and events
    so frames can be remapped during coalesce of legacy artifacts.
    """
    remarks = remarks if remarks is not None else []
    id_map = id_map if id_map is not None else {}
    doc = dict(beats_doc)
    doc["parent_scene_id"] = parent_scene_id
    beats_in = list(doc.get("beats") or [])
    beats_out: list[dict[str, Any]] = []
    seen_beat_ids: set[str] = set()

    for i, beat in enumerate(beats_in, start=1):
        b = dict(beat)
        order = int(b.get("order") or i)
        b["order"] = order
        bid = beat_id(parent_scene_id, order)
        old_id = b.get("id")
        if old_id and old_id != bid:
            id_map[str(old_id)] = bid
            # Scoped legacy keys: "scene_x::beat_1" for ambiguous bare ids
            id_map[f"{parent_scene_id}::{old_id}"] = bid
            remarks.append(
                {
                    "code": "beat_id_rewritten",
                    "path": f"beats[{i-1}].id",
                    "message": f"Rewrote beat id {old_id!r} → {bid!r} for uniqueness",
                    "severity": "info",
                    "from": old_id,
                    "to": bid,
                }
            )
        id_map[bid] = bid
        if bid in seen_beat_ids:
            bid = f"{bid}_x{i}"
            remarks.append(
                {
                    "code": "beat_id_collision",
                    "path": f"beats[{i-1}].id",
                    "message": f"Beat order collision; using {bid}",
                    "severity": "warning",
                }
            )
        seen_beat_ids.add(bid)
        b["id"] = bid
        b["parent_scene_id"] = parent_scene_id

        events_out: list[dict[str, Any]] = []
        for j, ev in enumerate(b.get("events") or [], start=1):
            e = dict(ev)
            eid = event_id(bid, j)
            old_eid = e.get("id")
            if old_eid and old_eid != eid:
                id_map[str(old_eid)] = eid
                id_map[f"{parent_scene_id}::{old_eid}"] = eid
                id_map[f"{bid}::{old_eid}"] = eid
                if old_id:
                    id_map[f"{old_id}::{old_eid}"] = eid
                remarks.append(
                    {
                        "code": "event_id_rewritten",
                        "path": f"beats[{i-1}].events[{j-1}].id",
                        "message": f"Rewrote event id {old_eid!r} → {eid!r}",
                        "severity": "info",
                        "from": old_eid,
                        "to": eid,
                    }
                )
            id_map[eid] = eid
            e["id"] = eid
            e["parent_beat_id"] = bid
            e["parent_scene_id"] = parent_scene_id

            entities = dict(e.get("entities") or {})
            present = entities.get("present") or []
            if isinstance(present, list):
                cast_present, props_found = _clean_present(
                    present, remarks, f"beats[{i-1}].events[{j-1}].entities.present"
                )
                entities["present"] = cast_present
                props_present = list(entities.get("props_present") or [])
                for pid in props_found:
                    if pid not in props_present:
                        props_present.append(pid)
                entities["props_present"] = props_present
            e["entities"] = entities
            events_out.append(e)

        b["events"] = events_out
        beats_out.append(b)

    doc["beats"] = beats_out
    return doc


def remap_frame_parents(
    frame: dict[str, Any],
    *,
    id_map: dict[str, str],
    scene_id: str | None = None,
) -> dict[str, Any]:
    """Remap legacy parent_beat_id / event_id using normalize id_map."""
    f = dict(frame)
    sid = scene_id or f.get("parent_scene_id")
    old_beat = f.get("parent_beat_id")
    old_evt = f.get("event_id")

    new_beat = None
    if old_beat:
        if sid and f"{sid}::{old_beat}" in id_map:
            new_beat = id_map[f"{sid}::{old_beat}"]
        elif old_beat in id_map:
            new_beat = id_map[old_beat]
    if new_beat:
        f["parent_beat_id"] = new_beat

    new_evt = None
    if old_evt:
        beat_key = f.get("parent_beat_id") or old_beat
        if beat_key and f"{beat_key}::{old_evt}" in id_map:
            new_evt = id_map[f"{beat_key}::{old_evt}"]
        elif sid and f"{sid}::{old_evt}" in id_map:
            new_evt = id_map[f"{sid}::{old_evt}"]
        elif old_evt in id_map:
            new_evt = id_map[old_evt]
        # When bare evt_1 collides globally, prefer scene-scoped only — if
        # unscoped map points at another scene's event, skip unless scoped hit.
        if new_evt and old_evt in id_map and f"{sid}::{old_evt}" not in id_map:
            # ambiguous bare event id without scene scope: only accept if parent beat matches
            if new_beat and not str(new_evt).startswith(f"evt_{new_beat}"):
                new_evt = None
    if new_evt:
        f["event_id"] = new_evt
    if sid:
        f["parent_scene_id"] = sid
    return f



def normalize_frame(
    frame: dict[str, Any],
    *,
    parent_scene_id: str,
    parent_beat_id: str,
    event_id_str: str,
    remarks: list[dict[str, Any]] | None = None,
    index: int = 1,
) -> dict[str, Any]:
    remarks = remarks if remarks is not None else []
    f = dict(frame)
    f["parent_scene_id"] = parent_scene_id
    f["parent_beat_id"] = parent_beat_id
    f["event_id"] = event_id_str
    f["id"] = f.get("id") or frame_id(event_id_str, index)

    visible = []
    props_visible = list(f.get("props_visible") or [])
    for j, ent in enumerate(f.get("entities_visible") or []):
        if not isinstance(ent, dict):
            continue
        cid = ent.get("cast_id")
        if is_prop_id(str(cid) if cid else ""):
            props_visible.append(str(cid))
            remarks.append(
                {
                    "code": "prop_in_frame_cast_slot",
                    "path": f"frame.{event_id_str}.entities_visible[{j}]",
                    "message": f"Moved prop {cid} from entities_visible to props_visible",
                    "severity": "warning",
                }
            )
            continue
        if cid and not is_cast_id(str(cid)):
            remarks.append(
                {
                    "code": "non_cast_in_frame_visible",
                    "path": f"frame.{event_id_str}.entities_visible[{j}].cast_id",
                    "message": f"Dropped non-cast visible id {cid}",
                    "severity": "warning",
                }
            )
            continue
        visible.append(ent)
    f["entities_visible"] = visible
    f["props_visible"] = props_visible
    return f


def normalize_location_enrichment(enr: dict[str, Any], location: dict[str, Any] | None = None) -> dict[str, Any]:
    """Apply outdoor/scale optional rules; set space_kind if missing."""
    e = dict(enr or {})
    space = (e.get("space_kind") or "").strip().lower()
    interior = e.get("interior")
    exterior = e.get("exterior")

    if not space:
        # Infer
        has_i = isinstance(interior, str) and interior.strip()
        has_e = isinstance(exterior, str) and exterior.strip()
        if has_e and not has_i:
            space = "exterior_only"
        elif has_i and not has_e:
            space = "interior_only"
        elif has_i and has_e:
            space = "mixed"
        else:
            # name heuristics
            name = ((location or {}).get("name") or "").lower()
            if any(k in name for k in ("pier", "bay", "street", "park", "city", "road", "harbor", "harbour")):
                space = "exterior_only"
            else:
                space = "mixed"
        e["space_kind"] = space
    else:
        e["space_kind"] = space

    if space == "exterior_only":
        e["interior"] = None
    elif space == "interior_only":
        e["exterior"] = None

    scale = dict(e.get("scale") or {})
    enum = scale.get("enum")
    custom = scale.get("custom")
    if enum and enum not in (None, "null", ""):
        # enum sufficient → custom null (not empty object)
        if custom is None or custom == {} or (
            isinstance(custom, dict)
            and not (custom.get("name") or "").strip()
            and not (custom.get("description") or "").strip()
        ):
            scale["custom"] = None
    elif isinstance(custom, dict) and (custom.get("name") or custom.get("description")):
        scale["enum"] = None
    e["scale"] = scale
    return e


def scan_placeholder_strings(obj: Any, path: str = "") -> list[dict[str, Any]]:
    remarks: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            remarks.extend(scan_placeholder_strings(v, f"{path}.{k}" if path else k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            remarks.extend(scan_placeholder_strings(v, f"{path}[{i}]"))
    elif isinstance(obj, str):
        if obj.strip().lower() in _PLACEHOLDERS:
            remarks.append(
                {
                    "code": "placeholder_string",
                    "path": path,
                    "message": f"Placeholder value {obj!r} should be concrete language",
                    "severity": "warning",
                    "value": obj,
                }
            )
    return remarks


def remark_location_optionals(locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Info remarks for legitimate outdoor/scale empties (not errors)."""
    remarks: list[dict[str, Any]] = []
    for i, loc in enumerate(locations):
        enr = loc.get("enrichment") or {}
        sk = enr.get("space_kind")
        lid = loc.get("id") or f"locations[{i}]"
        if sk == "exterior_only" and enr.get("interior") in (None, ""):
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].enrichment.interior",
                    "message": f"{lid}: interior null is correct for exterior_only",
                    "severity": "info",
                }
            )
        if sk == "interior_only" and enr.get("exterior") in (None, ""):
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].enrichment.exterior",
                    "message": f"{lid}: exterior null is correct for interior_only",
                    "severity": "info",
                }
            )
        scale = enr.get("scale") or {}
        if scale.get("enum") and scale.get("custom") is None:
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].enrichment.scale.custom",
                    "message": f"{lid}: scale.custom null is correct when enum is set",
                    "severity": "info",
                }
            )
    return remarks
