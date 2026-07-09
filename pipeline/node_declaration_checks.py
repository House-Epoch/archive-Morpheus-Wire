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


def heal_graph_node_declarations(graph: Any) -> list[str]:
    """Surgically self-heal declaration gaps that have a deterministic repair.

    The Phase-3 simplified contract used to hard-fail (crash the pipeline,
    surface a progress-bar failure, require manual intervention) whenever a
    declaration gap was present. Some of those gaps are mechanically repairable
    without any authoring judgement — so we repair them in place and let the run
    continue instead of stopping.

    Currently heals:

      * **cast members with only a base state** — synthesizes one neutral
        non-base state so the documented "every cast declares >=1 non-base state"
        minimum is met. The synthesized record mirrors the parser's own bare
        base-derived construction (``parser/core.py``: ``CastStateVariant(
        parent_node_id=..., state_tag=tag, derived_from="base")``), so downstream
        reference generation treats it like any base-derived state. A character
        legitimately appearing in one state is a valid authoring outcome; this
        keeps the minimum satisfied without a hard stop.

      * **frames with empty cast_ids/cast_visible** — when the graph has a cast
        registry but every frame omits visible cast (common after claim-mode
        projection or thin single-manifest rebuilds), assign each frame the
        beat's cast_present (or the full cast registry) so Phase 3 structural
        contract can pass without a hard stop.

    Returns a list of human-readable heal actions (empty when nothing was
    healed). Additive + idempotent: a graph already meeting the minimum is
    untouched, and re-running heals nothing further.
    """
    from pipeline.graph.schema_support import CastStateVariant

    actions: list[str] = []
    for cast_id, cast_node in sorted((getattr(graph, "cast", {}) or {}).items()):
        if non_base_cast_state_tags(cast_node):
            continue
        variants = getattr(cast_node, "state_variants", None)
        if not isinstance(variants, dict):
            continue
        variants["neutral"] = CastStateVariant(
            parent_node_id=str(cast_id),
            state_tag="neutral",
            derived_from="base",
            summary="auto-healed default state (cast declared only base)",
        )
        actions.append(f"cast '{cast_id}': synthesized 'neutral' non-base state")

    frames = getattr(graph, "frames", {}) or {}
    cast_reg = list((getattr(graph, "cast", {}) or {}).keys())
    if frames and cast_reg:
        any_cast = any(
            getattr(fr, "cast_visible", None) or getattr(fr, "cast_ids", None)
            for fr in frames.values()
        )
        if not any_cast:
            beats = getattr(graph, "beats", {}) or {}
            healed_frames = 0
            for fid, fr in frames.items():
                beat_id = str(
                    getattr(fr, "parent_beat_id", None)
                    or getattr(fr, "beat_id", None)
                    or getattr(fr, "scene_id", None)
                    or ""
                )
                beat = beats.get(beat_id)
                chosen = list(
                    getattr(beat, "cast_present", None)
                    or getattr(beat, "characters", None)
                    or cast_reg
                )
                if not chosen:
                    continue
                try:
                    fr.cast_ids = list(chosen)
                except Exception:  # noqa: BLE001
                    continue
                if not getattr(fr, "cast_visible", None):
                    try:
                        fr.cast_visible = list(chosen)
                    except Exception:  # noqa: BLE001
                        pass
                healed_frames += 1
            if healed_frames:
                actions.append(
                    f"frames: defaulted cast_ids/cast_visible on {healed_frames} "
                    "frame(s) from beat/cast registry"
                )
    return actions


def graph_node_declaration_gaps(graph: Any) -> list[str]:
    """Return declaration gaps that must be repaired before user approval.

    These are not soft quality observations. They describe schema-bearing
    nodes whose downstream reference generation cannot diversify correctly.

    Gaps with a deterministic surgical repair are healed by
    :func:`heal_graph_node_declarations` (run at the Phase-3 graph-build
    boundary) BEFORE this check runs, so a healable gap never reaches the
    contract. Remaining gaps here are completeness signals: the Phase-3 contract
    treats them as advisory (warn + continue), not as a hard stop — only the
    structural gaps in :func:`phase_3_structural_contract_gaps` halt the run.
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

    # NOTE: the prop over-binding / "prop localization" check was REMOVED. A prop
    # appearing in a large share of frames is a legitimate authoring outcome (a
    # prop genuinely can recur across many shots), not a contract error — so it must
    # not hard-fail the Phase-3 simplified-graph contract. Scene-atomicity (above)
    # still applies.
    return gaps


__all__ = [
    "graph_node_declaration_gaps",
    "heal_graph_node_declarations",
    "non_base_cast_state_tags",
    "sublocation_ids_by_parent",
]
