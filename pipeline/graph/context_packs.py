"""Deterministic context-pack assembler — adopts PR-86 §4.4 / §4.5.5 shape.

The two builders here run AFTER the manifest stage produces a populated
`NarrativeGraph`. They join scene + cast + location + prop data into
single self-contained payloads that downstream frame, image, and video
assemblers read as their sole input, so each consumer sees one tidy
bundle instead of having to traverse the whole graph.

There is **no LLM here**. Both builders are pure code; deterministic
input ↔ output. Failures surface as missing keys / empty fields rather
than retries.

Ownership invariants enforced (see `agent_prompts/shared/field_definitions.md`
for the canonical statement):

  • The CAST owns the AGE — every `CastPresentRecord.active_age` resolves to
    an existing entry in `CastNode.age_variants` OR to the synthetic
    default tag (`CAST_DEFAULT_AGE_TAG`) when no variant is pinned.
  • The AGE owns the STATE — every `CastPresentRecord.cast_state_id` is
    the full composite ID `<cast_id>_<age_tag>_<state_tag>` produced via
    `cast_state_composite_id`. Bare `state_tag` is never exposed.
  • The LOCATION owns the SUBLOCATION — `tagged_location.sub_location_id`
    is the composite `<location_id>_<sublocation_tag>` whenever a sub is
    resolved. Bare sublocation tags are never exposed.
  • The PROP owns the STATE — each `tagged_props[*].state_id` is the
    composite `<prop_id>_<state_tag>` when the frame pins a state.

`cast_to_cast_relations` is carved out of the frame's broader
`spatial_relations` by scanning each prose line for ≥2 cast tags from
this frame's CAST_PRESENT — frame agents read that list as the advisory
constraint surface on which cast appears together and how they face
each other. Persisted onto the graph keyed by FRAME id (beat-keyed
entries are legacy snapshots only).
"""

from __future__ import annotations

import re
from typing import Any

from core.morpheuswire_contracts import (
    creative_freedom_contract,
    normalize_creative_freedom_tier,
)
from pipeline.graph.narrative_graph import NarrativeGraph
from pipeline.graph.schema import BeatNode, CastNode, FrameNode, LocationNode, PropNode, SubLocationNode, WorldContext
from pipeline.graph.schema_support import (
    CAST_DEFAULT_AGE_TAG,
    CastStateVariant,
    FrameCastVisible,
    cast_state_composite_id,
    landmark_composite_id,
    prop_state_composite_id,
    resolve_cast_state_tag,
    sublocation_composite_id,
)


# ─── public output shapes ────────────────────────────────────────────────────


def _cast_present_record(
    cast_id: str,
    cast_node: CastNode | None,
    age_tag: str,
    state_tag: str,
    state_summary: str,
    beat_parent_id: str,
) -> dict[str, Any]:
    """Build one CAST_PRESENT entry for the Frame_Context_Pack.

    Cast-state is the addressing primitive — `cast_state_id` carries the
    canonical composite triple. Bare `cast_id` is kept too so existing
    code that still filters by cast can keep working.
    """
    species = (cast_node.species or "human") if cast_node else "human"
    age_resolved = (age_tag or CAST_DEFAULT_AGE_TAG).strip() or CAST_DEFAULT_AGE_TAG
    state_resolved = (state_tag or "").strip()
    return {
        "cast_id": cast_id,
        "species": species,
        "active_age": age_resolved,
        "active_state_tag": state_resolved,
        "cast_state_id": cast_state_composite_id(cast_id, age_resolved, state_resolved) if state_resolved else "",
        "beat_parent_id": beat_parent_id,
        "state_visible_summary": (state_summary or "").strip(),
    }


def _resolve_active_state_for_cast(
    cast_id: str,
    cast_node: CastNode | None,
    frame_cv: FrameCastVisible | None,
) -> tuple[str, str, str]:
    """Pick (age_tag, state_tag, summary) for a cast appearance.

    Resolution order (frame > variant override > cast default > base):

      1. `frame_cv.active_state_tag` / `frame_cv.state` — frame-level pin.
      2. `frame_cv.active_age` (if a writer populated it) — variant pin.
      3. `cast_node.age` — cast's default age.
      4. `CAST_DEFAULT_AGE_TAG` ("default") — synthetic age for legacy
         `CastNode.state_variants` entries.

    Summary falls through to whichever state actually owns the writer
    description for the rendered period.
    """
    state_tag = ""
    age_tag = CAST_DEFAULT_AGE_TAG
    summary = ""

    if frame_cv is not None:
        state_tag = resolve_cast_state_tag(
            getattr(frame_cv, "active_state_tag", None) or "",
            getattr(frame_cv, "state", None) or "",
        )
        explicit_age = (getattr(frame_cv, "active_age", None) or "").strip()
        if explicit_age:
            age_tag = explicit_age

    if cast_node is not None:
        if age_tag == CAST_DEFAULT_AGE_TAG and (cast_node.age or "").strip():
            age_tag = cast_node.age.strip()

        # Look up the state's wardrobe summary. Order:
        #   1. age_variants[age_tag].states[state_tag]
        #   2. state_variants[state_tag] (CastNode legacy — treat as default-age)
        if state_tag:
            variant = (cast_node.age_variants or {}).get(age_tag)
            sv: CastStateVariant | None = None
            if variant is not None:
                sv = (variant.states or {}).get(state_tag)
            if sv is None:
                sv = (cast_node.state_variants or {}).get(state_tag)
            if sv is not None:
                summary = (sv.condition or sv.description or sv.clothing or "").strip()

    return age_tag, state_tag, summary


