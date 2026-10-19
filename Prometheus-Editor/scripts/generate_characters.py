#!/usr/bin/env python3
"""Generate Character Reference Sheets using Nano Banana Pro (Gemini 3 Pro Image).

This script generates 16:9 character reference sheets at 2K resolution by:
1. Finding input reference images in each character folder (non-default filenames)
2. Using Nano Banana Pro (Gemini 3 Pro Image Preview) with 2K output
3. Saving as {character_name}_character_reference_sheet.png

Locked/Reserved Filenames (program-generated, do not use as inputs):
- reference.* (original reference image)
- reference_labeled.* (labeled version with name overlay)
- *_character_reference_sheet.* (generated character sheet)

Usage:
    python generate_characters.py <project_name> [--force]
    python generate_characters.py Genscape_Journey_of_Creator_and_IP
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib import request

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv
from project_config import ProjectConfig

load_dotenv()

# Accepted image file extensions
ACCEPTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# Reserved/locked filenames (program-generated, not user inputs)
RESERVED_PREFIXES = [
    "reference",           # reference.jpg, reference.png, etc.
    "reference_labeled",   # reference_labeled.jpg, etc.
]
RESERVED_SUFFIXES = [
    "_character_reference_sheet",  # marcus_character_reference_sheet.png
]

# Maximum input reference images
MAX_INPUT_REFS = 4


def is_reserved_filename(filename: str) -> bool:
    """Check if a filename is reserved/program-generated."""
    stem = Path(filename).stem.lower()
    
    # Check prefixes
    for prefix in RESERVED_PREFIXES:
        if stem == prefix or stem.startswith(prefix + "_"):
            return True
    
    # Check suffixes
    for suffix in RESERVED_SUFFIXES:
        if stem.endswith(suffix):
            return True
    
    return False


def get_input_images(char_dir: Path) -> List[Path]:
    """Get user-provided input images from character folder.
    
    Returns images that are NOT reserved/program-generated filenames.
    Limited to MAX_INPUT_REFS (4) images.
    """
    input_images_set = set()
    skipped = []

    for ext in ACCEPTED_EXTENSIONS:
        # Also check uppercase extensions for cross-platform compatibility
        for pattern in [f"*{ext}", f"*{ext.upper()}"]:
            for img_path in char_dir.glob(pattern):
                if is_reserved_filename(img_path.name):
                    continue  # Skip reserved filenames
                input_images_set.add(img_path)

    # Convert to list and sort by name for consistency
    input_images = sorted(input_images_set, key=lambda p: p.name.lower())
    
    # Limit to MAX_INPUT_REFS
    if len(input_images) > MAX_INPUT_REFS:
        skipped = input_images[MAX_INPUT_REFS:]
        input_images = input_images[:MAX_INPUT_REFS]
        print(f"  [WARN] Using first {MAX_INPUT_REFS} images. Skipped: {[p.name for p in skipped]}")
    
    return input_images


def encode_image_to_data_url(image_path: Path) -> str:
    """Encode image file to data URL for API.

    Args:
        image_path: Path to the image file

    Returns:
        Data URL string (data:mime;base64,...)
    """
    ext = image_path.suffix.lower()
    image_bytes = image_path.read_bytes()

    if ext in (".jpg", ".jpeg"):
        mime_type = "image/jpeg"
    elif ext == ".png":
        mime_type = "image/png"
    elif ext == ".webp":
        mime_type = "image/webp"
    else:
        mime_type = "image/png"

    data_b64 = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{data_b64}"


def get_aspect_template_path() -> Path:
    """Get path to blank 16:9 aspect ratio template."""
    workspace_root = Path(__file__).resolve().parent.parent
    template_path = workspace_root / "assets" / "aspect_templates" / "blank_16x9.png"

    if not template_path.exists():
        raise FileNotFoundError(
            f"Aspect template not found: {template_path}\n"
            "Run: py -c \"from PIL import Image; Image.new('RGB', (2560, 1440), 'black').save('assets/aspect_templates/blank_16x9.png')\""
        )

    return template_path


def get_character_reference_template_path() -> Optional[Path]:
    """Get path to the character reference template image (used as last input).

    Auto-resizing is now handled by encode_image_to_data_url(), so we can use
    the original file directly.
    """
    scripts_dir = Path(__file__).resolve().parent

    # Check for template (original or optimized)
    for filename in ["Character Reference Template.png",
                     "Character_Reference_Template_optimized.jpg"]:
        template_path = scripts_dir / filename
        if template_path.exists():
            return template_path

    return None


def generate_character_sheet(
    char_name: str,
    input_images: List[Path],
    api_key: str,
    aspect_template: Path = None,
    char_ref_template: Optional[Path] = None,
    style_info: Optional[Dict] = None
) -> Optional[bytes]:
    """Generate character reference sheet using Nano Banana Pro (Gemini 3 Pro Image) at 2K.

    Args:
        char_name: Character name for prompt
        input_images: List of input reference image paths
        api_key: Gemini API key
        aspect_template: (Unused - kept for compatibility) Path to blank 16:9 template
        char_ref_template: Path to character reference template (added as last input)
        style_info: Optional dict with style info from WORLD_BIBLE (tone, genre, era, etc.)

    Returns:
        Generated image bytes, or None on failure
    """
    # Build parts array for Gemini API
    parts: List[Dict] = []

    # Add input reference images
    for img_path in input_images:
        data_url = encode_image_to_data_url(img_path)
        # Parse data URL to get mime type and base64 data
        # Format: data:image/jpeg;base64,/9j/4AAQ...
        if data_url.startswith("data:"):
            header, b64_data = data_url.split(",", 1)
            mime_type = header.split(":")[1].split(";")[0]
        else:
            mime_type = "image/jpeg"
            b64_data = data_url

        parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": b64_data
            }
        })
        print(f"    + Input: {img_path.name}")

    # Add character reference template as last input
    if char_ref_template:
        data_url = encode_image_to_data_url(char_ref_template)
        if data_url.startswith("data:"):
            header, b64_data = data_url.split(",", 1)
            mime_type = header.split(":")[1].split(";")[0]
        else:
            mime_type = "image/jpeg"
            b64_data = data_url

        parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": b64_data
            }
        })
        print(f"    + Template: {char_ref_template.name}")
        template_fig = len(parts)
    else:
        template_fig = None

    # Build prompt referencing the input images
    figure_refs = ", ".join([f"image {i+1}" for i in range(len(input_images))])

    # Subject tag for labeling (uppercase, underscores to spaces)
    subject_tag = char_name.upper()

    # Include template reference in prompt if available
    template_instruction = ""
    if template_fig:
        template_instruction = f"""
