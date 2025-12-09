#!/usr/bin/env python3
"""Storyboard generation helpers - Project agnostic.

This module centralizes storyboard parsing and image generation using
Google Gemini ("Nano Banana Pro" = gemini-3-pro-image-preview, 2K, 16:9).

Includes character selection via Gemini Flash before image generation.

Usage:
    from storyboard import parse_storyboard, generate_shot
    from project_config import ProjectConfig

    config = ProjectConfig("MyProject")
    shots = parse_storyboard(config.storyboard_prompts_path)
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING
from urllib import error, request

# ============================================================================
#  UNICODE ENCODING FIX FOR WINDOWS CONSOLE
# ============================================================================
# Fix UnicodeEncodeError on Windows when printing Unicode characters (✓, ✗, etc.)
if sys.platform == "win32":
    # Set UTF-8 encoding for stdout/stderr on Windows
    import io
    try:
        # Use reconfigure() if available (Python 3.7+) - safer than wrapping
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        if hasattr(sys.stderr, 'reconfigure'):
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: wrap with TextIOWrapper (less safe but works)
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
        except Exception:
            pass
    # Also set environment variable for subprocess calls
    os.environ['PYTHONIOENCODING'] = 'utf-8'

# Import image utilities
from image_utils import ImageUtils

# Import aspect ratio utilities
from aspect_ratio_utils import get_aspect_template_inline_data

# Import generation logger
from generation_logger import get_logger

if TYPE_CHECKING:
    from project_config import ProjectConfig
    from character_system import CharacterSystem as CharacterManager


# ============================================================================
#  STYLE SUFFIX SYSTEM
# ============================================================================

def load_style_suffix(project: "ProjectConfig") -> str:
    """Load the visual style suffix from WORLD_BIBLE.json.

    The style suffix is a concise phrase that should be appended to ALL image
    generation prompts to ensure visual consistency across the project.

    Args:
        project: Project configuration

    Returns:
        Style suffix string, or empty string if not found
    """
    try:
        world_bible_path = project.world_bible_path
        if not world_bible_path.exists():
            return ""

        with open(world_bible_path, 'r', encoding='utf-8') as f:
            world_bible = json.load(f)

        # Try to get style_suffix from visual_style
        visual_style = world_bible.get("visual_style", {})
        if isinstance(visual_style, dict):
            style_suffix = visual_style.get("style_suffix", "")
            if style_suffix:
                return style_suffix

            # Fallback: build suffix from other visual_style fields
            parts = []
            if visual_style.get("art_direction"):
                parts.append(visual_style["art_direction"])
            if visual_style.get("rendering"):
                parts.append(visual_style["rendering"])
            if visual_style.get("color_palette"):
                parts.append(visual_style["color_palette"])
            if visual_style.get("lighting_style"):
                parts.append(visual_style["lighting_style"])
            if parts:
                return ", ".join(parts)

        # Fallback: build from genre and tone
        parts = []
        genre = world_bible.get("genre", [])
        tone = world_bible.get("tone", [])
        if genre:
            parts.extend(genre[:2] if isinstance(genre, list) else [genre])
        if tone:
            parts.extend(tone[:2] if isinstance(tone, list) else [tone])
        if parts:
            return ", ".join(parts) + " style"

        return ""
    except Exception as e:
        print(f"[STYLE] Warning: Could not load style suffix: {e}")
        return ""


def append_style_suffix(prompt: str, style_suffix: str) -> str:
    """Append style suffix to a prompt if not already present.

    Args:
        prompt: The image generation prompt
        style_suffix: The style suffix to append

    Returns:
        Prompt with style suffix appended
    """
    if not style_suffix:
        return prompt

    # Check if style suffix is already in the prompt (case-insensitive)
    if style_suffix.lower() in prompt.lower():
        return prompt

    # Append with clear separator
    return f"{prompt.rstrip()} || Style: {style_suffix}"


# ============================================================================
#  CHARACTER SELECTION SYSTEM
# ============================================================================

CHARACTER_SELECTION_SYSTEM_PROMPT = """You are a SHOT ANALYZER for storyboard production.

Your task is to analyze a shot prompt and select which characters/elements from the available list should appear in this shot.

INSTRUCTIONS:
1. Read the shot prompt carefully
2. Review the list of available characters/elements with their descriptions
3. Select ONLY the characters/elements that should appear in this specific shot
4. Consider both explicit mentions AND implied presence based on context

SELECTION CRITERIA:
- Select a character if they are explicitly named or described in the prompt
- Select a character if the scene context implies their presence
- Select style/branding elements if the shot requires consistent visual style
- Do NOT select characters who are not relevant to this specific shot
- When in doubt about a character, DO NOT include them

You must respond with ONLY a valid JSON object in this exact format:
{
    "selected_characters": ["char_id_1", "char_id_2"],
    "reasoning": "Brief explanation of why each character was selected"
}

