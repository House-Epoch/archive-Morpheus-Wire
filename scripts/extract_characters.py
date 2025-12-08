#!/usr/bin/env python3
"""Extract Characters - Scan prompts for tags and create reference folders.

This script:
1. Scans Storyboard_Prompts.txt for all [TAG] markers
2. Categorizes tags as characters vs environments/locations based on prefixes
3. Creates a folder per unique tag in the appropriate directory
4. For empty folders, generates reference sheets using Nano Banana:
   - Characters: 16:9 character sheet with head/body rotations
   - Environments: 16:9 mosaic showing environment from multiple angles
5. Labels reference sheets using the character labeler

Tag Classification:
- LOC_*, ENV_*, LOCATION_*, ENVIRONMENT_* -> environment folder
- All other tags -> characters folder

Usage:
    python extract_characters.py <project_name> [--generate-sheets]
    python extract_characters.py Genscape_Journey_of_Creator_and_IP --generate-sheets
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib import request

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from tag_system import TagParser

# Use canonical TagParser for tag extraction
_tag_parser = TagParser()

# Prefixes that indicate environment/location (not character)
ENVIRONMENT_PREFIXES = ('LOC_', 'ENV_', 'LOCATION_', 'ENVIRONMENT_')

# System/style tags to ignore (not characters or locations)
SYSTEM_TAGS = {
    'STYLE_MOOD_REFERENCE', 'STYLE_REF', 'STYLE',
    'BRAND_LOGO', 'BRAND_LOGO_VAR', 'BRAND_PRODUCT',
    'PROP_', 'PROPS_'
}


def update_world_bible_from_image_analysis(
    project: "ProjectConfig",
    tag: str,
    description: Dict,
    has_reference_image: bool = False
) -> bool:
    """Update WORLD_BIBLE.json with visual description from Gemini image analysis.

    When a reference image is provided, this ensures the world bible character/location
    entry is updated with the accurate visual description derived from the actual image.

    Args:
        project: ProjectConfig instance
        tag: The character/location tag (e.g., "MEI", "LOC_PAVILION")
        description: Dict with name, visual_description, description, etc. from Gemini
        has_reference_image: Whether this description was derived from a reference image

    Returns:
        True if world bible was updated, False otherwise
    """
    world_bible_path = project.script_dir / "WORLD_BIBLE.json"
    if not world_bible_path.exists():
        return False

    try:
        world_bible = json.loads(world_bible_path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, FileNotFoundError):
        return False

    updated = False
    tag_upper = tag.upper()

    # Determine if this is a character or location
    is_location = is_environment_tag(tag_upper)

    if is_location:
        # Update locations array
        locations = world_bible.get("locations", [])
        # Try to find matching location by ID
        loc_id_variants = [
            f"LOC_{tag_upper}",
            tag_upper,
            tag_upper.replace("LOC_", ""),
        ]

        for i, loc in enumerate(locations):
            # Skip if loc is not a dict (might be a string in some WORLD_BIBLE formats)
            if not isinstance(loc, dict):
                continue
            loc_id = loc.get("id", "").upper()
            if loc_id in loc_id_variants or any(v in loc_id for v in loc_id_variants):
                # Update the location with image-derived description
                if has_reference_image:
                    # Prioritize image analysis - update description with visual details
                    loc["visual_description"] = description.get("visual_description", "")
                    loc["image_style"] = description.get("image_style", "")
                    # Mark that this was updated from reference image
                    loc["_reference_image_analyzed"] = True
                    loc["_last_image_analysis"] = datetime.now().isoformat()
                    print(f"      ✓ Updated WORLD_BIBLE location [{loc_id}] from reference image")
                else:
                    # Only update if no existing description or not from image
                    if not loc.get("_reference_image_analyzed"):
                        if description.get("visual_description"):
                            loc["visual_description"] = description.get("visual_description", "")
                world_bible["locations"][i] = loc
                updated = True
                break
    else:
        # Update characters array
        characters = world_bible.get("characters", [])
        # Try to find matching character by ID
        char_id_variants = [
            f"CHAR_{tag_upper}",
            tag_upper,
            tag_upper.replace("CHAR_", ""),
        ]

        for i, char in enumerate(characters):
            # Skip if char is not a dict (might be a string in some WORLD_BIBLE formats)
            if not isinstance(char, dict):
                continue
            char_id = char.get("id", "").upper()
            char_name = char.get("name", "").upper().replace(" ", "_")

            if char_id in char_id_variants or char_name in char_id_variants or \
               any(v in char_id for v in char_id_variants):
                # Update the character with image-derived description
                if has_reference_image:
                    # Prioritize image analysis - this is the ground truth for visual appearance
                    visual_desc = description.get("visual_description", "")
                    if visual_desc:
                        # Merge visual description into character description
                        existing_desc = char.get("description", "")
                        # If existing description has narrative info, preserve it but update visual
                        char["visual_description"] = visual_desc
                        char["image_style"] = description.get("image_style", "")
                        # Mark that this was updated from reference image
                        char["_reference_image_analyzed"] = True
                        char["_last_image_analysis"] = datetime.now().isoformat()
                        print(f"      ✓ Updated WORLD_BIBLE character [{char_id}] from reference image")
                else:
                    # Only update if no existing visual description or not from image
                    if not char.get("_reference_image_analyzed"):
                        if description.get("visual_description"):
                            char["visual_description"] = description.get("visual_description", "")
                world_bible["characters"][i] = char
                updated = True
                break

    if updated:
        # Save updated world bible
        world_bible["_last_updated"] = datetime.now().isoformat()
        world_bible_path.write_text(json.dumps(world_bible, indent=2, ensure_ascii=False), encoding='utf-8')

    return updated


def is_environment_tag(tag: str) -> bool:
    """Check if a tag represents an environment/location."""
    return any(tag.startswith(prefix) for prefix in ENVIRONMENT_PREFIXES)


def is_system_tag(tag: str) -> bool:
    """Check if a tag is a system/style tag to ignore."""
    for sys_tag in SYSTEM_TAGS:
        if tag == sys_tag or tag.startswith(sys_tag):
            return True
    return False


def extract_tags_from_prompts(prompts_path: Path) -> Dict[str, List[str]]:
    """Extract all unique tags from storyboard prompts file.
    
    Returns dict mapping tag -> list of shot IDs where it appears.
    """
    if not prompts_path.exists():
        print(f"[ERROR] Prompts file not found: {prompts_path}")
        return {}
    
    content = prompts_path.read_text(encoding='utf-8')
    
    # Track tags and their shot appearances
    tag_shots: Dict[str, List[str]] = defaultdict(list)
    
    # Parse shot by shot
    current_shot = None
    for line in content.split('\n'):
        # Detect shot headers like "SHOT 1.1 | THE FINAL STROKE"
        shot_match = re.match(r'SHOT\s+(\d+\.\d+)', line)
        if shot_match:
            current_shot = shot_match.group(1)
            continue

        # Extract tags from this line using canonical TagParser
        tags = _tag_parser.extract_tags(line)
        for tag in tags:
            if current_shot and current_shot not in tag_shots[tag.name]:
                tag_shots[tag.name].append(current_shot)

    return dict(tag_shots)


def categorize_tags(tags: Dict[str, List[str]]) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    """Categorize tags into characters and environments.
    
    Returns (characters, environments) dicts.
    """
    characters = {}
    environments = {}
    
    for tag, shots in tags.items():
        if is_system_tag(tag):
            continue  # Skip system tags
        
        if is_environment_tag(tag):
            environments[tag] = shots
        else:
            characters[tag] = shots
    
    return characters, environments


def create_reference_folders(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]]
) -> Tuple[List[Path], List[Path]]:
    """Create folders for each tag in the appropriate directory.
    
    Returns (created_char_folders, created_env_folders).
    """
    created_chars = []
    created_envs = []
    
    # Create character folders
    for tag in characters:
        folder_name = tag.lower()
        folder_path = project.characters_dir / folder_name
        
        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            created_chars.append(folder_path)
            print(f"  [NEW] Created character folder: {folder_name}/")
        else:
            print(f"  [EXISTS] Character folder: {folder_name}/")
    
    # Create environment folders
    for tag in environments:
        # Remove prefix for folder name
        folder_name = tag.lower()
        for prefix in ENVIRONMENT_PREFIXES:
            if folder_name.startswith(prefix.lower()):
                folder_name = folder_name[len(prefix):]
                break
        
        folder_path = project.environment_dir / folder_name
        
        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            created_envs.append(folder_path)
            print(f"  [NEW] Created environment folder: {folder_name}/")
        else:
            print(f"  [EXISTS] Environment folder: {folder_name}/")
    
    return created_chars, created_envs





def encode_image_to_base64(image_path: Path) -> Tuple[str, str]:
    """Encode image to base64 and return (data, mime_type)."""
    ext = image_path.suffix.lower()
    mime_map = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}
    mime_type = mime_map.get(ext, 'image/jpeg')

    with open(image_path, 'rb') as f:
        data = base64.b64encode(f.read()).decode('utf-8')
    return data, mime_type


def extract_tag_context_from_prompts(prompts_path: Path, tag: str) -> str:
    """Extract all context about a tag from prompts file.

    Returns raw text snippets mentioning this tag for Gemini to analyze.
    """
    if not prompts_path.exists():
        return ""

    content = prompts_path.read_text(encoding='utf-8')
    tag_pattern = f"\\[{tag}\\]"

    # Find all lines containing this tag
    mentions = []
    for line in content.split('\n'):
        if re.search(tag_pattern, line):
            mentions.append(line.strip())

    return "\n".join(mentions[:10])  # Max 10 mentions


def find_existing_media_in_folder(folder_path: Path) -> List[Path]:
    """Find existing image files in a folder (user-provided references).

    Excludes generated files like *_labeled.* and *_reference_sheet.*
    """
    if not folder_path.exists():
        return []

    media_files = []
    for ext in ['*.jpg', '*.jpeg', '*.png', '*.webp']:
        for img in folder_path.glob(ext):
            # Skip generated files
            if '_labeled' in img.stem or '_reference_sheet' in img.stem:
                continue
            media_files.append(img)

    return sorted(media_files)[:4]  # Max 4 images


def scan_folders_for_existing_media(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]]
) -> Dict[str, List[Path]]:
    """Scan all tag folders for existing user-provided media.

    Returns dict mapping tag -> list of image paths.
    """
    media_map = {}

    # Scan character folders
    for tag in characters.keys():
        folder_name = tag.lower()
        folder_path = project.characters_dir / folder_name
        media = find_existing_media_in_folder(folder_path)
        if media:
            media_map[tag] = media
            print(f"    [{tag}] Found {len(media)} reference image(s)")

    # Scan environment folders
    for tag in environments.keys():
        folder_name = tag.lower()
        for prefix in ENVIRONMENT_PREFIXES:
            if folder_name.startswith(prefix.lower()):
                folder_name = folder_name[len(prefix):]
                break
        folder_path = project.environment_dir / folder_name
        media = find_existing_media_in_folder(folder_path)
        if media:
            media_map[tag] = media
            print(f"    [{tag}] Found {len(media)} reference image(s)")

    return media_map


def generate_single_tag_description_with_gemini(
    tag: str,
    tag_type: str,
    context: str,
    style_section: str,
    input_images: List[Path],
    api_key: str,
    story_content: str = "",
    beat_content: str = ""
) -> Optional[Dict]:
    """Generate description for a single tag, optionally with reference images.

    Args:
        story_content: Full story document for character/environment context
        beat_content: Beat document for additional narrative context

    Returns dict with name, description, visual_description, style_notes, image_style.
    """
    # Build parts array
    parts: List[Dict] = []

    # Add input images if available
    has_images = bool(input_images)
    if input_images:
        for img_path in input_images:
            data, mime_type = encode_image_to_base64(img_path)
            parts.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": data
                }
            })

    if has_images:
        image_instruction = f"""REFERENCE IMAGES PROVIDED:
