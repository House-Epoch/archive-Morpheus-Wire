"""Map Morpheus place/camera payloads → act_instance + validation helpers."""

from __future__ import annotations

from typing import Any, Optional


def cameras_in_payload(body: dict[str, Any]) -> list[str]:
    """Return human-readable paths where cameras appear (for CAMERA_IN_PLACE_FORM)."""
    hits: list[str] = []
    if body.get("cameras") is not None:
        hits.append("cameras")
    if body.get("camera") is not None:
        hits.append("camera")
    for i, beat in enumerate(body.get("beats") or []):
        if not isinstance(beat, dict):
            continue
        if beat.get("cameras") is not None:
            hits.append(f"beats[{i}].cameras")
        if beat.get("camera") is not None:
            hits.append(f"beats[{i}].camera")
        for j, item in enumerate(beat.get("cast") or []):
            if isinstance(item, dict) and str(item.get("kind") or "").lower() == "camera":
                hits.append(f"beats[{i}].cast[{j}] kind=camera")
        for j, item in enumerate(beat.get("props") or []):
            if isinstance(item, dict) and str(item.get("kind") or "").lower() == "camera":
                hits.append(f"beats[{i}].props[{j}] kind=camera")
        for j, item in enumerate(beat.get("items") or []):
            if isinstance(item, dict) and str(item.get("kind") or "").lower() == "camera":
                hits.append(f"beats[{i}].items[{j}] kind=camera")
    return hits


def _facing(intent: Optional[str]) -> str:
    f = str(intent or "south").lower()
    if f in ("north", "south", "east", "west"):
        return f
    return "south"


def _anchor_at(anchor_hint: Optional[str], room_id: Optional[str]) -> Any:
    if not anchor_hint:
        if room_id:
            return {"x": 0, "z": 0, "in": room_id}
        return {"x": 0, "z": 0}
    hint = str(anchor_hint).strip()
    # structure anchor grammar needs room context
    if room_id and ":" not in hint and not hint.startswith("node://"):
        return {"ref": f"{hint}:n:0.5", "in": room_id}
    if room_id and ":" in hint and not hint.startswith("node://"):
        return {"ref": hint, "in": room_id}
    return hint


def resolve_location_node(
    location_id: Optional[str],
    construct_ref_map: dict[str, str],
    world: dict[str, Any],
) -> Optional[str]:
    if not location_id:
        return None
    lid = str(location_id)
    if lid in construct_ref_map:
        ref = construct_ref_map[lid]
        return ref.replace("node://", "") if ref.startswith("node://") else ref
    nodes = (world.get("world") or world).get("nodes") or {}
    if lid in nodes:
        return lid
    for nid, node in nodes.items():
        if str((node.get("meta") or {}).get("source_id") or "") == lid:
            return nid
    return None


def build_act_from_place_beat(
    beat: dict[str, Any],
    *,
    construct_root: str,
    room_id: Optional[str],
    marker: Optional[str] = None,
) -> dict[str, Any]:
    """Build a one-beat act_instance for place resolve (no cameras)."""
    items: list[dict[str, Any]] = []
    place: dict[str, Any] = {}
    for c in beat.get("cast") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "").strip()
        if not cid:
            continue
        items.append({
            "id": cid,
            "name": str(c.get("name") or cid),
            "kind": "person",
            "size": "m",
            "color": "azure",
        })
        place[cid] = {
            "at": _anchor_at(c.get("anchor_hint"), room_id),
            "posture": str(c.get("posture") or "standing"),
            "facing": _facing(c.get("facing_intent")),
        }
        if room_id:
            place[cid]["in"] = room_id
    for p in beat.get("props") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "").strip()
        if not pid:
            continue
        items.append({
            "id": pid,
            "name": str(p.get("name") or pid),
            "kind": "object",
            "preset": "crate",
        })
        place[pid] = {"at": _anchor_at(p.get("anchor_hint"), room_id)}
        if room_id:
            place[pid]["in"] = room_id
        if p.get("attach"):
            place[pid]["attach"] = p["attach"]

    return {
        "act_instance": {
            "id": str(beat.get("beat_id") or "place"),
            "construct": construct_root,
            "marker": marker or str(beat.get("marker") or beat.get("beat_id") or ""),
            "items": items,
            "beats": [
                {
                    "id": str(beat.get("beat_id") or "b0"),
                    "event": str(beat.get("event") or beat.get("line") or ""),
                    "place": place,
                }
            ],
        }
    }


