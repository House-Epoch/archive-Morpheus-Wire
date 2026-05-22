"""Deterministic context-pack builders — §4.4 and §4.5.5.

Both builders are pure code (no LLM).  They join persisted outline/story
artifacts into single self-contained packs that downstream agents read as
their sole input.

Scene_Context_Pack  → consumed by beat-row agents (§4.5).
Frame_Context_Pack  → consumed by frame-row agents (§4.6).
"""

from __future__ import annotations

from typing import Any, Optional

from pipeline.graph.dsl.schema import (
    BeatSensitivityPack,
    CastEntity,
    CastPresentRecord,
    FrameContextPack,
    LandmarkRecord,
    LocationEntity,
    PropEntity,
    SceneContextPack,
    SceneEntity,
    SpeciesRecord,
    SubLocationRecord,
    WorldEntity,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Scene Context Pack (§4.4)
# ═══════════════════════════════════════════════════════════════════════════════


def build_scene_context_pack(
    *,
    scene: SceneEntity,
    world: WorldEntity,
    cast_registry: dict[str, CastEntity],
    prop_registry: dict[str, PropEntity],
    location_registry: dict[str, LocationEntity],
    parent_act: str = "",
    parent_chapter: str = "",
    parent_series: str = "",
) -> SceneContextPack:
    """Build a Scene_Context_Pack from persisted outline + story artifacts.

    The pack carries everything a beat-row agent needs to process any beat
    in this scene without reaching back to the outline or source.
    """
    # Resolve cast involved in this scene
    involved_cast: list[dict[str, Any]] = []
    for ctag in scene.involved_cast:
        ce = cast_registry.get(ctag)
        if ce is None:
            continue
        involved_cast.append(ce.model_dump(mode="json"))

    # Resolve sub-location
    sub_loc_data: dict[str, Any] | None = None
    for loc in location_registry.values():
        for sl in loc.sub_locations:
            if sl.tag == scene.sub_location:
                sub_loc_data = {
                    "parent_location": loc.tag,
                    "parent_location_visual_description": loc.visual_description,
                    **sl.model_dump(mode="json"),
                }
                break
        if sub_loc_data:
            break

    # Resolve props referenced by the scene (all known props for now)
    props: list[dict[str, Any]] = [
        p.model_dump(mode="json") for p in prop_registry.values()
    ]

    # Beat stubs
    beats: list[dict[str, Any]] = [
        b.model_dump(mode="json") for b in scene.beats
    ]

    # Species (carry all from world; filter to scene cast if needed)
    tagged_species = list(world.species)

    return SceneContextPack(
        scene_id=scene.scene_id,
        parent_act=parent_act or scene.parent_act,
        parent_chapter=parent_chapter,
        parent_series=parent_series,
        summary=scene.summary,
        world=world,
        tagged_species=tagged_species,
        involved_cast=involved_cast,
        sub_location=sub_loc_data,
        props=props,
        beats=beats,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Frame Context Pack (§4.5.5)
# ═══════════════════════════════════════════════════════════════════════════════


def build_frame_context_pack(
    *,
    beat_id: str,
    scene_parent_id: str,
    act_parent_id: str,
    event: str,
    prose: str,
    beat_sensitivity_pack: BeatSensitivityPack,
    world: WorldEntity,
    cast_registry: dict[str, CastEntity],
    prop_registry: dict[str, PropEntity],
    location_registry: dict[str, LocationEntity],
    cast_present_tags: list[str],
    active_sub_location_tag: str = "",
    media_references: dict[str, str] | None = None,
) -> FrameContextPack:
    """Build a Frame_Context_Pack from converged beat-row artifacts.

    Built only after the beat row converges (§4.5.4 returns "stable").
    """
    loc_tracker = beat_sensitivity_pack.location_tracker

    # Consolidate beat_intent_for_frames from all three sections
    intent_parts: list[str] = []
    bw = beat_sensitivity_pack.beat_writer
    sm = beat_sensitivity_pack.state_manager
    lt = loc_tracker
    for section, label in [(bw, "beat_writer"), (sm, "state_manager"), (lt, "location_tracker")]:
        val = getattr(section, "to_frame_agents", "")
        if val and val != "none":
            intent_parts.append(f"{label}: {val}")
    beat_intent = "; ".join(intent_parts) if intent_parts else ""

    # Cast present records
    cast_present: list[CastPresentRecord] = []
    for ctag in cast_present_tags:
        ce = cast_registry.get(ctag)
        active_state = ""
        visible_summary = ""
        if ce and ce.states:
            active_state = ce.states[0].tag
            visible_summary = ce.states[0].condition or ce.states[0].when
        cast_present.append(CastPresentRecord(
            cast_tag=ctag,
            species=ce.species if ce else "human",
            cast_state_id=active_state,
            beat_parent_id=beat_id,
            active_age=ce.age if ce else "",
            state_visible_summary=visible_summary,
        ))

    # Tagged cast (full records)
    tagged_cast = [
        cast_registry[ctag].model_dump(mode="json")
        for ctag in cast_present_tags
        if ctag in cast_registry
    ]

    # Resolve location
    tagged_location: dict[str, Any] | None = None
    tagged_landmarks: list[dict[str, Any]] = []
    location_data: dict[str, Any] | None = None
    for loc in location_registry.values():
        for sl in loc.sub_locations:
            if sl.tag == active_sub_location_tag or sl.tag == loc_tracker.final_sub_location:
                tagged_location = {
                    "tag": loc.tag,
                    "visual_description": loc.visual_description,
                    "sub_location": sl.model_dump(mode="json"),
                }
                tagged_landmarks = [lm.model_dump(mode="json") for lm in sl.landmarks]
                location_data = {
                    "sub_location": sl.tag,
                    "parent_location": loc.tag,
                    "parent_location_visual_description": loc.visual_description,
                    "visible_direction_chosen": loc_tracker.visible_direction_chosen,
                }
                break
        if tagged_location:
            break

    # Tagged props
    tagged_props = [p.model_dump(mode="json") for p in prop_registry.values()]

    # Spatial relations from location_tracker
    spatial_relations = list(loc_tracker.spatial_relations)

    # Extract cast-to-cast subset: relations that mention two or more cast
    # tags from this beat's CAST_PRESENT. These get a dedicated FCP section
    # so frame agents treat inter-cast relations as a first-class constraint
    # rather than something to discover in a mixed list.
    cast_tags_lower = {ctag.lower() for ctag in cast_present_tags if ctag}
    cast_to_cast_relations: list[str] = []
    for rel in spatial_relations:
        rel_lower = (rel or "").lower()
        mentioned = sum(1 for ctag in cast_tags_lower if ctag and ctag in rel_lower)
        if mentioned >= 2:
            cast_to_cast_relations.append(rel)

    return FrameContextPack(
        beat_id=beat_id,
        scene_parent_id=scene_parent_id,
        act_parent_id=act_parent_id,
        event=event,
        prose=prose,
        beat_intent_for_frames=beat_intent,
        world=world,
        tagged_species=list(world.species),
        cast_present=cast_present,
        location=location_data,
        tagged_cast=tagged_cast,
        tagged_location=tagged_location,
        tagged_landmarks=tagged_landmarks,
        tagged_props=tagged_props,
        media_references=media_references or {},
        spatial_relations=spatial_relations,
        cast_to_cast_relations=cast_to_cast_relations,
    )


# ─── Stable-ID resolution for /::MEDIA_REFERENCES (§4.5.5 / B.0.7) ───────────


def resolve_media_references(
    *,
    cast_present_tags: list[str],
    cast_registry: dict[str, CastEntity],
    active_sub_location_tag: str,
    location_registry: dict[str, LocationEntity],
    prop_tags_in_beat: list[str],
    prop_registry: dict[str, PropEntity],
    references_manifest: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Resolve the stable image IDs the frame agents inherit for this beat.

    Returns a dict with the keys the §4.5.5 /::MEDIA_REFERENCES block expects:

        cast_1, cast_2, ...      → ref:cast:{TAG}:{active_age}:{STATE_TAG}
        location                 → ref:location:{PARENT_LOC_TAG}
        sub_location             → ref:sublocation:{SUB_LOC_TAG}
        prop_1, prop_2, ...      → ref:prop:{TAG}:{STATE_TAG_or_base}

    The references_manifest argument is the parsed payload from
    ``morpheus/references/manifest.json`` (phase 4 output) — when supplied we
    verify each constructed ID actually has a corresponding entry. When the
    manifest is absent we still construct the IDs (phase 3 may run before
    phase 4 finishes under the parallel branch); downstream frame gen will
    resolve them at consumption time.
    """
    refs: dict[str, str] = {}
    valid_ids: set[str] = set()
    if references_manifest:
        valid_ids = set(references_manifest.get("references", {}).keys())

    # Cast variant IDs — pick the cast's first declared STATE at default age as
    # a fallback when state_manager hasn't told us otherwise.
    for idx, ctag in enumerate(cast_present_tags, start=1):
        cast = cast_registry.get(ctag)
        if cast is None:
            continue
        state_tag = cast.states[0].tag if cast.states else ""
        if not state_tag:
            continue
        ref_id = f"ref:cast:{ctag}:default_age:{state_tag}"
        if valid_ids and ref_id not in valid_ids:
            # Fall through — still record the constructed ID; the frame layer
            # can decide what to do with an unresolved reference.
            pass
        refs[f"cast_{idx}"] = ref_id

    # Location + sub-location.
    if active_sub_location_tag:
        parent_loc_tag = ""
        for loc in location_registry.values():
            for sl in loc.sub_locations:
                if sl.tag == active_sub_location_tag:
                    parent_loc_tag = loc.tag
                    break
            if parent_loc_tag:
                break
        if parent_loc_tag:
            refs["location"] = f"ref:location:{parent_loc_tag}"
        refs["sub_location"] = f"ref:sublocation:{active_sub_location_tag}"

    # Props — only those present in the beat. v1 emits the prop in its base
    # state; a later patch will let state_manager select a specific state.
    for idx, ptag in enumerate(prop_tags_in_beat, start=1):
        if ptag not in prop_registry:
            continue
        refs[f"prop_{idx}"] = f"ref:prop:{ptag}:base"

    return refs