You have been given {len(input_images)} reference image(s) showing this {tag_type}.
Analyze these images carefully and describe EXACTLY what you see.
Your visual_description must match the reference images precisely."""
    else:
        image_instruction = """NO REFERENCE IMAGES:
Create a detailed visual description based on the story and script context below."""

    # Build story context section
    story_context = ""
    if story_content:
        story_context = f"""
STORY DOCUMENT (use for character backgrounds, relationships, and visual details):
{story_content[:8000]}
{"[...truncated...]" if len(story_content) > 8000 else ""}
"""

    if beat_content:
        story_context += f"""
BEAT DOCUMENT (narrative structure and character moments):
{beat_content[:4000]}
{"[...truncated...]" if len(beat_content) > 4000 else ""}
"""

    prompt = f"""Analyze and create a detailed visual description for [{tag}] ({tag_type}).

{image_instruction}

STYLE CONTEXT:
{style_section}
{story_context}
SCRIPT MENTIONS OF [{tag}]:
{context}

Provide a JSON object with:
1. "name": Human-readable name (e.g., "Mei Lin", "The Pavilion")
2. "full_name": Full descriptive name (e.g., "Mei Lin - The Captive Courtesan")
3. "description": Brief role/purpose (1-2 sentences)
4. "visual_description": DETAILED visual description (3-5 sentences). {"Describe EXACTLY what you see in the reference images." if has_images else "Be specific about physical features, clothing, colors, textures. Use details from the story document."}
5. "style_notes": Specific lighting/framing notes from the script
6. "image_style": The visual medium - one of: "photorealistic live-action cinematography", "3D rendered animation", "2D hand-drawn animation", "digital illustration", "stylized CGI"
7. "type": "{tag_type}"

