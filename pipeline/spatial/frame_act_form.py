"""D4 — S-PLACE form per FrameNode (placement only; no cameras).

Mechanical form builder from FrameNode + parent beat roster. Validator hard-fails
camera items (``CAMERA_IN_PLACE_FORM``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


class PlaceFormValidationError(ValueError):
    def __init__(self, code: str, message: str, *, details: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _walk_cameras(obj: Any, path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        kind = obj.get("kind")
        if isinstance(kind, str) and kind.strip().lower() == "camera":
            hits.append(path)
        if "camera" in obj or "cameras" in obj:
            hits.append(f"{path}.camera(s)")
        for k, v in obj.items():
            hits.extend(_walk_cameras(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(_walk_cameras(v, f"{path}[{i}]"))
    return hits


def validate_place_form(form: Mapping[str, Any]) -> None:
    """Raise PlaceFormValidationError if cameras present."""
    hits = _walk_cameras(form)
    if hits:
        raise PlaceFormValidationError(
            "CAMERA_IN_PLACE_FORM",
            "Place forms must not include camera items or camera fields.",
            details={"paths": hits[:20]},
        )
    act = form.get("act") or form.get("act_instance") or {}
    if isinstance(act, Mapping):
        inner = act.get("act_instance") if "act_instance" in act else act
        if isinstance(inner, Mapping):
            for item in inner.get("items") or []:
                if isinstance(item, Mapping) and str(item.get("kind") or "").lower() == "camera":
                    raise PlaceFormValidationError(
                        "CAMERA_IN_PLACE_FORM",
                        "Place form items include kind=camera.",
                        details={"item": item.get("id")},
                    )


def build_place_form_for_frame(
    graph: Any,
    frame_id: str,
    *,
    world_version: Any = 1,
    construct_ref_map: Optional[Mapping[str, str]] = None,
    project_token: str = "",
) -> dict[str, Any]:
    """Build placement-only act form for one FrameNode."""
    frames = getattr(graph, "frames", None) or {}
    frame = frames.get(frame_id) if isinstance(frames, Mapping) else None
    if frame is None:
        raise ValueError(f"unknown frame {frame_id}")

    beat_id = str(
        getattr(frame, "parent_beat_id", None)
        or getattr(frame, "beat_id", None)
        or ""
    )
    scene_id = str(getattr(frame, "scene_id", None) or beat_id)
    beats = getattr(graph, "beats", None) or {}
    beat = beats.get(beat_id) if beat_id and isinstance(beats, Mapping) else None

    cast_ids = list(getattr(frame, "cast_ids", None) or [])
    prop_ids = list(getattr(frame, "prop_ids", None) or [])
    if beat is not None:
        if not cast_ids:
            cast_ids = list(getattr(beat, "cast_present", None) or [])
        if not prop_ids:
            prop_ids = list(getattr(beat, "props_present", None) or [])

    loc_id = str(
        getattr(frame, "location_id", None)
        or (getattr(beat, "primary_location", None) if beat else "")
        or ""
    )
    cref = dict(construct_ref_map or {})
    construct = cref.get(loc_id) or (f"node://{loc_id}" if loc_id else "node://unknown")

    cast_reg = getattr(graph, "cast", None) or {}
    prop_reg = getattr(graph, "props", None) or {}
    items: list[dict[str, Any]] = []
    place: dict[str, Any] = {}
    for cid in cast_ids:
        node = cast_reg.get(cid) if isinstance(cast_reg, Mapping) else None
        name = str(getattr(node, "display_name", None) or getattr(node, "name", None) or cid)
        items.append({"id": cid, "name": name, "kind": "person"})
        place[cid] = {
            "in": construct if construct.startswith("room_") else loc_id or "room",
            "posture": "standing",
            "facing": "south",
        }
    for pid in prop_ids:
        node = prop_reg.get(pid) if isinstance(prop_reg, Mapping) else None
        name = str(getattr(node, "name", None) or pid)
        items.append({"id": pid, "name": name, "kind": "object"})
        place[pid] = {"in": loc_id or "room", "attach": None}

    event = str(
        getattr(frame, "narrative_beat", None)
        or getattr(frame, "transition_action", None)
        or getattr(beat, "what_happens", None)
        or getattr(beat, "line", None)
        or frame_id
    )

    form = {
        "project_token": project_token or f"mw_{getattr(getattr(graph, 'project', None), 'project_id', 'project')}",
        "world_version": world_version,
        "marker": frame_id,
        "frame_id": frame_id,
        "beat_id": beat_id,
        "scene_id": scene_id,
        "location_id": loc_id,
        "act": {
            "act_instance": {
                "construct": construct,
                "items": items,
                "beats": [
                    {
                        "id": frame_id,
                        "event": event[:500],
                        "place": place,
                    }
                ],
            }
        },
        "options": {"resolve": True, "reject_cameras": True},
    }
    validate_place_form(form)
    return form


def build_place_forms_for_project(
    graph: Any,
    *,
    world_version: Any = 1,
    construct_ref_map: Optional[Mapping[str, str]] = None,
    project_token: str = "",
) -> list[dict[str, Any]]:
    order = list(getattr(graph, "frame_order", None) or (getattr(graph, "frames", None) or {}).keys())
    forms = []
    for fid in order:
        forms.append(
            build_place_form_for_frame(
                graph,
                fid,
                world_version=world_version,
                construct_ref_map=construct_ref_map,
                project_token=project_token,
            )
        )
    return forms


def write_place_forms(project_dir: Path | str, forms: Sequence[Mapping[str, Any]]) -> Path:
    path = Path(project_dir) / "spatial" / "place_forms.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(list(forms), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


__all__ = [
    "PlaceFormValidationError",
    "build_place_form_for_frame",
    "build_place_forms_for_project",
    "validate_place_form",
    "write_place_forms",
]
