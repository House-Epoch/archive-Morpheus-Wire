"""Reference-image variant enumeration + §3.9.2 DSL request builder.

This module is the deterministic, no-LLM front-end of Plan §B (reference image
generation). It walks the PlanBundle (the new §3.3 canonical entities) and
emits one ``ReferenceTarget`` per visual variant the downstream image service
needs to render:

  * cast variant per (CAST × active_age × STATE)
  * location per ///LOCATION_*
  * sub-location per //:SUB_LOCATION_*  (conditioned on its parent location)
  * prop base per ///PROP_*
  * prop state per (PROP × STATE)        (conditioned on the prop base)

For each target it can build the §3.9.2 DSL request block: ``media_style`` at
the top (opaque label, B.0.9), then ``///WORLD`` with the relevant principle
slice (cast → all principles; location/prop → physics-affecting only), then the
entity-specific block with fully-resolved fields.

The orchestrator threads the parent-location and prop-base reference IDs back
into the corresponding sub-location and prop-state requests via
``/:conditioned_on_*_ref_*``. That linking is handled in ``parallel_branch``;
the builder here exposes a slot for the caller to inject the resolved ID.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from pipeline.graph.dsl.schema import (
    CastAgeVariant,
    CastEntity,
    CastStateRecord,
    LandmarkRecord,
    LocationEntity,
    PrincipleRecord,
    PropEntity,
    PropStateRecord,
    SpeciesRecord,
    SubLocationRecord,
    WorldEntity,
)

# ─── Principle relevance filter ──────────────────────────────────────────────

_PHYSICS_KEYWORDS = (
    "physic",
    "material",
    "light",
    "matter",
    "gravity",
    "weather",
    "atmosphere",
    "element",
    "metal",
    "stone",
    "fabric",
    "fire",
    "water",
    "air",
)


def _physics_principles(world: WorldEntity) -> list[PrincipleRecord]:
    """Return the subset of WORLD principles that shape physical rendering.

    v1 rule per Plan B.0.2 / B.0.4 / B.0.5: keep a principle when its
    description mentions any physics/material/light/matter keyword.
    """
    keep: list[PrincipleRecord] = []
    for principle in world.principles:
        text = (principle.description or "").lower()
        if any(token in text for token in _PHYSICS_KEYWORDS):
            keep.append(principle)
    return keep


# ─── Target dataclasses ──────────────────────────────────────────────────────


@dataclass
class _Target:
    kind: str = ""  # cast | location | sublocation | prop_base | prop_state
    entity_tag: str = ""

    # The reference ID a caller may need to inject as conditioning input.
    # For sub-locations: the parent location's ref ID.
    # For prop states:  the prop base's ref ID.
    requires_conditioning_on: str = ""  # parent entity tag, e.g. LOC tag for sublocs


@dataclass
class CastVariantTarget(_Target):
    cast: CastEntity = field(default_factory=CastEntity)
    species: Optional[SpeciesRecord] = None  # resolved species record or None for human default
    active_age: str = "default_age"  # "default_age" or an AGE_{TAG}
    state: CastStateRecord = field(default_factory=CastStateRecord)
    # When active_age is non-default, the age variant's overrides applied to
    # the flat cast fields. `resolved_*` reflects those overrides.
    resolved_summary: str = ""
    resolved_height: str = ""
    resolved_build: str = ""
    resolved_hair_length: str = ""
    resolved_hair_color: str = ""
    resolved_age: str = ""


@dataclass
class LocationTarget(_Target):
    location: LocationEntity = field(default_factory=LocationEntity)


@dataclass
class SubLocationTarget(_Target):
    sub: SubLocationRecord = field(default_factory=SubLocationRecord)
    parent_location: LocationEntity = field(default_factory=LocationEntity)


@dataclass
class PropBaseTarget(_Target):
    prop: PropEntity = field(default_factory=PropEntity)


@dataclass
class PropStateTarget(_Target):
    prop: PropEntity = field(default_factory=PropEntity)
    state: PropStateRecord = field(default_factory=PropStateRecord)


ReferenceTarget = (
    CastVariantTarget
    | LocationTarget
    | SubLocationTarget
    | PropBaseTarget
    | PropStateTarget
)


# ─── Enumerators ─────────────────────────────────────────────────────────────


def _resolve_species(world: WorldEntity, cast: CastEntity) -> Optional[SpeciesRecord]:
    """Return the SPECIES record matching cast.species, or None for human default.

    A None return signals to the request builder to emit a synthetic
    ``//:SPECIES_HUMAN /:anatomy_baseline_human`` block — §3.9.2 mandates the
    species block is always emitted, even for human, so the generator sees an
    explicit anatomical baseline.
    """
    target = (cast.species or "human").strip() or "human"
    for sp in world.species:
        if sp.tag.upper() == target.upper():
            return sp
    return None


def enumerate_cast_variants(
    world: WorldEntity, cast: dict[str, CastEntity]
) -> list[CastVariantTarget]:
    """Cross-product of (CAST × active_age × STATE).

    Behavior follows Plan B.0.1:

    * Default-age states (cast.states) are emitted with active_age="default_age"
      and the cast's flat fields.
    * Each //:AGE_{TAG} variant emits its own states with the age variant's
      overrides applied into the flat fields.

    A cast with zero states is skipped (the §3.3 validator should have caught
    this upstream; we defend in depth here).
    """
    targets: list[CastVariantTarget] = []
    for tag, cast_entity in cast.items():
        species = _resolve_species(world, cast_entity)
        # Default-age states.
        for state in cast_entity.states:
            targets.append(
                CastVariantTarget(
                    kind="cast",
                    entity_tag=tag,
                    cast=cast_entity,
                    species=species,
                    active_age="default_age",
                    state=state,
                    resolved_summary=cast_entity.summary,
                    resolved_height=cast_entity.height,
                    resolved_build=cast_entity.build,
                    resolved_hair_length=cast_entity.hair_length,
                    resolved_hair_color=cast_entity.hair_color,
                    resolved_age=cast_entity.age,
                )
            )
        # Age-variant states — overrides applied into flat fields.
        for age_variant in cast_entity.age_variants:
            for state in age_variant.states:
                targets.append(
                    CastVariantTarget(
                        kind="cast",
                        entity_tag=tag,
                        cast=cast_entity,
                        species=species,
                        active_age=age_variant.tag or "default_age",
                        state=state,
                        resolved_summary=age_variant.summary or cast_entity.summary,
                        resolved_height=age_variant.height or cast_entity.height,
                        resolved_build=age_variant.build or cast_entity.build,
                        resolved_hair_length=age_variant.hair_length or cast_entity.hair_length,
                        resolved_hair_color=age_variant.hair_color or cast_entity.hair_color,
                        resolved_age=age_variant.tag or cast_entity.age,
                    )
                )
    return targets


def enumerate_locations(
    locations: dict[str, LocationEntity],
) -> list[LocationTarget]:
    return [LocationTarget(kind="location", entity_tag=tag, location=loc) for tag, loc in locations.items()]


def enumerate_sub_locations(
    locations: dict[str, LocationEntity],
) -> list[SubLocationTarget]:
    """One target per //:SUB_LOCATION_*. The parent location tag is recorded so
    the dispatcher can gate the sub-location request on the parent's reference."""
    targets: list[SubLocationTarget] = []
    for loc_tag, loc in locations.items():
        for sub in loc.sub_locations:
            targets.append(
                SubLocationTarget(
                    kind="sublocation",
                    entity_tag=sub.tag,
                    requires_conditioning_on=loc_tag,
                    sub=sub,
                    parent_location=loc,
                )
            )
    return targets


