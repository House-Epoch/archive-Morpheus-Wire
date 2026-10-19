#!/usr/bin/env python3
"""Moodboard Mosaic Generator - Core function for style reference handling.

Creates tagged mosaic images from style_reference_moodboard folder.
Outputs 2K resolution images optimized for Nano Banana (Gemini) generation.

Dimensions:
- 16:9 → 2560x1440 (landscape)
- 9:16 → 1440x2560 (portrait)

Usage:
    from moodboard_mosaic import create_moodboard_mosaic
    
    # Generate both aspect ratios
    paths = create_moodboard_mosaic(project_config)
    
    # Or generate specific aspect ratio
    path_16_9 = create_moodboard_mosaic(project_config, aspect_ratio="16:9")
    path_9_16 = create_moodboard_mosaic(project_config, aspect_ratio="9:16")
    
CLI:
    python moodboard_mosaic.py <project_name> [--aspect 16:9|9:16|both]
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import List, Optional, Tuple, TYPE_CHECKING

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("[ERROR] Pillow not installed. Run: pip install Pillow")
    sys.exit(1)

if TYPE_CHECKING:
    from project_config import ProjectConfig

# 2K dimensions for Nano Banana
DIMENSIONS = {
    "16:9": (2560, 1440),
    "9:16": (1440, 2560),
}

# Tag label settings
TAG_TEXT = "STYLE MOOD REFERENCE"
TAG_COLOR = (255, 165, 0)  # Orange
TAG_BG_COLOR = (0, 0, 0, 180)  # Semi-transparent black
TAG_PADDING = 20
TAG_FONT_SIZE = 36


def get_image_files(folder: Path) -> List[Path]:
    """Get all valid image files from a folder."""
    extensions = {".jpg", ".jpeg", ".png", ".webp"}
    images = []
    
    if not folder.is_dir():
        return images
    
    for f in folder.iterdir():
        if f.is_file() and f.suffix.lower() in extensions:
            # Skip already generated mosaics and labeled images
            if "_mosaic_" in f.stem or f.stem.endswith("_labeled"):
                continue
            # Skip README files
            if f.stem.lower() == "readme":
                continue
            images.append(f)
    
    return sorted(images)


def calculate_grid(num_images: int, target_width: int, target_height: int) -> Tuple[int, int]:
    """Calculate optimal grid dimensions for the mosaic.
    
    Returns (cols, rows) that best fit the target aspect ratio.
    """
    if num_images == 0:
        return (0, 0)
    if num_images == 1:
        return (1, 1)
    
    target_ratio = target_width / target_height
    
    best_cols, best_rows = 1, num_images
    best_diff = float('inf')
    
    for cols in range(1, num_images + 1):
        rows = math.ceil(num_images / cols)
        grid_ratio = cols / rows
        diff = abs(grid_ratio - target_ratio)
        
        if diff < best_diff:
            best_diff = diff
            best_cols, best_rows = cols, rows
    
    return (best_cols, best_rows)


def resize_to_fill(img: Image.Image, target_width: int, target_height: int) -> Image.Image:
    """Resize and crop image to fill target dimensions (center crop)."""
    img_ratio = img.width / img.height
    target_ratio = target_width / target_height
    
    if img_ratio > target_ratio:
        # Image is wider - fit height, crop width
        new_height = target_height
        new_width = int(new_height * img_ratio)
    else:
        # Image is taller - fit width, crop height
        new_width = target_width
        new_height = int(new_width / img_ratio)
    
    # Resize
    img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
    
    # Center crop
    left = (new_width - target_width) // 2
    top = (new_height - target_height) // 2
    right = left + target_width
    bottom = top + target_height
    
    return img.crop((left, top, right, bottom))


def add_tag_label(img: Image.Image, text: str = TAG_TEXT) -> Image.Image:
    """Add a tag label to the bottom of the image."""
    draw = ImageDraw.Draw(img, 'RGBA')
    
    # Try to load a font, fall back to default
    try:
        font = ImageFont.truetype("arial.ttf", TAG_FONT_SIZE)
    except (OSError, IOError):
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", TAG_FONT_SIZE)
        except (OSError, IOError):
            font = ImageFont.load_default()
    
    # Calculate text size
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    
    # Position at bottom center
    x = (img.width - text_width) // 2
    y = img.height - text_height - TAG_PADDING * 2
    
    # Draw background rectangle
    bg_rect = [
        x - TAG_PADDING,
        y - TAG_PADDING // 2,
        x + text_width + TAG_PADDING,
        y + text_height + TAG_PADDING // 2
    ]
    draw.rectangle(bg_rect, fill=TAG_BG_COLOR)
    
    # Draw text
    draw.text((x, y), text, font=font, fill=TAG_COLOR)
    
    return img


def create_mosaic(images: List[Path], width: int, height: int) -> Optional[Image.Image]:
    """Create a mosaic from a list of image paths."""
    if not images:
        return None
    
    num_images = len(images)
    cols, rows = calculate_grid(num_images, width, height)
    
    if cols == 0 or rows == 0:
        return None
    
    # Calculate cell dimensions
    cell_width = width // cols
    cell_height = height // rows
    
    # Create base canvas
    mosaic = Image.new('RGB', (width, height), (30, 30, 30))
    
    # Place images
    for idx, img_path in enumerate(images):
        if idx >= cols * rows:
            break
        
        row = idx // cols
        col = idx % cols
        
        try:
            with Image.open(img_path) as img:
                # Convert to RGB if necessary
                if img.mode in ('RGBA', 'P'):
                    img = img.convert('RGB')
                
                # Resize to fill cell
                cell_img = resize_to_fill(img, cell_width, cell_height)
                
                # Calculate position
                x = col * cell_width
                y = row * cell_height
                
                # Paste into mosaic
                mosaic.paste(cell_img, (x, y))
                
        except Exception as e:
            print(f"[WARN] Failed to process {img_path.name}: {e}")
            continue
    
    return mosaic


def create_moodboard_mosaic(
    project: "ProjectConfig",
    aspect_ratio: str = "both",
    add_label: bool = True
) -> dict:
    """Create moodboard mosaic image(s) from style_reference_moodboard folder.
    
    Args:
        project: ProjectConfig instance
        aspect_ratio: "16:9", "9:16", or "both"
        add_label: Whether to add the [STYLE MOOD REFERENCE] tag label
    
    Returns:
        dict with keys "16:9" and/or "9:16" containing output Path or None
    """
    results = {}
    
    # Get source images
    images = get_image_files(project.style_moodboard_dir)
    
    if not images:
        print(f"[INFO] No images found in {project.style_moodboard_dir}")
        return {"16:9": None, "9:16": None}
    
    print(f"[INFO] Found {len(images)} images for mosaic")
    
    ratios_to_generate = []
    if aspect_ratio == "both":
        ratios_to_generate = ["16:9", "9:16"]
    elif aspect_ratio in DIMENSIONS:
        ratios_to_generate = [aspect_ratio]
    else:
        print(f"[ERROR] Invalid aspect ratio: {aspect_ratio}")
        return {"16:9": None, "9:16": None}
    
    for ratio in ratios_to_generate:
        width, height = DIMENSIONS[ratio]
        ratio_safe = ratio.replace(":", "x")
        
        print(f"[INFO] Creating {ratio} mosaic ({width}x{height})...")
        
        mosaic = create_mosaic(images, width, height)
        
        if mosaic is None:
            results[ratio] = None
            continue
        
        if add_label:
            mosaic = add_tag_label(mosaic)
        
        # Save output
        output_name = f"style_moodboard_mosaic_{ratio_safe}.jpg"
        output_path = project.style_moodboard_dir / output_name
        
        mosaic.save(output_path, "JPEG", quality=95)
        print(f"[SUCCESS] Saved: {output_path}")
        
        results[ratio] = output_path
    
    return results


def get_mosaic_for_generation(
    project: "ProjectConfig",
    aspect_ratio: str = "16:9",
    regenerate: bool = False
) -> Optional[Path]:
    """Get or create a mosaic for use in image generation.
    
    This is the main entry point for other scripts to get the moodboard mosaic.
    
    Args:
        project: ProjectConfig instance
        aspect_ratio: "16:9" or "9:16"
        regenerate: If True, regenerate even if mosaic exists
    
    Returns:
        Path to mosaic image, or None if no source images
    """
    if aspect_ratio not in DIMENSIONS:
        print(f"[ERROR] Invalid aspect ratio: {aspect_ratio}")
        return None
    
    ratio_safe = aspect_ratio.replace(":", "x")
    mosaic_path = project.style_moodboard_dir / f"style_moodboard_mosaic_{ratio_safe}.jpg"
    
    # Check if mosaic already exists and is newer than source images
    if mosaic_path.exists() and not regenerate:
        source_images = get_image_files(project.style_moodboard_dir)
        if source_images:
            mosaic_mtime = mosaic_path.stat().st_mtime
            newest_source = max(img.stat().st_mtime for img in source_images)
            
            if mosaic_mtime >= newest_source:
                print(f"[INFO] Using existing mosaic: {mosaic_path.name}")
                return mosaic_path
    
    # Generate new mosaic
    results = create_moodboard_mosaic(project, aspect_ratio=aspect_ratio)
    return results.get(aspect_ratio)


if __name__ == "__main__":
    from project_config import ProjectConfig
    
    # Parse arguments
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    flags = [a for a in sys.argv[1:] if a.startswith("-")]
    
    if not args:
        print("Usage: python moodboard_mosaic.py <project_name> [--aspect 16:9|9:16|both]")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)
    
    project = ProjectConfig(args[0])
    
    # Parse aspect ratio flag
    aspect = "both"
    for i, flag in enumerate(flags):
        if flag == "--aspect" and i + 1 < len(flags):
            aspect = flags[i + 1]
        elif flag.startswith("--aspect="):
            aspect = flag.split("=")[1]
    
    print(f"\n{'='*50}")
    print(f"  MOODBOARD MOSAIC GENERATOR")
    print(f"{'='*50}")
    print(f"  Project: {project.project_name}")
    print(f"  Aspect Ratio: {aspect}")
    print(f"{'='*50}\n")
    
    results = create_moodboard_mosaic(project, aspect_ratio=aspect)
    
    print(f"\n{'='*50}")
    print("  RESULTS")
    print(f"{'='*50}")
    for ratio, path in results.items():
        status = f"✓ {path.name}" if path else "✗ Not created"
        print(f"  {ratio}: {status}")
    print(f"{'='*50}\n")

