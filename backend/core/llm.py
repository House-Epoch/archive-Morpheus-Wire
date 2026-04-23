"""
LLM client for Grok API integration with verbose debugging.

This module provides:
- Grok API client with detailed logging
- Story outline generation using the Agent system
- Performance tracking and timing
"""
import httpx
import json
import logging
import re
import time
from typing import Optional, Any
from .config import get_settings

# ═══════════════════════════════════════════════════════════════════
# VERBOSE DEBUG LOGGING
# ═══════════════════════════════════════════════════════════════════
logger = logging.getLogger("morpheus.llm")

def debug_llm(msg: str, data: Any = None):
    """Log LLM debug info."""
    if data:
        logger.debug(f"[LLM] {msg}: {data}")
    else:
        logger.debug(f"[LLM] {msg}")

def info_llm(msg: str, data: Any = None):
    """Log LLM info."""
    if data:
        logger.info(f"[LLM] {msg}: {data}")
    else:
        logger.info(f"[LLM] {msg}")

GROK_API_URL = "https://api.x.ai/v1/chat/completions"


async def call_grok(
    prompt: str,
    system_prompt: Optional[str] = None,
    model: str = "grok-3-mini",
    temperature: float = 0.7,
    max_tokens: int = 4000,
) -> str:
    """
    Call Grok API and return the response text.

    Includes verbose debugging for:
    - Request timing
    - Token usage
    - Response parsing
    """
    start_time = time.time()
    settings = get_settings()
    api_key = settings.grok_api_key or settings.xai_api_key

    if not api_key:
        logger.error("[LLM] ✗ No Grok API key configured")
        raise ValueError("GROK_API_KEY not configured in environment")

    info_llm("═" * 50)
    info_llm("GROK API CALL STARTING")
    info_llm(f"Model: {model}")
    info_llm(f"Temperature: {temperature}")
    info_llm(f"Max tokens: {max_tokens}")
    debug_llm(f"System prompt length: {len(system_prompt) if system_prompt else 0}")
    debug_llm(f"User prompt length: {len(prompt)}")

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            debug_llm("Sending request to Grok API...")
            response = await client.post(GROK_API_URL, json=payload, headers=headers)

            elapsed_ms = (time.time() - start_time) * 1000

            if response.status_code != 200:
                logger.error(f"[LLM] ✗ Grok API error: {response.status_code}")
                logger.error(f"[LLM] Response: {response.text[:500]}")
                raise Exception(f"Grok API error: {response.status_code} - {response.text}")

            data = response.json()
            content = data["choices"][0]["message"]["content"]

            # Log usage stats if available
            usage = data.get("usage", {})
            info_llm("GROK API CALL COMPLETE")
            info_llm(f"Response time: {elapsed_ms:.0f}ms")
            info_llm(f"Response length: {len(content)} chars")
            if usage:
                info_llm(f"Tokens - prompt: {usage.get('prompt_tokens', 'N/A')}, "
                        f"completion: {usage.get('completion_tokens', 'N/A')}, "
                        f"total: {usage.get('total_tokens', 'N/A')}")
            info_llm("═" * 50)

            return content

    except httpx.TimeoutException:
        elapsed_ms = (time.time() - start_time) * 1000
        logger.error(f"[LLM] ✗ Request timed out after {elapsed_ms:.0f}ms")
        raise
    except Exception as e:
        elapsed_ms = (time.time() - start_time) * 1000
        logger.error(f"[LLM] ✗ Request failed after {elapsed_ms:.0f}ms: {e}")
        raise