def enumerate_props(props: dict[str, PropEntity]) -> tuple[list[PropBaseTarget], list[PropStateTarget]]:
    """One base per prop, plus one PropStateTarget per (prop, state)."""
    bases: list[PropBaseTarget] = []
    states: list[PropStateTarget] = []
    for tag, prop in props.items():
        bases.append(PropBaseTarget(kind="prop_base", entity_tag=tag, prop=prop))
        for state in prop.states:
            states.append(
                PropStateTarget(
                    kind="prop_state",
                    entity_tag=tag,
                    requires_conditioning_on=tag,  # depends on the prop base of the same tag
                    prop=prop,
                    state=state,
                )
            )
    return bases, states


def enumerate_all(
    world: WorldEntity,
    cast: dict[str, CastEntity],
    locations: dict[str, LocationEntity],
    props: dict[str, PropEntity],
) -> list[ReferenceTarget]:
    """Convenience: enumerate every visual variant the outline declares."""
    out: list[ReferenceTarget] = []
    out.extend(enumerate_cast_variants(world, cast))
    out.extend(enumerate_locations(locations))
    out.extend(enumerate_sub_locations(locations))
    prop_bases, prop_states = enumerate_props(props)
    out.extend(prop_bases)
    out.extend(prop_states)
    return out