If NO characters should appear in the shot, respond with:
{
    "selected_characters": [],
    "reasoning": "This shot does not feature any of the available characters"
}"""


def _build_character_list_for_selection(char_manager: "CharacterManager") -> str:
    """Build a formatted list of available characters for the selection prompt."""
    lines = ["AVAILABLE CHARACTERS/ELEMENTS:"]
    lines.append("=" * 40)

    for char_id in char_manager.list_characters():
        char_data = char_manager.get_character(char_id)
        if not char_data:
            continue

        name = char_data.get("name", char_id)
        full_name = char_data.get("full_name", name)
        style = char_data.get("style", "unknown")
        description = char_data.get("description", "No description")

        # Get detection keywords if available
        keywords = char_data.get("detection_keywords", [])
        keywords_str = ", ".join(keywords[:5]) if keywords else "none"

        lines.append(f"\nID: {char_id}")
        lines.append(f"  Name: {full_name}")
        lines.append(f"  Style: {style}")
        lines.append(f"  Keywords: {keywords_str}")
        lines.append(f"  Description: {description[:200]}...")

    lines.append("\n" + "=" * 40)
    return "\n".join(lines)


def select_characters_for_shot(
    shot: "Shot",
    char_manager: "CharacterManager",
    api_key: str
) -> List[str]:
    """Use Gemini 2.5 Flash to select which characters should appear in a shot.

    Uses the unified API client for consistent error handling and model selection.

    Args:
        shot: The shot to analyze
        char_manager: CharacterManager with available characters
        api_key: Gemini API key

    Returns:
        List of character IDs that should appear in this shot
    """
    if not char_manager or not char_manager.has_characters():
        return []

    # Combine tags with prompt for better character detection
    # Tags from "Tags:" line contain [CHAR_X] [LOC_Y] markers
    prompt_with_tags = f"{shot.tags} {shot.prompt}" if shot.tags else shot.prompt

    try:
        from api_clients import GeminiClient

        # Build the prompt
        character_list = _build_character_list_for_selection(char_manager)

        prompt = f"""{CHARACTER_SELECTION_SYSTEM_PROMPT}

{character_list}

SHOT TO ANALYZE:
================
Shot ID: {shot.id}
Title: {shot.title}
Tags: {shot.tags if shot.tags else "(none)"}
Prompt: {shot.prompt}
================