LAYOUT REFERENCE:
Use the composition and layout style shown in image {template_fig} as a guide for arranging the subject views.
Follow the same professional reference sheet format with clear separation between views."""

    # Build style instruction from WORLD_BIBLE if available
    style_instruction = ""
    if style_info:
        style_parts = []
        if style_info.get("era"):
            style_parts.append(f"Era/Setting: {style_info['era']}")
        if style_info.get("tone"):
            tones = style_info["tone"] if isinstance(style_info["tone"], list) else [style_info["tone"]]
            style_parts.append(f"Tone: {', '.join(tones)}")
        if style_info.get("genre"):
            genres = style_info["genre"] if isinstance(style_info["genre"], list) else [style_info["genre"]]
            style_parts.append(f"Genre: {', '.join(genres)}")
        if style_info.get("visual_keywords"):
            style_parts.append(f"Visual Keywords: {', '.join(style_info['visual_keywords'])}")

        if style_parts:
            style_instruction = f"""
WORLD STYLE CONTEXT:
{chr(10).join('- ' + p for p in style_parts)}
Ensure the reference sheet reflects this visual style and aesthetic."""

    prompt = f"""Create a detailed professional REFERENCE SHEET for the subject "{char_name}".
{style_instruction}
REFERENCE SUBJECT:
Study the subject shown in {figure_refs} carefully. This is [{subject_tag}].
You must maintain EXACT fidelity to this subject's:
- Face structure, facial features, and expressions
- Body proportions, build, and posture
- Hair style, color, and texture
- Skin tone and complexion
- Clothing design, colors, and details
- Any accessories, props, or distinguishing features
- Overall art style and rendering quality

LAYOUT: Two rows in a 16:9 sheet

TOP ROW - HEAD/FACE ROTATION (6 frames, 1:1 square ratio each):
Arrange 6 close-up head shots in a horizontal row showing full head rotation:
1. FRONT - Face looking directly at camera
2. 3/4 LEFT - Face turned 45 degrees to the left
3. PROFILE LEFT - Face in full left profile (90 degrees)
4. BACK - Back of head view
5. PROFILE RIGHT - Face in full right profile (90 degrees)
6. 3/4 RIGHT - Face turned 45 degrees to the right

BOTTOM ROW - FULL BODY ROTATION (5 frames, 2:5 tall ratio each):
Arrange 5 full body shots (head to feet) in a horizontal row showing full body rotation:
1. FRONT - Full body facing camera, neutral standing pose
2. 3/4 LEFT - Full body at 45 degree angle to the left
3. BACK - Full body from behind
4. 3/4 RIGHT - Full body at 45 degree angle to the right
5. PROFILE - Full body side view (left or right profile)

LABELING REQUIREMENTS:
- Add a clear label "[{subject_tag}]" prominently at the top of the sheet
- Include the subject name "{char_name}" as a title
- Label each frame with its view angle (FRONT, 3/4 LEFT, PROFILE, BACK, etc.)
{template_instruction}