# ─── DSL request builders (§3.9.2) ───────────────────────────────────────────


def _emit_world(world: WorldEntity, principles: Iterable[PrincipleRecord]) -> list[str]:
    """Emit ``///WORLD`` with era/advancement/capabilities + the principle slice.

    Principles are passed in by the caller — cast requests pass world.principles
    in full; location/prop requests pass the physics-filtered slice.
    """
    lines = [
        "///WORLD",
        f"  /:era_{(world.era or 'unknown')}",
        f"  /:advancement_{(world.advancement or 'unknown')}",
        f"  /:capabilities_{(world.capabilities or 'unknown')}",
    ]
    for principle in principles:
        lines.append(f"  //:PRINCIPLE_{principle.tag}")
        lines.append(f"    /:description_{principle.description or 'unspecified'}")
    return lines


def _emit_species_block(species: Optional[SpeciesRecord]) -> list[str]:
    """Always emit a species block per §3.9.2 — synthetic baseline for human."""
    if species is None:
        return [
            "//:SPECIES_HUMAN",
            "  /:anatomy_baseline_human_two_arms_two_legs_upright_bipedal",
        ]
    return [
        f"//:SPECIES_{species.tag}",
        f"  /:anatomy_{species.anatomy or 'unspecified'}",
    ]


def _format_media_style(media_style: str) -> str:
    """Top-of-block opaque media_style label per B.0.9."""
    return "{media_style: " + (media_style or "live_clear") + "}"


def build_cast_request_dsl(
    target: CastVariantTarget,
    world: WorldEntity,
    media_style: str,
) -> str:
    """B.0.1 — cast variant reference request."""
    lines = [_format_media_style(media_style), ""]
    lines.extend(_emit_world(world, world.principles))
    lines.append("")
    lines.extend(_emit_species_block(target.species))
    lines.append("")
    species_tag = target.species.tag if target.species else "HUMAN"
    cast = target.cast
    state = target.state
    lines.extend(
        [
            f"///CAST_{cast.tag}",
            f"  /:species_{species_tag}",
            f"  /:gender_{(cast.gender or 'unspecified')}",
            f"  /:eye_color_{(cast.eye_color or 'unspecified')}",
            f"  /:hair_color_{(target.resolved_hair_color or 'unspecified')}",
            f"  /:hair_length_{(target.resolved_hair_length or 'unspecified')}",
            f"  /:age_{(target.resolved_age or 'unspecified')}",
            f"  /:summary_{(target.resolved_summary or 'unspecified')}",
            f"  /:height_{(target.resolved_height or 'unspecified')}",
            f"  /:build_{(target.resolved_build or 'unspecified')}",
            f"  //:STATE_{state.tag}",
            f"    /:when_{(state.when or 'unspecified')}",
            f"    /:head_{(state.head or 'unspecified')}",
            f"    /:top_{(state.top or 'unspecified')}",
            f"    /:bottom_{(state.bottom or 'unspecified')}",
            f"    /:footware_{(state.footware or 'unspecified')}",
            f"    /:condition_{(state.condition or 'unspecified')}",
        ]
    )
    lines.append("///")
    return "\n".join(lines)