Analyze this shot and select which characters/elements from the list above should appear.
Respond with ONLY the JSON object."""

        print(f"[CHAR SELECT] Analyzing shot {shot.id} for character selection...")

        # Use unified Gemini client
        client = GeminiClient(api_key)
        result = client.select_characters(
            shot_prompt=f"Shot {shot.id}: {shot.title}\nTags: {shot.tags}\n{shot.prompt}",
            available_characters=[
                {"id": cid, "description": char_manager.get_character(cid).get("description", "")}
                for cid in char_manager.list_characters()
            ]
        )

        selected = result.get("selected_characters", [])
        reasoning = result.get("reasoning", "")

        # Validate that selected IDs exist
        valid_ids = char_manager.list_characters()
        selected = [cid for cid in selected if cid in valid_ids]

        if selected:
            print(f"[CHAR SELECT] Selected: {', '.join(selected)}")
            if reasoning:
                print(f"[CHAR SELECT] Reason: {reasoning[:100]}...")
        else:
            print(f"[CHAR SELECT] No characters selected for this shot")

        return selected

    except ImportError:
        # Fallback to direct API call if api_clients not available
        print("[CHAR SELECT] api_clients module not available, using fallback")
        return char_manager.detect_character_tags(prompt_with_tags)
    except Exception as e:
        print(f"[CHAR SELECT] API error: {e}, using fallback detection")
        return char_manager.detect_character_tags(prompt_with_tags)


@dataclass
class Shot:
    """A single storyboard shot parsed from Storyboard_Prompts.txt."""
    id: str
    title: str
    prompt: str
    aspect_ratio: str = "16:9"  # Always 16:9 for now
    tags: str = ""  # Raw tags string from "Tags:" line, e.g., "[CHAR_KITTEN] [LOC_ALLEYWAY]"
    camera_direction: str = ""  # N, E, S, W - camera facing direction
    location_directions: Dict[str, str] = field(default_factory=dict)  # {loc_id: direction}


def archive_existing_storyboard(project: "ProjectConfig") -> bool:
    """Archive existing storyboard images before generating new ones.

    Moves all images from storyboard_images/ to archived_storyboards/YYYYMMDD_HHMMSS/

    Returns:
        True if images were archived, False if no images to archive
    """
    storyboard_dir = project.storyboard_images_dir

    # Check if there are any images to archive
    if not storyboard_dir.exists():
        return False

    # Get all image files (excluding iterations subfolder)
    image_files = []
    for ext in ["*.jpg", "*.jpeg", "*.png", "*.webp"]:
        image_files.extend([f for f in storyboard_dir.glob(ext) if f.is_file()])

    if not image_files:
        return False

    # Create timestamped archive folder
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_folder = project.archived_storyboards_dir / timestamp
    archive_folder.mkdir(parents=True, exist_ok=True)

    print(f"\n[ARCHIVE] Moving {len(image_files)} existing images to archive...")
    print(f"[ARCHIVE] Destination: {archive_folder.name}/")

    # Move each image to archive
    for img_path in image_files:
        dest_path = archive_folder / img_path.name
        shutil.move(str(img_path), str(dest_path))

    print(f"[ARCHIVE] ✓ Archived {len(image_files)} images")

    return True


# Parsing regex - matches multiple formats:
# Format 1: "SHOT 1.1a | Title" or "SHOT 1.1 | Title" or "SHOT 1.1a ALT | Title"
# Format 2: "## Shot 1.1" or "## Shot 1.1a" (markdown style)
# Note: The optional [A-Z]+ captures suffixes like "ALT" that may appear before the pipe
SHOT_HEADER_RE = re.compile(r"^SHOT\s+(\d+)\.(\d+[a-z]?)\s*(?:[A-Z]+\s*)?\|\s*(.+)$", re.IGNORECASE)
SHOT_HEADER_MD_RE = re.compile(r"^##\s*Shot\s+(\d+)\.(\d+[a-z]?)\s*$", re.IGNORECASE)


def parse_storyboard(path: Path) -> List[Shot]:
    """Parse Storyboard_Prompts.txt into a list of Shot objects.

    Supports two formats:
    1. "SHOT 1.1 | Title" with prompt on following lines
    2. "## Shot 1.1" (markdown) with "Prompt: ..." on following line

    NOTE: All shots use 16:9 aspect ratio. Aspect ratio parsing is ignored.
    Tags are captured from "Tags:" lines for reference image selection.
    """
    shots: List[Shot] = []
    current_id: str | None = None
    current_title: str = ""
    current_tags: str = ""  # Capture tags for reference image selection
    prompt_lines: List[str] = []
    collecting_prompt = False

    with path.open("r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")

            # Try Format 1: "SHOT 1.1 | Title"
            header_match = SHOT_HEADER_RE.match(line)
            if header_match:
                if current_id is not None:
                    prompt = " ".join(prompt_lines).strip()
                    camera_dir, loc_dirs = _extract_directional_locations(current_tags + " " + prompt)
                    shots.append(Shot(
                        id=current_id,
                        title=current_title,
                        prompt=prompt,
                        aspect_ratio="16:9",  # Always 16:9
                        tags=current_tags,
                        camera_direction=camera_dir,
                        location_directions=loc_dirs,
                    ))
                current_id = f"{header_match.group(1)}.{header_match.group(2)}"
                current_title = header_match.group(3).strip()
                current_tags = ""  # Reset tags for new shot
                prompt_lines = []
                collecting_prompt = False
                continue

            # Try Format 2: "## Shot 1.1" (markdown style)
            md_match = SHOT_HEADER_MD_RE.match(line)
            if md_match:
                if current_id is not None:
                    prompt = " ".join(prompt_lines).strip()
                    camera_dir, loc_dirs = _extract_directional_locations(current_tags + " " + prompt)
                    shots.append(Shot(
                        id=current_id,
                        title=current_title,
                        prompt=prompt,
                        aspect_ratio="16:9",  # Always 16:9
                        tags=current_tags,
                        camera_direction=camera_dir,
                        location_directions=loc_dirs,
                    ))
                current_id = f"{md_match.group(1)}.{md_match.group(2)}"
                current_title = f"Shot {current_id}"  # Use shot ID as title for markdown format
                current_tags = ""  # Reset tags for new shot
                prompt_lines = []
                collecting_prompt = False
                continue

            if current_id is None:
                continue

            stripped = line.strip()

            # Handle "Prompt: <content>" or "Director Prompt: <content>" - extract content after the prefix
            if stripped.startswith("Prompt:") or stripped.startswith("Director Prompt:"):
                collecting_prompt = True
                # Extract any content on the same line
                if stripped.startswith("Director Prompt:"):
                    prompt_content = stripped[16:].strip()  # Remove "Director Prompt:" prefix (16 chars)
                else:
                    prompt_content = stripped[7:].strip()  # Remove "Prompt:" prefix (7 chars)
                prompt_lines = [prompt_content] if prompt_content else []
                continue

            # Capture Tags line for reference image selection
            if stripped.startswith("Tags:"):
                current_tags = stripped[5:].strip()  # Remove "Tags:" prefix (5 chars)
                collecting_prompt = False
                continue

            # Skip other metadata lines - these are for reference only, not for image generation
            if stripped.startswith(("Aspect Ratio:", "Mood:", "Colors:", "Style:", "Characters:", "Framing:", "Action:", "Structured Card:", "```")):
                collecting_prompt = False
                continue

            if collecting_prompt and stripped:
                prompt_lines.append(stripped)

    if current_id is not None:
        prompt = " ".join(prompt_lines).strip()
        camera_dir, loc_dirs = _extract_directional_locations(current_tags + " " + prompt)
        shots.append(Shot(
            id=current_id,
            title=current_title,
            prompt=prompt,
            aspect_ratio="16:9",  # Always 16:9
            tags=current_tags,
            camera_direction=camera_dir,
            location_directions=loc_dirs,
        ))

    return shots


def _extract_directional_locations(text: str) -> Tuple[str, Dict[str, str]]:
    """Extract directional location tags from text.

    Parses tags like [LOC_ALLEYWAY_DIR_N], [LOC_BAZAAR_DIR_E] etc.

    Returns:
        Tuple of (camera_direction, location_directions_dict)
        - camera_direction: first direction found (n/e/s/w) or empty string
        - location_directions_dict: {location_id: direction}
    """
    dir_loc_pattern = re.compile(r'\[LOC_([A-Z_]+)_DIR_([NESW])\]', re.IGNORECASE)
    location_directions: Dict[str, str] = {}
    camera_direction = ""

    for match in dir_loc_pattern.finditer(text):
        loc_name = match.group(1).lower()
        direction = match.group(2).lower()
        location_directions[loc_name] = direction
        if not camera_direction:
            camera_direction = direction

    return camera_direction, location_directions


def slugify(text: str, max_len: int = 40) -> str:
    """Convert text to a filename-safe slug."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(text) > max_len:
        text = text[:max_len].rstrip("-")
    return text or "image"


