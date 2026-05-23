"""Mechanical declaration-completeness checks for Phase 1-3 graph nodes."""

from __future__ import annotations

from typing import Any


def non_base_cast_state_tags(cast_node: Any) -> set[str]:
    """Return declared cast state tags excluding the synthetic/base identity."""
    tags = {
        str(tag or getattr(variant, "state_tag", "") or "").strip()
        for tag, variant in (getattr(cast_node, "state_variants", {}) or {}).items()
    }
    for age_variant in (getattr(cast_node, "age_variants", {}) or {}).values():
        tags.update(
            str(tag or getattr(variant, "state_tag", "") or "").strip()
            for tag, variant in (getattr(age_variant, "states", {}) or {}).items()
        )
    return {tag for tag in tags if tag and tag != "base"}


def sublocation_ids_by_parent(graph: Any) -> dict[str, set[str]]:
    """Group concrete sublocation ids under their root location id."""
    by_parent: dict[str, set[str]] = {}
    for sub_id, sublocation in (getattr(graph, "sublocations", {}) or {}).items():
        parent_id = str(getattr(sublocation, "parent_location_id", "") or "").strip()
        location_id = str(getattr(sublocation, "location_id", "") or sub_id or "").strip()
        if not parent_id or not location_id:
            continue
        by_parent.setdefault(parent_id, set()).add(location_id)
    return by_parent


def graph_node_declaration_gaps(graph: Any) -> list[str]:
    """Return declaration gaps that must be repaired before user approval.

    These are not soft quality observations. They describe schema-bearing
    nodes whose downstream reference generation cannot diversify correctly.
    """
    gaps: list[str] = []

    cast_missing_non_base = [
        cast_id
        for cast_id, cast_node in sorted((getattr(graph, "cast", {}) or {}).items())
        if not non_base_cast_state_tags(cast_node)
    ]
    if cast_missing_non_base:
        gaps.append(
            f"{len(cast_missing_non_base)} cast member(s) declare only base/no non-base state "
            f"(sample: {', '.join(cast_missing_non_base[:8])})"
        )

    sublocations_by_parent = sublocation_ids_by_parent(graph)
    locations_missing_sublocations = [
        location_id
        for location_id in sorted((getattr(graph, "locations", {}) or {}).keys())
        if not sublocations_by_parent.get(str(location_id))
    ]
    if locations_missing_sublocations:
        gaps.append(
            f"{len(locations_missing_sublocations)} location(s) declare no sublocations "
            f"(sample: {', '.join(locations_missing_sublocations[:8])})"
        )

    root_location_ids = set((getattr(graph, "locations", {}) or {}).keys())
    frame_root_location_refs: list[str] = []
    for frame_id, frame in sorted((getattr(graph, "frames", {}) or {}).items()):
        location_id = str(getattr(frame, "location_id", "") or "").strip()
        if location_id in root_location_ids and sublocations_by_parent.get(location_id):
            frame_root_location_refs.append(f"{frame_id}->{location_id}")
    if frame_root_location_refs:
        gaps.append(
            f"{len(frame_root_location_refs)} frame(s) target root locations instead of declared sublocations "
            f"(sample: {', '.join(frame_root_location_refs[:8])})"
        )

    return gaps


__all__ = [
    "graph_node_declaration_gaps",
    "non_base_cast_state_tags",
    "sublocation_ids_by_parent",
]