Return ONLY valid JSON:
{{
  "name": "...",
  "full_name": "...",
  "description": "...",
  "visual_description": "...",
  "style_notes": "...",
  "image_style": "...",
  "type": "{tag_type}"
}}"""

    parts.append({"text": prompt})

    # Call Gemini API
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 2048,
        },
    }

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

    try:
        data_bytes = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data_bytes, headers=headers, method="POST")

        with request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        # Extract text response
        text = result.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")

        # Parse JSON from response
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]

        return json.loads(text.strip())

    except Exception as e:
        print(f"      [ERROR] Failed: {e}")
        return None


def generate_tag_descriptions_with_gemini(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]],
    existing_media: Dict[str, List[Path]] = None
) -> Dict[str, Dict]:
    """Use Gemini to analyze prompts (and reference images) to generate descriptions.

    Args:
        existing_media: Dict mapping tag -> list of image paths for user-provided references

    Returns dict mapping tag -> {name, description, visual_description, style_notes, image_style}
    """
    api_key = project.get_api_key()
    if not api_key:
        print("  [ERROR] No API key available")
        return {}

    prompts_path = project.storyboard_prompts_path
    if not prompts_path.exists():
        print("  [ERROR] Prompts file not found")
        return {}

    if existing_media is None:
        existing_media = {}

    # Read the full prompts file for context
    full_prompts = prompts_path.read_text(encoding='utf-8')

    # Read story document if available (for richer character/environment context)
    story_content = ""
    if hasattr(project, 'story_document_path') and project.story_document_path.exists():
        story_content = project.story_document_path.read_text(encoding='utf-8')
        print(f"  ✓ Loaded story document: {project.story_document_path.name}")

    # Read beat document if available (additional narrative context)
    beat_content = ""
    if hasattr(project, 'beat_document_path') and project.beat_document_path.exists():
        beat_content = project.beat_document_path.read_text(encoding='utf-8')
        print(f"  ✓ Loaded beat document: {project.beat_document_path.name}")

    # Extract style reference section if present
    style_section = ""
    if "Style Reference:" in full_prompts:
        style_start = full_prompts.find("Style Reference:")
        style_end = full_prompts.find("SHOT", style_start)
        if style_end > style_start:
            style_section = full_prompts[style_start:style_end].strip()

    # Build list of all tags with their context
    all_tags = {}

    for tag in characters.keys():
        context = extract_tag_context_from_prompts(prompts_path, tag)
        all_tags[tag] = {"type": "character", "context": context}

    for tag in environments.keys():
        context = extract_tag_context_from_prompts(prompts_path, tag)
        all_tags[tag] = {"type": "environment", "context": context}

    if not all_tags:
        return {}

    # Process each tag individually (to handle images per-tag)
    descriptions = {}
    total = len(all_tags)

    for i, (tag, info) in enumerate(all_tags.items(), 1):
        images = existing_media.get(tag, [])
        has_ref = "with reference" if images else "from script"
        print(f"    [{i}/{total}] {tag} ({has_ref})...")

        desc = generate_single_tag_description_with_gemini(
            tag=tag,
            tag_type=info["type"],
            context=info["context"],
            style_section=style_section,
            input_images=images,
            api_key=api_key,
            story_content=story_content,
            beat_content=beat_content
        )

        if desc:
            descriptions[tag] = desc
            print(f"      ✓ {desc.get('name', tag)}")

            # Update WORLD_BIBLE.json with image-derived visual description
            # This ensures character consistency between world bible and character config
            has_reference_image = bool(images)
            if update_world_bible_from_image_analysis(project, tag, desc, has_reference_image):
                if has_reference_image:
                    print(f"      ✓ Synced visual description to WORLD_BIBLE.json")
        else:
            print(f"      ✗ Failed to generate description")

    return descriptions


def save_tag_descriptions_to_config(
    project: ProjectConfig,
    descriptions: Dict[str, Dict]
) -> None:
    """Save generated tag descriptions to character_config.json."""
    config_path = project.character_config_path

    # Default config structure
    default_config = {
        "_comment": "AUTO-GENERATED - Run character_labeler.py to regenerate.",
        "characters": {},
        "tag_aliases": {},
        "label_settings": {
            "font_size": 24,
            "padding": 10,
            "position": "top_right",
            "opacity": 0.85
        }
    }

    # Load existing config (handle empty or invalid files)
    config = default_config
    if config_path.exists():
        try:
            content = config_path.read_text(encoding='utf-8').strip()
            if content:  # Only parse if not empty
                config = json.loads(content)
                # Ensure required keys exist
                if "characters" not in config:
                    config["characters"] = {}
                if "tag_aliases" not in config:
                    config["tag_aliases"] = {}
                if "label_settings" not in config:
                    config["label_settings"] = default_config["label_settings"]
        except json.JSONDecodeError:
            print(f"  ⚠ Invalid JSON in {config_path.name}, creating fresh config")
            config = default_config

    # Update characters with descriptions
    for tag, desc in descriptions.items():
        tag_lower = tag.lower()
        # Remove prefixes for folder name
        folder_name = tag_lower
        for prefix in ENVIRONMENT_PREFIXES:
            if folder_name.startswith(prefix.lower()):
                folder_name = folder_name[len(prefix):]
                break

        if folder_name not in config["characters"]:
            config["characters"][folder_name] = {}

        # Update with Gemini-generated fields
        config["characters"][folder_name].update({
            "name": desc.get("name", tag.replace("_", " ").title()),
            "full_name": desc.get("full_name", ""),
            "tags": [tag],
            "description": desc.get("description", ""),
            "visual_description": desc.get("visual_description", ""),
            "style_notes": desc.get("style_notes", ""),
            "image_style": desc.get("image_style", "photorealistic live-action cinematography"),
            "type": desc.get("type", "character"),
        })

        # Add tag alias
        config["tag_aliases"][tag] = folder_name

    # Save updated config
    config["_last_updated"] = __import__('datetime').datetime.now().isoformat()
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2)

    print(f"  ✓ Saved descriptions to {config_path.name}")


def generate_character_sheet_nano_banana(
    char_name: str,
    input_images: List[Path],
    output_path: Path,
    api_key: str,
    char_config: Dict = None
) -> bool:
    """Generate a 16:9 character reference sheet using Nano Banana.

    Creates a professional character sheet with head rotations and full body views.
    Uses visual_description from char_config for text-based generation.
    """
    # Build parts array for Gemini API
    parts: List[Dict] = []
    has_images = bool(input_images)

    # Add input reference images if available
    if input_images:
        for img_path in input_images[:4]:  # Max 4 input images
            data, mime_type = encode_image_to_base64(img_path)
            parts.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": data
                }
            })
            print(f"      + Input: {img_path.name}")

    char_tag = char_name.upper().replace(' ', '_')

    # Get display name and descriptions from config
    if char_config:
        display_name = char_config.get("name", char_name.replace('_', ' ').title())
        visual_desc = char_config.get("visual_description", "")
        style_notes = char_config.get("style_notes", "")
        image_style = char_config.get("image_style", "photorealistic live-action cinematography")
    else:
        display_name = char_name.replace('_', ' ').title()
        visual_desc = ""
        style_notes = ""
        image_style = "photorealistic live-action cinematography"

    if has_images:
        figure_refs = ", ".join([f"image {i+1}" for i in range(len(input_images[:4]))])
        reference_section = f"""REFERENCE CHARACTER:
