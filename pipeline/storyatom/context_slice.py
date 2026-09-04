"""The full slice of the story one picture was built from (WP-11 O1/O2).

A frame is not its prompt. It is the prompt, the blocking marks that place
each figure, the scene and the event it depicts, the location's description,
the dialogue spoken on it, and — for every cast member in it — the cast
node (name, eyes, hair, skin), the age node (build, height, face, hair, marks)
and the state node (wardrobe, condition, carried). Those are the facts that
tell one man in a dark suit from another, and a reviewer or an editor that
only sees the pixels and the ids cannot use them.

This module walks those edges once, mechanically, and returns them as one
dict plus a rendering a model can read. It never authors; every value is a
node field as Story Atom wrote it.
"""

from __future__ import annotations

from typing import Any

from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph

_SKIP_KEYS = frozenset({"tags", "edges", "cid", "aliases", "evidence", "warrant", "first_seen", "applies", "lane"})
_CAST_KEYS = ("name", "gender", "genotype", "station", "role", "color", "description")
_AGE_KEYS = ("band", "build", "height", "face", "hair", "marks")
_STATE_KEYS = ("name", "kind", "wardrobe", "condition", "carried", "cause")
_PROP_KEYS = ("name", "description", "kind", "material", "condition", "modes")
_PLACE_KEYS = ("name", "description", "scale", "radial", "orbital", "atmosphere")
_FRAME_KEYS = (
    "shot", "angle", "view", "composition", "focus", "motion_phase", "light", "weather", "sound", "palette_roles",
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _pick(node: dict[str, Any] | None, keys: tuple[str, ...]) -> dict[str, Any]:
    node = node or {}
    out: dict[str, Any] = {}
    for key in keys:
        value = node.get(key)
        if value in (None, "", [], {}):
            continue
        out[key] = value
    return out


def _marks(picture: PictureUnit) -> list[dict[str, str]]:
    position = picture.fields.get("position") if isinstance(picture.fields.get("position"), dict) else {}
    rows: list[dict[str, str]] = []
    for mark in position.get("mark") or []:
        if isinstance(mark, dict):
            rows.append({k: _text(v) for k, v in mark.items() if _text(v)})
    return rows


def _dialogue(sa: StoryAtomGraph, picture: PictureUnit) -> list[dict[str, str]]:
    lines: list[dict[str, str]] = []
    for cid in picture.dialogue_ids:
        node = sa.node(cid) or {}
        text = _text(node.get("text") or node.get("line"))
        if not text and _text(node.get("parent")):
            parent = sa.node(_text(node.get("parent"))) or {}
            text = _text(parent.get("line") or parent.get("text"))
        speaker = _text(node.get("speaker") or node.get("speaker_id"))
        lines.append(
            {
                "id": cid,
                "speaker": speaker,
                "speaker_name": _text((sa.node(speaker) or {}).get("name")) if speaker else "",
                "text": text,
                "tone": _text(node.get("tone")),
                "delivery": _text(node.get("delivery")),
            }
        )
    return lines


def _prop_ids(references: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for item in references.get("props") or []:
        cid = _text(item.get("prop_id") or item.get("cid") or item.get("entity_id")) if isinstance(item, dict) else _text(item)
        if cid and cid not in out:
            out.append(cid)
    return out


def picture_context(sa: StoryAtomGraph, picture: PictureUnit) -> dict[str, Any]:
    """Everything one picture was drawn from, resolved one edge out."""
    references = sa.frame_reference_ids(picture)
    position = picture.fields.get("position") if isinstance(picture.fields.get("position"), dict) else {}
    cast: list[dict[str, Any]] = []
    for entry in references.get("cast") or []:
        if not isinstance(entry, dict):
            continue
        cast_id = _text(entry.get("cast_id"))
        age_id = _text(entry.get("age_id"))
        state_id = _text(entry.get("state_id"))
        cast_node = sa.node(cast_id) or {}
        row: dict[str, Any] = {
            "cast_id": cast_id,
            "name": _text(cast_node.get("name")) or cast_id,
            "cast": _pick(cast_node, _CAST_KEYS),
            "age_id": age_id,
            "age": _pick(sa.node(age_id), _AGE_KEYS) if age_id else {},
            "state_id": state_id,
            "state": _pick(sa.node(state_id), _STATE_KEYS) if state_id else {},
            "plate": _text(sa.image_artifact(state_id) or sa.image_artifact(age_id) or sa.image_artifact(cast_id)),
            "blocking": next((m for m in _marks(picture) if m.get("subject") == cast_id), {}),
        }
        cast.append(row)
    props = [
        {"prop_id": cid, "name": _text((sa.node(cid) or {}).get("name")) or cid, "prop": _pick(sa.node(cid), _PROP_KEYS), "plate": _text(sa.image_artifact(cid))}
        for cid in _prop_ids(references)
    ]
    location_id = _text(references.get("location")) or picture.location_id
    scene = sa.node(picture.scene_id) or {} if picture.scene_id else {}
    event = sa.node(picture.evt_id) or {} if picture.evt_id else {}
    return {
        "picture_id": picture.cid,
        "kind": picture.kind,
        "delivery_order": picture.delivery_order,
        "image_prompt": picture.image_prompt,
        "frame": _pick(picture.fields, _FRAME_KEYS),
        "staging": _text(position.get("staging")),
        "blocking_marks": _marks(picture),
        "cast": cast,
        "props": props,
        "location": {"id": location_id, **_pick(sa.node(location_id), _PLACE_KEYS)} if location_id else {},
        "scene": {"id": picture.scene_id, **_pick(scene, ("number", "title", "act_position", "atmosphere"))} if picture.scene_id else {},
        "event": {"id": picture.evt_id, **_pick(event, ("line", "summary", "action", "beat"))} if picture.evt_id else {},
        "dialogue": _dialogue(sa, picture),
        "image_artifact": _text(sa.image_artifact(picture.cid)),
        "video_artifact": _text(sa.video_artifact(picture.cid)),
    }


def _kv_lines(prefix: str, values: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for key, value in values.items():
        if isinstance(value, dict):
            inner = "; ".join(f"{k}: {v}" for k, v in value.items() if _text(v))
            if inner:
                lines.append(f"{prefix}{key}: {inner}")
        elif isinstance(value, list):
            joined = ", ".join(_text(v) for v in value if _text(v))
            if joined:
                lines.append(f"{prefix}{key}: {joined}")
        elif _text(value):
            lines.append(f"{prefix}{key}: {_text(value)}")
    return lines


def render_picture_context(context: dict[str, Any], *, max_chars: int = 6000) -> str:
    """The slice as prose a model reads before looking at the pixels."""
    lines: list[str] = [f"Picture {context.get('picture_id')} ({context.get('kind')})."]
    scene = context.get("scene") or {}
    if scene:
        lines.append("Scene: " + "; ".join(f"{k}: {v}" for k, v in scene.items() if k != "atmosphere" and _text(v)))
    event = context.get("event") or {}
    if event.get("line"):
        lines.append(f"Event: {event['line']}")
    location = context.get("location") or {}
    if location:
        lines.append(f"Location: {location.get('name') or location.get('id')} — {location.get('description', '')}".rstrip(" —"))
    frame = context.get("frame") or {}
    lines.extend(_kv_lines("Frame ", {k: v for k, v in frame.items() if k in ("shot", "angle", "composition", "focus")}))
    if context.get("staging"):
        lines.append(f"Staging: {context['staging']}")
    for row in context.get("cast") or []:
        lines.append(f"Cast {row.get('name')} ({row.get('cast_id')}):")
        cast = row.get("cast") or {}
        color = cast.get("color") if isinstance(cast.get("color"), dict) else {}
        if color:
            lines.append("  colouring: " + "; ".join(f"{k} {v}" for k, v in color.items()))
        if cast.get("description"):
            lines.append(f"  description: {cast['description']}")
        lines.extend(_kv_lines("  age ", row.get("age") or {}))
        state = row.get("state") or {}
        if state.get("wardrobe"):
            lines.extend(_kv_lines("  wardrobe ", {"wardrobe": state["wardrobe"]}))
        for key in ("condition", "carried"):
            if state.get(key):
                lines.extend(_kv_lines("  ", {key: state[key]}))
        blocking = row.get("blocking") or {}
        if blocking:
            lines.append("  blocking: " + "; ".join(f"{k} {v}" for k, v in blocking.items() if k != "subject"))
    for row in context.get("props") or []:
        prop = row.get("prop") or {}
        lines.append(f"Prop {row.get('name')} ({row.get('prop_id')}): {prop.get('description', '')}".rstrip(": "))
    for line in context.get("dialogue") or []:
        who = line.get("speaker_name") or line.get("speaker") or "?"
        lines.append(f"Dialogue {who}: \"{line.get('text')}\"" + (f" ({line.get('delivery')})" if line.get("delivery") else ""))
    if context.get("image_prompt"):
        lines.append("Render prompt:")
        lines.append(str(context["image_prompt"]))
    text = "\n".join(lines)
    return text if len(text) <= max_chars else text[: max_chars - 1] + "…"


__all__ = ["picture_context", "render_picture_context"]