def load_reference_images(paths: List[Path]) -> List[Dict[str, str]]:
    """Load reference images and return a list of inline_data parts."""
    images: List[Dict[str, str]] = []
    for p in paths:
        if not p.is_file():
            print(f"[WARN] Reference image not found: {p}", file=sys.stderr)
            continue
        mime_type = "image/jpeg"
        if p.suffix.lower() == ".png":
            mime_type = "image/png"
        data_b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        images.append({"inline_data": {"mime_type": mime_type, "data": data_b64}})
    return images


def build_image_request_body(prompt: str, ref_images: List[Dict[str, str]],
                              aspect_ratio: str = "16:9") -> Dict:
    """Build JSON body for Nano Banana Pro (image generation).

    Args:
        prompt: The generation prompt
        ref_images: List of inline_data dicts for reference images
        aspect_ratio: "16:9" or "9:16"
    """
    # Add prefix and suffix for character reference handling and clean output
    prefix = "Create a new image using the provided characters. Learn the tags of each character and their appearance and freely utilize them to construct this scene: [do not add text from reference image tags or labels]-"
    suffix = " --no labels, no tags, no subtitles, no dialogue, no multi-frame, no text overlays, single frame only"
    full_prompt = f"{prefix}{prompt}{suffix}"

    parts: List[Dict] = []
    parts.extend(ref_images)
    parts.append({"text": full_prompt})

    return {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {
                "aspectRatio": aspect_ratio,
                "imageSize": "2K",
            },
        },
    }


def call_gemini_image(api_key: str, body: Dict, rate_limiter=None) -> Dict:
    """Call Gemini image endpoint (Nano Banana Pro) - single attempt."""
    from datetime import datetime

    if rate_limiter:
        rate_limiter.wait_if_needed()

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3-pro-image-preview:generateContent"
    )
    data = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    req = request.Request(url, data=data, headers=headers, method="POST")
    try:
        start_time = datetime.now()
        print(f"[API] Image generation...")
        with request.urlopen(req, timeout=300) as resp:
            resp_bytes = resp.read()
        elapsed = (datetime.now() - start_time).total_seconds()
        print(f"[API] Response received in {elapsed:.1f}s")

        if rate_limiter:
            rate_limiter.record_request()

        return json.loads(resp_bytes.decode("utf-8"))

    except error.HTTPError as e:
        msg = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Gemini API HTTP error {e.code}: {msg}") from e
    except error.URLError as e:
        raise RuntimeError(f"Gemini API connection error: {e}") from e


def extract_images_from_response(resp: Dict) -> List[Tuple[str, str]]:
    """Extract (base64_data, mime_type) from a Gemini image response."""
    images: List[Tuple[str, str]] = []
    candidates = resp.get("candidates") or []
    if not candidates:
        return images
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    for p in parts:
        inline = p.get("inlineData") or p.get("inline_data")
        if inline and inline.get("data"):
            mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
            images.append((inline["data"], mime))
    return images


def save_image(data_b64: str, mime_type: str, out_path: Path) -> None:
    """Save a base64-encoded image to disk."""
    binary = base64.b64decode(data_b64)
    out_path.write_bytes(binary)


# ============================================================================
#  SEEDREAM 4.5 (Replicate) IMAGE GENERATION - 16:9 ONLY
# ============================================================================

