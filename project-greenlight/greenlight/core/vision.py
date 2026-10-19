"""
Vision-based reference image analysis for entity dossier auto-population.

Sends a base64-encoded image to a vision-capable LLM (xAI Grok or Anthropic
Claude) and returns structured field suggestions for the entity's dossier.
Only empty/missing fields should be filled — the caller is responsible for
the merge logic.
"""

import asyncio
import base64
import json
import logging
from typing import Optional

import httpx

from .config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider constants (vision-capable models)
# ---------------------------------------------------------------------------

_XAI_VISION_MODEL = "grok-4-1-fast"
_XAI_API_URL = "https://api.x.ai/v1/chat/completions"

_ANTHROPIC_VISION_MODEL = "claude-sonnet-4-6"
_ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"

# Ordered preference — try xAI first, then Anthropic.
_VISION_PROVIDERS = ["xai", "anthropic"]


# ---------------------------------------------------------------------------
# System prompts per entity type
# ---------------------------------------------------------------------------

_CHARACTER_SYSTEM = """You are a visual analyst for cinematic pre-production.
Analyze this reference image of a CHARACTER and extract ONLY visual/physical
attributes that will be used for consistent image generation across a storyboard.

Return a JSON object with ONLY the fields you can confidently describe from
the image. Omit any field you cannot determine. Do NOT invent or guess.
Do NOT describe personality, psychology, motivations, or backstory.

{
  "age": "Estimated age or age range (e.g. '30s', 'teenager', 'elderly')",
  "gender": "Apparent gender presentation (e.g. 'male', 'female', 'androgynous')",
  "appearance.body": "Build, height impression, skin tone, ethnicity cues, posture",
  "appearance.head_face": "Face shape, eye color/shape, hair color/style/length, facial hair, scars, distinguishing facial features",
  "appearance.clothing": "Default outfit — garments, fabrics, colors, accessories, footwear",
  "appearance.voice": "Voice impression if inferable from visual cues (e.g. 'deep, commanding' for a large imposing figure)"
}

Return ONLY valid JSON. No markdown fencing, no extra text."""

_LOCATION_SYSTEM = """You are a visual analyst for cinematic pre-production.
Analyze this reference image of a LOCATION and extract visual attributes
that will be used for consistent image generation across a storyboard.

Return a JSON object with ONLY the fields you can confidently describe from
the image. Omit any field you cannot determine. Do NOT invent or guess.

{
  "summary": "One-paragraph description — atmosphere, key visual elements, mood",
  "structures": "Buildings, landmarks, fixtures, terrain features visible",
  "north": "What a camera would see looking in one primary direction",
  "east": "What a camera would see looking to the right of the primary view",
  "south": "What a camera would see looking opposite the primary view",
  "west": "What a camera would see looking to the left of the primary view"
}

If the image only shows one angle, fill the matching directional field and
leave the others out. Return ONLY valid JSON. No markdown fencing, no extra text."""

_PROP_SYSTEM = """You are a visual analyst for cinematic pre-production.
Analyze this reference image of a PROP / OBJECT and extract visual attributes
that will be used for consistent image generation across a storyboard.

Return a JSON object with ONLY the fields you can confidently describe from
the image. Omit any field you cannot determine. Do NOT invent or guess.

{
  "summary": "What this object is, its visual significance",
  "appearance": "Material, color, texture, size, distinctive visual features, condition/wear"
}

Return ONLY valid JSON. No markdown fencing, no extra text."""

_SYSTEM_PROMPTS = {
    "character": _CHARACTER_SYSTEM,
    "location": _LOCATION_SYSTEM,
    "prop": _PROP_SYSTEM,
}


# ---------------------------------------------------------------------------
# Vision API calls
# ---------------------------------------------------------------------------

async def _call_xai_vision(
    image_b64: str,
    mime_type: str,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """Call xAI Grok vision endpoint (OpenAI-compatible)."""
    headers = {
        "Authorization": f"Bearer {settings.xai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": _XAI_VISION_MODEL,
        "max_tokens": 2048,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{image_b64}",
                        },
                    },
                    {"type": "text", "text": user_prompt},
                ],
            },
        ],
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(_XAI_API_URL, headers=headers, json=body)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