STYLE REQUIREMENTS:
- Clean white or light neutral background
- Maximum detail
- Subject must be IDENTICAL across all views - same identity, same outfit, same structure, same style
- Stay TRUE to the reference subject's identity - do not alter or reimagine
- All frames should have consistent scale and positioning"""

    # Append style suffix at the END of the prompt for visual consistency
    if style_info and style_info.get("style_suffix"):
        prompt = f"{prompt}\n\n|| Style: {style_info['style_suffix']}"

    # Add prompt as text part
    parts.append({"text": prompt})

    # Print summary of what's being sent
    print(f"\n{'='*60}")
    print("IMAGES BEING SENT:")
    for i, img_path in enumerate(input_images, 1):
        print(f"  Image {i}: {img_path.name}")
    if char_ref_template:
        print(f"  Image {len(input_images)+1}: {char_ref_template.name} (template)")
    print(f"{'='*60}")
    print("PROMPT:")
    print(f"{'='*60}")
    print(prompt)
    print(f"{'='*60}\n")

    # Use centralized nano_banana module for all Nano Banana API calls
    # Note: add_prefix=False for reference sheets (prefix is for scene generation)
    from nano_banana import NanoBananaClient

    try:
        # Get reference images (all parts except the text prompt at the end)
        ref_images = parts[:-1] if parts else []

        client = NanoBananaClient(api_key=api_key, timeout=300)
        response = client.generate(prompt, ref_images, aspect_ratio="16:9", add_prefix=False)

        if response.success:
            image_data, _ = response.images[0]
            return image_data
        else:
            print("  [ERROR] No image data in response")
            return None

    except Exception as e:
        print(f"  [ERROR] API call failed: {e}")
        return None


def create_labeled_image(image_path: Path, label: str, output_path: Path,
                         label_color: tuple = (255, 0, 0)) -> bool:
    """Create a labeled version of the image with text overlay.

    Style: Red background, bold black text, centered in box, top-right position.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("  [WARN] Pillow not installed, cannot create labeled image")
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
        print(f"  [WARN] Failed to create labeled image: {e}")
        return False


def create_mosaic(images: List[Path], output_path: Path, target_ratio: float = 16/9) -> bool:
    """Create a mosaic from multiple images at the target aspect ratio.

    Arranges images in a grid that best fits the target ratio.
    """
    try:
        from PIL import Image
    except ImportError:
        print("  [WARN] Pillow not installed, cannot create mosaic")
        return False

    if not images:
        return False

    try:
        # Open all images
        imgs = [Image.open(p) for p in images]
        n = len(imgs)

        # Determine grid layout based on count and target ratio
        # For 16:9, we want more columns than rows
        if n == 1:
            cols, rows = 1, 1
        elif n == 2:
            cols, rows = 2, 1
        elif n == 3:
            cols, rows = 3, 1
        elif n == 4:
            cols, rows = 2, 2  # 2x2 grid
        elif n <= 6:
            cols, rows = 3, 2
        else:
            cols, rows = 4, 2

        # Calculate cell size - aim for 2K output (2730x1536 for 16:9)
        output_width = 2730
        output_height = int(output_width / target_ratio)
        cell_width = output_width // cols
        cell_height = output_height // rows

        # Create output canvas
        mosaic = Image.new('RGB', (output_width, output_height), (255, 255, 255))

        # Place each image
        for idx, img in enumerate(imgs):
            if idx >= cols * rows:
                break  # Skip if more images than grid cells

            row = idx // cols
            col = idx % cols

            # Resize image to fit cell while maintaining aspect ratio
            img_ratio = img.width / img.height
            cell_ratio = cell_width / cell_height

            if img_ratio > cell_ratio:
                # Image is wider - fit to width
                new_width = cell_width
                new_height = int(cell_width / img_ratio)
            else:
                # Image is taller - fit to height
                new_height = cell_height
                new_width = int(cell_height * img_ratio)

            img_resized = img.resize((new_width, new_height), Image.LANCZOS)

            # Center in cell
            x = col * cell_width + (cell_width - new_width) // 2
            y = row * cell_height + (cell_height - new_height) // 2

            mosaic.paste(img_resized, (x, y))

        # Save mosaic
        mosaic.save(output_path, quality=95)
        return True

    except Exception as e:
        print(f"  [WARN] Failed to create mosaic: {e}")
        return False


def prepare_labeled_inputs(char_dir: Path, char_name: str, input_images: List[Path]) -> Optional[Path]:
    """Create labeled inputs and mosaic if no labeled reference exists.

    Returns path to mosaic image, or None if failed.
    """
    char_id = char_dir.name
    char_tag = f"[{char_id.upper()}]"

    # Check if labeled reference already exists
    for ext in ACCEPTED_EXTENSIONS:
        labeled_ref = char_dir / f"reference_labeled{ext}"
        if labeled_ref.exists():
            print(f"  Using existing labeled reference: {labeled_ref.name}")
            return labeled_ref

    # No labeled reference - create labeled inputs folder
    labeled_dir = char_dir / "labeled_inputs"
    labeled_dir.mkdir(exist_ok=True)

    # Label each input image
    labeled_images = []
    for img_path in input_images:
        labeled_path = labeled_dir / f"{img_path.stem}_labeled{img_path.suffix}"

        if labeled_path.exists():
            print(f"    Using cached: {labeled_path.name}")
            labeled_images.append(labeled_path)
        else:
            print(f"    Labeling: {img_path.name}")
            if create_labeled_image(img_path, char_tag, labeled_path):
                labeled_images.append(labeled_path)
            else:
                # Fall back to original if labeling fails
                labeled_images.append(img_path)

    if not labeled_images:
        return None

    # Create mosaic from labeled images
    mosaic_path = labeled_dir / f"{char_id}_input_mosaic.png"
    if mosaic_path.exists() and not any(
        img.stat().st_mtime > mosaic_path.stat().st_mtime for img in labeled_images
    ):
        print(f"    Using cached mosaic: {mosaic_path.name}")
        return mosaic_path

    print(f"    Creating mosaic from {len(labeled_images)} images...")
    if create_mosaic(labeled_images, mosaic_path):
        return mosaic_path

    # Fall back to first labeled image if mosaic fails
    return labeled_images[0] if labeled_images else None


