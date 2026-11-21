#!/usr/bin/env python3
"""Character Labeler - Analyze and label character reference images.

Project-agnostic version that works with any project in projects/ folder.

This script:
1. Scans characters/ and environment/ folders for reference images
2. Uses Gemini 2.5 Flash to analyze each image
3. Creates labeled versions with character name overlay
4. Generates/updates character_config.json

Usage:
    python character_labeler.py <project_name> [--force]
    python character_labeler.py Genscape_Journey_of_Creator_and_IP --force
"""

from __future__ import annotations

import base64
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from urllib import error, request

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig

# Try to import PIL for image labeling
try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False
    print("[WARN] Pillow not installed. Run: pip install Pillow")


def update_world_bible_from_character_analysis(
    project: "ProjectConfig",
    char_id: str,
    analysis: Dict,
    char_name: str
) -> bool:
    """Update WORLD_BIBLE.json with visual description from Gemini character image analysis.

    When a reference image is analyzed by character_labeler, this ensures the world bible
    character entry is updated with the accurate visual description derived from the actual image.

    Args:
        project: ProjectConfig instance
        char_id: The character folder name/ID (e.g., "mei", "lin")
        analysis: Dict from analyze_image_with_gemini with physical_description, outfit_description, etc.
        char_name: Human-readable character name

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

    if not analysis:
        return False

    # Build comprehensive visual description from analysis
    visual_parts = []
    if analysis.get("physical_description"):
        visual_parts.append(analysis["physical_description"])
    if analysis.get("outfit_description"):
        visual_parts.append(f"Wearing: {analysis['outfit_description']}")
    if analysis.get("accessories"):
        visual_parts.append(f"Accessories: {analysis['accessories']}")

    visual_description = " ".join(visual_parts)

    # Find and update matching character in world bible
    characters = world_bible.get("characters", [])
    char_id_upper = char_id.upper()
    char_name_upper = char_name.upper().replace(" ", "_")

    # ID variants to match
    id_variants = [
        f"CHAR_{char_id_upper}",
        char_id_upper,
        f"CHAR_{char_name_upper}",
        char_name_upper,
    ]

    updated = False
    for i, char in enumerate(characters):
        wb_char_id = char.get("id", "").upper()
        wb_char_name = char.get("name", "").upper().replace(" ", "_")

        # Check if this is a match
        if wb_char_id in id_variants or wb_char_name in id_variants or \
           any(v in wb_char_id for v in id_variants if len(v) > 3):
            # Update with image-derived visual description
            char["visual_description"] = visual_description
            char["image_style"] = analysis.get("rendering_style", "photorealistic")
            char["color_palette"] = analysis.get("color_palette", [])
            char["_reference_image_analyzed"] = True
            char["_last_image_analysis"] = datetime.now().isoformat()

            world_bible["characters"][i] = char
            updated = True
            print(f"  [WORLD_BIBLE] Updated character [{wb_char_id}] with reference image analysis")
            break

    if updated:
        world_bible["_last_updated"] = datetime.now().isoformat()
        world_bible_path.write_text(json.dumps(world_bible, indent=2, ensure_ascii=False), encoding='utf-8')

    return updated


def analyze_image_with_gemini(api_key: str, image_path: Path, char_name: str) -> Optional[Dict]:
    """Use Gemini 2.5 Flash to analyze a character reference image."""
    
    # Read and encode image
    mime_type = "image/jpeg" if image_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    data_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    
    prompt = f"""Analyze this character reference image for "{char_name}".
    
Return a JSON object with these fields:
{{
    "physical_description": "age, build, skin tone, hair color/style, eye color, facial features",
    "outfit_description": "detailed clothing description",
    "color_palette": ["primary colors used"],
    "accessories": "any accessories or props",
    "rendering_style": "photorealistic OR 2d_animation OR stylized_dark OR hybrid",
    "full_prompt_description": "A complete description suitable for image generation"
}}

