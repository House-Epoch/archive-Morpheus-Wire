"""Normalize ids, entity slots, and location optionals; collect integrity remarks."""

from __future__ import annotations

import re
from typing import Any


_PLACEHOLDERS = {"unknown", "n/a", "none", "tbd", "unspecified", "null", "?"}

# Plan directional depth (Downloads northstar): six compass sectors around a sub_location.
# Replaces pure west/east with diagonal quarters; north/south retained as relational anchors.
DIRECTIONAL_VIEWS = (
    "northwest_view",
    "north_view",
    "northeast_view",
    "southeast_view",
    "south_view",
    "southwest_view",
)
# Legacy 4-cardinal set — accepted as aliases during normalize.
_LEGACY_CARDINAL_VIEWS = ("north_view", "west_view", "east_view", "south_view")
# Back-compat alias used by older call sites / remarks
_CARDINAL_VIEWS = DIRECTIONAL_VIEWS

DIRECTION_ENUM = (
    "northwest",
    "north",
    "northeast",
    "southeast",
    "south",
    "southwest",
)

_DIRECTION_ALIASES: dict[str, str] = {
    "northwest": "northwest",
    "nw": "northwest",
    "north-west": "northwest",
    "north_west": "northwest",
    "north": "north",
    "n": "north",
    "northeast": "northeast",
    "ne": "northeast",
    "north-east": "northeast",
    "north_east": "northeast",
    "southeast": "southeast",
    "se": "southeast",
    "south-east": "southeast",
    "south_east": "southeast",
    "south": "south",
    "s": "south",
    "southwest": "southwest",
    "sw": "southwest",
    "south-west": "southwest",
    "south_west": "southwest",
}

# `east` and `west` used to map onto `northeast` and `northwest`. This plan has
# six directions and no pure east or west, so that fold always landed the shot
# against a wall the word did not name — a guess dressed as a translation. It is
# gone: an unmappable facing is now reported and the field left empty, which is
# the honest outcome and the one an agent can act on.
_LOSSY_DIRECTION_ALIASES: set[str] = set()

_VIEW_FIELD_BY_DIRECTION = {d: f"{d}_view" for d in DIRECTION_ENUM}


def normalize_facing_direction(raw: Any) -> str | None:
    """One of DIRECTION_ENUM, or None when the value does not name one.

    Only spellings of the *same* direction are accepted — case, `north-east`,
    `north_east`, `ne`, and a trailing `_view`. That is reading a value, not
    choosing one.

    What used to follow it was a substring scan over the whole string, so
    `"facing north please"` resolved and, worse, any prose containing a compass
    word resolved to whatever it happened to contain. Combined with the old
    `east → northeast` fold it meant a shot could be composed against a wall
    nobody named, silently. A facing that does not name one of the six is now
    unmapped, and `normalize_frame` reports it.
    """
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if not text:
        return None
    # Strip trailing _view
    if text.endswith("_view"):
        text = text[: -len("_view")]
    return _DIRECTION_ALIASES.get(text)


def direction_to_view_field(direction: str | None) -> str | None:
    if not direction:
        return None
    canon = normalize_facing_direction(direction)
    if not canon:
        return None
    return _VIEW_FIELD_BY_DIRECTION.get(canon)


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


def normalize_cast_age_state(raw: Any, remarks: list[dict[str, Any]] | None = None, path: str = "cast_age_state") -> dict[str, Any] | None:
    """Normalize a cast_age_state pointer: {cast_id, age_id, state_id?}."""
    remarks = remarks if remarks is not None else []
    if raw is None:
        return None
    if isinstance(raw, str):
        if is_cast_id(raw):
            return {"cast_id": raw, "age_id": None, "state_id": None}
        if is_prop_id(raw):
            remarks.append(
                {
                    "code": "prop_in_cast_age_state",
                    "path": path,
                    "message": f"Prop id {raw} cannot be cast_age_state",
                    "severity": "error",
                    "value": raw,
                }
            )
            return None
        remarks.append(
            {
                "code": "invalid_cast_age_state",
                "path": path,
                "message": f"Expected cast_* id or object, got {raw!r}",
                "severity": "warning",
                "value": raw,
            }
        )
        return None
    if not isinstance(raw, dict):
        remarks.append(
            {
                "code": "invalid_cast_age_state",
                "path": path,
                "message": f"cast_age_state must be object or cast_* string, got {type(raw).__name__}",
                "severity": "warning",
            }
        )
        return None
    cid = raw.get("cast_id") or raw.get("id")
    if is_prop_id(str(cid) if cid else ""):
        remarks.append(
            {
                "code": "prop_in_cast_age_state",
                "path": f"{path}.cast_id",
                "message": f"Prop id {cid} cannot be cast_age_state",
                "severity": "error",
                "value": cid,
            }
        )
        return None
    if not cid or not is_cast_id(str(cid)):
        remarks.append(
            {
                "code": "invalid_cast_age_state",
                "path": f"{path}.cast_id",
                "message": f"Missing or invalid cast_id in cast_age_state: {cid!r}",
                "severity": "warning",
                "value": cid,
            }
        )
        return None
    # age_id / state_id are pointer FKs (never use bare "id" for age — that is cast_id on some models)
    age_id = _pointer_id_value(raw.get("age_id") if "age_id" in raw else raw.get("age"))
    state_id = _pointer_id_value(raw.get("state_id") if "state_id" in raw else raw.get("state"))
    out: dict[str, Any] = {
        "cast_id": str(cid),
        "age_id": age_id,
        "state_id": state_id,
    }
    # Preserve optional staging fields if present (frames)
    for k in (
        "action",
        "position",
        "appearance_note",
        "interactions",
        "interaction_with",
        "pose",
        "facing",
        "ground_depth",
    ):
        if k in raw and raw[k] is not None:
            out[k] = raw[k]
    # Promote flat depth/facing/pose into position when only flats were provided
    pos = out.get("position") if isinstance(out.get("position"), dict) else {}
    if not isinstance(pos, dict):
        pos = {}
    for flat, canon in (
        ("ground_depth", "ground_depth"),
        ("depth", "ground_depth"),
        ("facing", "facing"),
        ("pose", "pose"),
    ):
        if raw.get(flat) is not None and not pos.get(canon):
            pos[canon] = raw.get(flat)
    # Plan names depth alongside ground_depth; normalize facing to 6-direction enum when possible
    if pos.get("ground_depth") and not pos.get("depth"):
        pos["depth"] = pos["ground_depth"]
    if pos.get("depth") and not pos.get("ground_depth"):
        pos["ground_depth"] = pos["depth"]
    facing_canon = normalize_facing_direction(pos.get("facing"))
    if facing_canon:
        pos["facing"] = facing_canon
    if pos:
        out["position"] = pos
    # Normalize interaction_with shape when present
    iw = out.get("interaction_with")
    if isinstance(iw, dict):
        cast_i = iw.get("cast") if iw.get("cast") is not None else iw.get("casts")
        prop_i = iw.get("prop") if iw.get("prop") is not None else iw.get("props")
        if isinstance(cast_i, str):
            cast_i = [cast_i]
        if isinstance(prop_i, str):
            prop_i = [prop_i]
        out["interaction_with"] = {
            "cast": list(cast_i or []),
            "environment": iw.get("environment") or iw.get("env") or "",
            "prop": list(prop_i or []),
        }
    return out


def normalize_prop_state(raw: Any, remarks: list[dict[str, Any]] | None = None, path: str = "prop_state") -> dict[str, Any] | None:
    """Normalize a prop_state pointer: {prop_id, state_id?}."""
    remarks = remarks if remarks is not None else []
    if raw is None:
        return None
    if isinstance(raw, str):
        if is_prop_id(raw):
            return {"prop_id": raw, "state_id": None}
        if is_cast_id(raw):
            remarks.append(
                {
                    "code": "cast_in_prop_state",
                    "path": path,
                    "message": f"Cast id {raw} cannot be prop_state",
                    "severity": "error",
                    "value": raw,
                }
            )
            return None
        remarks.append(
            {
                "code": "invalid_prop_state",
                "path": path,
                "message": f"Expected prop_* id or object, got {raw!r}",
                "severity": "warning",
                "value": raw,
            }
        )
        return None
    if not isinstance(raw, dict):
        remarks.append(
            {
                "code": "invalid_prop_state",
                "path": path,
                "message": f"prop_state must be object or prop_* string, got {type(raw).__name__}",
                "severity": "warning",
            }
        )
        return None
    pid = raw.get("prop_id") or raw.get("id")
    if is_cast_id(str(pid) if pid else ""):
        remarks.append(
            {
                "code": "cast_in_prop_state",
                "path": f"{path}.prop_id",
                "message": f"Cast id {pid} cannot be prop_state",
                "severity": "error",
                "value": pid,
            }
        )
        return None
    if not pid or not is_prop_id(str(pid)):
        remarks.append(
            {
                "code": "invalid_prop_state",
                "path": f"{path}.prop_id",
                "message": f"Missing or invalid prop_id in prop_state: {pid!r}",
                "severity": "warning",
                "value": pid,
            }
        )
        return None
    out: dict[str, Any] = {
        "prop_id": str(pid),
        "state_id": raw.get("state_id") or raw.get("state") or None,
    }
    for k in ("note", "appearance_note", "action"):
        if k in raw and raw[k] is not None:
            out[k] = raw[k]
    return out


def normalize_cast_age_state_list(raw: Any, remarks: list[dict[str, Any]] | None = None, path: str = "cast_age_state") -> list[dict[str, Any]]:
    remarks = remarks if remarks is not None else []
    if raw is None:
        return []
    if not isinstance(raw, list):
        raw = [raw]
    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw):
        ptr = normalize_cast_age_state(item, remarks, f"{path}[{i}]")
        if ptr:
            out.append(ptr)
    return out


def normalize_prop_state_list(raw: Any, remarks: list[dict[str, Any]] | None = None, path: str = "prop_state") -> list[dict[str, Any]]:
    remarks = remarks if remarks is not None else []
    if raw is None:
        return []
    if not isinstance(raw, list):
        raw = [raw]
    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw):
        ptr = normalize_prop_state(item, remarks, f"{path}[{i}]")
        if ptr:
            out.append(ptr)
    return out