def archive_previous_assets(char_dir: Path, char_id: str) -> int:
    """Archive previous generated assets before regeneration.

    Moves labeled_inputs folder and character reference sheets to timestamped archive.
    Returns count of archived items.
    """
    from archive_utils import archive_folder, archive_file

    # Items to archive
    labeled_dir = char_dir / "labeled_inputs"
    archived_count = 0

    # Archive labeled_inputs folder
    if labeled_dir.exists() and any(labeled_dir.iterdir()):
        archive_folder(labeled_dir, subfolder="archive", verbose=True)
        archived_count += 1

    # Archive character reference sheets
    for ext in ACCEPTED_EXTENSIONS:
        sheet_path = char_dir / f"{char_id}_character_reference_sheet{ext}"
        if sheet_path.exists():
            archive_file(sheet_path, subfolder="archive", verbose=True)
            archived_count += 1

    return archived_count


def load_world_bible_style(project_dir: Path) -> Optional[Dict]:
    """Load style information from WORLD_BIBLE.json.

    Returns a dict with era, tone, genre, visual_keywords, and style_suffix if available.
    The style_suffix is a concise phrase to append to ALL image prompts for visual consistency.
    """
    # Try to find WORLD_BIBLE.json
    world_bible_path = project_dir / "inputs" / "script" / "WORLD_BIBLE.json"
    if not world_bible_path.exists():
        # Try flat structure
        world_bible_path = project_dir / "script" / "WORLD_BIBLE.json"

    if not world_bible_path.exists():
        return None

    try:
        world_bible = json.loads(world_bible_path.read_text(encoding="utf-8"))

        style_info = {}

        # Extract era from temporal_setting
        temporal = world_bible.get("temporal_setting", {})
        if temporal.get("era"):
            style_info["era"] = temporal["era"]

        # Extract tone and genre
        if world_bible.get("tone"):
            style_info["tone"] = world_bible["tone"]
        if world_bible.get("genre"):
            style_info["genre"] = world_bible["genre"]

        # Extract visual_style fields (new schema)
        visual_style = world_bible.get("visual_style", {})
        if isinstance(visual_style, dict):
            # Get the style_suffix - this is the key field for prompt suffixing
            if visual_style.get("style_suffix"):
                style_info["style_suffix"] = visual_style["style_suffix"]
            else:
                # Build a fallback suffix from other visual_style fields
                suffix_parts = []
                if visual_style.get("art_direction"):
                    suffix_parts.append(visual_style["art_direction"])
                if visual_style.get("rendering"):
                    suffix_parts.append(visual_style["rendering"])
                if visual_style.get("color_palette"):
                    suffix_parts.append(visual_style["color_palette"])
                if visual_style.get("lighting_style"):
                    suffix_parts.append(visual_style["lighting_style"])
                if suffix_parts:
                    style_info["style_suffix"] = ", ".join(suffix_parts)

            # Also store individual fields for context
            for field in ["art_direction", "rendering", "color_palette", "lighting_style"]:
                if visual_style.get(field):
                    style_info[field] = visual_style[field]

        # Collect visual keywords from all characters and locations
        visual_keywords = set()
        for char in world_bible.get("characters", []):
            for kw in char.get("visual_keywords", []):
                visual_keywords.add(kw)
        for loc in world_bible.get("locations", []):
            for kw in loc.get("visual_keywords", []):
                visual_keywords.add(kw)

        if visual_keywords:
            # Limit to first 10 keywords to keep prompt reasonable
            style_info["visual_keywords"] = list(visual_keywords)[:10]

        # If no style_suffix yet, build one from genre/tone as fallback
        if not style_info.get("style_suffix"):
            fallback_parts = []
            if style_info.get("genre"):
                genres = style_info["genre"] if isinstance(style_info["genre"], list) else [style_info["genre"]]
                fallback_parts.extend(genres[:2])
            if style_info.get("tone"):
                tones = style_info["tone"] if isinstance(style_info["tone"], list) else [style_info["tone"]]
                fallback_parts.extend(tones[:2])
            if fallback_parts:
                style_info["style_suffix"] = ", ".join(fallback_parts) + " style"

        return style_info if style_info else None

    except (json.JSONDecodeError, Exception) as e:
        print(f"  [WARN] Could not load WORLD_BIBLE style: {e}")
        return None


