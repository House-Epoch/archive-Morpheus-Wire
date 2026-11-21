#!/usr/bin/env python3
"""Shot List Generator - Parses story and Beat_Up to create detailed shot list.

Pipeline Step 3: Beat_Up.md + STORY_DOCUMENT.md → SHOT_LIST.md

This step:
1. Parses the STORY_DOCUMENT.md for full narrative context
2. Reads the Beat_Up.md for shot structure and coverage
3. Fills in event details and context for each shot
4. Prepares shots for CONCURRENT storyboard prompt generation

The output SHOT_LIST.md contains all the context needed for the Prompt Configurator
to generate detailed, consistent storyboard prompts that can be processed in parallel.

Usage:
    python shot_list_generator.py <project_name>
    python shot_list_generator.py <project_name> --api claude
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib import request, error

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig, find_workspace_root
from api_response_handler import APIResponseHandler
from prometheus_exceptions import APIError
from llm_selector import LLMConfig, generate_text as llm_generate_text
from typing import Optional, Union


def load_shot_list_prompt() -> str:
    """Load the Shot List Generator prompt."""
    root = find_workspace_root()
    prompt_path = root / "Master_Script_Agent_Prompts" / "SHOT_LIST_GENERATOR.md"

    if not prompt_path.exists():
        raise FileNotFoundError(f"Shot List Generator prompt not found: {prompt_path}")

    return prompt_path.read_text(encoding="utf-8")


def call_claude_api(system_prompt: str, user_message: str, api_key: str) -> str:
    """Call Claude API with system prompt and user message."""
    handler = APIResponseHandler()
    start_time = time.time()
    print()  # Blank line before spinner

    try:
        from api_clients import AnthropicClient
        client = AnthropicClient(api_key, timeout=300)
        response = client.generate_text(
            user_message,
            system=system_prompt,
            max_tokens=16000
        )
        elapsed = handler.measure_response_time(start_time)
        handler.log_response_received(elapsed, "Claude")
        return response.text
    except ImportError:
        # Fallback to direct API call
        url = "https://api.anthropic.com/v1/messages"
        body = {
            "model": "claude-sonnet-4-5-20250929",  # Updated to Sonnet 4.5
            "max_tokens": 16000,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_message}]
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01"
        }

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=300) as resp:
                result = handler.parse_json_response(resp.read())
            elapsed = handler.measure_response_time(start_time)
            handler.log_response_received(elapsed, "Claude")
            return handler.parse_claude_response(result)
        except error.HTTPError as e:
            handler.handle_http_error(e, "Claude")


def call_gemini_api(system_prompt: str, user_message: str, api_key: str) -> str:
    """Call Gemini API with system prompt and user message."""
    handler = APIResponseHandler()
    start_time = time.time()
    print()  # Blank line before spinner

    try:
        from api_clients import GeminiClient
        client = GeminiClient(api_key, timeout=300)
        full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
        response = client.generate_text(full_prompt, temperature=0.7, max_tokens=16000)
        elapsed = handler.measure_response_time(start_time)
        handler.log_response_received(elapsed, "Gemini")
        return response.text
    except ImportError:
        # Fallback to direct API call
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
        body = {
            "contents": [{"parts": [{"text": full_prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 16000}
        }
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=300) as resp:
                result = handler.parse_json_response(resp.read())
            elapsed = handler.measure_response_time(start_time)
            handler.log_response_received(elapsed, "Gemini")
            return handler.parse_gemini_response(result)
        except error.HTTPError as e:
            handler.handle_http_error(e, "Gemini")


def call_unified_llm(system_prompt: str, user_message: str, llm_config: LLMConfig) -> str:
    """Call LLM using unified llm_selector."""
    handler = APIResponseHandler()
    start_time = time.time()
    print()  # Blank line before spinner

    full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
    response = llm_generate_text(
        llm_config,
        full_prompt,
        system=system_prompt,
        max_tokens=16000
    )
    elapsed = handler.measure_response_time(start_time)
    handler.log_response_received(elapsed, llm_config.name or llm_config.model)
    return response.text


def run_shot_list_generator(
    project: ProjectConfig,
    api_mode: str = "claude",
    llm_config: Optional[LLMConfig] = None
) -> bool:
    """Run Shot List Generator - parse story and Beat_Up for detailed shot list.

    This step combines:
    1. STORY_DOCUMENT.md - Full narrative context for each scene
    2. Beat_Up.md - Shot structure with progressive and concurrent coverage

    Output: SHOT_LIST.md with complete context for concurrent prompt generation.

    Args:
        project: Project configuration
        api_mode: Legacy API mode ('claude' or 'gemini') - used if llm_config is None
        llm_config: Unified LLM configuration (preferred over api_mode)
    """

    beat_up_path = project.script_dir / "Beat_Up.md"
    story_path = project.script_dir / "STORY_DOCUMENT.md"
    world_bible_path = project.script_dir / "WORLD_BIBLE.json"
    output_path = project.script_dir / "SHOT_LIST.md"

    # Check for Beat_Up file
    if not beat_up_path.exists():
        print("No Beat_Up.md found.")
        print("Run Beat Writer first to generate the beat breakdown.")
        return False

    # Load Beat_Up
    beat_up_content = beat_up_path.read_text(encoding="utf-8")
    if not beat_up_content.strip():
        print("ERROR: Beat_Up.md is empty.")
        return False

    # Load Story Document for context (optional but recommended)
    story_content = ""
    if story_path.exists():
        story_content = story_path.read_text(encoding="utf-8")
        print(f"  ✓ Loaded STORY_DOCUMENT.md for context")
    else:
        print("  ⚠ No STORY_DOCUMENT.md found - proceeding with Beat_Up only")

    # Load WORLD_BIBLE for style context
    world_bible_context = ""
    if world_bible_path.exists():
        try:
            world_bible = json.loads(world_bible_path.read_text(encoding="utf-8"))
            style_parts = []

            # Extract global style information
            if world_bible.get("tone"):
                tones = world_bible["tone"] if isinstance(world_bible["tone"], list) else [world_bible["tone"]]
                style_parts.append(f"**Tone:** {', '.join(tones)}")
            if world_bible.get("genre"):
                genres = world_bible["genre"] if isinstance(world_bible["genre"], list) else [world_bible["genre"]]
                style_parts.append(f"**Genre:** {', '.join(genres)}")
            if world_bible.get("temporal_setting", {}).get("era"):
                style_parts.append(f"**Era:** {world_bible['temporal_setting']['era']}")

            # Collect visual keywords
            all_keywords = set()
            for char in world_bible.get("characters", []):
                all_keywords.update(char.get("visual_keywords", []))
            for loc in world_bible.get("locations", []):
                all_keywords.update(loc.get("visual_keywords", []))
            if all_keywords:
                style_parts.append(f"**Visual Keywords:** {', '.join(list(all_keywords)[:15])}")

            # Add directional location guidance
            locations = world_bible.get("locations", [])
            if locations:
                style_parts.append("\n**DIRECTIONAL LOCATION TAGS:**")
                style_parts.append("Use [LOC_NAME_DIR_N/E/S/W] tags to indicate camera facing direction:")
                for loc in locations[:5]:  # Limit to first 5 locations
                    loc_id = loc.get("id", "UNKNOWN")
                    style_parts.append(f"  - {loc_id}: [{loc_id}_DIR_N], [{loc_id}_DIR_E], [{loc_id}_DIR_S], [{loc_id}_DIR_W]")

            if style_parts:
                world_bible_context = "## GLOBAL STYLE (Apply to all shots)\n" + "\n".join(style_parts) + "\n\n"

            print(f"  ✓ Loaded WORLD_BIBLE.json for style context")
        except Exception as e:
            print(f"  ⚠ Could not load WORLD_BIBLE: {e}")
    else:
        print("  ⚠ No WORLD_BIBLE.json found - proceeding without style context")

    # Load system prompt
    print("Loading Shot List Generator prompt...")
    system_prompt = load_shot_list_prompt()

    # Build user message with story context, world bible style, and beat breakdown
    user_message = f"""Init SL