def extract_cast_ids(raw: Any) -> list[str]:
    """Pull cast_* ids from bare strings, cast_age_state objects, or mixed lists."""
    ids: list[str] = []
    if raw is None:
        return ids
    items = raw if isinstance(raw, list) else [raw]
    for item in items:
        if isinstance(item, str) and is_cast_id(item):
            ids.append(item)
        elif isinstance(item, dict):
            cid = item.get("cast_id") or item.get("id")
            if cid and is_cast_id(str(cid)):
                ids.append(str(cid))
    # stable unique order
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def extract_prop_ids(raw: Any) -> list[str]:
    """Pull prop_* ids from bare strings, prop_state objects, or mixed lists."""
    ids: list[str] = []
    if raw is None:
        return ids
    items = raw if isinstance(raw, list) else [raw]
    for item in items:
        if isinstance(item, str) and is_prop_id(item):
            ids.append(item)
        elif isinstance(item, dict):
            pid = item.get("prop_id") or item.get("id")
            if pid and is_prop_id(str(pid)):
                ids.append(str(pid))
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def normalize_space_zone(raw: Any, zone: str) -> dict[str, Any] | None:
    """Normalize beat-event interior/exterior → sub_location pointer."""
    if raw is None or raw == "" or raw is False:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        return {"sub_location": {"id": None, "name": text}}
    if not isinstance(raw, dict):
        return None
    sub = raw.get("sub_location")
    if sub is None and (raw.get("id") or raw.get("name") or raw.get("sub_location_id")):
        sub = {
            "id": raw.get("id") or raw.get("sub_location_id"),
            "name": raw.get("name") or raw.get("sub_location_name"),
        }
    if sub is None:
        # empty object → null
        if not any(raw.get(k) for k in ("sub_locations", "name", "id")):
            return None
        subs = raw.get("sub_locations")
        if isinstance(subs, list) and subs:
            sub = subs[0]
    if isinstance(sub, str):
        return {"sub_location": {"id": None, "name": sub}}
    if isinstance(sub, dict):
        sid = sub.get("id") or sub.get("sub_location_id")
        name = sub.get("name") or sub.get("label") or sub.get("sub_location_name")
        if not sid and not name:
            return None
        return {"sub_location": {"id": sid, "name": name}}
    return None


def normalize_event_space(event: dict[str, Any]) -> dict[str, Any]:
    """Ensure event has normalized interior/exterior sub_location slots (one side typically set)."""
    e = dict(event or {})
    interior = normalize_space_zone(e.get("interior"), "interior")
    exterior = normalize_space_zone(e.get("exterior"), "exterior")
    # Accept nested space / place blobs
    space = e.get("space") if isinstance(e.get("space"), dict) else None
    if space:
        zone = str(space.get("zone") or "").lower()
        sub = {
            "id": space.get("sub_location_id") or (space.get("sub_location") or {}).get("id"),
            "name": space.get("sub_location_name") or (space.get("sub_location") or {}).get("name"),
        }
        if zone == "interior" or (not zone and space.get("interior")):
            interior = normalize_space_zone({"sub_location": sub}, "interior") or interior
        elif zone == "exterior" or (not zone and space.get("exterior")):
            exterior = normalize_space_zone({"sub_location": sub}, "exterior") or exterior
        elif sub.get("id") or sub.get("name"):
            # default exterior if only outdoor-ish name
            exterior = normalize_space_zone({"sub_location": sub}, "exterior") or exterior
    e["interior"] = interior
    e["exterior"] = exterior
    return e


def normalize_sub_location_pointer(raw: Any) -> dict[str, Any] | None:
    """Normalize a scene/beat sub_location pointer under a main location."""
    if raw is None or raw == "" or raw is False:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.startswith("subloc_"):
            return {"id": text, "name": text}
        return {"id": None, "name": text}
    if not isinstance(raw, dict):
        return None
    # Nested {sub_location: {...}}
    if isinstance(raw.get("sub_location"), dict):
        return normalize_sub_location_pointer(raw.get("sub_location"))
    sid = raw.get("id") or raw.get("sub_location_id")
    name = raw.get("name") or raw.get("label") or raw.get("sub_location_name")
    if not sid and not name:
        return None
    out: dict[str, Any] = {"id": sid, "name": name}
    zone = raw.get("zone") or raw.get("space")
    if zone in ("interior", "exterior"):
        out["zone"] = zone
    mid = raw.get("main_location_id") or raw.get("location_id")
    if mid and str(mid).startswith("loc_"):
        out["main_location_id"] = str(mid)
    return out


