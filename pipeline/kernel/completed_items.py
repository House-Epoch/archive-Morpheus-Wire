"""Map job payload ``completedItems`` → work_item entity keys (PR-06 freeze)."""

from __future__ import annotations

from typing import Any, Iterable, Mapping


# kind values already used as plan entity keys
_KNOWN_KINDS = frozenset(
    {
        "frame",
        "location",
        "cast",
        "prop",
        "beat",
        "project",
        "outline",
        "rep_barrier",
        "graph_snapshot",
        "export_package",
        "clip",
        "video",
        "reference",
    }
)


def completed_item_entity_key(entry: Mapping[str, Any]) -> str | None:
    """Map a completedItems entry to entity_key (``id`` for known kinds)."""
    if not isinstance(entry, Mapping):
        return None
    kind = str(entry.get("kind") or "").strip().lower()
    item_id = str(entry.get("id") or entry.get("entity_key") or "").strip()
    if not item_id:
        return None
    if kind and kind not in _KNOWN_KINDS:
        # Unknown kinds: skip item mirror (stage-only shadow)
        return None
    return item_id


def iter_succeeded_entity_keys(
    completed_items: Iterable[Any] | None,
) -> list[str]:
    keys: list[str] = []
    for entry in completed_items or []:
        if not isinstance(entry, Mapping):
            continue
        status = str(entry.get("status") or "succeeded").strip().lower()
        if status not in {"succeeded", "complete", "completed", "ok", "done", ""}:
            continue
        key = completed_item_entity_key(entry)
        if key:
            keys.append(key)
    return keys


def example_frame_f12_mapping() -> dict[str, str]:
    """Documented example: kind=frame,id=F12 → entity_key F12."""
    return {"kind": "frame", "id": "F12", "entity_key": "F12"}


__all__ = [
    "completed_item_entity_key",
    "example_frame_f12_mapping",
    "iter_succeeded_entity_keys",
]