Study the character shown in {figure_refs} carefully. This is [{char_tag}].
You must maintain EXACT fidelity to this character's:
- Face structure, facial features, and expressions
- Body proportions, build, and posture
- Hair style, color, and texture
- Skin tone and complexion
- Clothing design, colors, and details
- Any accessories, props, or distinguishing features"""
    else:
        # Generate from visual description
        if not visual_desc:
            print(f"    [SKIP] No visual description for {char_name}")
            return False

        reference_section = f"""CHARACTER TO CREATE - [{char_tag}]:
{visual_desc}

{f"LIGHTING/FRAMING: {style_notes}" if style_notes else ""}

Create this character with EXACT fidelity to the description above."""

    prompt = f"""Create a multi-angle shot of "{display_name}" in {image_style} style.

{reference_section}

LAYOUT: 16:9 frame with two rows showing the same person from multiple angles

TOP ROW - HEAD/FACE ANGLES (6 views):
Six close-up head shots of the SAME person showing different angles:
1. FRONT - Face looking directly at camera
2. 3/4 LEFT - Face turned 45 degrees to the left
3. PROFILE LEFT - Face in full left profile
4. BACK - Back of head view
5. PROFILE RIGHT - Face in full right profile
6. 3/4 RIGHT - Face turned 45 degrees to the right

