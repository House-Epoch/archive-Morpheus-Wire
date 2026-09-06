"""Deterministic approved look inheritance with explicit operations/provenance."""
from __future__ import annotations

from copy import deepcopy

from . import ContractError, digest, require, validate
from .direction import pointer

APPENDABLE = frozenset({"shape_material_grammar", "camera_grammar", "lighting_grammar", "grade_intent", "animation_grammar", "forbidden_treatments"})


def _is_locked(path, locks):
    return any(path == lock or path.startswith(lock + "/") or lock.startswith(path + "/") for lock in locks)


def _override_issues(values, override, locks):
    path = override["pointer"]
    issues = []
    def issue(code, message):
        issues.append({"code": code, "pointer": path, "message": message,
                       "severity": "blocking", "owner": "visual_development"})
    if not path.startswith("/values/") or path.count("/") != 2:
        issue("LOOK_POINTER", "Address one complete visual field under /values/.")
        return issues
    key = path.removeprefix("/values/")
    if key not in values:
        issue("LOOK_LOCKED", "Choose an existing visual field; an override cannot invent a field.")
    if _is_locked(path, locks):
        issue("LOOK_LOCKED", "This field is locked. Preserve the locked source constraints and remove the conflicting override; any needed scene detail must be authored into the base before locking it.")
    if override["operation"] == "append" and (key not in APPENDABLE or not isinstance(override["value"], list)):
        issue("LOOK_APPEND", "Append requires an array of items for a declared appendable visual field, not a string or scalar.")
    if override["operation"] == "clear":
        issue("LOOK_REQUIRED", "Every visual field is required; retain a complete value rather than clearing it.")
    return issues


def _apply_override(values, override, locks):
    issues = _override_issues(values, override, locks)
    if issues:
        first = issues[0]
        raise ContractError(first["code"], first["pointer"], first["message"])
    key = override["pointer"].removeprefix("/values/")
    value = deepcopy(override["value"])
    result = deepcopy(values)
    result[key] = result[key] + value if override["operation"] == "append" else value
    validate("VisualValues", result)
    return result


def preflight_look(bible: dict) -> dict:
    """Check every authored scene override without approving or changing a draft."""
    validate("VisualBible", bible)
    issues, locks = [], [row["pointer"] for row in bible["locks"]]
    for index, lock in enumerate(locks):
        try:
            pointer(bible, lock)
        except ContractError as exc:
            issues.append({"code": exc.code, "pointer": lock, "lock_index": index,
                "message": "The lock must name an existing value: " + str(exc),
                "severity": "blocking", "owner": "visual_development"})
    scenes = {}
    for index, override in enumerate(bible["overrides"]):
        values = scenes.setdefault(override["scope_id"], deepcopy(bible["values"]))
        found = _override_issues(values, override, locks)
        if not found:
            try:
                scenes[override["scope_id"]] = _apply_override(values, override, locks)
            except ContractError as exc:
                found = [{"code": exc.code, "pointer": override["pointer"],
                    "message": "The resulting visual field must match VisualValues: " + str(exc),
                    "severity": "blocking", "owner": "visual_development"}]
        issues.extend({**item, "override_index": index, "scope_id": override["scope_id"]} for item in found)
    return {"format": "storyatom.look_preflight/v1", "bible_id": bible["bible_id"],
        "look_revision": bible["look_revision"], "bible_sha256": digest(bible),
        "valid": not issues, "issues": issues, "automatic_acceptance": False}


def resolve_look(bible: dict, *, scene_id: str, snapshot_id: str,
                 shot_id: str | None = None, shot_overrides: list[dict] = (),
                 allowed_shot_pointers: tuple[str, ...] = ()) -> dict:
    validate("VisualBible", bible)
    require(bible["approval"] == "approved" and not bible["unresolved_decisions"], "LOOK_APPROVAL_REQUIRED", "/approval", "approved, resolved visual bible required")
    values = deepcopy(bible["values"])
    locks = [lock["pointer"] for lock in bible["locks"]]
    for lock in locks:
        pointer(bible, lock)
    origins = {key: {"pointer": "/values/" + key, "source_id": bible["bible_id"],
        "source_revision": bible["look_revision"], "operation": "base", "locked": _is_locked("/values/" + key, locks)} for key in values}
    overrides = [o for o in bible["overrides"] if o["scope_id"] == scene_id]
    for override in shot_overrides:
        validate("VisualOverride", override)
        require(shot_id is not None and override["scope_id"] == shot_id and override["pointer"] in allowed_shot_pointers, "LOOK_PERMISSION", override["pointer"], "shot override requires explicit authorization")
    for override in [*overrides, *shot_overrides]:
        path = override["pointer"]
        key = path.removeprefix("/values/")
        operation = override["operation"]
        values = _apply_override(values, override, locks)
        origins[key] = {"pointer": path, "source_id": override["scope_id"],
            "source_revision": bible["look_revision"], "operation": operation, "locked": False}
    result = {"schema_version": "1.0.0", "snapshot_id": snapshot_id,
        "look_revision": bible["look_revision"], "scene_id": scene_id, "values": values,
        "field_origins": list(origins.values()), "source_bible_id": bible["bible_id"]}
    validate("LookSnapshot", result)
    return result
