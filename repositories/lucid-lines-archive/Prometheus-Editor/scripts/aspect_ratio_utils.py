#!/usr/bin/env python3
"""Aspect Ratio Utilities - 16:9 Template for Seedream.

This module provides the 16:9 blank template image used to enforce
2560x1440 output dimensions in Seedream via "match_input_image" mode.

Template: assets/aspect_templates/blank_16x9.png (2560x1440)

Usage:
    from aspect_ratio_utils import get_aspect_template, get_aspect_template_inline_data

    # Get path to template
    template_path = get_aspect_template("16:9")

    # Get as inline_data dict for API calls
    inline_data = get_aspect_template_inline_data("16:9")
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Dict, Optional

# Workspace root (parent of scripts/)
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent

# Template directory
TEMPLATES_DIR = WORKSPACE_ROOT / "assets" / "aspect_templates"

# Template filenames by aspect ratio
TEMPLATE_FILES = {
    "16:9": "blank_16x9.png",
    "9:16": "blank_9x16.png",
    "1:1": "blank_1x1.png",
}

# Template dimensions (for reference/creation)
TEMPLATE_DIMENSIONS = {
    "16:9": (2560, 1440),  # 2K QHD landscape
    "9:16": (1440, 2560),  # 2K QHD portrait
    "1:1": (2048, 2048),   # 2K square
}


def get_aspect_template(aspect_ratio: str = "16:9") -> Path:
    """Get path to the blank aspect ratio template image.
    
    Args:
        aspect_ratio: "16:9", "9:16", or "1:1"
        
    Returns:
        Path to the template image
        
    Raises:
        FileNotFoundError: If template doesn't exist
        ValueError: If aspect ratio is not supported
    """
    if aspect_ratio not in TEMPLATE_FILES:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}. Use: {list(TEMPLATE_FILES.keys())}")
    
    template_path = TEMPLATES_DIR / TEMPLATE_FILES[aspect_ratio]
    
    if not template_path.exists():
        # Try to create it
        _create_template(aspect_ratio)
        
    if not template_path.exists():
        raise FileNotFoundError(
            f"Aspect template not found: {template_path}\n"
            f"Create with: python -c \"from PIL import Image; "
            f"Image.new('RGB', {TEMPLATE_DIMENSIONS[aspect_ratio]}, 'black').save('{template_path}')\""
        )
    
    return template_path


def get_aspect_template_inline_data(aspect_ratio: str = "16:9") -> Dict:
    """Get aspect ratio template as inline_data dict for API calls.
    
    This format is compatible with Gemini and can be converted to data URLs
    for Replicate/Seedream.
    
    Args:
        aspect_ratio: "16:9", "9:16", or "1:1"
        
    Returns:
        Dict with inline_data format: {"inline_data": {"mime_type": "...", "data": "..."}}
    """
    template_path = get_aspect_template(aspect_ratio)
    
    data_b64 = base64.b64encode(template_path.read_bytes()).decode("ascii")
    
    return {
        "inline_data": {
            "mime_type": "image/png",
            "data": data_b64
        }
    }


def _create_template(aspect_ratio: str) -> bool:
    """Create a blank template image if it doesn't exist.
    
    Returns True if created successfully, False otherwise.
    """
    try:
        from PIL import Image
        
        TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        
        width, height = TEMPLATE_DIMENSIONS[aspect_ratio]
        template_path = TEMPLATES_DIR / TEMPLATE_FILES[aspect_ratio]
        
        # Create black image
        img = Image.new('RGB', (width, height), 'black')
        img.save(template_path, 'PNG')
        
        print(f"[ASPECT] Created template: {template_path.name} ({width}x{height})")
        return True
        
    except ImportError:
        print("[ASPECT] PIL not available, cannot create template")
        return False
    except Exception as e:
        print(f"[ASPECT] Failed to create template: {e}")
        return False


def ensure_all_templates() -> bool:
    """Ensure all aspect ratio templates exist, creating if needed.
    
    Returns True if all templates exist/were created.
    """
    all_ok = True
    for aspect_ratio in TEMPLATE_FILES:
        try:
            get_aspect_template(aspect_ratio)
        except FileNotFoundError:
            all_ok = False
    return all_ok


if __name__ == "__main__":
    # When run directly, ensure all templates exist
    print("Checking aspect ratio templates...")
    ensure_all_templates()
    
    for ar in TEMPLATE_FILES:
        try:
            path = get_aspect_template(ar)
            print(f"  {ar}: {path} ✓")
        except FileNotFoundError as e:
            print(f"  {ar}: MISSING - {e}")

