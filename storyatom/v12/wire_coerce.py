"""Map mmap / agent field names onto canonical schema keys before wire validation.

Agents follow SYSTEM PROMPTs (mmap language). Schemas use stable graph keys.
Coercion is renames + light extraction only — never invents narrative content.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def coerce_payload(payload_schema: str, payload: Any) -> Any:
    """Return a payload adjusted for the named schema (in-place-safe copy)."""
    if not isinstance(payload, dict):
        return payload
    name = payload_schema.replace("\\", "/").split("/")[-1].lower()
    if name == "scenes.schema.json":
        return _coerce_scenes(payload)
    if name == "entity_enrich.schema.json":
        return _coerce_entity_enrich(payload)
    return payload


def _coerce_scenes(payload: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(payload)
    scenes = out.get("scenes")
    if not isinstance(scenes, list):
        return out
    coerced: list[Any] = []
    for item in scenes:
        if isinstance(item, dict):
            coerced.append(_coerce_one_scene(item))
        else:
            coerced.append(item)
    out["scenes"] = coerced
    return out


def _coerce_one_scene(scene: dict[str, Any]) -> dict[str, Any]:
    s = dict(scene)

    if "id" not in s and s.get("scene_id"):
        s["id"] = s.pop("scene_id")
    else:
        s.pop("scene_id", None)

    if "relevant_props" in s:
        raw = s.pop("relevant_props")
        if not s.get("prop_ids"):
            s["prop_ids"] = _extract_prop_ids(raw)

    if "information_change" in s:
        val = s.pop("information_change")
        if "information_delta" not in s:
            s["information_delta"] = val

    if "interior_exterior" not in s:
        interior = s.get("interior")
        exterior = s.get("exterior")
        if interior is True or (isinstance(interior, str) and interior.lower() in {"true", "interior", "yes"}):
            s["interior_exterior"] = "interior"
        elif exterior is True or (isinstance(exterior, str) and exterior.lower() in {"true", "exterior", "yes"}):
            s["interior_exterior"] = "exterior"
        elif isinstance(interior, str) and interior.lower() in {"interior", "exterior"}:
            s["interior_exterior"] = interior.lower()
        elif isinstance(exterior, str) and exterior.lower() in {"interior", "exterior"}:
            s["interior_exterior"] = exterior.lower()
    # interior/exterior bools (or free-form) are not schema fields
    s.pop("interior", None)
    s.pop("exterior", None)

    return s


def _extract_prop_ids(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw] if raw.startswith("prop_") or raw else ([raw] if raw else [])
    if not isinstance(raw, list):
        return []
    ids: list[str] = []
    for item in raw:
        if isinstance(item, str) and item:
            ids.append(item)
        elif isinstance(item, dict):
            pid = item.get("prop_id") or item.get("id")
            if isinstance(pid, str) and pid:
                ids.append(pid)
    return ids


def _coerce_entity_enrich(payload: dict[str, Any]) -> dict[str, Any]:
    """Light alias cleanup for enrich payloads (cast/location/prop)."""
    out = deepcopy(payload)
    # prop agent uses identifying_marks; leave fields as-is — schema accepts them.
    if "state_id" in out and "id" not in out and isinstance(out.get("states"), list):
        pass
    # Normalize state ids: state_id → id when present on state objects
    states = out.get("states")
    if isinstance(states, list):
        fixed = []
        for st in states:
            if not isinstance(st, dict):
                fixed.append(st)
                continue
            node = dict(st)
            if "id" not in node and node.get("state_id"):
                node["id"] = node.pop("state_id")
            fixed.append(node)
        out["states"] = fixed
    return out