Be specific and detailed. Return ONLY valid JSON."""

    body = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": mime_type, "data": data_b64}},
                {"text": prompt}
            ]
        }],
        "generationConfig": {
            "responseModalities": ["TEXT"],
            "temperature": 0.3
        }
    }
    
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    data = json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    
    try:
        req = request.Request(url, data=data, headers=headers, method="POST")
        with request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        
        # Extract text from response
        candidates = result.get("candidates", [])
        if not candidates:
            return None
        
        text = ""
        for part in candidates[0].get("content", {}).get("parts", []):
            if "text" in part:
                text += part["text"]
        
        # Parse JSON from response
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        
        return json.loads(text.strip())

    except Exception as e:
        print(f"[WARN] Gemini analysis failed for {char_name}: {e}")
        return None


def generate_style_guide_with_gemini(api_key: str, characters: Dict, project_name: str,
                                     world_bible: Optional[Dict] = None) -> Optional[str]:
    """Use Gemini to generate a project-specific style guide based on analyzed characters.

    If WORLD_BIBLE has visual_style defined, uses that as the primary source.
    Otherwise, generates based on character analysis.
    """
    # Check if WORLD_BIBLE has visual_style defined - use that as primary source
    world_bible_style = ""
    if world_bible:
        visual_style = world_bible.get("visual_style", {})
        if isinstance(visual_style, dict) and visual_style:
            style_parts = []
            if visual_style.get("art_direction"):
                style_parts.append(f"Art Direction: {visual_style['art_direction']}")
            if visual_style.get("rendering"):
                style_parts.append(f"Rendering: {visual_style['rendering']}")
            if visual_style.get("color_palette"):
                style_parts.append(f"Color Palette: {visual_style['color_palette']}")
            if visual_style.get("lighting_style"):
                style_parts.append(f"Lighting: {visual_style['lighting_style']}")
            if visual_style.get("style_suffix"):
                style_parts.append(f"Style Suffix (append to all prompts): {visual_style['style_suffix']}")
            if style_parts:
                world_bible_style = "\n".join(style_parts)

        # Also get genre and tone
        genre = world_bible.get("genre", [])
        tone = world_bible.get("tone", [])
        if genre:
            genre_str = ", ".join(genre) if isinstance(genre, list) else genre
            world_bible_style += f"\nGenre: {genre_str}"
        if tone:
            tone_str = ", ".join(tone) if isinstance(tone, list) else tone
            world_bible_style += f"\nTone: {tone_str}"

    # Build a summary of all characters and their styles
    char_summaries = []
    styles_found = set()

    for char_id, char_data in characters.items():
        style = char_data.get("style", "photorealistic")
        # Skip generic/placeholder styles
        if style not in ["environment", "hybrid_paradise", ""]:
            styles_found.add(style)
        name = char_data.get("name", char_id)
        char_type = char_data.get("type", "character")
        char_summaries.append(f"- {name} ({char_type}): {style}")

    char_list = "\n".join(char_summaries)
    styles_list = ", ".join(sorted(styles_found)) if styles_found else "photorealistic"

    # Build prompt with WORLD_BIBLE context if available
    world_bible_context = ""
    if world_bible_style:
        world_bible_context = f"""
WORLD BIBLE VISUAL STYLE (USE THIS AS PRIMARY SOURCE):
{world_bible_style}

The style guide MUST align with the WORLD_BIBLE visual style above.
"""

    prompt = f"""Based on the following characters/elements for the project "{project_name}", generate a concise STYLE GUIDE for image generation.
{world_bible_context}
CHARACTERS/ELEMENTS:
{char_list}

STYLES DETECTED: {styles_list}

Generate a style guide in this EXACT format (fill in the bracketed sections):

# STYLE GUIDE

## Visual Style: [Describe the overall visual style in 3-5 words - MUST match WORLD_BIBLE if provided]

### Core Principles
- [Principle 1 about the main visual approach]
- [Principle 2 about consistency]
- [Principle 3 about mood/atmosphere]

### Character Rendering
- [How characters should be rendered based on their styles]
- [Lighting approach for characters]
- [Any special treatment notes]

### Environment Rendering
- [How environments/backgrounds should be rendered]
- [Lighting and atmosphere notes]
- [Color palette guidance]

Keep it concise and specific to this project's needs. Return ONLY the style guide text, no JSON."""

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["TEXT"],
            "temperature": 0.5
        }
    }

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    data = json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

    try:
        req = request.Request(url, data=data, headers=headers, method="POST")
        with request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        candidates = result.get("candidates", [])
        if not candidates:
            return None

        text = ""
        for part in candidates[0].get("content", {}).get("parts", []):
            if "text" in part:
                text += part["text"]

        return text.strip()

    except Exception as e:
        print(f"[WARN] Style guide generation failed: {e}")
        return None


