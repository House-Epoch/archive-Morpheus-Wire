"""Adapter from the new §3.9.2 DSL reference request to the flat text prompt
that the existing image handlers expect.

Per the directive "only the shape of data is changing but the processing
should be the same", the handler-side pipeline (Replicate calls, upscale
routes, output path conventions) is preserved exactly. This module is the
single point where the new structured request gets flattened into the
single ``prompt: str`` field on ``CastImageInput`` / ``LocationGridInput`` /
``PropImageInput`` etc.

The flattening rule:

1. **Lead with the legacy MEDIA_STYLE_PREFIX text** for the chosen
   media_style — the long, fluffy aesthetic description the prior pipeline
   used. The image model is already trained to respond to this prefix, so
   keeping it preserves visual continuity with prior projects.
2. **Then a structured, human-readable rendering** of the entity's
   appearance-bearing fields drawn from the DSL block. We do not pass the
   raw DSL syntax through to the model — the slash prefixes confuse it.
3. **The full DSL block is persisted separately** at
   ``morpheus/references/{id}/request.dsl`` for audit. The image gets the
   flat prompt; the audit log gets both.

For cast: identity summary + per-state wardrobe/condition lines.
For location: visual description.
For sub-location: parent context + description + four directional views + landmarks.
For prop base: visual description.
For prop state: base description + state-specific description.
"""

from __future__ import annotations

from typing import Iterable

from pipeline.morpheus_pipeline.reference_targets import (
    CastVariantTarget,
    LocationTarget,
    PropBaseTarget,
    PropStateTarget,
    ReferenceTarget,
    SubLocationTarget,
)

# Replicated from scripts/create_project.py:50 so the adapter doesn't import
# from a scripts/ module (which would invert the package dependency direction).
# Source of truth lives at scripts/create_project.py:MEDIA_STYLE_PREFIX — keep
# in sync. Plan B.0.9: media_style stays opaque; we look up the legacy prefix
# text once here and use it verbatim.
_MEDIA_STYLE_PREFIX = {
    "new_digital_anime": (
        "anime modern, a high-fidelity, polished 2D digital anime illustration "
        "aesthetic with clean, defined linework, smooth gradient shading, and "
        "advanced photorealistic material rendering, featuring a high-contrast "
        "palette."
    ),
    "live_retro_grain": (
        "live action - captured using a refined, fine-grain vintage analog film "
        "emulation, defined by diffused, shadowless studio portraiture lighting, "
        "an intentionally warm color grade saturating beige textiles and skin "
        "tones."
    ),
    "chiaroscuro_live": (
        "live action, a moody, high-contrast cinematic film aesthetic defined by "
        "dramatic chiaroscuro lighting driven by warm, glowing practical sources, "
        "featuring a rich color grade of deep crimsons and amber highlights that "
        "contrast sharply against cool, desaturated blue ambient moonlight, "
        "finished with crushed black levels, enveloping heavy shadows, and a "
        "subtle 35mm film grain."
    ),
    "chiaroscuro_3d": (
        "3d computer generated graphic art unreal game play render, a moody, "
        "high-contrast aesthetic defined by dramatic chiaroscuro lighting driven "
        "by warm, glowing practical sources, featuring a rich color grade of "
        "deep crimsons and amber highlights that contrast sharply against cool, "
        "desaturated blue ambient moonlight, finished with crushed black levels, "
        "enveloping heavy shadows."
    ),
    "chiaroscuro_anime": (
        "anime modern, a high-fidelity, polished 2D digital anime illustration "
        "aesthetic. A moody, high-contrast aesthetic defined by dramatic "
        "chiaroscuro lighting driven by warm, glowing practical sources, "
        "featuring a rich color grade of deep crimsons and amber highlights "
        "that contrast sharply against cool, desaturated blue ambient."
    ),
    "black_ink_anime": (
        "anime, gritty, 2D cel-shaded animation aesthetic defined by thick, "
        "variable-weight black ink outlines and stark, high-contrast hard "
        "shadows using pure black blocking, featuring a desaturated foreground "
        "color palette set against a stylized retro broadcast film grain."
    ),
    "live_soft_light": (
        "live action, a bright, nostalgic 35mm cinematic film aesthetic "
        "characterized by very soft, diffused naturalistic lighting and a "
        "shallow depth of field, featuring a muted pastel color palette with "
        "creamy, pristine skin tones, finished with a gentle film grain and a "
        "warm, inviting vintage studio grade."
    ),
    "live_clear": (
        "live action, a stark, high-contrast modern digital photography "
        "aesthetic defined by dramatic, directional overhead spotlighting that "
        "intensely isolates the luminous subject. The color palette is strictly "
        "minimalist, emphasizing stark whites and natural warm tones that "
        "sharply contrast with the deep, light-absorbing shadows, captured with "
        "ultra-sharp clinical resolution and pristine clarity."
    ),
}