def normalize_scene_sub_locations(
    raw: Any,
    *,
    main_locations: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize scene entities sub_location list (plan: main_location → sub_location)."""
    out: list[dict[str, Any]] = []
    if raw is None:
        return out
    items = raw if isinstance(raw, list) else [raw]
    default_main = (main_locations or [None])[0]
    for item in items:
        if isinstance(item, dict) and (
            item.get("main_location_id")
            or item.get("location_id")
            or item.get("main_location")
            or item.get("sub_location")
            or item.get("zone")
        ):
            mid = (
                item.get("main_location_id")
                or item.get("location_id")
                or item.get("main_location")
                or default_main
            )
            if isinstance(mid, dict):
                mid = mid.get("id") or mid.get("location_id")
            zone = item.get("zone")
            sub = normalize_sub_location_pointer(
                item.get("sub_location") if "sub_location" in item else item
            )
            if not sub and (item.get("id") or item.get("name")):
                sub = normalize_sub_location_pointer(item)
            if not sub:
                continue
            entry: dict[str, Any] = {
                "main_location_id": str(mid) if mid else None,
                "sub_location": {"id": sub.get("id"), "name": sub.get("name")},
            }
            if zone in ("interior", "exterior"):
                entry["zone"] = zone
            elif sub.get("zone") in ("interior", "exterior"):
                entry["zone"] = sub.get("zone")
            out.append(entry)
            continue
        sub = normalize_sub_location_pointer(item)
        if not sub:
            continue
        entry = {
            "main_location_id": sub.get("main_location_id") or default_main,
            "sub_location": {"id": sub.get("id"), "name": sub.get("name")},
        }
        if sub.get("zone") in ("interior", "exterior"):
            entry["zone"] = sub.get("zone")
        out.append(entry)
    return out


def normalize_scene_entities(entities: Any, remarks: list[dict[str, Any]] | None = None, path: str = "entities") -> dict[str, Any]:
    """Normalize scene/beat entity bags to cast_age_state + prop_state + main_locations + sub_locations."""
    remarks = remarks if remarks is not None else []
    e = dict(entities or {}) if isinstance(entities, dict) else {}

    # Cast: prefer cast_age_state, fall back to cast / present
    cast_raw = e.get("cast_age_state")
    if cast_raw is None:
        cast_raw = e.get("cast")
    if cast_raw is None and isinstance(e.get("present"), list):
        cast_raw = e.get("present")
    cast_list = normalize_cast_age_state_list(cast_raw, remarks, f"{path}.cast_age_state")

    # Props: prefer prop_state, fall back to props / props_present
    prop_raw = e.get("prop_state")
    if prop_raw is None:
        prop_raw = e.get("props")
    if prop_raw is None:
        prop_raw = e.get("props_present")
    prop_list = normalize_prop_state_list(prop_raw, remarks, f"{path}.prop_state")

    # Main locations: prefer main_locations, fall back to main_location / locations / location
    loc_raw = e.get("main_locations")
    if loc_raw is None:
        loc_raw = e.get("main_location")
    if loc_raw is None:
        loc_raw = e.get("locations")
    if loc_raw is None:
        loc_raw = e.get("location")
    locations: list[str] = []

    def _append_loc_id(item: Any) -> None:
        if isinstance(item, str) and item.startswith("loc_"):
            if item not in locations:
                locations.append(item)
        elif isinstance(item, dict):
            lid = item.get("id") or item.get("location_id") or item.get("main_location_id")
            if lid and str(lid).startswith("loc_") and str(lid) not in locations:
                locations.append(str(lid))

    if isinstance(loc_raw, list):
        for item in loc_raw:
            _append_loc_id(item)
    elif isinstance(loc_raw, str) and loc_raw.startswith("loc_"):
        locations = [loc_raw]
    elif isinstance(loc_raw, dict):
        # Schema allows main_location object alias: {"id":"loc_3","name":"Room"}
        _append_loc_id(loc_raw)

    # Sub-locations (plan: main_location → sub_location on scene entities)
    sub_raw = e.get("sub_locations")
    if sub_raw is None:
        sub_raw = e.get("sub_location")
    # Nested under main_location object(s) — always capture loc id from object form
    if isinstance(e.get("main_location"), dict):
        ml = e.get("main_location") or {}
        _append_loc_id(ml)
        if sub_raw is None and (ml.get("sub_location") or ml.get("sub_locations")):
            sub_raw = ml.get("sub_locations") if ml.get("sub_locations") is not None else {
                "main_location_id": ml.get("id") or ml.get("location_id") or ml.get("main_location_id"),
                "sub_location": ml.get("sub_location"),
                "zone": ml.get("zone"),
            }
    sub_locations = normalize_scene_sub_locations(sub_raw, main_locations=locations)
    # Pull main ids from sub_location pointers
    for sub in sub_locations:
        mid = sub.get("main_location_id")
        if mid and str(mid).startswith("loc_") and mid not in locations:
            locations.append(str(mid))

    # Legacy present list may mix cast objects and prop ids — already handled if cast_raw was present
    # If props leaked into cast_age_state path via bare prop in present, _clean_present style recovery:
    # also scan original present for prop strings when prop_list empty
    if not prop_list and isinstance(e.get("present"), list):
        for item in e["present"]:
            if isinstance(item, str) and is_prop_id(item):
                ptr = normalize_prop_state(item, remarks, f"{path}.present")
                if ptr:
                    prop_list.append(ptr)
            elif isinstance(item, dict):
                cid = item.get("cast_id") or item.get("id")
                if is_prop_id(str(cid) if cid else ""):
                    ptr = normalize_prop_state(
                        {"prop_id": cid, "state_id": item.get("state_id")},
                        remarks,
                        f"{path}.present",
                    )
                    if ptr:
                        prop_list.append(ptr)

    out = {
        "cast_age_state": cast_list,
        "prop_state": prop_list,
        "main_locations": locations,
        "locations": locations,  # legacy alias
        "sub_locations": sub_locations,
        # Compatibility mirrors for older consumers
        "cast": cast_list,
        "props": prop_list,
        "props_present": [p["prop_id"] for p in prop_list],
        "present": cast_list,
    }
    # Preserve interactions if present (beat events)
    if "interactions" in e:
        out["interactions"] = e.get("interactions")
    return out


def normalize_scene_ids(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for i, sc in enumerate(scenes, start=1):
        s = dict(sc)
        s["number"] = int(s.get("number") or i)
        s["id"] = scene_id(s["number"])
        if s.get("entities") is not None:
            s["entities"] = normalize_scene_entities(s.get("entities"), path=f"scenes[{i-1}].entities")
        out.append(s)
    return out


def _clean_present(present: list[Any], remarks: list[dict[str, Any]], path: str) -> tuple[list[dict], list[str]]:
    """Split cast present vs mis-slotted props; return cast_age_state list + prop ids found."""
    cast_present: list[dict[str, Any]] = []
    props_found: list[str] = []
    for j, entry in enumerate(present or []):
        if isinstance(entry, str):
            if is_prop_id(entry):
                props_found.append(entry)
                remarks.append(
                    {
                        "code": "prop_in_cast_slot",
                        "path": f"{path}[{j}]",
                        "message": f"Prop id {entry} was listed in cast present; moved to prop_state",
                        "severity": "warning",
                        "value": entry,
                    }
                )
                continue
            ptr = normalize_cast_age_state(entry, remarks, f"{path}[{j}]")
            if ptr:
                cast_present.append(ptr)
            continue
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
        # Explicit prop_state shaped object in present list
        if entry.get("prop_id") or is_prop_id(str(entry.get("id") or "")):
            pid = entry.get("prop_id") or entry.get("id")
            props_found.append(str(pid))
            remarks.append(
                {
                    "code": "prop_in_cast_slot",
                    "path": f"{path}[{j}]",
                    "message": f"Prop id {pid} was listed in cast present; moved to prop_state",
                    "severity": "warning",
                    "value": pid,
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
                    "message": f"Prop id {cid} was listed in cast present; moved to prop_state",
                    "severity": "warning",
                    "value": cid,
                }
            )
            continue
        ptr = normalize_cast_age_state(entry, remarks, f"{path}[{j}]")
        if ptr:
            cast_present.append(ptr)
    return cast_present, props_found


def normalize_dialogue_block(
    raw: Any,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "dialogue_block",
    cast_name_by_id: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """
    Normalize dialogue into ordered speaker-blocked lines:
      {order, speaker_id, speaker_name, line, direction?, excerpt?, style?,
       cast_age_state?}
    Accepts legacy shapes: plain strings, {speaker,line}, {speaker_id,line}, etc.

    `style` and `cast_age_state` are carried through rather than rebuilt. This
    used to emit a fixed six-key line, which silently discarded both: a comic
    panel's lettering register — the whole `balloon | caption | thought |
    whisper | burst | off_panel` vocabulary `pages.py` assigns — never survived
    into the graph, and neither did the speaker's appearance pointer. The page
    phase validates `style` against `LETTERING_STYLES` before writing it, so
    the contract here is only not to destroy it.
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

        row = {
            "order": order_i,
            "speaker_id": speaker_id if is_cast_id(speaker_id) else speaker_id,
            "speaker_name": speaker_name or (speaker_id if speaker_id else "UNKNOWN"),
            "line": line,
            "direction": direction,
            "excerpt": excerpt,
        }
        style = str(entry.get("style") or "").strip().lower()
        if style:
            row["style"] = style
        appearance = entry.get("cast_age_state")
        if isinstance(appearance, dict) and appearance.get("cast_id"):
            row["cast_age_state"] = appearance
        out.append(row)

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


DEPTH_RINGS = ("near", "mid", "far")

_DEPTH_RING_ALIASES: dict[str, str] = {
    "near": "near",
    "close": "near",
    "foreground": "near",
    "fore": "near",
    "front": "near",
    "mid": "mid",
    "middle": "mid",
    "mid-ground": "mid",
    "midground": "mid",
    "medium": "mid",
    "far": "far",
    "back": "far",
    "background": "far",
    "distant": "far",
    "rear": "far",
}


def normalize_depth_ring(raw: Any) -> str | None:
    """One of `near` / `mid` / `far`, or None when the value does not name one.

    The alias table is kept — `foreground` and `near` are two words for one
    ring, and reading them the same way is parsing. The substring scan that
    followed it is gone: it resolved `"close to camera"` and would resolve any
    sentence that happened to contain one of these words, which is guessing at
    a placement rather than reading one.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower().replace("_", "-")
    return _DEPTH_RING_ALIASES.get(text)


def _coerce_bool(raw: Any, default: bool = True) -> bool:
    """Strict-ish bool: the string 'false' must not read as True."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in ("false", "no", "0", "off", "none", ""):
            return False
        if text in ("true", "yes", "1", "on"):
            return True
    return default


def normalize_beat_staging(
    raw: Any,
    *,
    events: list[dict[str, Any]],
    remarks: list[dict[str, Any]] | None = None,
    path: str = "staging",
    id_map: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    """Beat-level blocking: placements persist across the beat's events.

    Placement sector/facing use the six-direction enum shared with sub_location
    views and camera facing. A position change is legal only via a transition.
    Returns None when the beat carries no usable staging.
    """
    remarks = remarks if remarks is not None else []
    blob = raw if isinstance(raw, dict) else {}

    placements: list[dict[str, Any]] = []
    seen_cast: set[str] = set()
    for idx, item in enumerate(blob.get("placements") or []):
        if not isinstance(item, dict):
            continue
        cast_id = item.get("cast_id") or item.get("id")
        if not isinstance(cast_id, str) or not cast_id.startswith("cast_"):
            remarks.append(
                {
                    "code": "staging_placement_dropped",
                    "path": f"{path}.placements[{idx}]",
                    "message": f"Placement without a cast_* id dropped: {cast_id!r}",
                    "severity": "warning",
                }
            )
            continue
        if cast_id in seen_cast:
            remarks.append(
                {
                    "code": "staging_placement_duplicate",
                    "path": f"{path}.placements[{idx}]",
                    "message": f"Duplicate placement for {cast_id}; keeping the first",
                    "severity": "warning",
                }
            )
            continue
        seen_cast.add(cast_id)
        out: dict[str, Any] = {"cast_id": cast_id}
        for key in ("age_id", "state_id", "pose"):
            if item.get(key):
                out[key] = item.get(key)
        raw_sector = item.get("sector")
        if raw_sector is None and isinstance(item.get("position"), str):
            raw_sector = item.get("position")
        sector = normalize_facing_direction(raw_sector if isinstance(raw_sector, str) else None)
        facing = normalize_facing_direction(item.get("facing"))
        depth = normalize_depth_ring(item.get("depth_ring") or item.get("depth"))
        if sector:
            out["sector"] = sector
        else:
            remarks.append(
                {
                    "code": "staging_sector_missing",
                    "path": f"{path}.placements[{idx}].sector",
                    "message": f"{cast_id} has no resolvable sector; screen position cannot be derived",
                    "severity": "warning",
                }
            )
        if facing:
            out["facing"] = facing
        if depth:
            out["depth_ring"] = depth
        else:
            # This used to substitute `mid` for anything unreadable, so a
            # placement the beat never gave a depth — or gave an unmappable one
            # — arrived downstream looking like a deliberate mid-ground choice.
            # An absent depth is now absent, and says so.
            remarks.append(
                {
                    "code": "staging_depth_missing",
                    "path": f"{path}.placements[{idx}].depth_ring",
                    "message": (
                        f"{cast_id} has no resolvable depth_ring "
                        f"({item.get('depth_ring') or item.get('depth')!r}); expected one of "
                        + " / ".join(DEPTH_RINGS)
                    ),
                    "severity": "warning",
                }
            )
        out["in_room"] = _coerce_bool(item.get("in_room"), True)
        placements.append(out)

    event_ids = [str(e.get("id")) for e in events if e.get("id")]
    remap = id_map or {}

    def resolve_anchor(value: Any) -> str | None:
        """Accept an authored event id even after normalize rewrote it."""
        if not isinstance(value, str) or not value:
            return None
        if value in event_ids:
            return value
        mapped = remap.get(value)
        return mapped if mapped in event_ids else None
    transitions: list[dict[str, Any]] = []
    for idx, item in enumerate(blob.get("transitions") or []):
        if not isinstance(item, dict):
            continue
        cast_id = item.get("cast_id")
        if not isinstance(cast_id, str) or not cast_id.startswith("cast_"):
            continue
        during = resolve_anchor(item.get("during_event_id"))
        after = resolve_anchor(item.get("after_event_id"))
        if not during and not after:
            remarks.append(
                {
                    "code": "staging_transition_unanchored",
                    "path": f"{path}.transitions[{idx}]",
                    "message": (
                        f"Transition for {cast_id} names no event in this beat; dropped"
                    ),
                    "severity": "warning",
                }
            )
            continue
        entry: dict[str, Any] = {"cast_id": cast_id, "during_event_id": during, "after_event_id": after}
        to_sector = normalize_facing_direction(item.get("to_sector"))
        to_depth = normalize_depth_ring(item.get("to_depth_ring"))
        to_facing = normalize_facing_direction(item.get("to_facing"))
        if to_sector:
            entry["to_sector"] = to_sector
        if to_depth:
            entry["to_depth_ring"] = to_depth
        if to_facing:
            entry["to_facing"] = to_facing
        if not (to_sector or to_depth or to_facing):
            remarks.append(
                {
                    "code": "staging_transition_empty",
                    "path": f"{path}.transitions[{idx}]",
                    "message": f"Transition for {cast_id} changes nothing; dropped",
                    "severity": "info",
                }
            )
            continue
        if item.get("reason"):
            entry["reason"] = item.get("reason")
        if cast_id not in seen_cast:
            remarks.append(
                {
                    "code": "staging_transition_unplaced",
                    "path": f"{path}.transitions[{idx}]",
                    "message": f"Transition moves {cast_id}, which has no placement on this beat",
                    "severity": "warning",
                }
            )
        transitions.append(entry)

    # Every cast present in any event needs somewhere to stand.
    present_ids: list[str] = []
    for e in events:
        for row in ((e.get("entities") or {}).get("cast_age_state") or []):
            cid = row.get("cast_id") if isinstance(row, dict) else row
            if isinstance(cid, str) and cid.startswith("cast_") and cid not in present_ids:
                present_ids.append(cid)
    unplaced = [c for c in present_ids if c not in seen_cast]
    if unplaced and placements:
        remarks.append(
            {
                "code": "staging_cast_unplaced",
                "path": f"{path}.placements",
                "message": "Cast present in events but not placed: " + ", ".join(unplaced),
                "severity": "warning",
            }
        )

    sub_id = blob.get("sub_location_id")
    if not isinstance(sub_id, str) or not sub_id:
        sub_id = None
        for e in events:
            for zone in ("interior", "exterior"):
                z = e.get(zone)
                if isinstance(z, dict):
                    sl = z.get("sub_location") if isinstance(z.get("sub_location"), dict) else z
                    if isinstance(sl, dict) and sl.get("id"):
                        sub_id = str(sl.get("id"))
                        break
            if sub_id:
                break

    if not placements and not transitions and not sub_id:
        return None
    return {
        "sub_location_id": sub_id,
        "placements": placements,
        "transitions": transitions,
    }


def placement_at_event(
    staging: dict[str, Any] | None,
    cast_id: str,
    event_id_str: str,
    *,
    event_order: list[str] | None = None,
) -> dict[str, Any] | None:
    """Resolve a cast placement as of one event, applying transitions in order.

    This is the persistence rule: a placement holds for every event in the beat
    until a transition moves it. `during_event_id` takes effect on that event;
    `after_event_id` takes effect on the events following it.
    """
    if not isinstance(staging, dict):
        return None
    base = next(
        (dict(p) for p in (staging.get("placements") or []) if p.get("cast_id") == cast_id),
        None,
    )
    if base is None:
        return None
    order = event_order or []
    try:
        target_index = order.index(event_id_str)
    except ValueError:
        target_index = len(order) - 1 if order else 0

    def anchor_index_of(tr: dict[str, Any]) -> int | None:
        anchor = tr.get("during_event_id") or tr.get("after_event_id")
        return order.index(anchor) if anchor in order else None

    ordered_transitions = sorted(
        (
            tr
            for tr in (staging.get("transitions") or [])
            if tr.get("cast_id") == cast_id and anchor_index_of(tr) is not None
        ),
        key=lambda tr: (anchor_index_of(tr), 0 if tr.get("during_event_id") else 1),
    )
    for tr in ordered_transitions:
        anchor_index = anchor_index_of(tr)
        applies = (
            anchor_index <= target_index
            if tr.get("during_event_id")
            else anchor_index < target_index
        )
        if not applies:
            continue
        if tr.get("to_sector"):
            base["sector"] = tr["to_sector"]
        if tr.get("to_depth_ring"):
            base["depth_ring"] = tr["to_depth_ring"]
        if tr.get("to_facing"):
            base["facing"] = tr["to_facing"]
    return base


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
        # Prefer main_location_id; keep location_id as legacy alias
        main_loc = b.get("main_location_id") or b.get("location_id")
        if main_loc:
            b["main_location_id"] = main_loc
            b["location_id"] = main_loc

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
            e = normalize_event_space(e)

            # Normalize present bags: cast_age_state + prop_state (with legacy present/props_present)
            entities_raw = dict(e.get("entities") or {})
            present_blob = entities_raw.get("present")
            # Support nested {present: {cast_age_state, prop_state}} from schema examples
            if isinstance(present_blob, dict):
                merged = dict(entities_raw)
                if present_blob.get("cast_age_state") is not None:
                    merged["cast_age_state"] = present_blob.get("cast_age_state")
                if present_blob.get("prop_state") is not None:
                    merged["prop_state"] = present_blob.get("prop_state")
                # also allow present.present list
                if isinstance(present_blob.get("present"), list):
                    merged["present"] = present_blob.get("present")
                entities_raw = merged
            entities = normalize_scene_entities(
                entities_raw,
                remarks,
                path=f"beats[{i-1}].events[{j-1}].entities",
            )
            # If legacy present list had mis-slotted props, fold through _clean_present too
            if isinstance(present_blob, list):
                cast_present, props_found = _clean_present(
                    present_blob, remarks, f"beats[{i-1}].events[{j-1}].entities.present"
                )
                # Prefer cleaned cast list if richer
                if cast_present:
                    entities["cast_age_state"] = cast_present
                    entities["present"] = cast_present
                    entities["cast"] = cast_present
                for pid in props_found:
                    if pid not in entities["props_present"]:
                        entities["props_present"].append(pid)
                    if not any(p.get("prop_id") == pid for p in entities["prop_state"]):
                        entities["prop_state"].append({"prop_id": pid, "state_id": None})
                        entities["props"] = entities["prop_state"]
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

        # Beat-level blocking — frames inherit these placements rather than re-authoring them
        staging = normalize_beat_staging(
            b.get("staging"),
            events=events_out,
            remarks=remarks,
            path=f"beats[{i-1}].staging",
            id_map=id_map,
        )
        if staging is not None:
            b["staging"] = staging
        else:
            b.pop("staging", None)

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
        # The inverse: lines on the beat that no event claims.
        #
        # A beat's block is a rollup — a summary of what its events say, built
        # above for the wiki. It is not an authoring slot, and dialogue written
        # there names no moment, so nothing downstream can decide which shot
        # speaks it. The frame builder places these on the beat's first event so
        # they are not lost, but that is a guess standing in for an assignment.
        #
        # Reported per beat, naming the lines, because this remark is carried
        # into the next beat pass as feedback: an agent told which lines have no
        # event can put them on one, which is the actual fix.
        if beat_dg and not event_dg_accum and (b.get("events") or []):
            unassigned = [ln.get("line") for ln in beat_dg if ln.get("line")]
            remarks.append(
                {
                    "code": "beat_dialogue_unassigned",
                    "path": f"beats[{i-1}].dialogue_block",
                    "message": (
                        f"{len(unassigned)} line(s) sit on the beat and on none of its "
                        f"{len(b.get('events') or [])} events, so no shot is named as speaking "
                        "them. Put each line on the event that speaks it: "
                        + "; ".join(repr(line[:60]) for line in unassigned[:4])
                        + ("; …" if len(unassigned) > 4 else "")
                    ),
                    # An error, not a note. The bar here is "output the projection
                    # could not use", and this is exactly that: the frame builder
                    # has to guess which shot speaks. Only errors are carried back
                    # into the next pass, and being told is the whole point — an
                    # agent that learns which lines have no event can put them on
                    # one, which is the fix a fallback only papers over.
                    "severity": "error",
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

    # Prefer structured visible: {cast_age_state, prop_state}
    visible_block = f.get("visible") if isinstance(f.get("visible"), dict) else {}
    cast_vis_raw = visible_block.get("cast_age_state") if visible_block else None
    if cast_vis_raw is None:
        cast_vis_raw = f.get("entities_visible") or f.get("visible_cast_age_state")
    prop_vis_raw = visible_block.get("prop_state") if visible_block else None
    if prop_vis_raw is None:
        prop_vis_raw = f.get("props_visible") or f.get("prop_state")

    cast_visible = normalize_cast_age_state_list(
        cast_vis_raw, remarks, path=f"frame.{event_id_str}.visible.cast_age_state"
    )
    # Recover props mis-slotted into entities_visible
    props_visible = normalize_prop_state_list(
        prop_vis_raw, remarks, path=f"frame.{event_id_str}.visible.prop_state"
    )
    cleaned_cast: list[dict[str, Any]] = []
    for j, ent in enumerate(cast_visible):
        cid = ent.get("cast_id")
        if is_prop_id(str(cid) if cid else ""):
            props_visible.append({"prop_id": str(cid), "state_id": ent.get("state_id")})
            remarks.append(
                {
                    "code": "prop_in_frame_cast_slot",
                    "path": f"frame.{event_id_str}.entities_visible[{j}]",
                    "message": f"Moved prop {cid} from entities_visible to prop_state",
                    "severity": "warning",
                }
            )
            continue
        cleaned_cast.append(ent)

    f["visible"] = {
        "cast_age_state": cleaned_cast,
        "prop_state": props_visible,
    }
    # Compatibility mirrors
    f["entities_visible"] = cleaned_cast
    f["props_visible"] = props_visible

    # Camera shot tech (angle/focus/focal) + optional facing enum on camera for wire compat.
    # Independent graph edge for camera → sublocation direction view is camera_facing_direction.
    cam = f.get("camera") if isinstance(f.get("camera"), dict) else {}
    if not isinstance(cam, dict):
        cam = {}
    cam.setdefault("angle", cam.get("angle") or "eye level")
    cam.setdefault("focus", cam.get("focus") or "primary action")
    if cam.get("focal_length") is None and f.get("focal_length") is not None:
        cam["focal_length"] = f.get("focal_length")

    # Harvest independent camera_facing_direction edge if agent already emitted it
    cfd_raw = f.get("camera_facing_direction")
    if cfd_raw is None and isinstance(f.get("edges"), dict):
        cfd_raw = f["edges"].get("camera_facing_direction")
    if not isinstance(cfd_raw, dict):
        cfd_raw = {}
    facing_raw = (
        cfd_raw.get("direction")
        or cfd_raw.get("facing_direction")
        or cfd_raw.get("facing")
        or cam.get("facing_direction")
        or cam.get("camera_facing_direction")
        or cam.get("facing")
        or cam.get("direction")
        or f.get("facing_direction")
        or cfd_raw.get("view")  # allow bare north_view selection
    )
    facing_canon = normalize_facing_direction(facing_raw)
    view_field = None
    if isinstance(cfd_raw.get("view"), str) and cfd_raw.get("view").strip().endswith("_view"):
        view_field = cfd_raw.get("view").strip()
        if not facing_canon:
            facing_canon = normalize_facing_direction(view_field)
    # A facing that does not resolve builds no edge, so the shot points at none
    # of the sub_location's six views and is composed against no set at all —
    # the whole location enrichment reaches that frame not at all. Nothing
    # reported it: there was no flag code for it in normalize, continuity or
    # staging, and the unreadable string stayed on `camera.facing_direction`,
    # so the graph carried an off-enum value in a field the vocabulary contract
    # calls closed. The composition contract calls this the frame's one spatial
    # decision; losing it silently is the most expensive silence available here.
    if not facing_canon and str(facing_raw or "").strip():
        remarks.append(
            {
                "code": "camera_facing_unresolved",
                "path": f"{event_id_str}/camera.facing_direction",
                "message": (
                    f"camera faces {str(facing_raw).strip()!r}, which is not one of "
                    + " / ".join(DIRECTION_ENUM)
                    + " — no directional view is selected, so this shot is composed against "
                    "none of the sub_location's six views"
                ),
                "severity": "error",
            }
        )
    elif facing_canon and str(facing_raw or "").strip().lower() in _LOSSY_DIRECTION_ALIASES:
        # It resolved, but to a different direction than the word names. Most of
        # the alias table is synonyms — `ne` and `north-east` *are* northeast —
        # but this plan vocabulary has no pure east or west, so those two are
        # folded onto the nearest diagonal. That is a real wall of a real room
        # and not the one that was asked for, and it happened silently.
        remarks.append(
            {
                "code": "camera_facing_coerced",
                "path": f"{event_id_str}/camera.facing_direction",
                "message": (
                    f"camera faces {str(facing_raw).strip()!r}, read as {facing_canon!r} — this "
                    "plan has six directions and no pure east or west, so the shot is composed "
                    "against a different wall than the word names"
                ),
                "severity": "warning",
            }
        )
    if facing_canon:
        cam["facing_direction"] = facing_canon
        view_field = view_field or direction_to_view_field(facing_canon)
    if view_field:
        # Skeleton edge — resolve_frame_camera_sublocation_view fills description + space
        edge: dict[str, Any] = {
            "direction": facing_canon or normalize_facing_direction(view_field) or "north",
            "view": view_field,
        }
        # Preserve agent-supplied independent space pointer if present
        if isinstance(cfd_raw.get("sub_location"), dict):
            edge["sub_location"] = {
                k: cfd_raw["sub_location"].get(k)
                for k in ("id", "name")
                if cfd_raw["sub_location"].get(k)
            }
        elif cfd_raw.get("sub_location_id") or cfd_raw.get("sub_location_name"):
            edge["sub_location"] = {}
            if cfd_raw.get("sub_location_id"):
                edge["sub_location"]["id"] = cfd_raw.get("sub_location_id")
            if cfd_raw.get("sub_location_name"):
                edge["sub_location"]["name"] = cfd_raw.get("sub_location_name")
        if cfd_raw.get("zone") in ("interior", "exterior"):
            edge["zone"] = cfd_raw.get("zone")
        if cfd_raw.get("main_location_id"):
            edge["main_location_id"] = cfd_raw.get("main_location_id")
        if isinstance(cfd_raw.get("description"), str) and cfd_raw.get("description").strip():
            edge["description"] = cfd_raw.get("description").strip()
        f["camera_facing_direction"] = edge
        # Compatibility mirror under camera
        cam["sublocation_view"] = {
            "field": view_field,
            "sub_location_id": (edge.get("sub_location") or {}).get("id"),
            "sub_location_name": (edge.get("sub_location") or {}).get("name"),
            "zone": edge.get("zone"),
            "description": edge.get("description") or "",
        }
    f["camera"] = cam

    # Space assignment may be present (from beat event or model)
    if f.get("assigned_by_beat") or f.get("interior") is not None or f.get("exterior") is not None:
        assigned = dict(f.get("assigned_by_beat") or {})
        if f.get("interior") is not None and "interior" not in assigned:
            assigned["interior"] = f.get("interior")
        if f.get("exterior") is not None and "exterior" not in assigned:
            assigned["exterior"] = f.get("exterior")
        if f.get("main_location_id") and "main_location_id" not in assigned:
            assigned["main_location_id"] = f.get("main_location_id")
        # normalize nested zones
        if "interior" in assigned:
            assigned["interior"] = normalize_space_zone(assigned.get("interior"), "interior")
        if "exterior" in assigned:
            assigned["exterior"] = normalize_space_zone(assigned.get("exterior"), "exterior")
        f["assigned_by_beat"] = assigned

    # Speaker-blocked dialogue on frames — attach cast_age_state when speaker_id present
    dg_raw = f.get("dialogue_block")
    if dg_raw is None:
        dg_raw = f.get("dialogue_edges") or f.get("dialogue") or []
    dg = normalize_dialogue_block(
        dg_raw, remarks, path=f"frame.{event_id_str}.dialogue_block"
    )
    for line in dg:
        if not line.get("cast_age_state") and line.get("speaker_id") and is_cast_id(str(line.get("speaker_id"))):
            line["cast_age_state"] = {
                "cast_id": line.get("speaker_id"),
                "age_id": line.get("age_id"),
                "state_id": line.get("state_id"),
            }
        elif line.get("cast_age_state"):
            ptr = normalize_cast_age_state(
                line.get("cast_age_state"),
                remarks,
                path=f"frame.{event_id_str}.dialogue_block.cast_age_state",
            )
            if ptr:
                line["cast_age_state"] = ptr
                line["speaker_id"] = line.get("speaker_id") or ptr.get("cast_id")
    f["dialogue_block"] = dg
    f["dialogue_edges"] = dg
    return f


def _slug_token(value: str, fallback: str = "space") -> str:
    raw = re.sub(r"[^a-z0-9]+", "_", (value or "").lower()).strip("_")
    return raw or fallback


def _normalize_sub_location(raw: Any, index: int, zone: str) -> dict[str, Any] | None:
    """Normalize one sub_location with six directional views (NW/N/NE/SE/S/SW)."""
    if not isinstance(raw, dict):
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
            return {
                "id": f"subloc_{zone}_{index + 1:03d}",
                "name": "main",
                **{v: text for v in DIRECTIONAL_VIEWS},
            }
        return None

    name = str(raw.get("name") or raw.get("label") or f"sub_{index + 1}").strip()
    sid = str(raw.get("id") or "").strip()
    if not sid:
        sid = f"subloc_{zone}_{_slug_token(name)}_{index + 1:03d}"

    out: dict[str, Any] = {"id": sid, "name": name}
    # Canonical six-direction keys + short aliases
    key_aliases = {
        "northwest_view": ("northwest_view", "northwest", "nw", "north_west", "north-west"),
        "north_view": ("north_view", "north", "n"),
        "northeast_view": ("northeast_view", "northeast", "ne", "north_east", "north-east"),
        "southeast_view": ("southeast_view", "southeast", "se", "south_east", "south-east"),
        "south_view": ("south_view", "south", "s"),
        "southwest_view": ("southwest_view", "southwest", "sw", "south_west", "south-west"),
    }
    for canon, aliases in key_aliases.items():
        val = ""
        for a in aliases:
            if isinstance(raw.get(a), str) and raw.get(a).strip():
                val = raw.get(a).strip()
                break
        out[canon] = val

    # Legacy pure west/east → seed nearest diagonals when diagonals empty
    west_text = ""
    east_text = ""
    for a in ("west_view", "west", "w"):
        if isinstance(raw.get(a), str) and raw.get(a).strip():
            west_text = raw.get(a).strip()
            break
    for a in ("east_view", "east", "e"):
        if isinstance(raw.get(a), str) and raw.get(a).strip():
            east_text = raw.get(a).strip()
            break
    if west_text:
        if not out.get("northwest_view"):
            out["northwest_view"] = west_text
        if not out.get("southwest_view"):
            out["southwest_view"] = west_text
    if east_text:
        if not out.get("northeast_view"):
            out["northeast_view"] = east_text
        if not out.get("southeast_view"):
            out["southeast_view"] = east_text

    fallback = ""
    for k in ("description", "view", "text", "summary"):
        if isinstance(raw.get(k), str) and raw.get(k).strip():
            fallback = raw.get(k).strip()
            break
    for canon in DIRECTIONAL_VIEWS:
        if not out[canon] and fallback:
            out[canon] = fallback

    # Drop empty shells with no views at all (six-dir + legacy cardinals)
    has_any = any(out.get(v) for v in DIRECTIONAL_VIEWS) or bool(west_text or east_text)
    if not has_any:
        return None
    # Ensure all six keys exist as strings
    for canon in DIRECTIONAL_VIEWS:
        if not out.get(canon):
            sibling = next((out[v] for v in DIRECTIONAL_VIEWS if out.get(v)), "")
            out[canon] = sibling or f"[{name} — {canon.replace('_view', '')} view not detailed]"
    return out


def _zone_absent(raw: Any) -> bool:
    """True when plan boolean 'no' / n/a / false / empty means no interior or exterior."""
    if raw is None or raw is False or raw == "" or raw == {} or raw == []:
        return True
    if isinstance(raw, str) and raw.strip().lower() in {
        "n/a",
        "na",
        "no",
        "none",
        "null",
        "false",
        "absent",
        "not applicable",
    }:
        return True
    if isinstance(raw, dict):
        # Explicit boolean flag on the zone object
        flag = raw.get("applicable") if "applicable" in raw else raw.get("present")
        if flag is False:
            return True
        if str(raw.get("boolean") or "").strip().lower() in {"no", "false", "n/a"}:
            return True
    return False


def _normalize_zone(raw: Any, zone: str) -> dict[str, Any] | None:
    """Normalize interior/exterior to {description?, sub_locations: [...]} or null.

    Northstar Phase 3: boolean yes → sub_locations with six directional visual objective views
    (northwest/north/northeast/southeast/south/southwest); optional zone-level visual overview
    in `description`; boolean no → null ("n/a").
    """
    if _zone_absent(raw):
        return None
    if raw is True:
        # Boolean yes without content — leave empty shell; callers may fill later
        return {"sub_locations": []}
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        sub = _normalize_sub_location({"name": "main", "description": text}, 0, zone)
        return {"description": text, "sub_locations": [sub]} if sub else None

    if isinstance(raw, list):
        subs = []
        for i, item in enumerate(raw):
            sub = _normalize_sub_location(item, i, zone)
            if sub:
                subs.append(sub)
        return {"sub_locations": subs} if subs else None

    if not isinstance(raw, dict):
        return None

    zone_description = ""
    if isinstance(raw.get("description"), str) and raw["description"].strip():
        zone_description = raw["description"].strip()

    # Already hierarchical
    candidates = raw.get("sub_locations")
    if candidates is None:
        candidates = raw.get("sub_location")
    view_keys = DIRECTIONAL_VIEWS + _LEGACY_CARDINAL_VIEWS
    if candidates is None and any(k in raw for k in view_keys):
        # Zone itself is a single sub_location-like dict
        candidates = [raw]
        zone_description = zone_description or ""
    if candidates is None and zone_description:
        candidates = [{"name": "main", "description": zone_description}]

    if not isinstance(candidates, list):
        if isinstance(candidates, dict):
            candidates = [candidates]
        else:
            return None

    subs: list[dict[str, Any]] = []
    for i, item in enumerate(candidates):
        sub = _normalize_sub_location(item, i, zone)
        if sub:
            subs.append(sub)
    if not subs:
        return None
    out: dict[str, Any] = {"sub_locations": subs}
    if zone_description:
        out["description"] = zone_description
    return out


def _scaffold_only_zone(raw: Any, zone: str) -> dict[str, Any] | None:
    """Rebuild a zone from world scaffolds alone, views unfilled.

    Used only when enrichment produced nothing for a zone the world phase did
    declare. The spaces keep their declared ids and names and carry explicit
    "not detailed" views, so the gap is legible to a reader and to the wiki
    rather than looking like a location that simply has no inside.
    """
    if _zone_absent(raw) or not isinstance(raw, dict):
        return None
    # Read the zone exactly as widely as the phase that wrote it does
    # (`PipelineOrchestrator._iter_location_sublocs`): `sub_locations` or the
    # singular `sub_location`, one dict or a list, and bare strings. Reading it
    # any narrower is how the rescue erases the zone it exists to save.
    declared = raw.get("sub_locations")
    if declared is None:
        declared = raw.get("sub_location")
    if isinstance(declared, dict):
        declared = [declared]
    if not isinstance(declared, list):
        return None
    subs: list[dict[str, Any]] = []
    for index, entry in enumerate(declared):
        item = {"name": entry.strip()} if isinstance(entry, str) and entry.strip() else entry
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip()
        name = str(item.get("name") or item.get("label") or "").strip()
        if not sid and not name:
            continue
        name = name or sid
        subs.append(
            {
                "id": sid or f"subloc_{zone}_{_slug_token(name)}_{index + 1:03d}",
                "name": name,
                **{
                    view: f"[{name} — {view.replace('_view', '')} view not detailed]"
                    for view in DIRECTIONAL_VIEWS
                },
            }
        )
    if not subs:
        return None
    return {
        "description": "Visual set: " + ", ".join(s["name"] for s in subs) + ".",
        "sub_locations": subs,
    }


def normalize_location_enrichment(enr: dict[str, Any], location: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize hierarchical location geography (interior/exterior sub_locations + scale).

    Accepts legacy flat string interior/exterior and optional space_kind for back-compat.
    Promotes scaffold fields from the main location node when enrichment omits them.
    """
    e = dict(enr or {})
    loc = location or {}

    # Prefer enrichment zones; fall back to main-location scaffold from world phase
    interior_raw = e.get("interior") if "interior" in e else loc.get("interior")
    exterior_raw = e.get("exterior") if "exterior" in e else loc.get("exterior")
    if interior_raw is None and "interior" not in e:
        interior_raw = loc.get("interior")
    if exterior_raw is None and "exterior" not in e:
        exterior_raw = loc.get("exterior")

    space = str(e.get("space_kind") or "").strip().lower()

    interior = _normalize_zone(interior_raw, "interior")
    exterior = _normalize_zone(exterior_raw, "exterior")

    # A sub_location with no views at all is dropped as an empty shell, which is
    # right when an agent half-filled one. It is wrong when the enrich phase
    # deliberately seeded id/name so that a *failed* sub_location call still
    # leaves the space on the graph: the drop then erases the whole zone,
    # including the ids the world phase declared, and every downstream call is
    # left staging against a location with no geography. Losing the views to a
    # failure is expected; losing the identity of the room is not.
    interior = interior or _scaffold_only_zone(loc.get("interior"), "interior")
    exterior = exterior or _scaffold_only_zone(loc.get("exterior"), "exterior")

    has_i = interior is not None
    has_e = exterior is not None

    if not space:
        if has_e and not has_i:
            space = "exterior_only"
        elif has_i and not has_e:
            space = "interior_only"
        elif has_i and has_e:
            space = "mixed"
        else:
            name = (loc.get("name") or "").lower()
            if any(
                k in name
                for k in ("pier", "bay", "street", "park", "city", "road", "harbor", "harbour", "alley")
            ):
                space = "exterior_only"
            else:
                space = "mixed"
    e["space_kind"] = space  # derived hint for remarks / wiki; not required by agents

    if space == "exterior_only":
        e["interior"] = None
        e["exterior"] = exterior
    elif space == "interior_only":
        e["exterior"] = None
        e["interior"] = interior
    else:
        e["interior"] = interior
        e["exterior"] = exterior

    # Scale: enrich first, then location scaffold
    scale_src = e.get("scale") if isinstance(e.get("scale"), dict) else None
    if not scale_src and isinstance(loc.get("scale"), dict):
        scale_src = loc.get("scale")
    scale = dict(scale_src or {})
    enum = scale.get("enum")
    custom = scale.get("custom")
    if enum and enum not in (None, "null", ""):
        if custom is None or custom == {} or (
            isinstance(custom, dict)
            and not (custom.get("name") or "").strip()
            and not (custom.get("description") or "").strip()
        ):
            scale["custom"] = None
    elif isinstance(custom, dict) and (custom.get("name") or custom.get("description")):
        scale["enum"] = None
    e["scale"] = scale

    if not e.get("location_id") and loc.get("id"):
        e["location_id"] = loc.get("id")
    return e


def apply_location_geography(location: dict[str, Any], enrichment: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge normalized enrichment onto a main location node (in-place friendly copy)."""
    loc = dict(location or {})
    enr = normalize_location_enrichment(enrichment if enrichment is not None else loc.get("enrichment") or {}, loc)
    loc["enrichment"] = enr
    # Promote hierarchical geography to the main location for graph consumers
    if "interior" in enr:
        loc["interior"] = enr.get("interior")
    if "exterior" in enr:
        loc["exterior"] = enr.get("exterior")
    if enr.get("scale"):
        loc["scale"] = enr.get("scale")
    if enr.get("space_kind"):
        loc["space_kind"] = enr.get("space_kind")
    return loc


def normalize_story_narrative_edges(edges: Any) -> dict[str, Any]:
    """Normalize narrative edges: main_factions, main_locations, excerpt sides."""
    e = dict(edges or {}) if isinstance(edges, dict) else {}

    # Locations
    locs = e.get("main_locations")
    if locs is None:
        locs = e.get("locations")
    loc_ids: list[str] = []
    if isinstance(locs, list):
        for item in locs:
            if isinstance(item, str) and item.startswith("loc_"):
                loc_ids.append(item)
            elif isinstance(item, dict):
                lid = item.get("id") or item.get("location_id")
                if str(lid or "").startswith("loc_"):
                    loc_ids.append(str(lid))
    elif isinstance(locs, str) and locs.startswith("loc_"):
        loc_ids = [locs]
    e["main_locations"] = loc_ids
    e["locations"] = loc_ids  # northstar alias

    # Factions — northstar main_factions; factions is legacy alias
    fac = e.get("main_factions")
    if fac is None:
        fac = e.get("factions")
    fac_ids: list[str] = []
    if isinstance(fac, list):
        for item in fac:
            if isinstance(item, str) and item.startswith("fac_"):
                fac_ids.append(item)
            elif isinstance(item, dict):
                fid = item.get("id") or item.get("faction_id")
                if str(fid or "").startswith("fac_"):
                    fac_ids.append(str(fid))
    elif isinstance(fac, str) and fac.startswith("fac_"):
        fac_ids = [fac]
    e["main_factions"] = fac_ids
    e["factions"] = fac_ids

    # Cast / props pointers
    if e.get("cast_age_state") is not None or e.get("cast") is not None:
        e["cast_age_state"] = normalize_cast_age_state_list(
            e.get("cast_age_state") if e.get("cast_age_state") is not None else e.get("cast")
        )
    if e.get("props") is not None:
        e["props"] = normalize_prop_state_list(e.get("props"))

    # Excerpt edges (dg/lr/sn/ds) — normalize present keys only (do not invent null scene)
    for key in ("dialogue", "lore", "description"):
        if key not in e:
            e[key] = []
        elif e[key] is None:
            e[key] = []
        elif not isinstance(e[key], list):
            e[key] = [e[key]]
    # scene may be object, array, or sn token string — leave absent if not provided
    if "scene" in e and e["scene"] is None:
        del e["scene"]

    return e


def normalize_story_doc(story: dict[str, Any]) -> dict[str, Any]:
    """Normalize story phase output for northstar field names.

    Wire format is a **flat** root (logline, time_span, dialogue, narratives, …).
    If the model wraps under ``{ "story": { … } }``, hoist inner fields when top-level
    is empty so Phase 2 drift does not drop the logline/narratives.
    """
    s = dict(story or {})
    inner = s.get("story")
    if isinstance(inner, dict):
        for key, value in inner.items():
            top = s.get(key)
            if top is None or top == "" or top == [] or top == {}:
                s[key] = value
        # Drop wrapper so downstream always reads flat keys
        s.pop("story", None)

    narratives = []
    for nar in s.get("narratives") or []:
        if not isinstance(nar, dict):
            continue
        n = dict(nar)
        n["edges"] = normalize_story_narrative_edges(n.get("edges"))
        narratives.append(n)
    s["narratives"] = narratives
    return s


def _pointer_id_value(raw: Any) -> str | None:
    """Coerce a pointer/node id field to a clean string; extract dict.id if model drifted."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, dict):
        inner = raw.get("id") or raw.get("age_id") or raw.get("state_id")
        if inner is None or inner == "":
            return None
        text = str(inner).strip()
        return text or None
    if isinstance(raw, (list, tuple)):
        return None
    text = str(raw).strip()
    # Reject accidental str(dict) pollution
    if text.startswith("{") and ":" in text:
        return None
    return text or None


def age_node_id(age: Any) -> str | None:
    """Resolve cast_age node id from world (id) or enrich (age_id) shapes."""
    if not isinstance(age, dict):
        return None
    return _pointer_id_value(age.get("id") if age.get("id") not in (None, "") else age.get("age_id")) or _pointer_id_value(
        age.get("age_id")
    ) or _pointer_id_value(age.get("id"))


def normalize_world_age(age: Any) -> dict[str, Any] | None:
    """Phase 1 cast_age node: canonical field is ``id`` (not age_id). No states."""
    if not isinstance(age, dict):
        return None
    a = dict(age)
    aid = age_node_id(a)
    if not aid:
        return None
    a["id"] = aid
    # World node shape: id only (age_id is the enrich/pointer FK name)
    a.pop("age_id", None)
    # States belong under ages only after Phase 3
    a.pop("states", None)
    return a


def normalize_state_node(state: Any, *, index: int = 0) -> dict[str, Any] | None:
    """
    State node (cast wardrobe/condition or prop mode).

    Canonical: ``id`` (stable) + ``name`` (human 1–3 word classifier).
    Accepts legacy ``label`` as alias for ``name``; mirrors both for back-compat.
    """
    if not isinstance(state, dict):
        return None
    s = dict(state)
    sid = s.get("id") or s.get("state_id")
    if sid in (None, ""):
        # Derive a stable-ish id from name/label when model omitted id
        hint = s.get("name") or s.get("label") or f"state_{index + 1}"
        slug = re.sub(r"[^a-z0-9]+", "_", str(hint).lower()).strip("_") or f"state_{index + 1}"
        sid = f"state_{slug}" if not str(slug).startswith("state_") else str(slug)
    s["id"] = str(sid).strip()
    name = s.get("name") or s.get("label")
    if name in (None, ""):
        name = s["id"]
    name = str(name).strip()
    s["name"] = name
    s["label"] = name  # legacy alias used in older prompts/examples
    return s


def normalize_cast_enrichment(enr: dict[str, Any] | None) -> dict[str, Any]:
    """
    Phase 3 cast enrich unit.

    Canonical:
      { cast_id, ages: [ { age_id, states: [ { id, name, wardrobe, … } ] } ] }

    ``age_id`` is a foreign key to world ``cast.ages[].id``.
    Accepts world-style ``id`` on an age row and normalizes to ``age_id``.
    Each state has node ``id`` + human ``name`` (``label`` accepted as alias).
    """
    raw = dict(enr or {}) if isinstance(enr, dict) else {}
    out: dict[str, Any] = dict(raw)
    cid = raw.get("cast_id") or raw.get("id")
    if cid and is_cast_id(str(cid)):
        out["cast_id"] = str(cid)

    ages_out: list[dict[str, Any]] = []
    for age in raw.get("ages") or []:
        if not isinstance(age, dict):
            continue
        a = dict(age)
        aid = age_node_id(a)
        if not aid:
            continue
        a["age_id"] = aid
        # Keep id as mirror for merge convenience (same value)
        a["id"] = aid
        states_out: list[dict[str, Any]] = []
        for i, st in enumerate(a.get("states") or []):
            node = normalize_state_node(st, index=i)
            if node:
                states_out.append(node)
        a["states"] = states_out
        ages_out.append(a)
    out["ages"] = ages_out
    return out


def apply_cast_enrichment(
    cast: dict[str, Any],
    enrichment: dict[str, Any] | None = None,
    remarks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Merge Phase 3 states onto world cast ages matched by id / age_id.

    Unmatched enrich ages are **not** promoted into the world graph when Phase 1
    already declared ages (typos must not become canonical timeline anchors).
    At most one enrich-only default age is kept when the world age list is empty.
    """
    person = dict(cast or {})
    enr = normalize_cast_enrichment(
        enrichment if enrichment is not None else person.get("enrichment")
    )
    person["enrichment"] = enr
    remarks = remarks if remarks is not None else []
    cid = str(person.get("id") or enr.get("cast_id") or "cast_unknown")

    enr_by_age: dict[str, dict[str, Any]] = {}
    for a in enr.get("ages") or []:
        aid = age_node_id(a)
        if aid:
            enr_by_age[aid] = a

    world_ages = [n for n in (normalize_world_age(a) for a in person.get("ages") or []) if n]

    # Exact string was the whole join, and when it missed it deleted every state
    # under the age — a character's entire wardrobe, logged as a warning. The
    # naming contract pushes agents *toward* the miss: Rule 1 asks for the
    # shortest identifying handle, so an enrich call told to match
    # `age_lyra_adult` reasonably writes `age_adult`.
    #
    # Resolve the way every other family is resolved, on the handle rather than
    # the whole id: `age_adult` and `age_lyra_adult` share "adult", which is the
    # label the world age carries. Ordered passes, exact id first, and ambiguity
    # refuses rather than picking — so this can only rescue an age that
    # previously matched nothing, never re-point one that already matched.
    from storyatom.graph.naming import id_suffix, resolve_entity

    resolved_to: dict[str, str] = {}
    rescued: list[tuple[str, str, str]] = []
    world_by_id = {n["id"]: n for n in world_ages}
    candidates = [
        {"id": n["id"], "name": n.get("label") or n.get("name")} for n in world_ages
    ]
    for enrich_id in enr_by_age:
        if enrich_id in world_by_id:
            continue
        got = resolve_entity(id_suffix(enrich_id, "age_"), candidates, prefix="age_")
        if got.ok and got.entity_id and got.entity_id not in resolved_to.values():
            resolved_to[enrich_id] = got.entity_id
            rescued.append((enrich_id, got.entity_id, got.how))

    ages_out: list[dict[str, Any]] = []
    seen: set[str] = set()
    matched_enrich: set[str] = set()
    for node in world_ages:
        aid = node["id"]
        seen.add(aid)
        match = enr_by_age.get(aid)
        if match is None:
            hit = next((e for e, w in resolved_to.items() if w == aid), None)
            match = enr_by_age.get(hit) if hit else None
            if match is not None:
                matched_enrich.add(hit or "")
        if match:
            node["states"] = list(match.get("states") or [])
            matched_enrich.add(str(age_node_id(match) or ""))
            if match.get("years") is not None and node.get("years") is None:
                node["years"] = match.get("years")
            if (match.get("name") or match.get("label")) and not node.get("label"):
                node["label"] = match.get("name") or match.get("label")
        ages_out.append(node)

    if rescued:
        remarks.append(
            {
                "code": "cast_enrich_age_id_resolved",
                "path": f"cast.{cid}.ages",
                "message": (
                    f"{cid}: "
                    + "; ".join(
                        f"enrich age {got!r} joined to world age {want!r} by {how}"
                        for got, want, how in rescued
                    )
                    + " — the states were kept. Declare the world id exactly to make this a match "
                    "rather than a resolution"
                ),
                "severity": "info",
            }
        )

    unmatched = [
        (aid, m)
        for aid, m in enr_by_age.items()
        if aid not in seen and aid not in matched_enrich
    ]
    if unmatched:
        if not seen:
            # World declared no ages — allow a single default from enrich
            aid, match = unmatched[0]
            ages_out.append(
                {
                    "id": aid,
                    "label": match.get("name") or match.get("label") or aid,
                    "years": match.get("years"),
                    "states": list(match.get("states") or []),
                }
            )
            if len(unmatched) > 1:
                remarks.append(
                    {
                        "code": "cast_enrich_extra_ages_dropped",
                        "path": f"cast.{cid}.ages",
                        "message": (
                            f"{cid}: world had no ages; kept one enrich default age {aid!r}, "
                            f"dropped {len(unmatched) - 1} extra enrich age(s)"
                        ),
                        "severity": "warning",
                        "value": [a for a, _ in unmatched[1:]],
                    }
                )
        elif len(ages_out) == 1 and not (ages_out[0].get("states") or []):
            # One world age, and it has no states yet. There is exactly one place
            # these can belong, so attaching them is a fact rather than a guess —
            # and the alternative is deleting a whole character's wardrobe over a
            # spelling. The world id stays canonical; only the states move.
            landed = [s for _, m in unmatched for s in (m.get("states") or [])]
            ages_out[0]["states"] = landed
            remarks.append(
                {
                    "code": "cast_enrich_ages_folded",
                    "path": f"cast.{cid}.ages",
                    "message": (
                        f"{cid}: {len(unmatched)} enrich age(s) matched no world age, but the cast "
                        f"has exactly one age ({ages_out[0].get('id')!r}) and it was empty — "
                        f"{len(landed)} state(s) attached there rather than discarded"
                    ),
                    "severity": "warning",
                    "value": [a for a, _ in unmatched],
                }
            )
        else:
            lost = sum(len(m.get("states") or []) for _, m in unmatched)
            remarks.append(
                {
                    "code": "cast_enrich_unmatched_ages_dropped",
                    "path": f"cast.{cid}.ages",
                    "message": (
                        f"{cid}: {len(unmatched)} enrich age(s) match no world-declared age and "
                        f"could not be resolved to one, so {lost} wardrobe state(s) are lost. "
                        "Every pointer at them resolves to nothing and every shot of this "
                        "character draws from no reference. World ages are "
                        + ", ".join(repr(a.get("id")) for a in ages_out)
                        + "; enrich sent " + ", ".join(repr(a) for a, _ in unmatched)
                    ),
                    # A typo must not become a canonical age node — but losing a
                    # character's entire wardrobe is not a warning. Nothing
                    # downstream can recover it and no rendered artifact shows
                    # the absence, which is the definition of a silent failure.
                    "severity": "error" if lost else "warning",
                    "value": [a for a, _ in unmatched],
                }
            )
    person["ages"] = ages_out
    return person


def normalize_genotype(genotype: Any) -> dict[str, Any]:
    """Ensure genotype.color.{eyes,hair,skin} with flat-field back-compat."""
    g = dict(genotype or {}) if isinstance(genotype, dict) else {}
    color = g.get("color") if isinstance(g.get("color"), dict) else {}
    color = dict(color)
    for key in ("eyes", "hair", "skin"):
        if not color.get(key) and g.get(key):
            color[key] = g.get(key)
    if color:
        g["color"] = color
    return g


def _scaffold_sub_locations_phase1(zone_raw: Any) -> dict[str, Any] | None:
    """Phase 1 world output: keep only sub_location id+name scaffolds (strip views)."""
    if _zone_absent(zone_raw):
        return None
    # Boolean yes without payload: keep empty shell so zone is not dropped
    if zone_raw is True:
        return {"sub_locations": []}
    if isinstance(zone_raw, str):
        text = zone_raw.strip()
        if not text or text.lower() in {"n/a", "na", "no", "none", "null", "false"}:
            return None
        # Free-text yes → empty shell (enrich invents sublocs)
        return {"sub_locations": []}
    if not isinstance(zone_raw, dict):
        return None
    candidates = zone_raw.get("sub_locations")
    if candidates is None:
        candidates = zone_raw.get("sub_location")
    if candidates is None:
        # Dict marked applicable without list → empty shell
        return {"sub_locations": []}
    if isinstance(candidates, dict):
        candidates = [candidates]
    if not isinstance(candidates, list):
        return None
    subs: list[dict[str, Any]] = []
    for i, item in enumerate(candidates):
        if isinstance(item, str) and item.strip():
            name = item.strip()
            slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"space_{i+1}"
            subs.append({"id": f"subloc_{slug}", "name": name})
            continue
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("label") or f"sub_{i+1}").strip()
        sid = str(item.get("id") or "").strip()
        if not sid:
            slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"space_{i+1}"
            sid = f"subloc_{slug}"
        subs.append({"id": sid, "name": name})
    return {"sub_locations": subs} if subs else None


def _as_entity_list(value: Any) -> list[dict[str, Any]]:
    """Accept list of entity objects, or a dict map id→entity (LLM drift)."""
    if isinstance(value, list):
        return [dict(x) for x in value if isinstance(x, dict)]
    if isinstance(value, dict):
        out: list[dict[str, Any]] = []
        for key, item in value.items():
            if not isinstance(item, dict):
                continue
            node = dict(item)
            if not node.get("id") and isinstance(key, str) and key:
                node["id"] = key
            out.append(node)
        return out
    return []


def _hoist_world_entity_lists(doc: dict[str, Any]) -> dict[str, Any]:
    """
    Binding shape:

      {
        "world": { era, advancements, principles, species },
        "cast": [...],
        "locations": [...],
        "props": [...],
        "factions": [...],
        "cultures": [...]
      }

    Models often nest cast/locations/props/factions/cultures *inside* ``world``. If
    top-level lists are empty/missing, hoist nested lists so enrich + coalesce +
    wiki do not drop every entity (dashboard Cast/Props/Locations → 0) — and, for
    cultures, so every character is not dressed from era prose alone.
    """
    out = dict(doc)
    inner = out.get("world")
    if not isinstance(inner, dict):
        inner = {}
        out["world"] = inner
    else:
        inner = dict(inner)
        out["world"] = inner

    for key in ("cast", "locations", "props", "factions", "cultures"):
        top = _as_entity_list(out.get(key))
        nested = _as_entity_list(inner.get(key))
        if top:
            chosen = top
        elif nested:
            chosen = nested
        else:
            chosen = []
        out[key] = chosen
        # Keep bible fields only on the outer lists (canonical for phase 3+)
        if key in inner:
            inner.pop(key, None)

    out["world"] = inner
    return out


def normalize_world_doc(world_doc: dict[str, Any]) -> dict[str, Any]:
    """Normalize world phase: hoist entities, genotype colors, location scaffolds."""
    doc = _hoist_world_entity_lists(dict(world_doc or {}))

    cast_out = []
    for c in doc.get("cast") or []:
        if not isinstance(c, dict):
            continue
        person = dict(c)
        person["genotype"] = normalize_genotype(person.get("genotype"))
        # cast owns ages; each age node uses canonical ``id`` (age_id accepted as alias)
        ages_norm: list[dict[str, Any]] = []
        for age in person.get("ages") or []:
            node = normalize_world_age(age)
            if node:
                ages_norm.append(node)
        person["ages"] = ages_norm
        cast_out.append(person)
    doc["cast"] = cast_out

    loc_out = []
    for loc in doc.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        node = dict(loc)
        # Phase 1 contract: scaffolds only — do not promote enrich views here
        if "interior" in node:
            node["interior"] = _scaffold_sub_locations_phase1(node.get("interior"))
        if "exterior" in node:
            node["exterior"] = _scaffold_sub_locations_phase1(node.get("exterior"))
        # Normalize scale custom empties
        scale = node.get("scale") if isinstance(node.get("scale"), dict) else {}
        if scale:
            enum = scale.get("enum")
            custom = scale.get("custom")
            if enum and (
                custom is None
                or custom == {}
                or (
                    isinstance(custom, dict)
                    and not (custom.get("name") or "").strip()
                    and not (custom.get("description") or "").strip()
                )
            ):
                scale = dict(scale)
                scale["custom"] = None
                node["scale"] = scale
        loc_out.append(node)
    doc["locations"] = loc_out

    # Ensure props/factions are always lists of objects (already hoisted)
    doc["props"] = _as_entity_list(doc.get("props"))
    doc["factions"] = _as_entity_list(doc.get("factions"))
    # Cultures carry the dress idiom every wardrobe is cut in, so they are
    # canonicalized here rather than read raw downstream: ids get their `cul_`
    # prefix, an outfit written without a register becomes everyday wear, and a
    # culture that is only a name is dropped instead of reaching the cast agent
    # as an instruction to dress somebody in nothing in particular.
    from storyatom.graph.culture import normalize_cultures

    doc["cultures"] = normalize_cultures(doc.get("cultures"))
    return doc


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
        sk = enr.get("space_kind") or loc.get("space_kind")
        lid = loc.get("id") or f"locations[{i}]"
        interior = enr.get("interior") if "interior" in enr else loc.get("interior")
        exterior = enr.get("exterior") if "exterior" in enr else loc.get("exterior")
        if sk == "exterior_only" and interior in (None, ""):
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].interior",
                    "message": f"{lid}: interior null is correct for outdoor-only (exterior sub_locations only)",
                    "severity": "info",
                }
            )
        if sk == "interior_only" and exterior in (None, ""):
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].exterior",
                    "message": f"{lid}: exterior null is correct for indoor-only (interior sub_locations only)",
                    "severity": "info",
                }
            )
        scale = enr.get("scale") or loc.get("scale") or {}
        if scale.get("enum") and scale.get("custom") is None:
            remarks.append(
                {
                    "code": "optional_empty_ok",
                    "path": f"world.locations[{i}].scale.custom",
                    "message": f"{lid}: scale.custom null is correct when enum is set",
                    "severity": "info",
                }
            )
        # Count mapped views for diagnostics
        for zone_name, zone in (("interior", interior), ("exterior", exterior)):
            if not isinstance(zone, dict):
                continue
            subs = zone.get("sub_locations") or []
            if isinstance(subs, list) and subs:
                views = sum(
                    1
                    for s in subs
                    if isinstance(s, dict)
                    for v in _CARDINAL_VIEWS
                    if isinstance(s.get(v), str) and s.get(v).strip()
                )
                remarks.append(
                    {
                        "code": "location_views_mapped",
                        "path": f"world.locations[{i}].{zone_name}.sub_locations",
                        "message": f"{lid}: {zone_name} has {len(subs)} sub_location(s), {views} directional views",
                        "severity": "info",
                    }
                )
    return remarks


def _match_enriched_sub_location(
    enr: dict[str, Any],
    *,
    zone: str | None,
    sub_id: str | None,
    sub_name: str | None,
) -> tuple[str | None, dict[str, Any] | None]:
    """Find sub_location in location enrich; try preferred zone then the other; id then name."""
    if not isinstance(enr, dict):
        return zone, None
    zones = []
    if zone in ("interior", "exterior"):
        zones.append(zone)
    for z in ("interior", "exterior"):
        if z not in zones:
            zones.append(z)

    def _subs(zname: str) -> list[dict[str, Any]]:
        zb = enr.get(zname)
        if not isinstance(zb, dict):
            return []
        raw = zb.get("sub_locations") or []
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            return []
        return [s for s in raw if isinstance(s, dict)]

    # Pass 1: exact id in preferred zones
    if sub_id:
        for zname in zones:
            for s in _subs(zname):
                if s.get("id") == sub_id:
                    return zname, s
        # loose id containment
        sid = str(sub_id).lower()
        for zname in zones:
            for s in _subs(zname):
                other = str(s.get("id") or "").lower()
                if other and (sid in other or other in sid):
                    return zname, s
    # Pass 2: name match
    if sub_name:
        want = str(sub_name).strip().lower()
        for zname in zones:
            for s in _subs(zname):
                if str(s.get("name") or "").strip().lower() == want:
                    return zname, s
        for zname in zones:
            for s in _subs(zname):
                nm = str(s.get("name") or "").strip().lower()
                if nm and (want in nm or nm in want):
                    return zname, s
    # Pass 3: single sub_location in preferred zone
    if zone:
        only = _subs(zone)
        if len(only) == 1:
            return zone, only[0]
    return zone, None


def resolve_frame_camera_sublocation_view(
    frame: dict[str, Any],
    *,
    location_enrichment: dict[str, Any] | None = None,
    default_facing: str = "north",
) -> dict[str, Any]:
    """First-class edge: frame.camera_facing_direction → sub_location.*_view.

    Plan: camera facing direction is independent of cast facing and of shot angle/focus.
    It points at interior|exterior → sub_location → one of six direction views, with
    description resolved from location enrich (edge to sublocation view description).

    Also mirrors under camera.sublocation_view and edges.camera_facing_direction.
    """
    f = dict(frame or {})
    cam = dict(f.get("camera") or {}) if isinstance(f.get("camera"), dict) else {}
    cfd = f.get("camera_facing_direction") if isinstance(f.get("camera_facing_direction"), dict) else {}
    if not cfd and isinstance(f.get("edges"), dict):
        maybe = f["edges"].get("camera_facing_direction")
        if isinstance(maybe, dict):
            cfd = dict(maybe)

    facing = normalize_facing_direction(
        cfd.get("direction")
        or cfd.get("facing_direction")
        or cfd.get("view")
        or cam.get("facing_direction")
        or cam.get("facing")
        or cam.get("direction")
        or default_facing
    ) or default_facing
    view_field = None
    if isinstance(cfd.get("view"), str) and str(cfd.get("view")).endswith("_view"):
        view_field = str(cfd.get("view")).strip()
    view_field = view_field or direction_to_view_field(facing) or "north_view"
    facing = normalize_facing_direction(view_field) or facing
    cam["facing_direction"] = facing

    # Space for the edge: prefer explicit camera_facing_direction pointer (independent),
    # else fall back to assigned_by_beat / frame interior|exterior.
    zone = cfd.get("zone") if cfd.get("zone") in ("interior", "exterior") else None
    sub_meta: dict[str, Any] | None = None
    if isinstance(cfd.get("sub_location"), dict) and (
        cfd["sub_location"].get("id") or cfd["sub_location"].get("name")
    ):
        sub_meta = dict(cfd["sub_location"])
    elif cfd.get("sub_location_id") or cfd.get("sub_location_name"):
        sub_meta = {}
        if cfd.get("sub_location_id"):
            sub_meta["id"] = cfd.get("sub_location_id")
        if cfd.get("sub_location_name"):
            sub_meta["name"] = cfd.get("sub_location_name")

    assigned = f.get("assigned_by_beat") if isinstance(f.get("assigned_by_beat"), dict) else {}
    if sub_meta is None:
        for zname in ("interior", "exterior"):
            z = assigned.get(zname)
            if isinstance(z, dict):
                sl = z.get("sub_location") if isinstance(z.get("sub_location"), dict) else z
                if isinstance(sl, dict) and (sl.get("id") or sl.get("name")):
                    zone = zone or zname
                    sub_meta = sl
                    break
    if sub_meta is None:
        for zname in ("interior", "exterior"):
            z = f.get(zname)
            if isinstance(z, dict):
                sl = z.get("sub_location") if isinstance(z.get("sub_location"), dict) else z
                if isinstance(sl, dict) and (sl.get("id") or sl.get("name")):
                    zone = zone or zname
                    sub_meta = sl
                    break

    sub_id = (sub_meta or {}).get("id")
    sub_name = (sub_meta or {}).get("name")
    main_loc = (
        cfd.get("main_location_id")
        or assigned.get("main_location_id")
        or f.get("main_location_id")
    )

    description = ""
    if isinstance(cfd.get("description"), str) and cfd.get("description").strip():
        description = cfd.get("description").strip()
    if isinstance(sub_meta, dict) and isinstance(sub_meta.get(view_field), str) and sub_meta.get(view_field).strip():
        description = description or str(sub_meta.get(view_field)).strip()

    enr = location_enrichment if isinstance(location_enrichment, dict) else {}
    if enr:
        matched_zone, match = _match_enriched_sub_location(
            enr, zone=zone, sub_id=str(sub_id) if sub_id else None, sub_name=str(sub_name) if sub_name else None
        )
        if match:
            zone = matched_zone or zone
            description = description or (match.get(view_field) or "")
            sub_id = sub_id or match.get("id")
            sub_name = sub_name or match.get("name")
            # If preferred view empty on match, leave description empty (do not invent)

    edge: dict[str, Any] = {
        "direction": facing,
        "view": view_field,
        "description": description or "",
    }
    if zone:
        edge["zone"] = zone
    if main_loc:
        edge["main_location_id"] = main_loc
    if sub_id or sub_name:
        edge["sub_location"] = {}
        if sub_id:
            edge["sub_location"]["id"] = sub_id
        if sub_name:
            edge["sub_location"]["name"] = sub_name

    f["camera_facing_direction"] = edge
    # Graph edges mirror (plan: edge sublocation.direction view)
    edges = dict(f.get("edges") or {}) if isinstance(f.get("edges"), dict) else {}
    edges["camera_facing_direction"] = edge
    f["edges"] = edges

    # Compatibility mirror under camera (older consumers)
    cam["sublocation_view"] = {
        "field": view_field,
        "description": edge.get("description") or "",
        "sub_location_id": sub_id,
        "sub_location_name": sub_name,
        "zone": zone,
    }
    f["camera"] = cam
    return f
