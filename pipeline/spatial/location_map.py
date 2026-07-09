"""G-M3 — Validate graph locations against construct_ref_map after S-BUILD."""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence


def collect_required_location_ids(graph: Any) -> list[str]:
    """All location ids referenced by beats/scenes + registry roots/sublocs."""
    ids: list[str] = []
    seen: set[str] = set()

    def add(x: Any) -> None:
        s = str(x or "").strip()
        if s and s not in seen:
            seen.add(s)
            ids.append(s)

    for lid in (getattr(graph, "locations", None) or {}):
        add(lid)
    for sid in (getattr(graph, "sublocations", None) or {}):
        add(sid)
    for beat in (getattr(graph, "beats", None) or {}).values():
        add(getattr(beat, "primary_location", None))
    for scene in (getattr(graph, "scene_nodes", None) or {}).values():
        add(getattr(scene, "primary_location", None))
    for frame in (getattr(graph, "frames", None) or {}).values():
        add(getattr(frame, "location_id", None))
    return ids


def validate_construct_ref_map(
    graph: Any,
    construct_ref_map: Mapping[str, str] | None,
    *,
    unmapped: Optional[Sequence[str]] = None,
    fail_closed: bool = True,
) -> dict[str, Any]:
    """Every required loc must be in map or explicit unmapped list.

    Returns report; raises ValueError when fail_closed and missing required.
    """
    required = collect_required_location_ids(graph)
    cref = dict(construct_ref_map or {})
    unmapped_set = {str(u).strip() for u in (unmapped or []) if str(u).strip()}
    missing = [lid for lid in required if lid not in cref and lid not in unmapped_set]
    report = {
        "ok": not missing,
        "required": required,
        "mapped": [lid for lid in required if lid in cref],
        "unmappedExplicit": [lid for lid in required if lid in unmapped_set],
        "missing": missing,
        "code": "" if not missing else "CONSTRUCT_REF_MISSING",
    }
    if missing and fail_closed:
        raise ValueError(
            f"CONSTRUCT_REF_MISSING: locations not in construct_ref_map or unmapped: {missing}"
        )
    return report


__all__ = [
    "collect_required_location_ids",
    "validate_construct_ref_map",
]