def media_style_prefix(media_style: str) -> str:
    return _MEDIA_STYLE_PREFIX.get(media_style, _MEDIA_STYLE_PREFIX["live_clear"])


# ─── Flat-prompt builders ────────────────────────────────────────────────────


def _value_or(text: str, fallback: str = "unspecified") -> str:
    text = (text or "").replace("_", " ").strip()
    return text or fallback


def _world_atmosphere_line(world_era: str, world_advancement: str) -> str:
    era = _value_or(world_era, "")
    adv = _value_or(world_advancement, "")
    parts = [p for p in (era, adv) if p]
    if not parts:
        return ""
    return f"World context: {', '.join(parts)}."


def build_cast_prompt(
    target: CastVariantTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    cast = target.cast
    state = target.state
    age_label = "" if target.active_age == "default_age" else f" at {_value_or(target.active_age)}"
    lines: list[str] = [media_style_prefix(media_style)]
    atmosphere = _world_atmosphere_line(world_era, world_advancement)
    if atmosphere:
        lines.append(atmosphere)
    lines.append(
        f"Subject: {cast.tag.replace('_', ' ').title()}{age_label}, "
        f"{_value_or(cast.gender)} {_value_or(target.resolved_build)} build, "
        f"{_value_or(target.resolved_height)} tall, "
        f"{_value_or(target.resolved_hair_color)} {_value_or(target.resolved_hair_length)} hair, "
        f"{_value_or(cast.eye_color)} eyes."
    )
    if target.resolved_summary:
        lines.append(f"Identity: {_value_or(target.resolved_summary)}.")
    if state.tag:
        lines.append(
            f"Wardrobe ({_value_or(state.tag)}, {_value_or(state.when)}): "
            f"head {_value_or(state.head)}, top {_value_or(state.top)}, "
            f"bottom {_value_or(state.bottom)}, footwear {_value_or(state.footware)}; "
            f"condition: {_value_or(state.condition)}."
        )
    lines.append(
        "Full-body, head-to-toes, neutral standing pose, plain neutral backdrop, "
        "reference sheet for downstream frame composition."
    )
    return " ".join(line.strip() for line in lines if line and line.strip())


def build_location_prompt(
    target: LocationTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    loc = target.location
    lines = [media_style_prefix(media_style)]
    atmosphere = _world_atmosphere_line(world_era, world_advancement)
    if atmosphere:
        lines.append(atmosphere)
    lines.append(
        f"Location ({loc.tag.replace('_', ' ').title()}): "
        f"{_value_or(loc.visual_description)}."
    )
    lines.append(
        "Wide establishing render of the location's overall character — "
        "atmospheric backdrop used as the conditioning input for downstream "
        "sub-location renders."
    )
    return " ".join(line.strip() for line in lines if line and line.strip())


def build_sub_location_prompt(
    target: SubLocationTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    sub = target.sub
    parent = target.parent_location
    lines = [media_style_prefix(media_style)]
    atmosphere = _world_atmosphere_line(world_era, world_advancement)
    if atmosphere:
        lines.append(atmosphere)
    lines.append(
        f"Sub-location ({sub.tag.replace('_', ' ').title()}) inside "
        f"{parent.tag.replace('_', ' ').title()}: "
        f"{_value_or(sub.description)}."
    )
    if parent.visual_description:
        lines.append(f"Parent location context: {_value_or(parent.visual_description)}.")
    direction_views = [
        ("north", sub.north_view),
        ("east", sub.east_view),
        ("south", sub.south_view),
        ("west", sub.west_view),
    ]
    direction_text = "; ".join(
        f"{name}: {_value_or(view)}" for name, view in direction_views if view
    )
    if direction_text:
        lines.append(f"Directional views — {direction_text}.")
    if sub.landmarks:
        landmark_text = ", ".join(
            f"{lm.tag.replace('_', ' ').lower()} ({_value_or(lm.wall_or_floor)}, "
            f"{_value_or(lm.fixed_or_movable)}): {_value_or(lm.visual_description)}"
            for lm in sub.landmarks
        )
        lines.append(f"Landmarks (must be visible in render): {landmark_text}.")
    lines.append(
        "Neutral establishing render of the space showing all four cardinal "
        "directions clearly, with every landmark visible for downstream cast "
        "positioning."
    )
    return " ".join(line.strip() for line in lines if line and line.strip())


def build_prop_base_prompt(
    target: PropBaseTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    prop = target.prop
    lines = [media_style_prefix(media_style)]
    atmosphere = _world_atmosphere_line(world_era, world_advancement)
    if atmosphere:
        lines.append(atmosphere)
    lines.append(
        f"Prop ({prop.tag.replace('_', ' ').title()}), default/neutral state: "
        f"{_value_or(prop.visual_description)}."
    )
    lines.append(
        "Isolated render on a neutral background — base reference used as "
        "conditioning for state-variant renders."
    )
    return " ".join(line.strip() for line in lines if line and line.strip())


def build_prop_state_prompt(
    target: PropStateTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    prop = target.prop
    state = target.state
    lines = [media_style_prefix(media_style)]
    atmosphere = _world_atmosphere_line(world_era, world_advancement)
    if atmosphere:
        lines.append(atmosphere)
    lines.append(
        f"Prop ({prop.tag.replace('_', ' ').title()}) in state "
        f"{_value_or(state.tag)} ({_value_or(state.when)}): "
        f"{_value_or(state.visual_description)}."
    )
    if prop.visual_description:
        lines.append(f"Base appearance: {_value_or(prop.visual_description)}.")
    lines.append(
        "Isolated render on a neutral background. Maintain the silhouette and "
        "material identity of the base prop; the state changes the surface, "
        "completeness, or condition, not the object's underlying identity."
    )
    return " ".join(line.strip() for line in lines if line and line.strip())


def build_prompt_for_target(
    target: ReferenceTarget,
    *,
    media_style: str,
    world_era: str = "",
    world_advancement: str = "",
) -> str:
    """Dispatch to the correct flat-prompt builder for this target type."""
    if isinstance(target, CastVariantTarget):
        return build_cast_prompt(target, media_style=media_style, world_era=world_era, world_advancement=world_advancement)
    if isinstance(target, LocationTarget):
        return build_location_prompt(target, media_style=media_style, world_era=world_era, world_advancement=world_advancement)
    if isinstance(target, SubLocationTarget):
        return build_sub_location_prompt(target, media_style=media_style, world_era=world_era, world_advancement=world_advancement)
    if isinstance(target, PropBaseTarget):
        return build_prop_base_prompt(target, media_style=media_style, world_era=world_era, world_advancement=world_advancement)
    if isinstance(target, PropStateTarget):
        return build_prop_state_prompt(target, media_style=media_style, world_era=world_era, world_advancement=world_advancement)
    raise TypeError(f"Unsupported target type: {type(target).__name__}")


__all__ = [
    "build_cast_prompt",
    "build_location_prompt",
    "build_prompt_for_target",
    "build_prop_base_prompt",
    "build_prop_state_prompt",
    "build_sub_location_prompt",
    "media_style_prefix",
]
