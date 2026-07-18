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


def normalize_dialogue_block(
    raw: Any,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "dialogue_block",
    cast_name_by_id: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """
    Normalize dialogue into ordered speaker-blocked lines:
      {order, speaker_id, speaker_name, line, direction?, excerpt?}
    Accepts legacy shapes: plain strings, {speaker,line}, {speaker_id,line}, etc.
    """
    remarks = remarks if remarks is not None else []
    cast_name_by_id = cast_name_by_id or {}
    if raw is None:
        return []
    if isinstance(raw, dict):
        # single line object
        raw = [raw]
    if not isinstance(raw, list):
        remarks.append(
            {
                "code": "dialogue_block_invalid_type",
                "path": path,
                "message": f"dialogue must be a list, got {type(raw).__name__}",
                "severity": "warning",
            }
        )
        return []

    out: list[dict[str, Any]] = []
    for i, entry in enumerate(raw, start=1):
        if entry is None:
            continue
        if isinstance(entry, str):
            text = entry.strip()
            if not text:
                continue
            # "NAME: line" heuristic
            speaker_name = ""
            line = text
            if ":" in text[:80]:
                left, right = text.split(":", 1)
                if left.strip() and right.strip() and len(left) < 48:
                    speaker_name = left.strip()
                    line = right.strip()
            out.append(
                {
                    "order": i,
                    "speaker_id": "",
                    "speaker_name": speaker_name or "UNKNOWN",
                    "line": line,
                    "direction": "",
                    "excerpt": None,
                }
            )
            if not speaker_name:
                remarks.append(
                    {
                        "code": "dialogue_line_missing_speaker",
                        "path": f"{path}[{i-1}]",
                        "message": "Plain string dialogue without NAME: prefix; speaker set UNKNOWN",
                        "severity": "warning",
                    }
                )
            continue

        if not isinstance(entry, dict):
            remarks.append(
                {
                    "code": "dialogue_line_invalid",
                    "path": f"{path}[{i-1}]",
                    "message": "Dialogue entry must be object or string",
                    "severity": "warning",
                }
            )
            continue

        speaker_id = str(
            entry.get("speaker_id")
            or entry.get("cast_id")
            or entry.get("speaker")
            or ""
        ).strip()
        # If speaker looks like a name not cast_*, keep as name
        speaker_name = str(
            entry.get("speaker_name")
            or entry.get("name")
            or entry.get("character")
            or ""
        ).strip()
        if speaker_id and not is_cast_id(speaker_id) and not speaker_name:
            speaker_name = speaker_id
            speaker_id = ""
        if is_cast_id(speaker_id) and not speaker_name:
            speaker_name = cast_name_by_id.get(speaker_id, speaker_id)

        line = str(
            entry.get("line")
            or entry.get("text")
            or entry.get("dialogue")
            or entry.get("content")
            or ""
        ).strip()
        if not line:
            remarks.append(
                {
                    "code": "dialogue_line_empty",
                    "path": f"{path}[{i-1}]",
                    "message": "Dialogue entry missing spoken line text",
                    "severity": "warning",
                }
            )
            continue

        direction = str(entry.get("direction") or entry.get("parenthetical") or "").strip()
        excerpt = entry.get("excerpt") or entry.get("source_excerpt")
        if excerpt is not None and not isinstance(excerpt, dict):
            excerpt = None

        order = entry.get("order")
        try:
            order_i = int(order) if order is not None else i
        except (TypeError, ValueError):
            order_i = i

        out.append(
            {
                "order": order_i,
                "speaker_id": speaker_id if is_cast_id(speaker_id) else speaker_id,
                "speaker_name": speaker_name or (speaker_id if speaker_id else "UNKNOWN"),
                "line": line,
                "direction": direction,
                "excerpt": excerpt,
            }
        )

    out.sort(key=lambda x: int(x.get("order") or 0))
    for i, row in enumerate(out, start=1):
        row["order"] = i
    return out


def format_dialogue_block_text(block: list[dict[str, Any]]) -> str:
    """Human-readable speaker-blocked dialogue for wiki/PDF."""
    lines: list[str] = []
    for row in block or []:
        name = str(row.get("speaker_name") or row.get("speaker_id") or "UNKNOWN").upper()
        direction = str(row.get("direction") or "").strip()
        line = str(row.get("line") or "").strip()
        if not line:
            continue
        if direction:
            lines.append(f"{name} ({direction}): {line}")
        else:
            lines.append(f"{name}: {line}")
    return "\n".join(lines)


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

        # Beat-level dialogue block
        beat_dg_raw = b.get("dialogue_block")
        if beat_dg_raw is None:
            beat_dg_raw = b.get("dialogue") or []
        beat_dg = normalize_dialogue_block(
            beat_dg_raw, remarks, path=f"beats[{i-1}].dialogue_block"
        )

        events_out: list[dict[str, Any]] = []
        event_dg_accum: list[dict[str, Any]] = []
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

            edges = dict(e.get("edges") or {})
            ev_dg_raw = e.get("dialogue_block")
            if ev_dg_raw is None:
                ev_dg_raw = edges.get("dialogue")
            if ev_dg_raw is None:
                ev_dg_raw = e.get("dialogue") or []
            ev_dg = normalize_dialogue_block(
                ev_dg_raw, remarks, path=f"beats[{i-1}].events[{j-1}].dialogue_block"
            )
            e["dialogue_block"] = ev_dg
            edges["dialogue"] = ev_dg
            e["edges"] = edges
            event_dg_accum.extend(ev_dg)
            events_out.append(e)

        # If beat-level block empty but events have lines, roll up for PDF coverage
        if not beat_dg and event_dg_accum:
            beat_dg = normalize_dialogue_block(
                event_dg_accum, remarks, path=f"beats[{i-1}].dialogue_block.rollup"
            )
            remarks.append(
                {
                    "code": "dialogue_block_rolled_up",
                    "path": f"beats[{i-1}].dialogue_block",
                    "message": "Beat dialogue_block filled by rolling up event dialogue",
                    "severity": "info",
                }
            )
        b["dialogue_block"] = beat_dg
        b["dialogue_present"] = bool(beat_dg) if b.get("dialogue_present") is None else bool(
            b.get("dialogue_present") or beat_dg
        )
        if b.get("dialogue_present") and not beat_dg:
            remarks.append(
                {
                    "code": "dialogue_present_without_block",
                    "path": f"beats[{i-1}].dialogue_block",
                    "message": "dialogue_present true but dialogue_block empty",
                    "severity": "warning",
                }
            )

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

    # Speaker-blocked dialogue on frames
    dg_raw = f.get("dialogue_block")
    if dg_raw is None:
        dg_raw = f.get("dialogue_edges") or f.get("dialogue") or []
    dg = normalize_dialogue_block(
        dg_raw, remarks, path=f"frame.{event_id_str}.dialogue_block"
    )
    f["dialogue_block"] = dg
    f["dialogue_edges"] = dg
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