async def _call_anthropic_vision(
    image_b64: str,
    mime_type: str,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """Call Anthropic Claude vision endpoint."""
    headers = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": _ANTHROPIC_VERSION,
        "Content-Type": "application/json",
    }
    body = {
        "model": _ANTHROPIC_VISION_MODEL,
        "max_tokens": 2048,
        "temperature": 0.3,
        "system": system_prompt,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime_type,
                            "data": image_b64,
                        },
                    },
                    {"type": "text", "text": user_prompt},
                ],
            },
        ],
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(_ANTHROPIC_API_URL, headers=headers, json=body)
        resp.raise_for_status()
        return resp.json()["content"][0]["text"]


_VISION_CALLERS = {
    "xai": _call_xai_vision,
    "anthropic": _call_anthropic_vision,
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _parse_json_response(text: str) -> dict:
    """Extract a JSON object from an LLM response, tolerating markdown fences."""
    text = text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        # Remove opening fence (```json or ```)
        first_newline = text.index("\n")
        text = text[first_newline + 1:]
        if text.endswith("```"):
            text = text[:-3].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Last resort: find first { ... last }
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])
        raise


async def analyze_reference_image(
    image_bytes: bytes,
    entity_tag: str,
    entity_type: str,
    existing_entity: dict,
) -> dict:
    """Analyze a reference image and return suggested dossier field updates.

    Args:
        image_bytes: Raw PNG image bytes.
        entity_tag: Entity tag (e.g. CHAR_MEI).
        entity_type: One of "character", "location", "prop".
        existing_entity: Current entity dict from world config.

    Returns:
        Dict of field -> value suggestions. Only includes fields that the
        vision model could confidently extract.
    """
    image_b64 = base64.b64encode(image_bytes).decode("utf-8")
    mime_type = "image/png"

    system_prompt = _SYSTEM_PROMPTS.get(entity_type, _CHARACTER_SYSTEM)

    entity_name = existing_entity.get("name", entity_tag)
    user_prompt = (
        f"This is a reference image for the {entity_type} named "
        f'"{entity_name}" (tag: {entity_tag}). '
        f"Analyze the image and return the JSON fields."
    )

    # Build available provider list
    available = []
    for provider in _VISION_PROVIDERS:
        key = settings.get_api_key(provider)
        if key:
            available.append(provider)

    if not available:
        raise ValueError("No vision-capable API keys configured (need xAI or Anthropic)")

    last_exc: Optional[Exception] = None
    for provider in available:
        try:
            caller = _VISION_CALLERS[provider]
            raw_text = await caller(image_b64, mime_type, system_prompt, user_prompt)
            suggestions = _parse_json_response(raw_text)
            logger.info(
                "Vision analysis for %s via %s returned %d fields",
                entity_tag, provider, len(suggestions),
            )
            return suggestions
        except Exception as exc:
            logger.warning("Vision provider %s failed for %s: %s", provider, entity_tag, exc)
            last_exc = exc

    raise RuntimeError(f"All vision providers failed for {entity_tag}: {last_exc}") from last_exc


def merge_analysis_into_entity(entity: dict, suggestions: dict, overwrite: bool = False) -> dict:
    """Merge vision analysis suggestions into an entity.

    When overwrite=False (default, used for background auto-analysis on upload),
    only populates fields that are empty/missing.
    When overwrite=True (used for manual "Analyze Reference" button),
    overwrites all fields with fresh analysis.

    Handles nested appearance fields (e.g. "appearance.body").

    Returns:
        Dict of fields that were actually updated (for logging).
    """
    updated = {}

    for field, value in suggestions.items():
        if not value or not isinstance(value, str) or not value.strip():
            continue

        # Handle nested appearance fields like "appearance.body"
        if "." in field:
            parts = field.split(".", 1)
            parent, child = parts[0], parts[1]
            current_parent = entity.get(parent)

            if isinstance(current_parent, dict):
                existing_val = current_parent.get(child, "")
                if overwrite or not existing_val or not str(existing_val).strip():
                    current_parent[child] = value.strip()
                    updated[field] = value.strip()
            elif current_parent is None or current_parent == "" or overwrite:
                if isinstance(current_parent, dict):
                    current_parent[child] = value.strip()
                else:
                    entity[parent] = {child: value.strip()}
                updated[field] = value.strip()
        else:
            existing_val = entity.get(field, "")
            if overwrite or not existing_val or not str(existing_val).strip():
                entity[field] = value.strip()
                updated[field] = value.strip()

    return updated