def _spatial_relations_for_beat(beat: BeatNode | None) -> list[str]:
    """Pull all per-cast `relational_position` lines visible from this beat.

    Stage 2 stores spatial relations on each FrameCastVisible
    (`relational_position` list) and on `blocking_preferences.relational_position`.
    Until a dedicated `BeatNode.spatial_relations` field exists, we treat
    the per-cast lines as the de-facto beat-level relation pool.
    """
    return []  # extension point — beat-level pool is unused today


def _carve_cast_to_cast(
    relations: list[str], cast_present_tags: list[str]
) -> list[str]:
    """Return relations that mention ≥2 cast tags from CAST_PRESENT.

    Mirrors PR-86 `context_packs.py:199-204`. Lower-cases both sides and
    matches each tag on token boundaries (audit G7: a bare substring match
    let `cast_mei` count as "mentioned" inside `cast_meilin`). Relation lines
    are often underscore-joined (`cast_a_facing_cast_b_across_table`), so the
    boundary class is "next char is not a letter/digit" — an underscore IS a
    valid tag boundary, but a letter continuation (`cast_meilin`) is not.
    """
    if not relations or not cast_present_tags:
        return []
    cast_tags_lower = {(tag or "").strip().lower() for tag in cast_present_tags if tag}
    cast_tags_lower.discard("")
    if not cast_tags_lower:
        return []
    tag_patterns = [
        re.compile(r"(?<![a-z0-9])" + re.escape(tag) + r"(?![a-z0-9])")
        for tag in sorted(cast_tags_lower)
    ]
    out: list[str] = []
    for rel in relations:
        rel_lower = (rel or "").strip().lower()
        if not rel_lower:
            continue
        mentions = sum(1 for pattern in tag_patterns if pattern.search(rel_lower))
        if mentions >= 2:
            out.append(rel)
    return out


# ─── Scene Context Pack (§4.4) ───────────────────────────────────────────────


def build_scene_context_pack(
    graph: NarrativeGraph,
    scene_id: str,
) -> dict[str, Any]:
    """Build the Scene_Context_Pack consumed by beat-row Ripple workers.

    Joins the scene's beats + the world + each cast/prop/location involved.
    Beat-row workers (entity_rep, cast_continuity, frame_position) read
    this single payload instead of crawling the full graph.
    """
    # A "scene" in the simplified graph collapses onto the beat that owns
    # all the frames for that narrative arc. The legacy scene-id alias on
    # BeatNode is just a back-compat read of beat_id (see schema.py), so
    # matching on `beat_id` alone covers both callers.
    beats_in_scene: list[BeatNode] = [
        beat
        for beat in graph.beats.values()
        if beat.beat_id == scene_id
    ]

    # Collect every cast/prop/location involved across the beats.
    involved_cast: list[str] = []
    involved_props: list[str] = []
    locations_involved: list[str] = []
    seen_cast: set[str] = set()
    seen_props: set[str] = set()
    seen_locs: set[str] = set()
    for beat in beats_in_scene:
        for ctag in beat.cast_present or []:
            if ctag and ctag not in seen_cast:
                seen_cast.add(ctag)
                involved_cast.append(ctag)
        for ptag in beat.props_present or []:
            if ptag and ptag not in seen_props:
                seen_props.add(ptag)
                involved_props.append(ptag)
        loc_tag = (beat.primary_location or "").strip()
        if loc_tag and loc_tag not in seen_locs:
            seen_locs.add(loc_tag)
            locations_involved.append(loc_tag)

    tagged_cast = [
        graph.cast[ctag].model_dump(mode="json")
        for ctag in involved_cast
        if ctag in graph.cast
    ]
    tagged_props = [
        graph.props[ptag].model_dump(mode="json")
        for ptag in involved_props
        if ptag in graph.props
    ]
    tagged_locations: list[dict[str, Any]] = []
    for loc_tag in locations_involved:
        # `loc_tag` may be either a root location_id or a sublocation_id.
        # Resolve both lookups so the pack carries whichever is present.
        loc_node = graph.locations.get(loc_tag)
        if loc_node is not None:
            tagged_locations.append({
                "kind": "location",
                "composite_id": loc_tag,
                "node": loc_node.model_dump(mode="json"),
            })
            continue
        sub_node = graph.sublocations.get(loc_tag)
        if sub_node is not None:
            parent = (sub_node.parent_location_id or "").strip()
            tagged_locations.append({
                "kind": "sublocation",
                "composite_id": sublocation_composite_id(parent, loc_tag),
                "parent_location_id": parent,
                "node": sub_node.model_dump(mode="json"),
            })

    return {
        "kind": "scene_context_pack",
        "scene_id": scene_id,
        "world": graph.world.model_dump(mode="json"),
        "tagged_species": [
            sp.model_dump(mode="json")
            for sp in (graph.world.species_records or [])
        ],
        "involved_cast": involved_cast,
        "tagged_cast": tagged_cast,
        "involved_props": involved_props,
        "tagged_props": tagged_props,
        "tagged_locations": tagged_locations,
        "beats": [beat.model_dump(mode="json") for beat in beats_in_scene],
    }


