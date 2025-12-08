#!/usr/bin/env python3
"""Image Utilities - Unified image handling and analysis module.

Consolidates image_analysis.py, aspect_ratio_utils.py, and moodboard_mosaic.py
into a single comprehensive image utilities system.

Provides:
1. Image analysis using Gemini vision
2. Aspect ratio template management
3. Moodboard mosaic generation
4. Image format validation
5. Image processing utilities
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from project_config import ProjectConfig

from verbose_logger import VerboseLogger
from prometheus_exceptions import FileError, ValidationError

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# Workspace root
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent

# Template directory
TEMPLATES_DIR = WORKSPACE_ROOT / "assets" / "aspect_templates"

# Template filenames by aspect ratio
TEMPLATE_FILES = {
    "16:9": "blank_16x9.png",
    "9:16": "blank_9x16.png",
    "1:1": "blank_1x1.png",
}

# Template dimensions
TEMPLATE_DIMENSIONS = {
    "16:9": (2560, 1440),  # 2K QHD landscape
    "9:16": (1440, 2560),  # 2K QHD portrait
    "1:1": (2048, 2048),   # 2K square
}

# Supported image formats
SUPPORTED_FORMATS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}

# Moodboard settings
MOODBOARD_TAG_TEXT = "STYLE MOOD REFERENCE"
MOODBOARD_TAG_COLOR = (255, 165, 0)  # Orange
MOODBOARD_TAG_BG_COLOR = (0, 0, 0, 180)  # Semi-transparent black
MOODBOARD_TAG_PADDING = 20
MOODBOARD_TAG_FONT_SIZE = 36


class ImageUtils:
    """Unified image utilities system."""

    def __init__(self, verbose: bool = False):
        """Initialize image utilities.
        
        Args:
            verbose: Enable verbose logging
        """
        self.logger = VerboseLogger("ImageUtils", verbose=verbose)
        if not HAS_PIL:
            self.logger.warning("Pillow not installed. Image processing disabled.")

    def get_aspect_template(self, aspect_ratio: str = "16:9") -> Path:
        """Get path to aspect ratio template image.
        
        Args:
            aspect_ratio: "16:9", "9:16", or "1:1"
            
        Returns:
            Path to template image
            
        Raises:
            FileNotFoundError: If template doesn't exist
            ValueError: If aspect ratio unsupported
        """
        if aspect_ratio not in TEMPLATE_FILES:
            raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
        
        template_path = TEMPLATES_DIR / TEMPLATE_FILES[aspect_ratio]
        
        if not template_path.exists():
            raise FileError(f"Aspect template not found: {template_path}")
        
        return template_path

    def get_aspect_template_inline_data(self, aspect_ratio: str = "16:9") -> Dict:
        """Get aspect ratio template as inline_data dict for API calls.
        
        Args:
            aspect_ratio: "16:9", "9:16", or "1:1"
            
        Returns:
            Dict with base64-encoded image data
        """
        template_path = self.get_aspect_template(aspect_ratio)
        
        with open(template_path, "rb") as f:
            image_data = base64.standard_b64encode(f.read()).decode("utf-8")
        
        return {
            "inline_data": {
                "mime_type": "image/png",
                "data": image_data
            }
        }

    def validate_image_format(self, image_path: Path) -> bool:
        """Validate that image has supported format.
        
        Args:
            image_path: Path to image file
            
        Returns:
            True if format supported, False otherwise
        """
        return image_path.suffix.lower() in SUPPORTED_FORMATS

    def get_image_files(self, folder: Path) -> List[Path]:
        """Get all valid image files from folder.
        
        Args:
            folder: Path to folder
            
        Returns:
            List of image file paths
        """
        images = []
        
        if not folder.is_dir():
            return images
        
        for f in folder.iterdir():
            if f.is_file() and self.validate_image_format(f):
                # Skip generated files and README
                if "_mosaic_" in f.stem or f.stem.endswith("_labeled"):
                    continue
                if f.stem.lower() == "readme":
                    continue
                images.append(f)
        
        return sorted(images)

    def encode_image_to_base64(self, image_path: Path) -> str:
        """Encode image file to base64 string.
        
        Args:
            image_path: Path to image file
            
        Returns:
            Base64-encoded image data
            
        Raises:
            FileError: If file cannot be read
        """
        try:
            with open(image_path, "rb") as f:
                return base64.standard_b64encode(f.read()).decode("utf-8")
        except Exception as e:
            raise FileError(f"Failed to encode image: {e}")