def place_cast_props(resolved_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Split resolved act items into cast/props dicts for Morpheus response."""
    cast: dict[str, Any] = {}
    props: dict[str, Any] = {}
    for it in resolved_items:
        iid = str(it.get("id") or "")
        kind = str(it.get("kind") or "")
        pos = it.get("world_uu") or it.get("pos_uu") or {}
        entry = {
            "world_pos": {
                "x": int(pos.get("x", 0)),
                "y": int(pos.get("y", 0)),
                "z": int(pos.get("z", 0)),
            },
            "posture": it.get("posture"),
        }
        if it.get("facing") is not None:
            entry["world_facing"] = it.get("facing")
        if kind == "person":
            cast[iid] = entry
        elif kind in ("object", "furniture", "vehicle"):
            props[iid] = entry
            if it.get("attached_to") or it.get("attach"):
                props[iid]["holder_cast_id"] = (
                    it.get("attached_to") or it.get("attach")
                )
    return {"cast": cast, "props": props}


def merge_camera_into_act(
    place_doc: dict[str, Any],
    cameras: list[dict[str, Any]],
    *,
    room_id: Optional[str] = None,
    cam_direction_hint: Optional[str] = None,
) -> dict[str, Any]:
    """Copy place act and add camera items + beat camera drive."""
    import copy
    doc = copy.deepcopy(place_doc)
    act = doc.get("act_instance") or doc
    items = list(act.get("items") or [])
    beats = list(act.get("beats") or [])
    if not beats:
        beats = [{"id": "b0", "place": {}}]
    beat = dict(beats[0])
    place = dict(beat.get("place") or {})

    cams = list(cameras or [])
    if not cams:
        cams = [{
            "id": "cam_a",
            "rank": 1,
            "shot_kind": "medium",
            "fov": 50,
            "cam_direction_hint": cam_direction_hint or "south",
        }]
    cams = sorted(cams, key=lambda c: int(c.get("rank") or 99))
    primary = cams[0]
    cam_id = str(primary.get("id") or "cam_a")
    if not any(i.get("id") == cam_id for i in items):
        items.append({"id": cam_id, "name": cam_id, "kind": "camera"})

    look = primary.get("look")
    fov = float(primary.get("fov") or 50)
    hint = str(primary.get("cam_direction_hint")
               or cam_direction_hint or "south").lower()
    # place camera relative to room origin
    eye_offsets = {
        "north": {"x": 0, "y": 1.6, "z": -3.5},
        "south": {"x": 0, "y": 1.6, "z": 3.5},
        "east": {"x": 3.5, "y": 1.6, "z": 0},
        "west": {"x": -3.5, "y": 1.6, "z": 0},
        "above": {"x": 0, "y": 4.0, "z": 0.1},
        "low": {"x": 0, "y": 0.6, "z": 2.5},
    }
    at = eye_offsets.get(hint, eye_offsets["south"])
    cam_place: dict[str, Any] = {"at": dict(at), "fov": fov}
    if room_id:
        cam_place["in"] = room_id
        cam_place["at"] = {**at}  # metres in room frame via resolve when in set
    if look:
        cam_place["look"] = look
    else:
        # look at first person if any
        for it in items:
            if it.get("kind") == "person":
                cam_place["look"] = it["id"]
                break
    place[cam_id] = cam_place
    beat["place"] = place
    beat["camera"] = cam_id
    act["items"] = items
    act["beats"] = [beat]
    if "act_instance" in doc:
        doc["act_instance"] = act
        return doc
    return {"act_instance": act}