BOTTOM ROW - FULL BODY ANGLES (5 views):
Five full body shots (head to feet) of the SAME person from different angles:
1. FRONT - Full body facing camera, neutral standing pose
2. 3/4 LEFT - Full body at 45 degree angle to the left
3. BACK - Full body from behind
4. 3/4 RIGHT - Full body at 45 degree angle to the right
5. PROFILE - Full body side view

VISUAL STYLE: {image_style}
- Clean white or light neutral background
- Person must look IDENTICAL across all views (same face, same clothes, same features)
- High quality {image_style} with cinematic lighting"""

    # Use centralized nano_banana module
    # Note: add_prefix=False for reference sheets (prefix is for scene generation)
    from nano_banana import NanoBananaClient

    try:
        client = NanoBananaClient(api_key=api_key, timeout=300)
        response = client.generate(prompt, parts if parts else None, aspect_ratio="16:9", add_prefix=False)

        if response.success:
            img_bytes, _ = response.images[0]
            output_path.write_bytes(img_bytes)
            print(f"    ✓ Generated: {output_path.name}")
            return True

        print("    [ERROR] No image data in response")
        return False

    except Exception as e:
        print(f"    [ERROR] API call failed: {e}")
        return False


def generate_environment_mosaic_nano_banana(
    env_name: str,
    input_images: List[Path],
    output_path: Path,
    api_key: str,
    env_config: Dict = None
) -> bool:
    """Generate a 16:9 environment mosaic using Nano Banana.

    Creates a mosaic showing the environment from multiple angles/times of day.
    Uses visual_description from env_config for text-based generation.
    """
    # Build parts array for Gemini API
    parts: List[Dict] = []
    has_images = bool(input_images)

    # Add input reference images if available
    if input_images:
        for img_path in input_images[:4]:  # Max 4 input images
            data, mime_type = encode_image_to_base64(img_path)
            parts.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": data
                }
            })
            print(f"      + Input: {img_path.name}")

    env_tag = env_name.upper().replace(' ', '_')

    # Get display name and descriptions from config
    if env_config:
        display_name = env_config.get("name", env_name.replace('_', ' ').title())
        visual_desc = env_config.get("visual_description", "")
        style_notes = env_config.get("style_notes", "")
        image_style = env_config.get("image_style", "photorealistic live-action cinematography")
    else:
        display_name = env_name.replace('_', ' ').title()
        visual_desc = ""
        style_notes = ""
        image_style = "photorealistic live-action cinematography"

    if has_images:
        figure_refs = ", ".join([f"image {i+1}" for i in range(len(input_images[:4]))])
        reference_section = f"""REFERENCE ENVIRONMENT:
