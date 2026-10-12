"""Morpheus Wire — Media Style Power Words Doctrine.

Enforces strictly mandatory power words across visual prompts tailored to medium:
- Real / Photographic: "live action", "real life", camera lenses and sensor texturing.
- 3D Computer Graphics: "3D computer generated graphic art, unreal video game asset render".
- Anime: "anime" followed by specific tonal and sub-genre characteristics.
- 2D Animation: "2D animation", hand-drawn line art.
- Claymation: "claymation", plasticine fingerprints and stop-motion armature texturing.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple


POWER_WORD_TAXONOMY: Dict[str, Dict[str, Any]] = {
    "live_action": {
        "required_terms": ["live action", "real life"],
        "default_suffix": (
            ", live action, real life, 35mm anamorphic lens, authentic skin texture, "
            "subtle optical sensor grain, realistic depth of field, physical practical lighting"
        ),
        "aliases": ["live", "live_clear", "photographic", "cinema", "film", "movie", "real"],
    },
    "unreal_3d": {
        "required_terms": ["unreal video game asset render"],
        "default_suffix": (
            ", 3D computer generated graphic art, unreal video game asset render, "
            "unreal engine 5 lumen lighting, physically based rendering (PBR), high-poly mesh"
        ),
        "aliases": ["3d", "unreal", "game", "cgi", "octane", "render"],
    },
    "anime": {
        "required_terms": ["anime"],
        "default_suffix": (
            ", anime style, clean ink line art, vibrant atmospheric lighting, "
            "cel shading, high aesthetic quality anime production"
        ),
        "aliases": ["anime", "manga", "cel_anime", "shinkai", "ghibli"],
    },
    "animation_2d": {
        "required_terms": ["2d animation"],
        "default_suffix": (
            ", 2D animation, hand-drawn traditional animation frame, "
            "expressive character contours, flat stylized palette"
        ),
        "aliases": ["2d", "cartoon", "animation", "illustration", "drawn"],
    },
    "claymation": {
        "required_terms": ["claymation"],
        "default_suffix": (
            ", claymation, tactile plasticine clay models, visible fingerprint textures, "
            "stop-motion animation character, miniature table lighting, handmade armature"
        ),
        "aliases": ["clay", "claymation", "stopmotion", "stop_motion", "aardman"],
    },
}


def classify_media_style(style_input: str) -> str:
    """Map any user or manifest style string to a canonical power word category."""
    norm = (style_input or "").lower().strip()
    
    # 1. Exact match first across all categories
    for cat, data in POWER_WORD_TAXONOMY.items():
        if norm == cat or norm in data["aliases"]:
            return cat

    # 2. Word boundary substring match (longest alias first to prevent sub-string collisions)
    for cat, data in POWER_WORD_TAXONOMY.items():
        sorted_aliases = sorted(data["aliases"], key=len, reverse=True)
        for alias in sorted_aliases:
            if re.search(r"\b" + re.escape(alias) + r"\b", norm):
                return cat

    return "live_action"


def enforce_power_words(prompt: str, style_input: str = "live_action") -> str:
    """Enforce the mandatory power words for the given style on prompt.

    If any mandatory power term is absent, appends the canonical power phrase suffix.
    """
    category = classify_media_style(style_input)
    config = POWER_WORD_TAXONOMY[category]
    req_terms = config["required_terms"]
    
    prompt_lower = prompt.lower()
    missing_terms = [t for t in req_terms if t.lower() not in prompt_lower]
    
    if not missing_terms:
        return prompt.strip()
    
    clean_prompt = prompt.rstrip(" .,;")
    return clean_prompt + config["default_suffix"]


def validate_prompt_power_words(prompt: str, style_input: str = "live_action") -> Tuple[bool, List[str]]:
    """Check whether a prompt strictly satisfies the power words requirement."""
    category = classify_media_style(style_input)
    config = POWER_WORD_TAXONOMY[category]
    req_terms = config["required_terms"]
    prompt_lower = prompt.lower()
    missing = [t for t in req_terms if t.lower() not in prompt_lower]
    return (len(missing) == 0, missing)