def build_location_request_dsl(
    target: LocationTarget,
    world: WorldEntity,
    media_style: str,
) -> str:
    """B.0.2 — location reference request (slim; physics principles only)."""
    lines = [_format_media_style(media_style), ""]
    lines.extend(_emit_world(world, _physics_principles(world)))
    lines.append("")
    loc = target.location
    lines.extend(
        [
            f"///LOCATION_{loc.tag}",
            f"  /:visual_description_{(loc.visual_description or 'unspecified')}",
            "///",
        ]
    )
    return "\n".join(lines)


def build_sub_location_request_dsl(
    target: SubLocationTarget,
    world: WorldEntity,
    media_style: str,
    *,
    parent_location_ref_id: str,
) -> str:
    """B.0.3 — sub-location reference: neutral establishing render with all four
    directional views and every landmark visible."""
    lines = [_format_media_style(media_style), ""]
    lines.extend(_emit_world(world, _physics_principles(world)))
    lines.append("")
    sub = target.sub
    parent = target.parent_location
    lines.extend(
        [
            f"//:SUB_LOCATION_{sub.tag}",
            f"  /:parent_location_{parent.tag}",
            f"  /:parent_location_visual_description_{(parent.visual_description or 'unspecified')}",
            f"  /:conditioned_on_location_ref_{parent_location_ref_id}",
            f"  /:description_{(sub.description or 'unspecified')}",
            f"  /:north_view_{(sub.north_view or 'unspecified')}",
            f"  /:east_view_{(sub.east_view or 'unspecified')}",
            f"  /:south_view_{(sub.south_view or 'unspecified')}",
            f"  /:west_view_{(sub.west_view or 'unspecified')}",
        ]
    )
    for landmark in sub.landmarks:
        lines.extend(_emit_landmark_block(landmark))
    lines.append("///")
    return "\n".join(lines)


def _emit_landmark_block(landmark: LandmarkRecord) -> list[str]:
    return [
        f"  /::LANDMARK_{landmark.tag}",
        f"    /:visual_description_{(landmark.visual_description or 'unspecified')}",
        f"    /:wall_or_floor_{(landmark.wall_or_floor or 'unspecified')}",
        f"    /:fixed_or_movable_{(landmark.fixed_or_movable or 'unspecified')}",
    ]


def build_prop_base_request_dsl(
    target: PropBaseTarget,
    world: WorldEntity,
    media_style: str,
) -> str:
    """B.0.4 — prop base reference request (neutral default state)."""
    lines = [_format_media_style(media_style), ""]
    lines.extend(_emit_world(world, _physics_principles(world)))
    lines.append("")
    prop = target.prop
    lines.extend(
        [
            f"///PROP_{prop.tag}",
            f"  /:visual_description_{(prop.visual_description or 'unspecified')}",
            "///",
        ]
    )
    return "\n".join(lines)


def build_prop_state_request_dsl(
    target: PropStateTarget,
    world: WorldEntity,
    media_style: str,
    *,
    prop_base_ref_id: str,
) -> str:
    """B.0.5 — prop state reference request, conditioned on the prop base."""
    lines = [_format_media_style(media_style), ""]
    lines.extend(_emit_world(world, _physics_principles(world)))
    lines.append("")
    prop = target.prop
    state = target.state
    lines.extend(
        [
            f"///PROP_{prop.tag}",
            f"  /:visual_description_{(prop.visual_description or 'unspecified')}",
            f"  /:conditioned_on_prop_base_ref_{prop_base_ref_id}",
            f"  //:STATE_{state.tag}",
            f"    /:when_{(state.when or 'unspecified')}",
            f"    /:visual_description_{(state.visual_description or 'unspecified')}",
            "///",
        ]
    )
    return "\n".join(lines)


__all__ = [
    "CastVariantTarget",
    "LocationTarget",
    "PropBaseTarget",
    "PropStateTarget",
    "ReferenceTarget",
    "SubLocationTarget",
    "build_cast_request_dsl",
    "build_location_request_dsl",
    "build_prop_base_request_dsl",
    "build_prop_state_request_dsl",
    "build_sub_location_request_dsl",
    "enumerate_all",
    "enumerate_cast_variants",
    "enumerate_locations",
    "enumerate_props",
    "enumerate_sub_locations",
]