{world_bible_context}

---

## STORY DOCUMENT (Full Narrative Context)

{story_content if story_content else "[No story document available - use Beat_Up for context]"}

---

## BEAT_UP DOCUMENT (Shot Structure & Coverage)

{beat_up_content}

---

## YOUR TASK

Generate the complete SHOT_LIST.md with:

1. **Full Event Context** - For each shot, include the narrative context from the story
2. **Concurrent Shot Grouping** - Group shots that happen at the same moment (marked with "Concurrent With:")
3. **Progressive Flow** - Maintain the temporal progression of shots
4. **Detailed Prompts** - Each shot gets a complete storyboard prompt with:
   - Character descriptions and expressions
   - Environment and lighting details
   - Camera angle and composition
   - Emotional tone and atmosphere
5. **DIRECTIONAL LOCATION TAGS** - Use [LOC_NAME_DIR_N/E/S/W] for all location tags:
   - N/E/S/W indicates which direction the camera is FACING
   - This enables correct reference image selection during storyboard generation
   - Maintain directional continuity within scenes

The output should be structured so that storyboard prompts can be generated
CONCURRENTLY (in parallel) while maintaining visual consistency.

Use the tagging and quality requirements defined in the system prompt and REFERENCE.md."""

    # Call API
    print("=" * 60)
    print("SHOT LIST GENERATOR - Parsing Story & Creating Shot List")
    print("=" * 60)

    # Use unified LLM config if provided, otherwise fall back to legacy api_mode
    if llm_config is not None:
        print(f"  🤖 Using LLM: {llm_config.name or llm_config.model}")
        response = call_unified_llm(system_prompt, user_message, llm_config)
    elif api_mode == "claude":
        api_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY or CLAUDE_API_KEY not set")
        response = call_claude_api(system_prompt, user_message, api_key)
    else:
        api_key = project.get_api_key()
        response = call_gemini_api(system_prompt, user_message, api_key)

    # Validate response
    if not response or not response.strip():
        print("ERROR: Empty response from API.")
        return False

    # Save the shot list
    output_path.write_text(response, encoding="utf-8")
    print(f"  ✓ Saved: {output_path.name}")

    return True


# ============================================================================
#  CLI ENTRY POINT
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Shot List Generator - Beat_Up to Shot List")
    parser.add_argument("project", help="Project name")
    parser.add_argument("--api", choices=["gemini", "claude"], default="claude",
                        help="API to use (default: claude)")

    args = parser.parse_args()

    try:
        config = ProjectConfig(args.project)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    success = run_shot_list_generator(config, api_mode=args.api)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