# ─── Frame Context Pack (§4.5.5) ─────────────────────────────────────────────


def _creative_freedom_policy(graph: NarrativeGraph) -> dict[str, Any]:
    """Canonical creative-freedom policy carried to every context pack.

    Mirrors the legacy "Creative Freedom (Extracted)" block so frame/video
    agents always see the tier, permission, and (critically) the failure
    modes that tell them how to avoid drift. Blanks fall back to the tier
    contract so the policy is never empty.
    """
    project = graph.project
    tier = normalize_creative_freedom_tier(getattr(project, "creative_freedom", ""))
    contract = creative_freedom_contract(tier)
    return {
        "creative_freedom": tier,
        "permission": (
            str(getattr(project, "creative_freedom_permission", "") or "").strip()
            or contract["permission"]
        ),
        "failure_modes": (
            str(getattr(project, "creative_freedom_failure_modes", "") or "").strip()
            or contract["failure_modes"]
        ),
        "dialogue_policy": (
            str(getattr(project, "dialogue_policy", "") or "").strip()
            or contract["dialogue_policy"]
        ),
        "can_create_dialogue": tier in {"creative", "unbounded"},
    }


def build_frame_context_pack(
    graph: NarrativeGraph,
    frame_id: str,
) -> dict[str, Any]:
    """Build the Frame_Context_Pack consumed by frame-row Ripple workers.

    The key adoption from PR-86 is `cast_present` — every entry carries
    the canonical composite cast-age-state id so frame agents address
    cast STATES, never bare cast ids. The pack also exposes the
    carved-out `cast_to_cast_relations` so inter-cast relations are a
    first-class section instead of being mixed into spatial_relations.
    """
    frame: FrameNode | None = graph.frames.get(frame_id)
    if frame is None:
        return {
            "kind": "frame_context_pack",
            "frame_id": frame_id,
            "world": graph.world.model_dump(mode="json"),
            "cast_present": [],
            "tagged_cast": [],
            "tagged_props": [],
            "tagged_location": None,
            "tagged_landmarks": [],
            "spatial_relations": [],
            "cast_to_cast_relations": [],
            "sensitivity_hints": None,
            "creative_freedom_policy": _creative_freedom_policy(graph),
        }

    beat_id = (
        getattr(frame, "parent_beat_id", "")
        or getattr(frame, "scene_id", "")
        or ""
    )
    beat: BeatNode | None = graph.beats.get(beat_id) if beat_id else None

    # Build CAST_PRESENT — one entry per visible cast appearance. Each
    # entry's `cast_state_id` is the canonical composite triple.
    cast_present_records: list[dict[str, Any]] = []
    cast_present_tags: list[str] = []
    seen_cast: set[str] = set()
    for fcv in frame.cast_visible or []:
        cast_id = (getattr(fcv, "cast_id", "") or "").strip()
        if not cast_id:
            continue
        if cast_id in seen_cast:
            continue
        seen_cast.add(cast_id)
        cast_present_tags.append(cast_id)
        cast_node = graph.cast.get(cast_id)
        age_tag, state_tag, summary = _resolve_active_state_for_cast(
            cast_id, cast_node, fcv
        )
        cast_present_records.append(
            _cast_present_record(
                cast_id=cast_id,
                cast_node=cast_node,
                age_tag=age_tag,
                state_tag=state_tag,
                state_summary=summary,
                beat_parent_id=beat_id,
            )
        )

    # Tagged cast registry — full CastNode payloads for every visible cast.
    tagged_cast = [
        graph.cast[ctag].model_dump(mode="json")
        for ctag in cast_present_tags
        if ctag in graph.cast
    ]

    # Resolve the active location. Prefer the frame's pin; fall back to
    # the parent beat's primary_location.
    location_tag = (
        getattr(frame, "location_id", "")
        or (beat.primary_location if beat is not None else "")
        or ""
    )
    tagged_location: dict[str, Any] | None = None
    tagged_landmarks: list[dict[str, Any]] = []
    if location_tag:
        # Sub-location takes precedence — the renderer addresses subs by
        # their composite `<location>_<sublocation>` id.
        sub_node: SubLocationNode | None = graph.sublocations.get(location_tag)
        if sub_node is not None:
            parent = (sub_node.parent_location_id or "").strip()
            tagged_location = {
                "kind": "sublocation",
                "composite_id": sublocation_composite_id(parent, location_tag),
                "parent_location_id": parent,
                "node": sub_node.model_dump(mode="json"),
            }
            for landmark in sub_node.landmarks or []:
                tagged_landmarks.append({
                    "composite_id": landmark_composite_id(parent, location_tag, landmark.tag),
                    "tag": landmark.tag,
                    "visual_description": landmark.visual_description,
                    "wall_or_floor": landmark.wall_or_floor,
                    "fixed_or_movable": landmark.fixed_or_movable,
                })
        else:
            loc_node: LocationNode | None = graph.locations.get(location_tag)
            if loc_node is not None:
                tagged_location = {
                    "kind": "location",
                    "composite_id": location_tag,
                    "node": loc_node.model_dump(mode="json"),
                }
                # Roll up landmarks from every sublocation that names this
                # location as its parent.
                for sub in graph.sublocations.values():
                    if (sub.parent_location_id or "") != location_tag:
                        continue
                    sub_tag = sub.location_id
                    for landmark in sub.landmarks or []:
                        tagged_landmarks.append({
                            "composite_id": landmark_composite_id(location_tag, sub_tag, landmark.tag),
                            "tag": landmark.tag,
                            "visual_description": landmark.visual_description,
                            "wall_or_floor": landmark.wall_or_floor,
                            "fixed_or_movable": landmark.fixed_or_movable,
                            "sublocation_id": sublocation_composite_id(location_tag, sub_tag),
                        })

    # Tagged props — frame's prop_visible references with composite state IDs.
    tagged_props: list[dict[str, Any]] = []
    for fpv in frame.prop_visible or []:
        prop_id = (getattr(fpv, "prop_id", "") or "").strip()
        if not prop_id:
            continue
        prop_node: PropNode | None = graph.props.get(prop_id)
        # Frame may pin a specific state on FramePropVisible; otherwise
        # fall through to the prop's default `base`.
        state_tag = (getattr(fpv, "active_state_tag", "") or getattr(fpv, "state", "") or "base").strip() or "base"
        entry = {
            "prop_id": prop_id,
            "active_state_tag": state_tag,
            "state_id": prop_state_composite_id(prop_id, state_tag),
        }
        if prop_node is not None:
            entry["node"] = prop_node.model_dump(mode="json")
        tagged_props.append(entry)

    # Spatial relations from the frame's per-cast blocking — flatten the
    # `relational_position` lists into a single beat-level pool and carve
    # the cast-to-cast subset.
    spatial_relations: list[str] = []
    for fcv in frame.cast_visible or []:
        for line in getattr(fcv, "relational_position", []) or []:
            text = (str(line) or "").strip()
            if text and text not in spatial_relations:
                spatial_relations.append(text)
    cast_to_cast = _carve_cast_to_cast(spatial_relations, cast_present_tags)

    # Persist the carved-out relations onto the graph keyed by FRAME — the
    # frame prompt assembler reads them from there. Keying per frame (audit
    # G7) stops frame A's blocking from leaking into frame B of the same
    # beat; writing unconditionally (including empty) clears stale entries
    # when a frame is rebuilt with no inter-cast relations.
    graph.cast_to_cast_relations[frame_id] = list(cast_to_cast)

    return {
        "kind": "frame_context_pack",
        "frame_id": frame_id,
        "beat_id": beat_id,
        "scene_id": getattr(frame, "scene_id", ""),
        "world": graph.world.model_dump(mode="json"),
        "tagged_species": [
            sp.model_dump(mode="json")
            for sp in (graph.world.species_records or [])
        ],
        "cast_present": cast_present_records,
        "tagged_cast": tagged_cast,
        "tagged_props": tagged_props,
        "tagged_location": tagged_location,
        "tagged_landmarks": tagged_landmarks,
        "spatial_relations": spatial_relations,
        "cast_to_cast_relations": cast_to_cast,
        "sensitivity_hints": (
            frame.sensitivity_hints.model_dump(mode="json")
            if frame.sensitivity_hints is not None
            else None
        ),
        "creative_freedom_policy": _creative_freedom_policy(graph),
    }


__all__ = [
    "build_scene_context_pack",
    "build_frame_context_pack",
]
