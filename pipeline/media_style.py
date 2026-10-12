"""Canonical media-style prefix table and resolver.

Every image generation prompt in the pipeline must LEAD with the resolved
media style prefix. This module is the single source of truth: the graph
prompt assembler, the ensemble media runtime, the location grid builders,
the project cover generator, and the agent asset skills all resolve the
prefix through here so no lane can drift back to the raw slug (e.g.
"live_clear") or drop the prefix entirely.
"""

from __future__ import annotations

# Media style → style prefix.
#
# IMPORTANT: each prefix is prepended VERBATIM to every frame and video
# prompt assembled from the graph. Scene-content directives (specific
# lighting direction, color palette, mood words like "moonlight",
# "crimsons", "beige skin tones", "overhead spotlighting") therefore
# leak into every frame regardless of the actual scene's lighting plan,
# location, or time of day — a sunny tea-house scene under
# `chiaroscuro_live` would have inherited "ambient moonlight"; a
# day-lit street under `live_clear` would have inherited "overhead
# spotlighting".
#
# These prefixes are now scrubbed of scene-content directives and
# carry only the post-quality envelope: medium (live action / anime /
# 3D), film stock / grain, render aesthetic, color-grade contour
# (high-contrast vs soft, neutral vs warm), and shallow-depth-of-field
# language. Specific lighting direction, palette colors, skin-tone
# bias, and time-of-day mood are now driven by the authored frame
# composition surface: driving shot description, background, position
# blocks, acting, and camera context.
MEDIA_STYLE_PREFIX = {
    "new_digital_anime":  "anime modern, a high-fidelity, polished 2D digital anime illustration aesthetic with clean, defined linework, smooth gradient shading, and advanced photorealistic material rendering. ",
    "live_retro_grain":   "live action, real life, a cinematic film still from a vintage 35mm motion picture: fine analog grain, anamorphic lens character, motivated practical light. ",
    "chiaroscuro_live":   "live action, real life, a cinematic film still from a high-contrast 35mm motion picture: crushed blacks, a single motivated key light, subtle grain. ",
    "chiaroscuro_3d":     "3D computer generated graphic art, unreal video game asset render: physically based materials, ray-traced global illumination, high-contrast lighting with crushed black levels. ",
    "chiaroscuro_anime":  "anime modern, high-fidelity polished 2D digital anime illustration aesthetic, high-contrast rendering. ",
    "black_ink_anime":    "anime, gritty 2D cel-shaded animation aesthetic with thick, variable-weight black ink outlines, set against a stylized retro broadcast film grain. ",
    "live_soft_light":    "live action, real life, a cinematic film still from a 35mm motion picture: shallow depth of field, soft motivated light, gentle grain, a warm studio grade. ",
    "live_clear":         "live action, real life, a cinematic film still from a modern digital motion picture: crisp large-format sensor clarity, natural motivated light, a restrained filmic grade, lived-in faces and surfaces, never a studio portrait or a product photograph. ",
    "claymation":         "claymation, handcrafted stop-motion clay animation aesthetic with sculpted plasticine surfaces, subtle thumbprint texture, and miniature practical-set depth. ",
    "stop_motion_miniature": "handcrafted stop-motion miniature animation, practical miniature-set depth, tactile painted surfaces and paper-sky materials. ",
    "2d_animation":       "2D animation, clean flat-color cel animation aesthetic with confident uniform linework, simple graphic shapes, and smooth painted backgrounds. ",
    "western_comic":      "western comic, inked comic-book illustration aesthetic with bold variable-weight outlines, expressive hatching, and flat halftone-accented color fills. ",
}

DEFAULT_MEDIA_STYLE = "live_clear"

# Scope → the style a project of that form starts on.
#
# `live_clear` is live-action photography ("modern digital photography
# aesthetic ... ultra-sharp clinical resolution"), and every project got it
# regardless of what it was making. A comic is drawn, so it came out
# photographic instead of inked — and because `live_clear` is in
# `handlers.models.LIVE_ACTION_STYLES` it also went through live-action
# upscaling. Live on 2026-08-05 every comic on the instance carried it.
#
# Only the scopes whose medium contradicts the default appear here; a film, a
# short story and a trailer are all shot, so they keep it. This is the default
# a project *starts* on, never a constraint: the picker still offers all
# eleven styles, and an explicit choice always wins.
DEFAULT_MEDIA_STYLE_BY_SCOPE: dict[str, str] = {
    "comic": "western_comic",
}


def default_media_style_for_scope(scope: str | None) -> str:
    """The style a project of this scope starts on, before the user picks one."""
    key = str(scope or "").strip().lower()
    return DEFAULT_MEDIA_STYLE_BY_SCOPE.get(key, DEFAULT_MEDIA_STYLE)


def _looks_like_slug(value: str) -> bool:
    """True when ``value`` is shaped like a table key rather than prefix prose.

    Every key in ``MEDIA_STYLE_PREFIX`` is a short lower_snake_case token;
    every prefix is a comma-bearing sentence of several words. Whitespace is
    the discriminator that matters — no slug contains any, and no real prefix
    is a single bare word.
    """
    return bool(value) and not any(ch.isspace() for ch in value)