Study the environment shown in {figure_refs} carefully. This is [LOC_{env_tag}].
You must maintain EXACT fidelity to this environment's:
- Architectural style and structures
- Color palette and materials
- Lighting mood and atmosphere
- Key landmarks and features
- Overall aesthetic and feel"""
    else:
        # Generate from visual description
        if not visual_desc:
            print(f"    [SKIP] No visual description for {env_name}")
            return False

        reference_section = f"""ENVIRONMENT TO CREATE - [LOC_{env_tag}]:
{visual_desc}

{f"LIGHTING/FRAMING: {style_notes}" if style_notes else ""}

Create this environment with EXACT fidelity to the description above."""

    prompt = f"""Create a multi-angle location shot of "{display_name}" in {image_style} style.

{reference_section}

LAYOUT: 16:9 frame with 2x3 grid showing the SAME location from multiple angles and lighting conditions

Create 6 views of this SAME location:
1. WIDE ESTABLISHING - Full wide shot showing the complete environment
2. MEDIUM SHOT - Closer view highlighting key features
3. DETAIL SHOT - Close-up of distinctive architectural/environmental details
4. ALTERNATE ANGLE - Different perspective of the same location
5. DAWN/DUSK LIGHTING - Same environment with warm golden hour lighting
6. NIGHT/DRAMATIC - Same environment with dramatic or night lighting

