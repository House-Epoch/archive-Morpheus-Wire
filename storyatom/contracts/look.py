"""Deterministic approved look inheritance with explicit operations/provenance."""
from __future__ import annotations
from copy import deepcopy
from . import require, validate
from .direction import pointer

APPENDABLE = frozenset({"shape_material_grammar", "camera_grammar", "lighting_grammar", "grade_intent", "animation_grammar", "forbidden_treatments"})


def resolve_look(bible: dict, *, scene_id: str, snapshot_id: str,
                 shot_id: str | None = None, shot_overrides: list[dict] = (),
                 allowed_shot_pointers: tuple[str, ...] = ()) -> dict:
    validate("VisualBible", bible)
    require(bible["approval"] == "approved" and not bible["unresolved_decisions"], "LOOK_APPROVAL_REQUIRED", "/approval", "approved, resolved visual bible required")
    values = deepcopy(bible["values"])
    locks = [lock["pointer"] for lock in bible["locks"]]
    for lock in locks:
        pointer(bible, lock)
    def is_locked(path):
        return any(path == lock or path.startswith(lock + "/") or lock.startswith(path + "/") for lock in locks)
    origins = {key: {"pointer": "/values/" + key, "source_id": bible["bible_id"],
        "source_revision": bible["look_revision"], "operation": "base", "locked": is_locked("/values/" + key)} for key in values}
    overrides = [o for o in bible["overrides"] if o["scope_id"] == scene_id]
    for override in shot_overrides:
        validate("VisualOverride", override)
        require(shot_id is not None and override["scope_id"] == shot_id and override["pointer"] in allowed_shot_pointers, "LOOK_PERMISSION", override["pointer"], "shot override requires explicit authorization")
    for override in [*overrides, *shot_overrides]:
        path = override["pointer"]
        require(path.startswith("/values/") and path.count("/") == 2, "LOOK_POINTER", path, "v1 overrides address complete visual fields")
        key = path.removeprefix("/values/")
        require(key in values and not is_locked(path), "LOOK_LOCKED", path, "unknown or locked field")
        operation, value = override["operation"], deepcopy(override["value"])
        if operation == "append":
            require(key in APPENDABLE and isinstance(value, list), "LOOK_APPEND", path, "append requires a declared appendable array")
            values[key] = values[key] + value
        elif operation == "clear":
            # All VisualValues fields are required by the frozen schema.
            require(False, "LOOK_REQUIRED", path, "cannot clear a required visual field")
        else:
            values[key] = value
        validate("VisualValues", values)
        origins[key] = {"pointer": path, "source_id": override["scope_id"],
            "source_revision": bible["look_revision"], "operation": operation, "locked": False}
    result = {"schema_version": "1.0.0", "snapshot_id": snapshot_id,
        "look_revision": bible["look_revision"], "scene_id": scene_id, "values": values,
        "field_origins": list(origins.values()), "source_bible_id": bible["bible_id"]}
    validate("LookSnapshot", result)
    return result