def resolve_media_style_prefix(
    media_style_prefix: str | None,
    media_style: str | None = None,
) -> str:
    """Resolve the prefix text that must lead every image prompt.

    Priority chain (first non-empty wins):
    1. ``media_style_prefix`` — the onboarding-supplied prefix, verbatim.
    2. ``MEDIA_STYLE_PREFIX`` lookup from the ``media_style`` slug. A value
       that is prefix *prose* rather than a slug is returned as-is, so
       callers holding either form can pass what they have.
    3. The ``live_clear`` prefix.

    A value that is slug-SHAPED but not in the table is drift, not prose —
    a renamed style, a typo, or a payload built against an older table. It
    used to be returned verbatim, which meant ``media_style="anime"``
    became the entire style envelope: a one-word prefix that satisfies
    every "the prompt leads with the style" guard we have while carrying
    almost none of the styling force the table entries carry. That failure
    is invisible by construction — the render just comes back in house
    style. Such a value falls back to the default instead.
    """
    # Callers pass raw onboarding/payload values, so coerce before stripping —
    # a non-string (int, dict, model field) must degrade to the fallback chain,
    # not raise inside prompt assembly.
    prefix = str(media_style_prefix or "").strip()
    if prefix:
        return prefix
    slug = str(media_style or "").strip()
    if not slug:
        return MEDIA_STYLE_PREFIX[DEFAULT_MEDIA_STYLE].strip()
    table = MEDIA_STYLE_PREFIX.get(slug)
    if table:
        return table.strip()
    if _looks_like_slug(slug):
        return MEDIA_STYLE_PREFIX[DEFAULT_MEDIA_STYLE].strip()
    return slug


def strip_leading_media_style_prefix(prompt: str, prefix: str) -> str:
    """Return ``prompt`` without a leading ``prefix``, for embedding contexts.

    The grid builders lead the final wrapped prompt with the resolved prefix,
    so a base prompt that already starts with the same prefix (the assembler
    leads every flat prompt with it) would repeat the style envelope mid-prompt.
    Case-insensitive match, mirroring ``lead_with_media_style_prefix``.
    """
    body = (prompt or "").strip()
    lead = str(prefix or "").strip()
    if lead and body.lower().startswith(lead.lower()):
        return body[len(lead):].lstrip()
    return body


# Restyle instruction for an image that already exists (prunaai/p-image-edit).
#
# A restyle is the one image operation in the pipeline where the CONTENT is
# already settled and only the medium is in question, so the prompt is almost
# entirely a list of things not to touch. Left to a bare "make it anime" the
# editor recomposes: it re-poses the subject, re-frames the shot, and invents
# wardrobe — and every one of those breaks continuity against the frames and
# plates around it that are being converted in the same pass.
RESTYLE_PROMPT_TEMPLATE = (
    "Convert image 1 to a different rendering medium. Target medium and finish: "
    "{style}\n"
    "Keep everything else identical: the composition, camera angle and framing, "
    "the subject's identity, face, body and species, their pose and expression, "
    "their wardrobe, every prop and background element, and the position of all "
    "of them in the frame. Do not add or remove anything, do not re-pose, "
    "re-frame, crop or zoom, and do not change the aspect ratio. Only the way "
    "the picture is made changes."
)


def restyle_prompt(style_prefix: str) -> str:
    """The p-image-edit instruction that converts one image to ``style_prefix``."""
    return RESTYLE_PROMPT_TEMPLATE.format(style=str(style_prefix or "").strip())


# The hidden instruction every generated still carries between the style and
# the authored subject. It is provider-facing and never authored by Story
# Atom. Two live findings on 2026-09-02 drive it: a location plate's burned-in
# view label ("orb 300") was reproduced in the corner of a rendered frame, and
# every signboard and jacket carried invented lettering; and the live-action
# frames read as studio portraits (subjects square to camera, flat clean
# light) rather than film stills.
FRAME_STILL_PRESET = (
    "A single film frame captured mid-action, composed by a cinematographer: "
    "camera at a deliberate height and lens, subjects caught inside their movement, "
    "faces doing what the direction says. "
    "The reference images carry identity, wardrobe, props and place; they may bear "
    "label chips, captions, view tags such as orb_000 or rad_120, grids or frames "
    "that are metadata for the operator: never reproduce any text, label, caption, "
    "watermark, chip or grid line from a reference. No lettering anywhere in the "
    "picture unless the subject description names a sign and its words."
)


def compose_generation_prompt(style: str, preset: str, details: str) -> str:
    """Every generation prompt: 1 media style, 2 preset, 3 other details.

    Style is the medium envelope. Preset is the lane instruction (full-body
    plate, still hidden instruction, comic page lead). Details are the
    authored subject. Empty slots are omitted, not padded.
    """
    style_text = str(style or "").strip()
    preset_text = str(preset or "").strip()
    detail_text = str(details or "").strip()
    if style_text:
        preset_text = strip_leading_media_style_prefix(preset_text, style_text)
        detail_text = strip_leading_media_style_prefix(detail_text, style_text)
    chunks = [part for part in (style_text, preset_text, detail_text) if part]
    return "\n".join(chunks).strip()


def lead_with_media_style_prefix(prompt: str, prefix: str) -> str:
    """Return ``prompt`` guaranteed to start with ``prefix``.

    No-op when the prompt already leads with the prefix (case-insensitive)
    so double application is safe.
    """
    prefix = (prefix or "").strip()
    body = (prompt or "").strip()
    if not prefix:
        return body
    if body.lower().startswith(prefix.lower()):
        return body
    return f"{prefix} {body}".strip()