def call_seedream_image(api_key: str, prompt: str, ref_images: List[Dict] = None,
                        width: int = 2560, height: int = 1440,
                        rate_limiter=None, aspect_ratio: str = "16:9") -> Dict:
    """Call Replicate Seedream 4.5 endpoint for image generation/editing.

    Uses direct HTTP API calls to Replicate for ByteDance Seedream 4.5.
    Supports both text-to-image and image editing with reference images.

    ALWAYS uses 16:9 aspect ratio (2560x1440) via blank template as image1.
    Uses "match_input_image" mode so output matches the 16:9 template.

    Args:
        api_key: Replicate API token
        prompt: The generation/editing prompt
        ref_images: Optional list of reference images for editing mode
                    Each dict should have 'inline_data' with 'data' (base64) and 'mime_type'
        width: Ignored - always 2560
        height: Ignored - always 1440
        rate_limiter: Optional rate limiter
        aspect_ratio: Ignored - always 16:9

    Returns:
        Response dict with generated image data (compatible with existing format)

    Note:
        Seedream 4.5 supports image editing when ref_images are provided.
        Reference images in prompt as "Figure 2", "Figure 3", etc.
        Figure 1 is ALWAYS the 16:9 blank template (2560x1440).
    """
    if rate_limiter:
        rate_limiter.wait_if_needed()

    try:
        start_time = datetime.now()

        # ALWAYS use 16:9 template as image1 to enforce 2560x1440 output
        aspect_template = get_aspect_template_inline_data("16:9")

        print(f"[API] Seedream: Using 16:9 blank template (2560x1440) as image1")

        # Build image_input list - image1 is ALWAYS the 16:9 template
        image_input = []

        # image1: 16:9 blank template (enforces 2560x1440 output)
        template_data = aspect_template["inline_data"]["data"]
        template_mime = aspect_template["inline_data"]["mime_type"]
        image_input.append(f"data:{template_mime};base64,{template_data}")

        # image2+: Reference images (if any)
        if ref_images:
            for i, img in enumerate(ref_images, start=2):
                if "inline_data" in img:
                    data = img["inline_data"].get("data", "")
                    mime = img["inline_data"].get("mime_type", "image/png")
                    data_url = f"data:{mime};base64,{data}"
                    image_input.append(data_url)

        # Build input parameters - match_input_image uses image1 (16:9 template)
        input_params = {
            "prompt": prompt,
            "size": "2K",
            "aspect_ratio": "match_input_image",  # Match image1 = 16:9 template
            "image_input": image_input
        }

        ref_count = len(ref_images) if ref_images else 0
        print(f"[API] Seedream 4.5: {ref_count} reference(s) + 16:9 template, mode=match_input_image")

        # Use direct HTTP API instead of SDK (Python 3.14 compatibility)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Prefer": "wait"  # Wait for result synchronously
        }

        # Create prediction
        create_url = "https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions"
        body = json.dumps({"input": input_params}).encode("utf-8")

        req = request.Request(create_url, data=body, headers=headers, method="POST")
        with request.urlopen(req, timeout=300) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        # Check if we need to poll for completion
        status = result.get("status", "")
        if status in ("starting", "processing"):
            # Poll for completion
            poll_url = result.get("urls", {}).get("get", f"https://api.replicate.com/v1/predictions/{result['id']}")
            poll_headers = {"Authorization": f"Bearer {api_key}"}

            max_polls = 120  # 2 minutes max
            for _ in range(max_polls):
                time.sleep(1)
                poll_req = request.Request(poll_url, headers=poll_headers, method="GET")
                with request.urlopen(poll_req, timeout=30) as poll_resp:
                    result = json.loads(poll_resp.read().decode("utf-8"))

                status = result.get("status", "")
                if status == "succeeded":
                    break
                elif status == "failed":
                    error = result.get("error", "Unknown error")
                    raise RuntimeError(f"Replicate prediction failed: {error}")
                elif status == "canceled":
                    raise RuntimeError("Replicate prediction was canceled")

        # Get output URLs
        output = result.get("output", [])

        elapsed = (datetime.now() - start_time).total_seconds()
        print(f"[API] Seedream 4.5 response received in {elapsed:.1f}s")

        if rate_limiter:
            rate_limiter.record_request()

        # Convert Replicate output to dict format compatible with existing code
        # Replicate returns a list of image URLs or FileOutput objects
        result = {"data": []}

        if output:
            # Handle different output formats from Replicate
            if isinstance(output, list):
                for item in output:
                    if hasattr(item, 'url'):
                        result["data"].append({"url": item.url})
                    elif isinstance(item, str):
                        result["data"].append({"url": item})
            elif hasattr(output, 'url'):
                result["data"].append({"url": output.url})
            elif isinstance(output, str):
                result["data"].append({"url": output})

        return result

    except Exception as e:
        raise RuntimeError(f"Replicate API error: {e}") from e


def extract_images_from_seedream_response(resp: Dict) -> List[Tuple[str, str]]:
    """Extract (base64_data, mime_type) from a Seedream response.

    Replicate returns image URLs that need to be downloaded.
    """
    images: List[Tuple[str, str]] = []
    data_list = resp.get("data") or []

    for item in data_list:
        # b64_json format (if available)
        b64_data = item.get("b64_json")
        if b64_data:
            images.append((b64_data, "image/png"))
        # url format - download and convert to base64
        elif item.get("url"):
            try:
                img_url = item["url"]
                req = request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
                with request.urlopen(req, timeout=120) as img_resp:
                    img_data = img_resp.read()
                    b64_data = base64.b64encode(img_data).decode("ascii")
                    # Determine mime type from URL or content-type
                    content_type = img_resp.headers.get("Content-Type", "image/png")
                    if "jpeg" in content_type or "jpg" in content_type:
                        mime = "image/jpeg"
                    elif "webp" in content_type:
                        mime = "image/webp"
                    else:
                        mime = "image/png"
                    images.append((b64_data, mime))
            except Exception as e:
                print(f"[WARN] Failed to download Seedream image: {e}")

    return images


