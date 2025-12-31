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