def create_labeled_image(image_path: Path, label: str, output_path: Path,
                         label_color: tuple = (255, 0, 0)) -> bool:
    """Create a labeled version of the image with text overlay.

    Style: Red background, bold black text, centered in box, top-right position.
    """
    if not HAS_PIL:
        return False

    try:
        img = Image.open(image_path)
        draw = ImageDraw.Draw(img)

        # Try to use a bold font, fall back to regular then default
        font_size = max(24, img.width // 20)
        font = None
        for font_name in ["arialbd.ttf", "Arial Bold.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"]:
            try:
                font = ImageFont.truetype(font_name, font_size)
                break
            except:
                continue
        if font is None:
            font = ImageFont.load_default()

        # Calculate text size
        bbox = draw.textbbox((0, 0), label, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        # Generous padding to ensure text doesn't overflow
        padding_h = max(20, text_width // 8)  # Horizontal padding
        padding_v = max(15, text_height // 4)  # Vertical padding
        margin = max(10, img.width // 50)  # Margin from edge

        # Box dimensions (larger than text)
        box_width = text_width + padding_h * 2
        box_height = text_height + padding_v * 2

        # Position: top-right corner with margin
        box_x = img.width - box_width - margin
        box_y = margin

        # Draw red background rectangle
        draw.rectangle(
            [box_x, box_y, box_x + box_width, box_y + box_height],
            fill=(255, 0, 0)  # Always red background
        )

        # Draw bold black text centered in the box
        text_x = box_x + padding_h
        text_y = box_y + padding_v
        draw.text((text_x, text_y), label, fill=(0, 0, 0), font=font)  # Black text

        # Save
        img.save(output_path, quality=95)
        return True

    except Exception as e:
        print(f"[WARN] Failed to create labeled image: {e}")
        return False


def get_style_notes(style: str, char_name: str) -> str:
    """Get style notes based on rendering style."""
    if style == "photorealistic":
        return f"""PHOTOREALISTIC CHARACTER
{char_name} must ALWAYS be rendered as a REAL PERSON with cinematic quality.
- Real human with natural skin texture, lighting, and shadows
- Cinematic photography with natural film grain
- NEVER animated, illustrated, or stylized"""

    elif style == "2d_animation":
        return f"""2D ANIMATED CHARACTER
{char_name} must ALWAYS be rendered as 2D ANIMATION.
- Classic cel-shaded animation with clean outlines and flat colors
- Bright, saturated colors
- Expressive 2D animation style"""

    elif style == "stylized_dark":
        return f"""STYLIZED DARK CHARACTER
- Dark, menacing, anonymous silhouettes
- Can be semi-transparent or glitchy
- Should feel threatening and impersonal"""

    else:
        return f"Hybrid style for {char_name}"


def label_character_reference(project: ProjectConfig, char_id: str, char_name: str, api_key: str, force: bool = True) -> bool:
    """Label and analyze a single character reference image.

    This is called after generate_characters.process_character() to:
    1. Analyze the generated reference sheet with Gemini
    2. Create a labeled version with the character name
    3. Update character_config.json
    4. Update WORLD_BIBLE.json with visual description

    Args:
        project: ProjectConfig instance
        char_id: Character folder name (e.g., "mei", "lin")
        char_name: Human-readable character name (e.g., "Mei Lin")
        api_key: Gemini API key
        force: If True, re-analyze even if already done

    Returns:
        True if successful, False otherwise
    """
    char_dir = project.characters_dir / char_id
    if not char_dir.exists():
        print(f"[WARN] Character folder not found: {char_dir}")
        return False

    # Find reference image with priority order
    ref_image = None

    # Priority 1: User-provided reference.*
    for ext in [".jpg", ".jpeg", ".png", ".webp"]:
        candidate = char_dir / f"reference{ext}"
        if candidate.is_file():
            ref_image = candidate
            break

    # Priority 2: Generated multi-angle shot
    if not ref_image:
        multi_angle_path = char_dir / f"{char_id}_multi_angle.png"
        if multi_angle_path.exists():
            ref_image = multi_angle_path

    # Priority 3: Legacy character reference sheet
    if not ref_image:
        char_sheet_path = char_dir / f"{char_id}_character_reference_sheet.png"
        if char_sheet_path.exists():
            ref_image = char_sheet_path

    # Priority 4: Fallback to input_1.* (from extract_characters)
    if not ref_image:
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            candidate = char_dir / f"input_1{ext}"
            if candidate.is_file():
                ref_image = candidate
                break

    # Priority 5: Any image in folder
    if not ref_image:
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            for img in char_dir.glob(f"*{ext}"):
                if "_labeled" not in img.stem:  # Skip already labeled
                    ref_image = img
                    break
            if ref_image:
                break

    if not ref_image:
        print(f"[WARN] No reference image found for {char_id}")
        return False

    print(f"  [INFO] Found reference image: {ref_image.name}")

    # Load existing config or create new
    if project.character_config_path.exists():
        config = project.load_character_config()
    else:
        config = {"characters": {}, "tag_aliases": {}}

    characters = config.get("characters", {})
    tag_aliases = config.get("tag_aliases", {})

    # Analyze with Gemini
    existing = characters.get(char_id, {})
    if force or not existing.get("analysis"):
        print(f"  [INFO] Analyzing reference image with Gemini...")
        analysis = analyze_image_with_gemini(api_key, ref_image, char_name)
    else:
        analysis = existing.get("analysis")

    # Determine style
    style = "photorealistic"
    if analysis:
        style = analysis.get("rendering_style", "photorealistic")

    # Derive canonical tag for this character
    # char_id is like "char_leo" -> canonical tag is "CHAR_LEO"
    if char_id.startswith("char_"):
        canonical_tag = f"CHAR_{char_id[5:].upper()}"
    else:
        canonical_tag = char_id.upper()

    # Create labeled image using canonical tag as filename
    # e.g., CHAR_LEO_labeled.png instead of reference_labeled.png
    labeled_path = char_dir / f"{canonical_tag}_labeled.png"
    label_color = (255, 0, 0)  # Red background with black text
    if create_labeled_image(ref_image, canonical_tag, labeled_path, label_color):
        print(f"  [OK] Created labeled reference: {labeled_path.name}")
    else:
        print(f"  [WARN] Failed to create labeled image")
        return False

    # Build character entry
    char_entry = {
        "name": char_name,
        "full_name": f"{char_name}",
        "tags": [canonical_tag],
        "style": style,
        "style_notes": get_style_notes(style, char_name),
        "description": analysis.get("full_prompt_description", f"{char_name} - reference image provided") if analysis else f"{char_name}",
        "reference_image": str(labeled_path.relative_to(project.characters_dir)),
        "labeled_image": str(labeled_path.relative_to(project.characters_dir)),
        "source_image": str(ref_image.relative_to(project.characters_dir)),
        "analysis": analysis,
        "label_color": list(label_color)
    }

    characters[char_id] = char_entry
    tag_aliases[canonical_tag] = char_id

    # Update WORLD_BIBLE.json with the image analysis
    if analysis and (force or not existing.get("analysis")):
        if update_world_bible_from_character_analysis(project, char_id, analysis, char_name):
            print(f"  [OK] Updated WORLD_BIBLE.json with visual description")

    # Save updated config
    config["characters"] = characters
    config["tag_aliases"] = tag_aliases
    project.character_config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"  [OK] Updated character_config.json")

    return True


def process_project(project: ProjectConfig, force: bool = False) -> None:
    """Process all characters and environments in a project."""

    api_key = project.get_api_key()
    
    # Load existing config or create new
    if project.character_config_path.exists() and not force:
        config = project.load_character_config()
        print(f"[INFO] Loaded existing config with {len(config.get('characters', {}))} characters")
    else:
        config = {"characters": {}, "tag_aliases": {}}
    
    characters = config.get("characters", {})
    tag_aliases = config.get("tag_aliases", {})
    
    # Process characters folder
    for char_dir in project.characters_dir.iterdir():
        if not char_dir.is_dir():
            continue

        char_id = char_dir.name
        char_name = char_id.replace("_", " ").title()

        # Find reference image with priority order:
        # 1. reference.* (user-provided)
        # 2. {char_id}_multi_angle.png (generated by extract_characters)
        # 3. {char_id}_character_reference_sheet.png (legacy)
        # 4. input_1.* (fallback from storyboard)
        # 5. Any image in folder
        ref_image = None

        # Priority 1: User-provided reference.*
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            candidate = char_dir / f"reference{ext}"
            if candidate.is_file():
                ref_image = candidate
                break

        # Priority 2: Generated multi-angle shot
        if not ref_image:
            multi_angle_path = char_dir / f"{char_id}_multi_angle.png"
            if multi_angle_path.exists():
                ref_image = multi_angle_path

        # Priority 3: Legacy character reference sheet
        if not ref_image:
            char_sheet_path = char_dir / f"{char_id}_character_reference_sheet.png"
            if char_sheet_path.exists():
                ref_image = char_sheet_path

        # Priority 4: Fallback to input_1.* (from extract_characters)
        if not ref_image:
            for ext in [".jpg", ".jpeg", ".png", ".webp"]:
                candidate = char_dir / f"input_1{ext}"
                if candidate.is_file():
                    ref_image = candidate
                    break

        # Priority 5: Any image in folder
        if not ref_image:
            for ext in [".jpg", ".jpeg", ".png", ".webp"]:
                for img in char_dir.glob(f"*{ext}"):
                    if "_labeled" not in img.stem:  # Skip already labeled
                        ref_image = img
                        break
                if ref_image:
                    break

        if not ref_image:
            print(f"[WARN] No reference image for {char_id}")
            continue

        print(f"[INFO] Processing character: {char_name}")

        # Analyze with Gemini if not already done or force
        existing = characters.get(char_id, {})
        if force or not existing.get("analysis"):
            analysis = analyze_image_with_gemini(api_key, ref_image, char_name)
        else:
            analysis = existing.get("analysis")

        # Determine style
        style = "photorealistic"
        if analysis:
            style = analysis.get("rendering_style", "photorealistic")

        # Derive canonical tag for this character
        # char_id is like "char_leo" -> canonical tag is "CHAR_LEO"
        if char_id.startswith("char_"):
            canonical_tag = f"CHAR_{char_id[5:].upper()}"
        else:
            canonical_tag = char_id.upper()

        # Create labeled image using canonical tag as filename
        # e.g., CHAR_LEO_labeled.png instead of reference_labeled.png
        labeled_path = char_dir / f"{canonical_tag}_labeled.png"
        label_color = (255, 0, 0)  # Red background with black text per user spec
        create_labeled_image(ref_image, canonical_tag, labeled_path, label_color)

        # Build character entry - labeled_image is the ONLY reference for storyboard generation
        char_entry = {
            "name": char_name,
            "full_name": f"{char_name}",
            "tags": [canonical_tag],
            "style": style,
            "style_notes": get_style_notes(style, char_name),
            "description": analysis.get("full_prompt_description", f"{char_name} - reference image provided") if analysis else f"{char_name}",
            "reference_image": str(labeled_path.relative_to(project.characters_dir)),  # Use labeled for storyboard
            "labeled_image": str(labeled_path.relative_to(project.characters_dir)),
            "source_image": str(ref_image.relative_to(project.characters_dir)),  # Original unlabeled source
            "analysis": analysis,
            "label_color": list(label_color)
        }
        print(f"  [INFO] Created labeled reference: {labeled_path.name}")

        characters[char_id] = char_entry

        # Add tag aliases
        tag_aliases[canonical_tag] = char_id

        # Update WORLD_BIBLE.json with the image analysis to ensure character consistency
        # This syncs the visual description from the reference image to the world bible
        if analysis and (force or not existing.get("analysis")):
            update_world_bible_from_character_analysis(project, char_id, analysis, char_name)
    
    # Process props folder
    # Props support MULTIPLE reference images (different angles/variations of the same prop)
    if project.props_dir.is_dir():
        for prop_dir in project.props_dir.iterdir():
            if not prop_dir.is_dir():
                continue

            prop_id = prop_dir.name
            prop_name = prop_id.replace("_", " ").title()

            # Build the tag with PROP_ prefix for proper cataloging
            prop_tag = f"PROP_{prop_id.upper()}"

            # Collect ALL images in the prop folder as multiple angle references
            all_images = []
            for ext in [".jpg", ".jpeg", ".png", ".webp"]:
                for img in prop_dir.glob(f"*{ext}"):
                    # Skip labeled images and mosaics
                    if "_labeled" not in img.stem and "_mosaic" not in img.stem:
                        all_images.append(img)

            if not all_images:
                print(f"[WARN] No reference images for prop: {prop_id}")
                continue

            print(f"[INFO] Processing prop: {prop_name} ({len(all_images)} image(s))")

            # Use first image as primary reference
            primary_ref = sorted(all_images)[0]

            # Create labeled image using canonical tag as filename
            # e.g., PROP_RIVER_STONE_labeled.png instead of reference_labeled.png
            labeled_path = prop_dir / f"{prop_tag}_labeled.png"
            label_color = (100, 150, 255)  # Blue background for props
            create_labeled_image(primary_ref, prop_tag, labeled_path, label_color)
            print(f"  [INFO] Created labeled reference: {labeled_path.name}")

            # Build list of all reference images (relative paths for config)
            reference_images = []
            for img in sorted(all_images):
                rel_path = str(img.relative_to(project.props_dir))
                reference_images.append(rel_path)

            # Build prop entry with multiple reference images
            prop_entry = {
                "name": prop_name,
                "full_name": f"{prop_name} (Prop)",
                "tags": [prop_tag, prop_id.upper()],  # Include both PROP_NAME and NAME for compatibility
                "category": "props",  # Explicit category for proper handling
                "style": "photorealistic",
                "style_notes": f"Prop: {prop_name} - {len(all_images)} angle reference(s)",
                "description": f"{prop_name} - {len(all_images)} reference angle(s) provided",
                "reference_image": str(labeled_path.relative_to(project.props_dir)),  # Primary labeled
                "labeled_image": str(labeled_path.relative_to(project.props_dir)),
                "source_image": str(primary_ref.relative_to(project.props_dir)),  # Primary unlabeled
                "reference_images": reference_images,  # ALL angle references (plural)
                "analysis": None,
                "label_color": list(label_color)
            }

            characters[prop_id] = prop_entry
            # Add aliases for both tag formats
            tag_aliases[prop_tag] = prop_id
            tag_aliases[prop_id.upper()] = prop_id

    # Process environments folder
    # Environments support MULTIPLE reference images (different shot angles of the same location)
    # Each directional image (N/E/S/W) gets its own labeled version with direction-specific tag
    for env_dir in project.environment_dir.iterdir():
        if not env_dir.is_dir():
            continue

        env_id = env_dir.name
        env_name = env_id.replace("_", " ").title()

        # Build the base tag with LOC_ prefix for proper cataloging
        env_tag = f"LOC_{env_id.upper()}"

        # Collect ALL images in the environment folder as multiple angle references
        # This allows different shot angles of the same location to be used as references
        all_images = []
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            for img in env_dir.glob(f"*{ext}"):
                # Skip labeled images and mosaics
                if "_labeled" not in img.stem and "_mosaic" not in img.stem:
                    all_images.append(img)

        if not all_images:
            continue

        print(f"[INFO] Processing environment: {env_name} ({len(all_images)} angle(s))")

        # Label each directional image with its direction-specific tag
        # e.g., suburban_street_dir_n.png -> LOC_SUBURBAN_STREET_DIR_N_labeled.png
        label_color = (255, 0, 0)  # Red background with black text per user spec
        directional_labeled = {}  # {direction: labeled_path}

        for direction in ['n', 'e', 's', 'w']:
            dir_image = env_dir / f"{env_id}_dir_{direction}.png"
            if dir_image.exists():
                dir_tag = f"LOC_{env_id.upper()}_DIR_{direction.upper()}"
                # Use tag-based filename: LOC_SUBURBAN_STREET_DIR_N_labeled.png
                labeled_path = env_dir / f"{dir_tag}_labeled.png"
                create_labeled_image(dir_image, dir_tag, labeled_path, label_color)
                directional_labeled[direction] = labeled_path
                print(f"  [INFO] Created directional labeled: {labeled_path.name}")

                # Add tag alias for directional tag
                tag_aliases[dir_tag] = env_id

        # Determine primary reference image with priority order:
        # 1. reference.* (user-provided primary)
        # 2. {env_id}_dir_n.png (directional North - primary view)
        # 3. {env_id}_multi_angle.png (generated composite - legacy)
        # 4. {env_id}_environment_reference_sheet.png (legacy)
        # 5. First image alphabetically
        primary_ref = None
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            candidate = env_dir / f"reference{ext}"
            if candidate.is_file():
                primary_ref = candidate
                break
        if not primary_ref:
            # Check for directional North image (primary view in 4-directional system)
            dir_n_path = env_dir / f"{env_id}_dir_n.png"
            if dir_n_path.exists():
                primary_ref = dir_n_path
        if not primary_ref:
            multi_angle_path = env_dir / f"{env_id}_multi_angle.png"
            if multi_angle_path.exists():
                primary_ref = multi_angle_path
        if not primary_ref:
            env_sheet_path = env_dir / f"{env_id}_environment_reference_sheet.png"
            if env_sheet_path.exists():
                primary_ref = env_sheet_path
        if not primary_ref:
            primary_ref = sorted(all_images)[0]

        # Create labeled image using canonical tag as filename
        # e.g., LOC_SUBURBAN_STREET_labeled.png instead of reference_labeled.png
        labeled_path = env_dir / f"{env_tag}_labeled.png"
        create_labeled_image(primary_ref, env_tag, labeled_path, label_color)
        print(f"  [INFO] Created primary labeled reference: {labeled_path.name}")

        # Build list of all reference images (relative paths for config)
        reference_images = []
        for img in sorted(all_images):
            rel_path = str(img.relative_to(project.environment_dir))
            reference_images.append(rel_path)

        # Build directional_images dict for config (direction -> labeled path)
        directional_images = {}
        for direction, labeled in directional_labeled.items():
            directional_images[direction] = str(labeled.relative_to(project.environment_dir))

        # Build environment entry with multiple reference images
        env_entry = {
            "name": env_name,
            "full_name": f"{env_name} (Environment)",
            "tags": [env_tag, env_id.upper()],  # Include both LOC_NAME and NAME for compatibility
            "category": "locations",  # Explicit category for proper handling
            "style": "environment",  # Generic - actual style comes from WORLD_BIBLE visual_style
            "style_notes": f"Environment: {env_name} - {len(all_images)} angle reference(s)",
            "description": f"{env_name} - {len(all_images)} reference angle(s) provided",
            "reference_image": str(labeled_path.relative_to(project.environment_dir)),  # Primary labeled
            "labeled_image": str(labeled_path.relative_to(project.environment_dir)),
            "source_image": str(primary_ref.relative_to(project.environment_dir)),  # Primary unlabeled
            "reference_images": reference_images,  # ALL angle references (plural)
            "directional_images": directional_images,  # {n: path, e: path, s: path, w: path}
            "analysis": None,
            "label_color": list(label_color)
        }

        characters[env_id] = env_entry
        # Add aliases for both tag formats
        tag_aliases[env_tag] = env_id
        tag_aliases[env_id.upper()] = env_id

    # Process style_reference_moodboard folder (activates when images present)
    if project.style_moodboard_dir.is_dir():
        style_images = list(project.style_moodboard_dir.glob("*.jpg")) + \
                       list(project.style_moodboard_dir.glob("*.jpeg")) + \
                       list(project.style_moodboard_dir.glob("*.png")) + \
                       list(project.style_moodboard_dir.glob("*.webp"))
        # Filter out README and labeled images
        style_images = [img for img in style_images if not img.stem.endswith("_labeled")]

        if style_images:
            print(f"\n[INFO] Processing style moodboard: {len(style_images)} images found")

            # Create a composite entry for style references
            characters["style_mood_reference"] = {
                "name": "Style Mood Reference",
                "full_name": "Style Mood Reference (Moodboard)",
                "tags": ["STYLE_MOOD_REFERENCE", "STYLE_REFERENCE"],
                "category": "style",  # Explicit category for proper handling
                "style": "reference",
                "style_notes": "Visual style and mood references for the project",
                "description": f"Collection of {len(style_images)} style reference images",
                "reference_images": [str(img.relative_to(project.style_moodboard_dir)) for img in style_images],
                "analysis": None,
                "label_color": [255, 165, 0]  # Orange
            }
            tag_aliases["STYLE_MOOD_REFERENCE"] = "style_mood_reference"
            tag_aliases["STYLE_REFERENCE"] = "style_mood_reference"

            # Label each style image
            for img in style_images:
                labeled_path = img.parent / f"{img.stem}_labeled{img.suffix}"
                create_labeled_image(img, "STYLE REF", labeled_path, (255, 165, 0))

            # Generate mosaics for Nano Banana input
            try:
                from moodboard_mosaic import create_moodboard_mosaic
                print("[INFO] Generating style moodboard mosaics (16:9 and 9:16)...")
                mosaic_results = create_moodboard_mosaic(project, aspect_ratio="both")
                for ratio, path in mosaic_results.items():
                    if path:
                        print(f"[SUCCESS] Created {ratio} mosaic: {path.name}")
            except Exception as e:
                print(f"[WARN] Could not generate mosaics: {e}")

    # Process branding/logo folder
    if project.branding_logo_dir.is_dir():
        logo_images = list(project.branding_logo_dir.glob("*.jpg")) + \
                      list(project.branding_logo_dir.glob("*.jpeg")) + \
                      list(project.branding_logo_dir.glob("*.png")) + \
                      list(project.branding_logo_dir.glob("*.webp"))
        logo_images = [img for img in logo_images if not img.stem.endswith("_labeled")]

        if logo_images:
            print(f"[INFO] Processing branding/logo: {len(logo_images)} images found")

            characters["brand_logo"] = {
                "name": "Brand Logo",
                "full_name": "Brand Logo (Primary)",
                "tags": ["BRAND_LOGO"],
                "style": "branding",
                "style_notes": "Primary brand logo",
                "description": f"Primary logo - {len(logo_images)} variants",
                "reference_images": [str(img.relative_to(project.branding_logo_dir)) for img in logo_images],
                "analysis": None,
                "label_color": [0, 200, 100]  # Green
            }
            tag_aliases["BRAND_LOGO"] = "brand_logo"

            for img in logo_images:
                labeled_path = img.parent / f"{img.stem}_labeled{img.suffix}"
                create_labeled_image(img, "LOGO", labeled_path, (0, 200, 100))

    # Process branding/logo_variations folder
    if project.branding_logo_var_dir.is_dir():
        var_images = list(project.branding_logo_var_dir.glob("*.jpg")) + \
                     list(project.branding_logo_var_dir.glob("*.jpeg")) + \
                     list(project.branding_logo_var_dir.glob("*.png")) + \
                     list(project.branding_logo_var_dir.glob("*.webp"))
        var_images = [img for img in var_images if not img.stem.endswith("_labeled")]

        if var_images:
            print(f"[INFO] Processing branding/logo_variations: {len(var_images)} images found")

            characters["brand_logo_var"] = {
                "name": "Brand Logo Variations",
                "full_name": "Brand Logo Variations",
                "tags": ["BRAND_LOGO_VAR"],
                "style": "branding",
                "style_notes": "Logo variations and alternate marks",
                "description": f"Logo variations - {len(var_images)} variants",
                "reference_images": [str(img.relative_to(project.branding_logo_var_dir)) for img in var_images],
                "analysis": None,
                "label_color": [100, 200, 100]  # Light green
            }
            tag_aliases["BRAND_LOGO_VAR"] = "brand_logo_var"

            for img in var_images:
                labeled_path = img.parent / f"{img.stem}_labeled{img.suffix}"
                create_labeled_image(img, "LOGO VAR", labeled_path, (100, 200, 100))

    # Process branding/products folder
    if project.branding_products_dir.is_dir():
        product_images = list(project.branding_products_dir.glob("*.jpg")) + \
                         list(project.branding_products_dir.glob("*.jpeg")) + \
                         list(project.branding_products_dir.glob("*.png")) + \
                         list(project.branding_products_dir.glob("*.webp"))
        product_images = [img for img in product_images if not img.stem.endswith("_labeled")]

        if product_images:
            print(f"[INFO] Processing branding/products: {len(product_images)} images found")

            characters["brand_product"] = {
                "name": "Brand Products",
                "full_name": "Brand Products",
                "tags": ["BRAND_PRODUCT"],
                "style": "branding",
                "style_notes": "Product imagery and branded assets",
                "description": f"Product images - {len(product_images)} items",
                "reference_images": [str(img.relative_to(project.branding_products_dir)) for img in product_images],
                "analysis": None,
                "label_color": [200, 100, 200]  # Purple
            }
            tag_aliases["BRAND_PRODUCT"] = "brand_product"

            for img in product_images:
                labeled_path = img.parent / f"{img.stem}_labeled{img.suffix}"
                create_labeled_image(img, "PRODUCT", labeled_path, (200, 100, 200))

    # Load WORLD_BIBLE for style context
    world_bible = None
    if project.world_bible_path.exists():
        try:
            with open(project.world_bible_path, 'r', encoding='utf-8') as f:
                world_bible = json.load(f)
            print(f"[INFO] Loaded WORLD_BIBLE for style context")
        except Exception as e:
            print(f"[WARN] Could not load WORLD_BIBLE: {e}")

    # Generate project-specific style guide using Gemini
    print("\n[INFO] Generating project style guide with Gemini...")
    style_guide = generate_style_guide_with_gemini(api_key, characters, project.project_name, world_bible)

    if style_guide:
        print("[INFO] Style guide generated successfully")
    else:
        # Provide a template if generation fails
        style_guide = """# STYLE GUIDE

## Visual Style: [Define your visual style]

### Core Principles
- [Principle 1]
- [Principle 2]
- [Principle 3]

### Character Rendering
- [How characters should be rendered]
- [Lighting approach]

### Environment Rendering
- [How environments should be rendered]
- [Color palette guidance]"""
        print("[WARN] Using template style guide - edit in character_config.json")

    # Save config (preserve suggested_tags if they exist)
    saved_config = {
        "_comment": "AUTO-GENERATED - Run character_labeler.py to regenerate.",
        "_last_updated": datetime.now().isoformat(),
        "style_guide": style_guide,
        "characters": characters,
        "tag_aliases": tag_aliases,
        "label_settings": {
            "font_size": 24,
            "padding": 10,
            "position": "top_right",
            "opacity": 0.85
        }
    }

    # Preserve suggested_tags from existing config if present
    if "suggested_tags" in config:
        saved_config["suggested_tags"] = config["suggested_tags"]

    project.save_character_config(saved_config)
    print(f"\n[INFO] Saved config with {len(characters)} entries to {project.character_config_path}")


if __name__ == "__main__":
    force = "--force" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    
    if not args:
        print("Usage: python character_labeler.py <project_name> [--force]")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)
    
    config = ProjectConfig(args[0])
    config.print_status()
    
    process_project(config, force=force)