def _extract_and_parse_json(response: str) -> list[dict]:
    """
    Extract and parse JSON from LLM response with robust error handling.

    Handles:
    - Markdown code blocks (```json ... ```)
    - Leading/trailing text around JSON
    - Common JSON syntax errors (trailing commas, missing commas)
    - Nested JSON extraction
    """
    debug_llm("Starting JSON extraction...")
    cleaned = response.strip()

    # Step 1: Extract from markdown code blocks
    if "```" in cleaned:
        debug_llm("Detected markdown code blocks")
        # Find content between code blocks
        code_block_pattern = r"```(?:json)?\s*([\s\S]*?)```"
        matches = re.findall(code_block_pattern, cleaned)
        if matches:
            # Use the longest match (most likely to be the full JSON)
            cleaned = max(matches, key=len).strip()
            debug_llm(f"Extracted {len(cleaned)} chars from code block")

    # Step 2: Find JSON array boundaries
    # Look for the outermost [ ... ] that contains our data
    first_bracket = cleaned.find('[')
    last_bracket = cleaned.rfind(']')

    if first_bracket != -1 and last_bracket != -1 and last_bracket > first_bracket:
        cleaned = cleaned[first_bracket:last_bracket + 1]
        debug_llm(f"Extracted JSON array: {len(cleaned)} chars")

    # Step 3: Try to parse as-is first
    try:
        result = json.loads(cleaned)
        debug_llm("JSON parsed successfully on first attempt")
        return result
    except json.JSONDecodeError as e:
        debug_llm(f"Initial parse failed: {e}")

    # Step 4: Apply common JSON repairs
    repaired = _repair_json(cleaned)

    try:
        result = json.loads(repaired)
        debug_llm("JSON parsed successfully after repair")
        return result
    except json.JSONDecodeError as e:
        debug_llm(f"Parse failed after repair: {e}")
        # Log more context around the error
        if hasattr(e, 'pos') and e.pos:
            start = max(0, e.pos - 50)
            end = min(len(repaired), e.pos + 50)
            logger.error(f"[LLM] JSON error context: ...{repaired[start:end]}...")
        raise


def _repair_json(json_str: str) -> str:
    """
    Attempt to repair common JSON syntax errors from LLM output.
    """
    debug_llm("Attempting JSON repair...")
    repaired = json_str

    # Fix 1: Remove trailing commas before ] or }
    # e.g., [1, 2, 3,] -> [1, 2, 3]
    repaired = re.sub(r',\s*([}\]])', r'\1', repaired)

    # Fix 2: Add missing commas between array elements or object properties
    # Pattern: } followed by { without comma (common in arrays of objects)
    repaired = re.sub(r'}\s*{', r'}, {', repaired)

    # Pattern: ] followed by { without comma
    repaired = re.sub(r']\s*{', r'], {', repaired)

    # Pattern: } followed by [ without comma
    repaired = re.sub(r'}\s*\[', r'}, [', repaired)

    # Pattern: ] followed by [ without comma
    repaired = re.sub(r']\s*\[', r'], [', repaired)

    # Pattern: " followed by " without comma (end of string value, start of key)
    # This is tricky - we need to be careful not to break valid strings
    # Look for: "value"\n"key" pattern (missing comma between properties)
    repaired = re.sub(r'"\s*\n\s*"([^"]+)":', r'",\n"\1":', repaired)

    # Fix 3: Handle unescaped quotes in strings (very common LLM error)
    # This is complex and risky, so we'll be conservative

    # Fix 4: Remove any BOM or invisible characters
    repaired = repaired.replace('\ufeff', '').replace('\u200b', '')

    # Fix 5: Normalize line endings
    repaired = repaired.replace('\r\n', '\n').replace('\r', '\n')

    debug_llm(f"Repair complete, length: {len(repaired)}")
    return repaired


async def write_scene(
    scene_data: dict,
    context: str = "",
    previous_prose: Optional[str] = None,
    length_tier: str = "medium_production",
) -> str:
    """
    Write scene prose using the Agent system.

    Returns the generated prose text.
    """
    from .agents import GenerationAgent, CreativeLens

    start_time = time.time()
    settings = get_settings()

    info_llm("═" * 50)
    info_llm("SCENE WRITING STARTING")
    info_llm(f"Scene: {scene_data.get('scene_number', 1)}")
    info_llm(f"Location: {scene_data.get('location_tag', 'Unknown')}")
    info_llm(f"Length tier: {length_tier}")

    # Create agent and build prompts
    agent = GenerationAgent(story_id="temp", length_tier=length_tier)
    system_prompt, user_prompt = agent.build_scene_prompt(
        scene_data=scene_data,
        context=context,
        previous_prose=previous_prose,
        lens=CreativeLens.EXPECTED
    )

    # Call Grok API
    prose = await call_grok(
        prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=settings.grok_writer_temperature,
        max_tokens=3000,
    )

    elapsed_ms = (time.time() - start_time) * 1000
    word_count = len(prose.split())

    info_llm("SCENE WRITING COMPLETE")
    info_llm(f"Word count: {word_count}")
    info_llm(f"Total time: {elapsed_ms:.0f}ms")
    info_llm("═" * 50)

    return prose