def build_seedream_request_body(prompt: str, ref_images: List[Dict] = None,
                                 aspect_ratio: str = "16:9") -> Dict:
    """Build request body for Seedream 4.5 - ALWAYS 16:9 (2560x1440).

    Args:
        prompt: The generation prompt
        ref_images: List of reference images (for editing mode)
        aspect_ratio: Ignored - always 16:9

    Returns:
        Dict with prompt, width=2560, height=1440, ref_images
    """
    # Always 16:9 at 2K resolution
    return {
        "prompt": prompt,
        "width": 2560,
        "height": 1440,
        "ref_images": ref_images
    }


# ============================================================================
#  UNIFIED GENERATOR INTERFACE
# ============================================================================

class ImageGenerator:
    """Unified interface for image generation with multiple backends.

    Supported generators:
    - "nano_banana" / "gemini": Google Gemini 3 Pro Image Preview
    - "seedream" / "seedream45": ByteDance Seedream 4.5 via Replicate
    """

    GENERATORS = {
        "nano_banana": "gemini",
        "gemini": "gemini",
        "seedream": "seedream",
        "seedream4": "seedream",
        "seedream_4": "seedream",
        "seedream45": "seedream",
        "seedream_45": "seedream",
        "seedream4.5": "seedream",
    }

    def __init__(self, generator_type: str = "nano_banana",
                 gemini_api_key: str = None,
                 replicate_api_key: str = None):
        """Initialize the image generator.

        Args:
            generator_type: "nano_banana"/"gemini" or "seedream"/"seedream45"
            gemini_api_key: API key for Gemini (required for nano_banana)
            replicate_api_key: API key for Replicate (required for seedream)
        """
        self.generator_type = self.GENERATORS.get(generator_type.lower(), "gemini")
        self.gemini_api_key = gemini_api_key
        self.replicate_api_key = replicate_api_key or os.getenv("REPLICATE_API_TOKEN")

        # Validate API keys
        if self.generator_type == "gemini" and not gemini_api_key:
            raise ValueError("Gemini API key required for nano_banana generator")
        if self.generator_type == "seedream" and not self.replicate_api_key:
            raise ValueError("Replicate API key required for Seedream generator. "
                           "Set REPLICATE_API_TOKEN environment variable.")

    def generate(self, prompt: str, ref_images: List[Dict] = None,
                 aspect_ratio: str = "16:9", rate_limiter=None) -> List[Tuple[str, str]]:
        """Generate an image using the configured backend.

        Args:
            prompt: The generation prompt
            ref_images: List of reference images (inline_data format)
            aspect_ratio: "16:9" or "9:16"
            rate_limiter: Optional rate limiter

        Returns:
            List of (base64_data, mime_type) tuples
        """
        if self.generator_type == "gemini":
            return self._generate_gemini(prompt, ref_images, aspect_ratio, rate_limiter)
        elif self.generator_type == "seedream":
            return self._generate_seedream(prompt, ref_images, aspect_ratio, rate_limiter)
        else:
            raise ValueError(f"Unknown generator type: {self.generator_type}")

    def _generate_gemini(self, prompt: str, ref_images: List[Dict],
                         aspect_ratio: str, rate_limiter) -> List[Tuple[str, str]]:
        """Generate using Gemini (Nano Banana Pro).

        Delegates to the centralized nano_banana module.
        """
        from nano_banana import NanoBananaClient

        client = NanoBananaClient(api_key=self.gemini_api_key, timeout=300)
        response = client.generate(prompt, ref_images or [], aspect_ratio, rate_limiter, add_prefix=True)

        # Return as base64 strings (matching original interface)
        return response.get_base64_images()

    def _generate_seedream(self, prompt: str, ref_images: List[Dict],
                           aspect_ratio: str, rate_limiter) -> List[Tuple[str, str]]:
        """Generate using Seedream 4.5 via Replicate."""
        body = build_seedream_request_body(prompt, ref_images, aspect_ratio)
        resp = call_seedream_image(
            self.replicate_api_key,
            body["prompt"],
            ref_images,
            body["width"],
            body["height"],
            rate_limiter=rate_limiter,
            aspect_ratio=aspect_ratio  # Pass aspect ratio for template enforcement
        )
        return extract_images_from_seedream_response(resp)

    @property
    def name(self) -> str:
        """Get human-readable name of the generator."""
        if self.generator_type == "gemini":
            return "Nano Banana Pro (Gemini)"
        elif self.generator_type == "seedream":
            return "Seedream 4.5 (Replicate)"
        return self.generator_type