def load_world_bible(project_dir: Path) -> Optional[Dict]:
    """Load the full WORLD_BIBLE.json."""
    world_bible_path = project_dir / "inputs" / "script" / "WORLD_BIBLE.json"
    if not world_bible_path.exists():
        world_bible_path = project_dir / "script" / "WORLD_BIBLE.json"

    if not world_bible_path.exists():
        return None

    try:
        return json.loads(world_bible_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def find_character_in_world_bible(world_bible: Dict, folder_name: str) -> Optional[Dict]:
    """Find a character in WORLD_BIBLE by matching folder name to character id or name.

    Matches folder_name (e.g., 'mei', 'general_zhang') against:
    - Character id (e.g., 'CHAR_MEI')
    - Character name (e.g., 'Mei (The Strategist)')
    """
    if not world_bible:
        return None

    folder_lower = folder_name.lower().replace("_", " ")

    for char in world_bible.get("characters", []):
        # Match by id (e.g., CHAR_MEI -> mei)
        char_id = char.get("id", "").lower().replace("char_", "")
        if char_id and char_id == folder_lower.replace(" ", ""):
            return char

        # Match by name (e.g., "Mei (The Strategist)" -> mei)
        char_name = char.get("name", "").lower()
        # Extract first word or name before parenthesis
        name_parts = char_name.split("(")[0].strip().split()
        if name_parts and name_parts[0] == folder_lower.split()[0]:
            return char

        # Match full folder name against full name
        if folder_lower in char_name or char_name.startswith(folder_lower):
            return char

    return None


def find_location_in_world_bible(world_bible: Dict, folder_name: str) -> Optional[Dict]:
    """Find a location in WORLD_BIBLE by matching folder name to location id or name.

    Matches folder_name (e.g., 'alleyway', 'grand_bazaar') against:
    - Location id (e.g., 'LOC_ALLEYWAY')
    - Location name (e.g., 'The Grand Bazaar')
    """
    if not world_bible:
        return None

    folder_lower = folder_name.lower().replace("_", " ")

    for loc in world_bible.get("locations", []):
        # Match by id (e.g., LOC_ALLEYWAY -> alleyway)
        loc_id = loc.get("id", "").lower().replace("loc_", "")
        if loc_id and loc_id == folder_lower.replace(" ", "_"):
            return loc
        if loc_id and loc_id.replace("_", " ") == folder_lower:
            return loc

        # Match by name
        loc_name = loc.get("name", "").lower()
        if folder_lower in loc_name or loc_name.startswith(folder_lower):
            return loc

    return None


# Direction mappings for location reference generation
DIRECTION_INFO = {
    "N": {"name": "North", "rotation_prompt": "facing north"},
    "E": {"name": "East", "rotation_prompt": "rotated 90 degrees right, facing east"},
    "S": {"name": "South", "rotation_prompt": "rotated 180 degrees, facing south"},
    "W": {"name": "West", "rotation_prompt": "rotated 90 degrees left, facing west"},
}


def generate_directional_location_images(
    loc_name: str,
    loc_info: Dict,
    output_dir: Path,
    api_key: str,
    style_info: Optional[Dict] = None,
    input_images: List[Path] = None
) -> List[Tuple[Path, str]]:
    """Generate 4 directional reference images for a location.

    Creates North, East, South, West views of the location.
    - North is generated first from description or input images
    - E/S/W are generated using North image as reference with rotation prompts

    Args:
        loc_name: Location name for prompts
        loc_info: Location info from WORLD_BIBLE with directional_views
        output_dir: Directory to save images
        api_key: Gemini API key
        style_info: Optional style info from WORLD_BIBLE
        input_images: Optional list of input reference images

    Returns:
        List of (path, direction_tag) tuples for generated images
    """
    from nano_banana import NanoBananaClient

    generated = []
    client = NanoBananaClient(api_key=api_key, timeout=180)

    # Get location details
    description = loc_info.get("description", "")
    atmosphere = loc_info.get("atmosphere", "")
    visual_keywords = loc_info.get("visual_keywords", [])
    directional_views = loc_info.get("directional_views", {})
    period_details = loc_info.get("period_details", {})

    # Build style context and get style suffix
    style_context = ""
    style_suffix = ""
    if style_info:
        parts = []
        if style_info.get("era"):
            parts.append(f"Era: {style_info['era']}")
        if style_info.get("tone"):
            tones = style_info["tone"] if isinstance(style_info["tone"], list) else [style_info["tone"]]
            parts.append(f"Tone: {', '.join(tones)}")
        if style_info.get("genre"):
            genres = style_info["genre"] if isinstance(style_info["genre"], list) else [style_info["genre"]]
            parts.append(f"Genre: {', '.join(genres)}")
        if parts:
            style_context = f"Style: {'; '.join(parts)}. "
        # Get style suffix for appending to prompts
        style_suffix = style_info.get("style_suffix", "")

    visual_desc = ", ".join(visual_keywords) if visual_keywords else ""
    arch_style = period_details.get("architecture", "")
    lighting = period_details.get("lighting", "")

    # Create folder name for output files
    folder_name = output_dir.name

    # Step 1: Generate NORTH view first
    north_view_desc = directional_views.get("north", "")
    north_path = output_dir / f"{folder_name}_dir_n.png"

    # Build reference images for North generation
    ref_images = []
    if input_images:
        for img_path in input_images[:3]:
            data_url = encode_image_to_data_url(img_path)
            if data_url.startswith("data:"):
                header, b64_data = data_url.split(",", 1)
                mime_type = header.split(":")[1].split(";")[0]
            else:
                mime_type = "image/jpeg"
                b64_data = data_url
            ref_images.append({"data": b64_data, "mime_type": mime_type})

    north_prompt = f"""Create a cinematic establishing shot of "{loc_name}" facing NORTH.

LOCATION: {description}
ATMOSPHERE: {atmosphere}
{f"NORTH VIEW: {north_view_desc}" if north_view_desc else ""}
{f"ARCHITECTURE: {arch_style}" if arch_style else ""}
{f"LIGHTING: {lighting}" if lighting else ""}
{f"VISUAL DETAILS: {visual_desc}" if visual_desc else ""}
{style_context}

REQUIREMENTS:
- Wide establishing shot showing the full environment
- Camera facing NORTH direction
- High quality cinematic composition
- 16:9 aspect ratio
- Consistent with the location's period and atmosphere"""

    # Append style suffix at the END of the prompt for visual consistency
    if style_suffix:
        north_prompt = f"{north_prompt}\n\n|| Style: {style_suffix}"

    print(f"    Generating NORTH view...")
    try:
        response = client.generate(north_prompt, ref_images if ref_images else None,
                                   aspect_ratio="16:9", add_prefix=False)
        if response.success and response.images:
            img_bytes, _ = response.images[0]
            north_path.write_bytes(img_bytes)
            generated.append((north_path, f"LOC_{folder_name.upper()}_DIR_N"))
            print(f"      ✓ Saved: {north_path.name}")
        else:
            print(f"      [WARN] Failed to generate NORTH view")
            return generated
    except Exception as e:
        print(f"      [ERROR] NORTH generation failed: {e}")
        return generated

    # Step 2: Generate E, S, W views using NORTH as reference
    # Encode the north image for use as reference
    north_data_url = encode_image_to_data_url(north_path)
    if north_data_url.startswith("data:"):
        header, north_b64 = north_data_url.split(",", 1)
        north_mime = header.split(":")[1].split(";")[0]
    else:
        north_mime = "image/png"
        north_b64 = north_data_url

    north_ref = [{"data": north_b64, "mime_type": north_mime}]

    for direction in ["E", "S", "W"]:
        dir_info = DIRECTION_INFO[direction]
        dir_view_desc = directional_views.get(dir_info["name"].lower(), "")
        dir_path = output_dir / f"{folder_name}_dir_{direction.lower()}.png"

        # Map direction to relative rotation from north
        if direction == "E":
            rotation_desc = "Turn 90 degrees RIGHT from the north view"
        elif direction == "S":
            rotation_desc = "Turn 180 degrees from the north view (opposite direction)"
        else:  # W
            rotation_desc = "Turn 90 degrees LEFT from the north view"

        dir_prompt = f"""Get a new angle of this scene facing {dir_info["name"].upper()}.

REFERENCE: The first image shows this location facing NORTH.
TASK: {rotation_desc} to show the {dir_info["name"]} view of the same location.

{f"{dir_info['name'].upper()} VIEW: {dir_view_desc}" if dir_view_desc else ""}
LOCATION: {description}
{style_context}

REQUIREMENTS:
- Same location, different camera direction
- Maintain consistent architecture, lighting, and atmosphere
- Camera now facing {dir_info["name"].upper()}
- High quality cinematic composition
- 16:9 aspect ratio"""

        print(f"    Generating {dir_info['name'].upper()} view...")
        try:
            response = client.generate(dir_prompt, north_ref, aspect_ratio="16:9", add_prefix=False)
            if response.success and response.images:
                img_bytes, _ = response.images[0]
                dir_path.write_bytes(img_bytes)
                generated.append((dir_path, f"LOC_{folder_name.upper()}_DIR_{direction}"))
                print(f"      ✓ Saved: {dir_path.name}")
            else:
                print(f"      [WARN] Failed to generate {dir_info['name']} view")
        except Exception as e:
            print(f"      [ERROR] {dir_info['name']} generation failed: {e}")

    return generated


def generate_initial_character_images(
    char_name: str,
    char_info: Dict,
    output_dir: Path,
    api_key: str,
    style_info: Optional[Dict] = None,
    num_images: int = 3
) -> List[Path]:
    """Generate initial character reference images from WORLD_BIBLE description.

    Uses text-to-image to create initial reference images that can then be used
    to generate the full reference sheet.

    Returns list of generated image paths.
    """
    from nano_banana import NanoBananaClient

    # Build character description from WORLD_BIBLE
    description = char_info.get("description", "")
    visual_keywords = char_info.get("visual_keywords", [])
    role = char_info.get("role", "")

    # Build style context
    style_context = ""
    if style_info:
        parts = []
        if style_info.get("era"):
            parts.append(style_info["era"])
        if style_info.get("tone"):
            tones = style_info["tone"] if isinstance(style_info["tone"], list) else [style_info["tone"]]
            parts.append(", ".join(tones[:3]))
        if style_info.get("genre"):
            genres = style_info["genre"] if isinstance(style_info["genre"], list) else [style_info["genre"]]
            parts.append(", ".join(genres[:2]))
        if parts:
            style_context = f"Style: {'; '.join(parts)}. "

    visual_desc = ", ".join(visual_keywords) if visual_keywords else ""

    generated_paths = []
    client = NanoBananaClient(api_key=api_key, timeout=180)

    # Generate multiple reference images with different poses/angles
    poses = [
        "portrait, front view, looking at camera",
        "three-quarter view, slight turn, natural pose",
        "full body shot, standing pose, neutral background"
    ]

    # Get style suffix for appending to prompts
    style_suffix = style_info.get("style_suffix", "") if style_info else ""

    for i, pose in enumerate(poses[:num_images]):
        prompt = f"""Create a detailed character portrait of {char_name}.

CHARACTER DESCRIPTION:
{description}

VISUAL DETAILS: {visual_desc}
ROLE: {role}
{style_context}

SHOT: {pose}

REQUIREMENTS:
- High quality, detailed rendering
- Consistent character design
- Clean background
- Cinematic lighting
- Professional character art style"""

        # Append style suffix at the END of the prompt for visual consistency
        if style_suffix:
            prompt = f"{prompt}\n\n|| Style: {style_suffix}"

        print(f"    Generating initial image {i+1}/{num_images}: {pose.split(',')[0]}...")

        try:
            response = client.generate(prompt, None, aspect_ratio="1:1", add_prefix=False)

            if response.success and response.images:
                img_bytes, _ = response.images[0]
                output_path = output_dir / f"generated_ref_{i+1}.png"
                output_path.write_bytes(img_bytes)
                generated_paths.append(output_path)
                print(f"      ✓ Saved: {output_path.name}")
            else:
                print(f"      [WARN] Failed to generate image {i+1}")
        except Exception as e:
            print(f"      [ERROR] Generation failed: {e}")

    return generated_paths


def process_character(char_dir: Path, api_key: str, aspect_template: Path,
                      char_ref_template: Optional[Path] = None,
                      force: bool = False,
                      style_info: Optional[Dict] = None,
                      world_bible: Optional[Dict] = None) -> bool:
    """Process a single character folder.

    Args:
        char_dir: Path to the character/subject folder
        api_key: Gemini API key
        aspect_template: Path to aspect ratio template (unused, kept for compatibility)
        char_ref_template: Path to character reference template
        force: If True, regenerate even if sheet exists
        style_info: Optional style info from WORLD_BIBLE
        world_bible: Optional full WORLD_BIBLE dict for character lookup

    Returns True if character sheet was generated successfully.
    """
    char_id = char_dir.name
    char_name = char_id.replace("_", " ").title()

    # Check for existing character sheet
    sheet_path = char_dir / f"{char_id}_character_reference_sheet.png"
    if sheet_path.exists() and not force:
        print(f"[SKIP] {char_name}: Reference sheet exists (use --force to regenerate)")
        return True

    # Archive previous assets if force regenerating
    if force:
        archived = archive_previous_assets(char_dir, char_id)
        if archived > 0:
            print(f"  [ARCHIVE] Moved {archived} previous asset(s) to archive/")

    # Get input images
    input_images = get_input_images(char_dir)

    if not input_images:
        # No input images - try to generate from WORLD_BIBLE description
        if world_bible:
            char_info = find_character_in_world_bible(world_bible, char_id)
            if char_info:
                print(f"[GEN] {char_name}: No images found, generating from WORLD_BIBLE description...")
                print(f"      Character: {char_info.get('name', char_name)}")
                print(f"      Role: {char_info.get('role', 'Unknown')}")

                # Generate initial reference images from description
                generated_images = generate_initial_character_images(
                    char_name, char_info, char_dir, api_key, style_info, num_images=3
                )

                if generated_images:
                    input_images = generated_images
                    print(f"      Generated {len(input_images)} initial reference image(s)")
                else:
                    print(f"  [FAIL] Could not generate initial images from description")
                    return False
            else:
                print(f"[SKIP] {char_name}: No input images and not found in WORLD_BIBLE")
                return False
        else:
            print(f"[SKIP] {char_name}: No input reference images found")
            print(f"       Add images to: {char_dir}")
            print(f"       (Avoid reserved names: reference.*, reference_labeled.*, *_character_reference_sheet.*)")
            return False

    print(f"[GEN] {char_name}: Using {len(input_images)} input image(s)")

    # Prepare labeled inputs and mosaic
    mosaic_path = prepare_labeled_inputs(char_dir, char_name, input_images)
    if mosaic_path:
        # Use mosaic as the single input image
        generation_inputs = [mosaic_path]
        print(f"    Using mosaic as input: {mosaic_path.name}")
    else:
        # Fall back to original inputs
        generation_inputs = input_images

    # Generate reference sheet (try with template first, then without if flagged)
    start_time = datetime.now()
    image_data = generate_character_sheet(
        char_name, generation_inputs, api_key, aspect_template, char_ref_template, style_info
    )

    # If failed and we used a template, retry without it (may be content-flagged)
    if image_data is None and char_ref_template:
        print(f"  [RETRY] Attempting without reference template...")
        image_data = generate_character_sheet(
            char_name, generation_inputs, api_key, aspect_template, None, style_info
        )

    elapsed = (datetime.now() - start_time).total_seconds()

    if image_data:
        sheet_path.write_bytes(image_data)
        print(f"  [OK] Saved: {sheet_path.name} ({elapsed:.1f}s)")
        return True
    else:
        print(f"  [FAIL] Could not generate reference sheet")
        return False


def process_location(loc_dir: Path, api_key: str, force: bool = False,
                     style_info: Optional[Dict] = None,
                     world_bible: Optional[Dict] = None) -> bool:
    """Process a single location folder to generate 4 directional reference images.

    Args:
        loc_dir: Path to the location/environment folder
        api_key: Gemini API key
        force: If True, regenerate even if images exist
        style_info: Optional style info from WORLD_BIBLE
        world_bible: Optional full WORLD_BIBLE dict for location lookup

    Returns True if directional images were generated successfully.
    """
    loc_id = loc_dir.name
    loc_name = loc_id.replace("_", " ").title()

    # Check for existing directional images
    existing_dirs = []
    for direction in ["n", "e", "s", "w"]:
        dir_path = loc_dir / f"{loc_id}_dir_{direction}.png"
        if dir_path.exists():
            existing_dirs.append(direction.upper())

    if len(existing_dirs) == 4 and not force:
        print(f"[SKIP] {loc_name}: All 4 directional images exist (use --force to regenerate)")
        return True

    if existing_dirs and not force:
        print(f"[PARTIAL] {loc_name}: Has {len(existing_dirs)}/4 directions ({', '.join(existing_dirs)})")

    # Archive previous assets if force regenerating
    if force and existing_dirs:
        archived = archive_previous_assets(loc_dir, loc_id)
        if archived > 0:
            print(f"  [ARCHIVE] Moved {archived} previous asset(s) to archive/")

    # Get input images
    input_images = get_input_images(loc_dir)

    # Try to find location in WORLD_BIBLE
    loc_info = None
    if world_bible:
        loc_info = find_location_in_world_bible(world_bible, loc_id)

    if not loc_info and not input_images:
        print(f"[SKIP] {loc_name}: No input images and not found in WORLD_BIBLE")
        return False

    if not loc_info:
        # Create minimal loc_info from folder name
        loc_info = {
            "name": loc_name,
            "description": f"A location called {loc_name}",
            "directional_views": {}
        }

    print(f"[GEN] {loc_name}: Generating 4 directional reference images...")
    if input_images:
        print(f"      Using {len(input_images)} input image(s) as reference")

    # Generate directional images
    start_time = datetime.now()
    generated = generate_directional_location_images(
        loc_name, loc_info, loc_dir, api_key, style_info, input_images
    )
    elapsed = (datetime.now() - start_time).total_seconds()

    if generated:
        print(f"  [OK] Generated {len(generated)}/4 directional images ({elapsed:.1f}s)")
        return len(generated) == 4
    else:
        print(f"  [FAIL] Could not generate directional images")
        return False


def process_project(project: ProjectConfig, force: bool = False,
                    skip_characters: bool = False, skip_locations: bool = False) -> None:
    """Process all characters and locations in a project."""

    api_key = project.get_api_key()  # Use Gemini API key
    aspect_template = get_aspect_template_path()  # Kept for compatibility
    char_ref_template = get_character_reference_template_path()

    # Load style info and full WORLD_BIBLE
    style_info = load_world_bible_style(project.project_dir)
    world_bible = load_world_bible(project.project_dir)

    print(f"\n{'='*60}")
    print(f"  GENERATE REFERENCE SHEETS (2K)")
    print(f"  Using: Nano Banana Pro (Gemini 3 Pro Image)")
    print(f"  Project: {project.project_name}")
    print(f"{'='*60}")

    if char_ref_template:
        print(f"  Using template: {char_ref_template.name}")
    else:
        print(f"  No reference template found in scripts/")

    if style_info:
        print(f"  Style from WORLD_BIBLE: {style_info.get('era', 'N/A')}")

    if world_bible:
        char_count = len(world_bible.get("characters", []))
        loc_count = len(world_bible.get("locations", []))
        print(f"  WORLD_BIBLE loaded: {char_count} characters, {loc_count} locations defined")
    print()

    char_success = 0
    char_failed = 0
    loc_success = 0
    loc_failed = 0

    # Process characters
    if not skip_characters:
        if not project.characters_dir.is_dir():
            print(f"[WARN] Characters directory not found: {project.characters_dir}")
        else:
            print(f"\n--- PROCESSING CHARACTERS ---")
            for char_dir in sorted(project.characters_dir.iterdir()):
                if not char_dir.is_dir():
                    continue

                result = process_character(
                    char_dir, api_key, aspect_template, char_ref_template, force, style_info, world_bible
                )
                if result:
                    char_success += 1
                else:
                    char_failed += 1

    # Process locations/environments
    if not skip_locations:
        env_dir = project.project_dir / "inputs" / "environment"
        if not env_dir.exists():
            env_dir = project.project_dir / "environment"

        if not env_dir.is_dir():
            print(f"[WARN] Environment directory not found: {env_dir}")
        else:
            print(f"\n--- PROCESSING LOCATIONS (4-Directional) ---")
            for loc_dir in sorted(env_dir.iterdir()):
                if not loc_dir.is_dir():
                    continue

                result = process_location(
                    loc_dir, api_key, force, style_info, world_bible
                )
                if result:
                    loc_success += 1
                else:
                    loc_failed += 1

    print(f"\n{'='*60}")
    print(f"  COMPLETE:")
    print(f"    Characters: {char_success} generated, {char_failed} failed")
    print(f"    Locations:  {loc_success} generated, {loc_failed} failed")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    force = "--force" in sys.argv
    skip_chars = "--skip-characters" in sys.argv or "--locations-only" in sys.argv
    skip_locs = "--skip-locations" in sys.argv or "--characters-only" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]

    if not args:
        print("Usage: python generate_characters.py <project_name> [options]")
        print("\nThis generates reference images using Nano Banana Pro (Gemini 3 Pro Image):")
        print("  - Characters: 16:9 character reference sheets at 2K")
        print("  - Locations: 4 directional views (N/E/S/W) at 2K each")
        print("\nOptions:")
        print("  --force            Regenerate even if images exist")
        print("  --characters-only  Only process characters, skip locations")
        print("  --locations-only   Only process locations, skip characters")
        print(f"\nMax input images per subject: {MAX_INPUT_REFS}")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)

    config = ProjectConfig(args[0])
    config.print_status()

    process_project(config, force=force, skip_characters=skip_chars, skip_locations=skip_locs)