async def generate_verbose_events(
    scene_data: dict,
    entities: list[dict],
    existing_events: list[dict] = None,
    length_tier: str = "medium_production",
) -> list[dict]:
    """
    Generate verbose narrative events for a scene.

    Returns a list of event dictionaries.
    """
    from .agents import GenerationAgent

    start_time = time.time()
    settings = get_settings()

    info_llm("═" * 50)
    info_llm("VERBOSE EVENT GENERATION STARTING")
    info_llm(f"Scene: {scene_data.get('scene_number', 1)}")
    info_llm(f"Entities: {len(entities)}")

    agent = GenerationAgent(story_id="temp", length_tier=length_tier)
    system_prompt, user_prompt = agent.build_verbose_event_prompt(
        scene_data=scene_data,
        entities=entities,
        existing_events=existing_events
    )

    response = await call_grok(
        prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=0.5,
        max_tokens=2000,
    )

    try:
        events = _extract_and_parse_json(response)
        elapsed_ms = (time.time() - start_time) * 1000

        info_llm("VERBOSE EVENT GENERATION COMPLETE")
        info_llm(f"Events generated: {len(events)}")
        info_llm(f"Total time: {elapsed_ms:.0f}ms")
        info_llm("═" * 50)

        return events
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"[LLM] ✗ Failed to parse verbose events JSON: {e}")
        raise ValueError(f"Invalid JSON response: {e}")


async def resolve_conflict(
    conflict_data: dict,
    scene_context: dict,
    entities: list[dict],
    length_tier: str = "medium_production",
) -> dict:
    """
    Resolve a narrative conflict using LLM.

    Returns a resolution dictionary.
    """
    from .agents import GenerationAgent

    start_time = time.time()

    info_llm("═" * 50)
    info_llm("CONFLICT RESOLUTION STARTING")
    info_llm(f"Conflict type: {conflict_data.get('type', 'unknown')}")

    agent = GenerationAgent(story_id="temp", length_tier=length_tier)
    system_prompt, user_prompt = agent.build_conflict_resolution_prompt(
        conflict_data=conflict_data,
        scene_context=scene_context,
        entities=entities
    )

    response = await call_grok(
        prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=0.4,
        max_tokens=1500,
    )

    try:
        # Parse as object (not array)
        cleaned = response.strip()
        if "```" in cleaned:
            code_block_pattern = r"```(?:json)?\s*([\s\S]*?)```"
            matches = re.findall(code_block_pattern, cleaned)
            if matches:
                cleaned = max(matches, key=len).strip()

        first_brace = cleaned.find('{')
        last_brace = cleaned.rfind('}')
        if first_brace != -1 and last_brace != -1:
            cleaned = cleaned[first_brace:last_brace + 1]

        resolution = json.loads(cleaned)
        elapsed_ms = (time.time() - start_time) * 1000

        info_llm("CONFLICT RESOLUTION COMPLETE")
        info_llm(f"Resolution type: {resolution.get('resolution_type', 'unknown')}")
        info_llm(f"Total time: {elapsed_ms:.0f}ms")
        info_llm("═" * 50)

        return resolution
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"[LLM] ✗ Failed to parse conflict resolution JSON: {e}")
        raise ValueError(f"Invalid JSON response: {e}")