def generate_shot(shot: Shot, project: "ProjectConfig", char_manager: "CharacterManager" = None,
                  api_key: str = None, rate_limiter=None,
                  use_character_selection: bool = True,
                  generator: str = "seedream",
                  replicate_api_key: str = None,
                  cancel_event=None,
                  sequence_lead_image: Path = None) -> List[Path]:
    """Generate images for a single shot.

    Args:
        shot: The shot to generate
        project: Project configuration
        char_manager: Character manager for reference images
        api_key: Gemini API key (for nano_banana generator)
        rate_limiter: Optional rate limiter
        use_character_selection: If True, use Gemini Flash to select characters.
                                 If False, use keyword detection (legacy behavior).
        generator: Image generator to use - "seedream"/"seedream45" (default) or "nano_banana"/"gemini"
        replicate_api_key: Replicate API key (for seedream generator)
        cancel_event: Optional threading.Event for cancellation. If set, generation will be aborted.
        sequence_lead_image: Optional path to the first shot's image in this sequence.
                            Used as a reference to maintain visual consistency within the sequence.

    Returns list of saved file paths, or empty list if cancelled.
    """
    log = get_logger()
    gen_start = datetime.now()

    # Helper to check cancellation - supports both threading.Event and CancellationToken
    def is_cancelled():
        if cancel_event is None:
            return False
        # threading.Event uses is_set()
        if hasattr(cancel_event, 'is_set'):
            return cancel_event.is_set()
        # CancellationToken uses is_cancelled property
        if hasattr(cancel_event, 'is_cancelled'):
            return cancel_event.is_cancelled
        return False

    prompt = shot.prompt.strip()
    if not prompt:
        log._print(f"[WARN] Skipping SHOT {shot.id} with empty prompt.")
        return []

    # Check for cancellation before starting
    if is_cancelled():
        log._print(f"[CANCELLED] Skipping SHOT {shot.id} - cancelled before start")
        return []

    api_key = api_key or project.get_api_key()
    aspect_ratio = shot.aspect_ratio or "16:9"

    # Start shot logging
    log.start_shot(shot.id, shot.title, aspect_ratio)

    # Use character manager if available
    selected_chars = []
    if char_manager and char_manager.has_characters():
        log.step("Character Selection")

        # Combine tags with prompt for character detection
        # Tags from "Tags:" line contain [CHAR_X] [LOC_Y] markers for reference image selection
        prompt_with_tags = f"{shot.tags} {prompt}" if shot.tags else prompt

        if use_character_selection:
            # Step 1: Use Gemini Flash to select which characters appear in this shot
            # Use prompt_with_tags so tags are detected for reference image selection
            detected = char_manager.detect_character_tags(prompt_with_tags)
            log._print(f"  Detected in prompt: {detected if detected else '(none)'}")

            selected_chars = select_characters_for_shot(shot, char_manager, api_key)
            log._print(f"  AI selected: {selected_chars if selected_chars else '(none)'}")

            # Step 2: Process prompt with only the selected characters
            # Use prompt_with_tags so tagged locations/props are included
            # Only include character references - no style moodboard for cleaner generation
            enhanced_prompt, ref_images = char_manager.process_prompt_with_selection(
                prompt_with_tags,
                selected_chars,
                include_moodboard=False,  # Only character sheets, no style moodboard
                aspect_ratio=aspect_ratio
            )
        else:
            # Legacy behavior: use keyword detection
            detected = char_manager.detect_character_tags(prompt_with_tags)
            log._print(f"  Keyword detection: {detected if detected else '(none)'}")
            selected_chars = detected

            enhanced_prompt, ref_images = char_manager.process_prompt(
                prompt_with_tags,
                include_all_refs=True,
                aspect_ratio=aspect_ratio
            )

        # Step 3: Add directional location references if available
        if shot.location_directions:
            log.step("Directional Location References")
            for loc_id, direction in shot.location_directions.items():
                log._print(f"  Location: {loc_id} facing {direction.upper()}")
                # Try to load directional reference using character manager
                dir_ref = char_manager.get_location_reference_for_tag(
                    f"LOC_{loc_id.upper()}_DIR_{direction.upper()}",
                    aspect_ratio=aspect_ratio
                )
                if dir_ref:
                    ref_images.append(dir_ref)
                    log._print(f"    ✓ Loaded directional reference ({direction.upper()} view)")
                else:
                    log._print(f"    ✗ No directional reference found")
    else:
        enhanced_prompt = prompt
        ref_images = []

    # Add sequence lead image as first reference for visual consistency within sequence
    if sequence_lead_image and sequence_lead_image.exists():
        log.step("Sequence Lead Reference")
        log._print(f"  Using sequence lead: {sequence_lead_image.name}")
        try:
            # Encode the sequence lead image
            with open(sequence_lead_image, "rb") as f:
                img_data = base64.b64encode(f.read()).decode("utf-8")

            # Determine mime type
            suffix = sequence_lead_image.suffix.lower()
            mime_type = "image/jpeg" if suffix in [".jpg", ".jpeg"] else "image/png"

            lead_ref = {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": img_data
                }
            }
            # Insert at the beginning so it's the primary visual reference
            ref_images.insert(0, lead_ref)
            log._print(f"    ✓ Sequence lead image added as primary reference")
        except Exception as e:
            log._print(f"    ✗ Failed to load sequence lead: {e}")

    # Log reference images
    log.step("Reference Images")
    log._print(f"  Total references: {len(ref_images)}")
    log._print(f"  Target aspect ratio: {aspect_ratio}")
    for i, ref in enumerate(ref_images, 1):
        if "inline_data" in ref:
            data_len = len(ref["inline_data"].get("data", ""))
            size_kb = data_len * 3 / 4 / 1024  # base64 to bytes
            mime = ref["inline_data"].get("mime_type", "unknown")
            log._print(f"    [{i}] {mime} ({size_kb:.1f} KB)")

    # Log the enhanced prompt
    log.step("Enhanced Prompt")
    log.log_prompt_full(enhanced_prompt)
    word_count = len(enhanced_prompt.split())
    char_count = len(enhanced_prompt)
    log.log_prompt_stats(char_count, word_count)

    # Append style suffix from WORLD_BIBLE for visual consistency
    log.step("Style Suffix")
    style_suffix = load_style_suffix(project)
    if style_suffix:
        enhanced_prompt = append_style_suffix(enhanced_prompt, style_suffix)
        log._print(f"  Style: {style_suffix}")
        log._print(f"  ✓ Style suffix appended to prompt")
    else:
        log._print(f"  ✗ No style suffix found in WORLD_BIBLE")
        log._print(f"    Tip: Add 'visual_style.style_suffix' to WORLD_BIBLE.json")

    # Create the appropriate generator
    log.step("Image Generation")
    try:
        img_generator = ImageGenerator(
            generator_type=generator,
            gemini_api_key=api_key,
            replicate_api_key=replicate_api_key
        )
        log._print(f"  Generator: {img_generator.name}")

        # Add Seedream-specific prefix for reference image guidance and suffix for clean output
        if generator in ["seedream", "seedream45", "seedream4", "seedream_4", "seedream_45", "seedream4.5"]:
            seedream_suffix = " --no labels, no tags, no subtitles, no dialogue, no multi-frame, no text overlays, single frame only"
            if ref_images:
                seedream_prefix = "Use these reference images and tags to create a new image, keep reference characters true to their design and identity. "
                enhanced_prompt = seedream_prefix + enhanced_prompt + seedream_suffix
                log._print(f"  Added Seedream reference prefix + suffix")
            else:
                enhanced_prompt = enhanced_prompt + seedream_suffix
                log._print(f"  Added Seedream suffix")
    except ValueError as e:
        log._print(f"  [ERROR] Generator init failed: {e}")
        log._print(f"  Falling back to Gemini...")
        img_generator = ImageGenerator(
            generator_type="gemini",
            gemini_api_key=api_key
        )

    # Log API request details
    log.log_api_request(
        img_generator.name,
        aspect_ratio,
        len(ref_images),
        has_aspect_template=(generator in ["seedream", "seedream45"])
    )

    # Check for cancellation before making the API call (most expensive operation)
    if is_cancelled():
        log._print(f"[CANCELLED] Aborting SHOT {shot.id} before API call")
        log.end_shot(success=False)
        return []

    # Generate images using the unified interface
    api_start = datetime.now()
    images = img_generator.generate(
        enhanced_prompt,
        ref_images,
        aspect_ratio=aspect_ratio,
        rate_limiter=rate_limiter
    )
    api_duration = (datetime.now() - api_start).total_seconds()

    # Check for cancellation after API call (before saving)
    if is_cancelled():
        log._print(f"[CANCELLED] Aborting SHOT {shot.id} after API call (not saving)")
        log.end_shot(success=False)
        return []

    if not images:
        log.log_api_response(False, api_duration, error="No image data returned")
        log.end_shot(success=False)
        return []

    log.log_api_response(True, api_duration)

    # Save output
    log.step("Saving Output")
    project.storyboard_images_dir.mkdir(parents=True, exist_ok=True)

    filename_base = f"shot_{shot.id.replace('.', '_')}_{slugify(shot.title)}"
    written: List[Path] = []

    for idx, (data_b64, mime) in enumerate(images, start=1):
        ext = ".jpg" if "jpeg" in mime.lower() else ".png"
        out_path = project.storyboard_images_dir / f"{filename_base}_{idx}{ext}"
        save_image(data_b64, mime, out_path)

        size_kb = len(data_b64) * 3 / 4 / 1024
        log.log_save(str(out_path), size_kb)
        written.append(out_path)

    total_duration = (datetime.now() - gen_start).total_seconds()
    log.end_shot(success=True, output_path=str(written[0]) if written else None)

    return written


if __name__ == "__main__":
    from project_config import ProjectConfig
    
    config = ProjectConfig.from_args()
    
    if not config.storyboard_prompts_path.exists():
        print(f"No storyboard found at {config.storyboard_prompts_path}")
        sys.exit(1)
    
    shots = parse_storyboard(config.storyboard_prompts_path)
    print(f"Parsed {len(shots)} shots from storyboard")
    
    for shot in shots[:5]:
        print(f"  SHOT {shot.id}: {shot.title}")

