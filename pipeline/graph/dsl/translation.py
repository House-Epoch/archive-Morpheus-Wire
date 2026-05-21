"""Translation layer — maps between legacy canonical schema and new plan schema.

This module is the bridge that ensures backward compatibility.  It provides
bidirectional converters:

  legacy → plan:  ``to_plan_*()`` functions read existing NarrativeGraph nodes
                  and produce the new DSL-schema Pydantic models.
  plan → legacy:  ``to_legacy_*()`` functions read DSL-schema models and
                  update existing NarrativeGraph nodes in-place.

The translation is lossless in the forward direction (legacy → plan) for
fields that have equivalents.  New plan-only fields (e.g. ``advancement``,
``landmarks``, ``spatial_relations``) are populated with defaults when
converting from legacy; they acquire real values only when the new pipeline
agents run.

Design rule: NO existing NarrativeGraph field is removed or renamed.  The
translation layer ADDS new fields where needed and leaves legacy fields
readable.
"""

from __future__ import annotations

from typing import Any, Optional

from pipeline.graph.dsl.schema import (
    BeatRecord,
    CastEntity,
    CastStateRecord,
    ChapterEntity,
    ActEntity,
    LandmarkRecord,
    LocationEntity,
    PrincipleRecord,
    PropEntity,
    PropStateRecord,
    SceneEntity,
    SeriesEntity,
    SpeciesRecord,
    SubLocationRecord,
    WorldEntity,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Legacy → Plan
# ═══════════════════════════════════════════════════════════════════════════════


def to_plan_world(world_ctx: Any) -> WorldEntity:
    """Convert legacy ``WorldContext`` to the new ``WorldEntity``."""
    era = getattr(world_ctx, "era", "") or ""
    tech = getattr(world_ctx, "technology_level", "") or ""
    desc = getattr(world_ctx, "world_description", "") or ""
    arch = getattr(world_ctx, "architecture_style", "") or ""
    raw_principles = getattr(world_ctx, "principles", "") or ""
    principles: list[PrincipleRecord] = []
    if raw_principles:
        principles.append(PrincipleRecord(tag="GENERAL", description=raw_principles))
    return WorldEntity(
        era=era,
        advancement=tech,
        capabilities=desc,
        species=[SpeciesRecord(tag="HUMAN", anatomy="standard_human_anatomy")],
        principles=principles,
    )


def to_plan_cast(cast_node: Any) -> CastEntity:
    """Convert legacy ``CastNode`` → ``CastEntity``."""
    identity = getattr(cast_node, "identity", None)
    states: list[CastStateRecord] = []
    for stag, sv in (getattr(cast_node, "state_variants", {}) or {}).items():
        states.append(CastStateRecord(
            tag=stag,
            when=getattr(sv, "description", "") or getattr(sv, "condition", "") or "",
            head=getattr(sv, "headwear", "") or "",
            top=getattr(sv, "top", "") or getattr(sv, "clothing", "") or "",
            bottom=getattr(sv, "bottom", "") or "",
            footware=getattr(sv, "footwear", "") or "",
            condition=getattr(sv, "condition", "") or "",
        ))
    return CastEntity(
        tag=getattr(cast_node, "cast_id", ""),
        species="human",
        gender=getattr(identity, "gender", "") or "" if identity else "",
        eye_color=getattr(identity, "eyes", "") or "" if identity else "",
        hair_color=getattr(identity, "hair_color", "") or "" if identity else "",
        hair_length=getattr(identity, "hair_length", "") or "" if identity else "",
        age=getattr(identity, "age_descriptor", "") or "" if identity else "",
        summary=getattr(identity, "physical_description", "") or "" if identity else "",
        height=getattr(identity, "stature", "") or "" if identity else "",
        build=getattr(identity, "build", "") or "" if identity else "",
        states=states,
    )


def to_plan_prop(prop_node: Any) -> PropEntity:
    """Convert legacy ``PropNode`` → ``PropEntity``."""
    states: list[PropStateRecord] = []
    for stag, sv in (getattr(prop_node, "state_variants", {}) or {}).items():
        states.append(PropStateRecord(
            tag=stag,
            when=getattr(sv, "description", "") or "",
            visual_description=getattr(sv, "appearance", "") or "",
        ))
    return PropEntity(
        tag=getattr(prop_node, "prop_id", ""),
        visual_description=getattr(prop_node, "description", "") or getattr(prop_node, "appearance", "") or "",
        states=states,
    )


def to_plan_location(loc_node: Any, sublocs: dict[str, Any] | None = None) -> LocationEntity:
    """Convert legacy ``LocationNode`` + sub-locations → ``LocationEntity``."""
    sub_list: list[SubLocationRecord] = []
    parent_id = getattr(loc_node, "location_id", "")
    for sid, snode in (sublocs or {}).items():
        parent = getattr(snode, "parent_location_id", "") or ""
        if parent and parent != parent_id:
            continue
        sub_list.append(SubLocationRecord(
            tag=sid,
            description=getattr(snode, "description", "") or "",
            north_view=getattr(snode, "northfacing", "") or "",
            east_view=getattr(snode, "eastfacing", "") or "",
            south_view=getattr(snode, "southfacing", "") or "",
            west_view=getattr(snode, "westfacing", "") or "",
            landmarks=[],  # Landmarks are new; populated by the new Outline Agent
        ))
    return LocationEntity(
        tag=parent_id,
        visual_description=getattr(loc_node, "description", "") or getattr(loc_node, "appearance", "") or "",
        sub_locations=sub_list,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Plan → Legacy (write-back without breaking existing fields)
# ═══════════════════════════════════════════════════════════════════════════════


def apply_plan_world_to_legacy(plan_world: WorldEntity, legacy_world: Any) -> Any:
    """Write new plan fields onto the legacy ``WorldContext`` without removing any field.

    Returns the updated legacy_world for convenience (mutation is in-place).
    """
    if plan_world.era:
        legacy_world.era = plan_world.era
    if plan_world.advancement:
        legacy_world.technology_level = plan_world.advancement
    if plan_world.capabilities:
        legacy_world.world_description = plan_world.capabilities
    # Serialise principles back as a joined string for the legacy field
    if plan_world.principles:
        legacy_world.principles = "; ".join(
            f"{p.tag}: {p.description}" for p in plan_world.principles if p.description
        )
    return legacy_world


def apply_plan_cast_to_legacy(plan_cast: CastEntity, legacy_cast: Any) -> Any:
    """Write new plan fields onto a legacy ``CastNode``.

    Returns the updated legacy_cast for convenience (mutation is in-place).
    """
    identity = getattr(legacy_cast, "identity", None)
    if identity is None:
        return legacy_cast
    if plan_cast.gender:
        identity.gender = plan_cast.gender
    if plan_cast.eye_color:
        identity.eyes = plan_cast.eye_color
    if plan_cast.hair_color:
        identity.hair_color = plan_cast.hair_color
    if plan_cast.hair_length:
        identity.hair_length = plan_cast.hair_length
    if plan_cast.age:
        identity.age_descriptor = plan_cast.age
    if plan_cast.build:
        identity.build = plan_cast.build
    if plan_cast.summary:
        identity.physical_description = plan_cast.summary
    return legacy_cast


# ═══════════════════════════════════════════════════════════════════════════════
# Structure helpers — build Series/Chapter/Act from legacy beat/frame data
# ═══════════════════════════════════════════════════════════════════════════════


def infer_structure_from_graph(graph: Any) -> tuple[SeriesEntity, ChapterEntity, list[ActEntity], list[SceneEntity]]:
    """Derive SERIES → CHAPTER → ACT → SCENE hierarchy from the legacy graph.

    The legacy graph has a flat beat registry with beat_order.  This function
    groups beats into scenes (one scene per beat in the current model) and
    wraps them in a single act → chapter → series for the new plan.
    """
    project = getattr(graph, "project", None)
    title = getattr(project, "title", "untitled") if project else "untitled"
    beats_dict = getattr(graph, "beats", {}) or {}
    beat_order = getattr(graph, "beat_order", []) or list(beats_dict.keys())

    # Build scenes — in legacy, each beat is effectively a scene
    scenes: list[SceneEntity] = []
    for bid in beat_order:
        bnode = beats_dict.get(bid)
        if bnode is None:
            continue
        scenes.append(SceneEntity(
            scene_id=bid,
            parent_act="ACT_1",
            summary="",
            involved_cast=getattr(bnode, "cast_present", []) or [],
            sub_location="",
            beats=[BeatRecord(
                beat_id=f"{bid}_BEAT_1",
                event="",
                dialogue_cast_id="",
                dialogue="",
            )],
        ))

    scene_ids = [s.scene_id for s in scenes]
    act = ActEntity(act_id="ACT_1", parent_chapter="CHAPTER_1", summary="", scene_ids=scene_ids)
    chapter = ChapterEntity(chapter_id="CHAPTER_1", parent_series=title.upper().replace(" ", "_"),
                            summary="", act_ids=["ACT_1"])
    series = SeriesEntity(tag=title.upper().replace(" ", "_"), summary="", chapter_ids=["CHAPTER_1"])

    return series, chapter, [act], scenes
