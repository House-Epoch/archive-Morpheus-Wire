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

    # Scene-to-location atomicity: a scene_id should occupy exactly ONE location.
    # A scene whose frames scatter across multiple distinct root locations reads
    # as incoherent setting-jumping (the miles_pilot failure: 30 frames under one
    # scene_id spanning five locations -> scene_purity 0.30). Normalize each
    # frame's location to its declared root (sublocation -> parent; an undeclared
    # sub-slug like ``loc_crossroads_center`` -> ``loc_crossroads``) so legitimate
    # sub-area variation within one place does not false-trip the check.
    sub_to_root: dict[str, str] = {}
    for parent_id, sub_ids in sublocations_by_parent.items():
        for sub_id in sub_ids:
            sub_to_root[str(sub_id)] = str(parent_id)

    def _root_of(loc_id: str) -> str:
        if not loc_id:
            return ""
        if loc_id in root_location_ids:
            return loc_id
        if loc_id in sub_to_root:
            return sub_to_root[loc_id]
        for root_id in root_location_ids:
            if loc_id == root_id or loc_id.startswith(f"{root_id}_"):
                return root_id
        return loc_id

    scene_roots: dict[str, set[str]] = {}
    for frame_id, frame in (getattr(graph, "frames", {}) or {}).items():
        scene_id = str(getattr(frame, "scene_id", "") or "").strip()
        if not scene_id:
            continue
        root = _root_of(str(getattr(frame, "location_id", "") or "").strip())
        if root:
            scene_roots.setdefault(scene_id, set()).add(root)
    multi_loc_scenes = {sid: roots for sid, roots in scene_roots.items() if len(roots) > 1}
    if multi_loc_scenes:
        sample = "; ".join(
            f"{sid}:{','.join(sorted(roots))}" for sid, roots in list(multi_loc_scenes.items())[:5]
        )
        gaps.append(
            f"{len(multi_loc_scenes)} scene(s) span multiple locations — a scene must occupy "
            f"exactly one location; split the scene or relabel the frames "
            f"(sample: {sample})"
        )

    # Prop localization: a NON-carried prop bound to a large share of frames reads
    # as "the same object in every shot" (the prop_bleed mess). Carried/held props
    # (a MacGuffin the lead moves with) legitimately recur and are exempt — per the
    # cross-project analysis we must NOT unbind those. Small projects are skipped
    # (sub-20-frame ratios are noise).
    all_frames = getattr(graph, "frames", {}) or {}
    n_frames = len(all_frames)
    if n_frames >= 20:
        prop_frame_count: dict[str, int] = {}
        # Per-prop per-scene tally so a prop CONCENTRATED in a single scene (its
        # active scene) is recognised as correctly localized — the bleed the gate
        # targets is a prop SPREAD across many scenes ("same object in every shot"),
        # not a prop central to one large scene (e.g. a Go board over a Go match).
        prop_scene_count: dict[str, dict[str, int]] = {}
        carried_props: set[str] = set()
        for frame in all_frames.values():
            scene_id = str(
                getattr(frame, "scene_id", "")
                or getattr(frame, "parent_beat_id", "")
                or ""
            ).strip()
            seen_props: set[str] = set()
            for pv in (getattr(frame, "prop_visible", []) or []):
                pid = str(getattr(pv, "prop_id", "") or "").strip()
                if pid:
                    seen_props.add(pid)
                    if str(getattr(pv, "holder_cast_id", "") or "").strip():
                        carried_props.add(pid)
            for cv in (getattr(frame, "cast_visible", []) or []):
                for pid in (getattr(cv, "props_held", []) or []):
                    if pid:
                        carried_props.add(str(pid))
            for pid in (getattr(frame, "prop_ids", []) or []):
                if pid:
                    seen_props.add(str(pid))
            for pid in seen_props:
                prop_frame_count[pid] = prop_frame_count.get(pid, 0) + 1
                by_scene = prop_scene_count.setdefault(pid, {})
                by_scene[scene_id] = by_scene.get(scene_id, 0) + 1

        def _dominant_scene_share(pid: str) -> float:
            counts = prop_scene_count.get(pid) or {}
            total = sum(counts.values())
            return (max(counts.values()) / total) if total else 0.0

        # Over-bound = non-carried, in >30% of ALL frames, AND not concentrated in a
        # single scene (dominant-scene share < 75%). A single-scene prop has a
        # dominant share of 1.0 and is exempt regardless of how large that scene is.
        overbound = [
            (pid, cnt) for pid, cnt in prop_frame_count.items()
            if pid not in carried_props
            and cnt / n_frames > 0.30
            and _dominant_scene_share(pid) < 0.75
        ]
        if overbound:
            overbound.sort(key=lambda kv: -kv[1])
            sample = "; ".join(
                f"{pid} {cnt}/{n_frames} across {len(prop_scene_count.get(pid) or {})} scenes"
                for pid, cnt in overbound[:5]
            )
            gaps.append(
                f"{len(overbound)} non-carried prop(s) appear in >30% of frames "
                f"SPREAD across scenes (over-bound; attach to the scenes where the "
                f"object is active, or mark it carried) (sample: {sample})"
            )

    return gaps


__all__ = [
    "graph_node_declaration_gaps",
    "non_base_cast_state_tags",
    "sublocation_ids_by_parent",
]