VISUAL STYLE: {image_style}
- Maintain consistent architectural style across all panels
- Same location, different angles and lighting conditions
- High quality {image_style} with cinematic composition"""

    # Use centralized nano_banana module
    # Note: add_prefix=False for reference sheets (prefix is for scene generation)
    from nano_banana import NanoBananaClient

    try:
        client = NanoBananaClient(api_key=api_key, timeout=300)
        response = client.generate(prompt, parts if parts else None, aspect_ratio="16:9", add_prefix=False)

        if response.success:
            img_bytes, _ = response.images[0]
            output_path.write_bytes(img_bytes)
            print(f"    ✓ Generated: {output_path.name}")
            return True

        print("    [ERROR] No image data in response")
        return False

    except Exception as e:
        print(f"    [ERROR] API call failed: {e}")
        return False


def generate_reference_sheets_for_empty_folders(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]],
    existing_media: Dict[str, List[Path]] = None
) -> Tuple[int, int]:
    """Generate multi-angle shots for all folders using visual descriptions from config.

    Uses user-provided input images if available (from existing_media or folder scan),
    otherwise generates from visual_description in character_config.json.

    Args:
        existing_media: Dict mapping tag -> list of user-provided image paths

    Returns (characters_generated, environments_generated).
    """
    api_key = project.get_api_key()
    if not api_key:
        print("  [ERROR] No API key available")
        return 0, 0

    if existing_media is None:
        existing_media = {}

    # Load character config for visual descriptions
    config_path = project.character_config_path
    char_configs = {}
    if config_path.exists():
        try:
            content = config_path.read_text(encoding='utf-8').strip()
            if content:
                config = json.loads(content)
                char_configs = config.get("characters", {})
        except json.JSONDecodeError:
            print(f"  ⚠ Invalid JSON in {config_path.name}, skipping")
            char_configs = {}

    chars_generated = 0
    envs_generated = 0

    # Process characters
    print("\n  Processing character folders...")
    for tag in characters.keys():
        folder_name = tag.lower()
        folder_path = project.characters_dir / folder_name

        if not folder_path.exists():
            continue

        # Check for existing reference image (skip if any complete reference exists)
        # This includes: labeled references, multi-angle sheets, or user-provided reference images
        skip_files = [
            "reference_labeled.png", "reference_labeled.jpg",
            "reference.png", "reference.jpg", "reference.jpeg", "reference.webp",
            f"{folder_name}_character_reference_sheet.png",
            f"{folder_name}_multi_angle.png"
        ]
        existing_ref = None
        for f in skip_files:
            if (folder_path / f).exists():
                existing_ref = f
                break

        if existing_ref:
            print(f"    [{tag}] ✓ Already has reference ({existing_ref}) - skipping")
            continue

        # Use existing_media if available, otherwise scan folder
        input_images = existing_media.get(tag, [])
        if not input_images:
            input_images = find_existing_media_in_folder(folder_path)

        # Get config for this character
        char_config = char_configs.get(folder_name, {})
        visual_desc = char_config.get("visual_description", "")

        if input_images:
            print(f"    [{tag}] Generating multi-angle shot from {len(input_images)} reference images...")
        elif visual_desc:
            print(f"    [{tag}] Generating multi-angle shot from visual description...")
            print(f"      {visual_desc[:80]}...")
        else:
            print(f"    [{tag}] No images or visual description - skipping")
            continue

        # Define output path for the multi-angle sheet
        sheet_path = folder_path / f"{folder_name}_multi_angle.png"

        if generate_character_sheet_nano_banana(folder_name, input_images, sheet_path, api_key, char_config):
            chars_generated += 1

    # Process environments
    print("\n  Processing environment folders...")
    for tag in environments.keys():
        folder_name = tag.lower()
        for prefix in ENVIRONMENT_PREFIXES:
            if folder_name.startswith(prefix.lower()):
                folder_name = folder_name[len(prefix):]
                break

        folder_path = project.environment_dir / folder_name

        if not folder_path.exists():
            continue

        # Check for existing reference image (skip if any complete reference exists)
        # This includes: labeled references, multi-angle sheets, or user-provided reference images
        skip_files = [
            "reference_labeled.png", "reference_labeled.jpg",
            "reference.png", "reference.jpg", "reference.jpeg", "reference.webp",
            f"{folder_name}_environment_reference_sheet.png",
            f"{folder_name}_multi_angle.png"
        ]
        existing_ref = None
        for f in skip_files:
            if (folder_path / f).exists():
                existing_ref = f
                break

        if existing_ref:
            print(f"    [{tag}] ✓ Already has reference ({existing_ref}) - skipping")
            continue

        # Use existing_media if available, otherwise scan folder
        input_images = existing_media.get(tag, [])
        if not input_images:
            input_images = find_existing_media_in_folder(folder_path)

        # Get config for this environment
        env_config = char_configs.get(folder_name, {})
        visual_desc = env_config.get("visual_description", "")

        if input_images:
            print(f"    [{tag}] Generating multi-angle shot from {len(input_images)} reference images...")
        elif visual_desc:
            print(f"    [{tag}] Generating multi-angle shot from visual description...")
            print(f"      {visual_desc[:80]}...")
        else:
            print(f"    [{tag}] No images or visual description - skipping")
            continue

        # Define output path for the multi-angle sheet
        sheet_path = folder_path / f"{folder_name}_multi_angle.png"

        if generate_environment_mosaic_nano_banana(folder_name, input_images, sheet_path, api_key, env_config):
            envs_generated += 1

    return chars_generated, envs_generated


def run_character_labeler(project: ProjectConfig) -> bool:
    """Run the character labeler to process all reference folders."""
    try:
        from character_labeler import process_project
        print("\n[INFO] Running character labeler...")
        process_project(project, force=False)
        return True
    except Exception as e:
        print(f"[ERROR] Character labeler failed: {e}")
        return False


def generate_reference_sheets(project: ProjectConfig) -> bool:
    """Generate character reference sheets for populated folders."""
    try:
        from generate_characters import process_project
        print("\n[INFO] Generating character reference sheets...")
        process_project(project, force=False)
        return True
    except Exception as e:
        print(f"[ERROR] Reference sheet generation failed: {e}")
        return False


def extract_characters(project: ProjectConfig, generate_sheets: bool = False) -> None:
    """Main extraction process.

    When generate_sheets=True:
    - Characters get 16:9 character sheets with head/body rotations
    - Environments get 16:9 mosaic images showing multiple angles/lighting
    - These are saved as *_character_reference_sheet.png and *_environment_reference_sheet.png
    - The labeler then processes them for use in storyboard generation
    """
    print(f"\n{'='*60}")
    print(f"  EXTRACT CHARACTERS & ENVIRONMENTS")
    print(f"  Project: {project.project_name}")
    print(f"{'='*60}\n")

    # Archive old character_config.json if it exists
    config_path = project.character_config_path
    if config_path.exists():
        content = config_path.read_text(encoding='utf-8').strip()
        if content:  # Only archive if not empty
            from archive_utils import archive_file
            archive_file(config_path, subfolder="archive", copy=False)

        # Config was moved to archive, start fresh
        print("[RESET] Starting with fresh character_config.json\n")

    # Step 1: Extract tags from prompts
    print("[STEP 1] Scanning Storyboard_Prompts.txt for tags...")
    tags = extract_tags_from_prompts(project.storyboard_prompts_path)

    if not tags:
        print("[WARN] No tags found in prompts file.")
        return

    print(f"  Found {len(tags)} unique tags\n")

    # Step 2: Categorize tags
    print("[STEP 2] Categorizing tags...")
    characters, environments = categorize_tags(tags)

    print(f"  Characters: {len(characters)}")
    for tag, shots in sorted(characters.items()):
        print(f"    [{tag}] - appears in {len(shots)} shots")

    print(f"\n  Environments: {len(environments)}")
    for tag, shots in sorted(environments.items()):
        print(f"    [{tag}] - appears in {len(shots)} shots")

    # Step 3: Create folders
    print(f"\n[STEP 3] Creating reference folders...")
    created_chars, created_envs = create_reference_folders(
        project, characters, environments
    )

    print(f"\n  Created {len(created_chars)} character folders")
    print(f"  Created {len(created_envs)} environment folders")

    # Step 4: Generate visual descriptions using Gemini (if generating sheets)
    if generate_sheets:
        # Step 4a: Scan for existing user-provided media
        print(f"\n[STEP 4] Scanning folders for existing reference media...")
        print("  (User-provided images will be used for Gemini analysis and Nano Banana generation)")
        existing_media = scan_folders_for_existing_media(project, characters, environments)

        if existing_media:
            print(f"\n  Found reference media for {len(existing_media)} tags")
        else:
            print(f"\n  No user-provided media found - will generate from script descriptions")

        # Step 4b: Generate descriptions with Gemini (using images if available)
        print(f"\n[STEP 5] Generating visual descriptions with Gemini...")
        print("  Analyzing prompts (and reference images) to create detailed descriptions...")
        descriptions = generate_tag_descriptions_with_gemini(
            project, characters, environments, existing_media
        )

        if descriptions:
            save_tag_descriptions_to_config(project, descriptions)
        else:
            print("  [WARN] No descriptions generated - will skip image generation")

        # Step 6: Generate reference sheets using Nano Banana
        print(f"\n[STEP 6] Generating multi-angle shots with Nano Banana...")
        print("  - Characters: 16:9 multi-angle shots (head/body rotations)")
        print("  - Environments: 16:9 multi-angle location shots (various angles/lighting)")
        chars_gen, envs_gen = generate_reference_sheets_for_empty_folders(
            project, characters, environments, existing_media
        )
        print(f"\n  Generated {chars_gen} character multi-angle shots")
        print(f"  Generated {envs_gen} environment multi-angle shots")

        # Step 7: Run character labeler to update config
        print(f"\n[STEP 7] Running character labeler...")
        print("  This updates character_config.json for storyboard generation")
        run_character_labeler(project)
    else:
        print(f"\n[STEP 4] Skipping description & sheet generation (use --generate-sheets)")

        # Step 5: Run character labeler to update config
        print(f"\n[STEP 5] Running character labeler...")
        print("  This updates character_config.json for storyboard generation")
        run_character_labeler(project)

    print(f"\n{'='*60}")
    print(f"  EXTRACTION COMPLETE")
    print("  Reference sheets are now available for storyboard generation")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    generate_sheets = "--generate-sheets" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]

    if not args:
        print("Usage: python extract_characters.py <project_name> [--generate-sheets]")
        print("\nThis script:")
        print("  1. Scans Storyboard_Prompts.txt for [TAG] markers")
        print("  2. Creates folders for characters and environments")
        print("  3. Populates empty folders with storyboard images")
        print("  4. Generates reference sheets using Nano Banana (with --generate-sheets):")
        print("     - Characters: 16:9 character sheets with head/body rotations")
        print("     - Environments: 16:9 mosaic images with multiple angles/lighting")
        print("  5. Runs character labeler to update character_config.json")
        print("  6. Reference sheets are then used by storyboard generator")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)

    config = ProjectConfig(args[0])
    config.print_status()

    extract_characters(config, generate_sheets=generate_sheets)