async def respin_act(
    act_data: dict,
    story_context: dict,
    user_guidance: Optional[str] = None,
    length_tier: str = "medium_production",
) -> dict:
    """
    Generate an alternative version of an act.

    Returns the new act data dictionary.
    """
    from .agents import GenerationAgent, CreativeLens

    start_time = time.time()
    settings = get_settings()

    info_llm("═" * 50)
    info_llm("ACT RESPIN STARTING")
    info_llm(f"Act: {act_data.get('act_number', 1)}")

    agent = GenerationAgent(story_id="temp", length_tier=length_tier)
    system_prompt, user_prompt = agent.build_act_respin_prompt(
        act_data=act_data,
        story_context=story_context,
        user_guidance=user_guidance,
        lens=CreativeLens.UNEXPECTED  # Use unexpected lens for variety
    )

    response = await call_grok(
        prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=settings.outline_temperature + 0.1,
        max_tokens=3000,
    )

    try:
        # Parse as object
        cleaned = response.strip()
        if "```" in cleaned:
            code_block_pattern = r"```(?:json)?\s*([\s\S]*?)```"
            matches = re.findall(code_block_pattern, cleaned)
            if matches:
                cleaned = max(matches, key=len).strip()

        first_brace = cleaned.find('{')
        last_brace = cleaned.rfind('}')
        if first_brace != -1 and last_brace != -1:
            cleaned = cleaned[first_brace:last_brace + 1]

        new_act = json.loads(cleaned)
        elapsed_ms = (time.time() - start_time) * 1000

        info_llm("ACT RESPIN COMPLETE")
        info_llm(f"New title: {new_act.get('title', 'Untitled')}")
        info_llm(f"Total time: {elapsed_ms:.0f}ms")
        info_llm("═" * 50)

        return new_act
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"[LLM] ✗ Failed to parse act respin JSON: {e}")
        raise ValueError(f"Invalid JSON response: {e}")


async def generate_story_outline(
    title: str,
    prompt: str,
    genre: Optional[str] = None,
    length_tier: Optional[str] = None,
    world_config: Optional[dict] = None,
) -> list[dict]:
    """
    Generate a story outline with acts using the Agent system.

    Uses:
    - The Four Questions framework
    - Length tier configuration
    - World config integration
    - Verbose debugging throughout
    """
    from .agents import GenerationAgent, CreativeLens

    start_time = time.time()
    settings = get_settings()
    tier = length_tier or "medium_production"

    info_llm("═" * 50)
    info_llm("OUTLINE GENERATION STARTING")
    info_llm(f"Title: {title}")
    info_llm(f"Genre: {genre or 'General Fiction'}")
    info_llm(f"Length tier: {tier}")
    info_llm(f"World config: {'Yes' if world_config else 'No'}")

    # Create agent and build prompts
    agent = GenerationAgent(story_id="temp", length_tier=tier)
    system_prompt, user_prompt = agent.build_outline_prompt(
        title=title,
        premise=prompt,
        genre=genre or "General Fiction",
        world_config=world_config,
        lens=CreativeLens.EXPECTED  # Use expected path for initial generation
    )

    debug_llm("Prompts built by agent")
    debug_llm(f"System prompt preview: {system_prompt[:200]}...")
    debug_llm(f"User prompt preview: {user_prompt[:200]}...")

    # Call Grok API
    response = await call_grok(
        prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=settings.outline_temperature,
        max_tokens=4000,
    )

    # Parse JSON response with robust extraction and repair
    try:
        debug_llm("Parsing JSON response...")
        acts = _extract_and_parse_json(response)

        elapsed_ms = (time.time() - start_time) * 1000
        info_llm("OUTLINE GENERATION COMPLETE")
        info_llm(f"Acts generated: {len(acts)}")
        info_llm(f"Total time: {elapsed_ms:.0f}ms")

        # Log act summaries
        for act in acts:
            debug_llm(f"Act {act.get('act_number', '?')}: {act.get('title', 'Untitled')}")
            scenes = act.get('scenes', [])
            debug_llm(f"  Scenes: {len(scenes)}")

        info_llm("═" * 50)
        return acts

    except (json.JSONDecodeError, ValueError) as e:
        elapsed_ms = (time.time() - start_time) * 1000
        logger.error(f"[LLM] ✗ Failed to parse JSON after {elapsed_ms:.0f}ms")
        logger.error(f"[LLM] Error: {e}")
        logger.error(f"[LLM] Response preview: {response[:500]}...")
        raise ValueError(f"Invalid JSON response from LLM: {e}")

