#!/usr/bin/env python3
"""Character Manager - Centralized character reference and injection system.

This module provides:
1. Loading character config from project config/character_config.json
2. Detecting character tags in prompts (e.g., [MARCUS], [KATY])
3. Injecting character reference images and descriptions into prompts
4. Building enhanced prompts with character context
5. Enforcing mixed reality style (Who Framed Roger Rabbit / Space Jam)

Usage:
    from character_manager import CharacterManager
    from project_config import ProjectConfig
    
    config = ProjectConfig("MyProject")
    cm = CharacterManager(config)
    enhanced_prompt, ref_images = cm.process_prompt(original_prompt)
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

from tag_system import TagParser, TagValidator, correct_tags

if TYPE_CHECKING:
    from project_config import ProjectConfig

# Style guide is now loaded from project config, not hardcoded
# Projects can define their own style in config/style_guide.txt


class CharacterManager:
    """Manages character references and prompt injection."""

    def __init__(self, project_config: "ProjectConfig"):
        """Initialize with a project configuration.

        Args:
            project_config: ProjectConfig instance for the target project
        """
        self.project = project_config
        self.config: Dict = {}
        self.tag_aliases: Dict[str, str] = {}
        self.style_guide: str = ""
        self.suggested_tags: Dict = {}  # Writer-suggested tags for context
        self._last_used_location: Optional[str] = None  # Track last used location for fallback
        self._load_config()

    def _load_config(self):
        """Load character configuration from JSON file."""
        if not self.project.character_config_path.exists():
            print(f"[CHAR] No character config found at {self.project.character_config_path}")
            return

        try:
            data = self.project.load_character_config()
            self.config = data.get("characters", {})
            self.tag_aliases = data.get("tag_aliases", {})
            self.style_guide = data.get("style_guide", "")
            self.suggested_tags = data.get("suggested_tags", {})
            print(f"[CHAR] Loaded {len(self.config)} characters from config")
            if self.style_guide:
                print(f"[CHAR] Project style guide loaded")
            if self.suggested_tags:
                # Count non-metadata suggested tags
                tag_count = len([k for k in self.suggested_tags.keys() if not k.startswith("_")])
                if tag_count > 0:
                    print(f"[CHAR] Loaded {tag_count} suggested tags for context")
        except Exception as e:
            print(f"[CHAR] Error loading config: {e}")

    def reload_config(self):
        """Reload configuration from disk."""
        self._load_config()

    def get_character(self, char_id: str) -> Optional[Dict]:
        """Get character info by ID (e.g., 'marcus', 'anything_katy')."""
        return self.config.get(char_id)

    def get_character_by_tag(self, tag: str) -> Optional[Dict]:
        """Get character info by tag (e.g., 'MARCUS', 'KATY')."""
        tag_upper = tag.upper().strip()
        char_id = self.tag_aliases.get(tag_upper)
        if char_id:
            return self.config.get(char_id)
        return None

    def detect_character_tags(self, prompt: str) -> List[str]:
        """Detect character tags in a prompt.

        Returns list of character IDs found (e.g., ['marcus', 'anything_katy'])

        Detection methods:
        1. Explicit tags: [MARCUS], [KATY], etc. (using canonical TagParser)
        2. Name mentions: "Marcus", "Anything Katy", "Katy", etc.
        3. Keyword detection: character-specific keywords from config
        """
        char_ids = []
        prompt_upper = prompt.upper()
        prompt_lower = prompt.lower()

        # Method 1: Explicit [TAG] markers using canonical TagParser
        parser = TagParser()
        found_tags = parser.extract_tags(prompt)

        for tag in found_tags:
            char_id = self.tag_aliases.get(tag.name)
            if char_id and char_id not in char_ids:
                char_ids.append(char_id)

        # Method 2: Name and keyword detection
        for char_id, char_data in self.config.items():
            if char_id in char_ids:
                continue  # Already found via tag

            # Check character name
            char_name = char_data.get("name", "").lower()
            if char_name and char_name in prompt_lower:
                char_ids.append(char_id)
                continue

            # Check detection keywords (e.g., "creator", "artist" for Marcus)
            keywords = char_data.get("detection_keywords", [])
            for keyword in keywords:
                if keyword.lower() in prompt_lower:
                    char_ids.append(char_id)
                    break

        return char_ids

    def _find_reference_file(self, char_id: str, ref_path_str: str) -> Optional[Path]:
        """Find a reference file, trying alternate naming conventions.

        Checks both characters_dir and environment_dir, and tries alternate
        naming patterns like *_multi_angle.png vs *_character_reference_sheet.png.
        """
        from pathlib import Path

        # Directories to search
        search_dirs = [self.project.characters_dir, self.project.environment_dir]

        for base_dir in search_dirs:
            ref_path = base_dir / ref_path_str
            if ref_path.is_file():
                return ref_path

            # Try alternate naming conventions
            # If looking for *_character_reference_sheet.png, also try *_multi_angle.png
            # and vice versa
            if ref_path_str:
                parent = Path(ref_path_str).parent
                stem = Path(ref_path_str).stem
                suffix = Path(ref_path_str).suffix

                alternates = []
                if "_character_reference_sheet" in stem:
                    alt_stem = stem.replace("_character_reference_sheet", "_multi_angle")
                    alternates.append(parent / f"{alt_stem}{suffix}")
                elif "_environment_reference_sheet" in stem:
                    alt_stem = stem.replace("_environment_reference_sheet", "_multi_angle")
                    alternates.append(parent / f"{alt_stem}{suffix}")
                elif "_multi_angle" in stem:
                    alt_stem = stem.replace("_multi_angle", "_character_reference_sheet")
                    alternates.append(parent / f"{alt_stem}{suffix}")
                    alt_stem = stem.replace("_multi_angle", "_environment_reference_sheet")
                    alternates.append(parent / f"{alt_stem}{suffix}")

                # Also try just looking for any image in the char folder
                char_folder = base_dir / parent
                if char_folder.is_dir():
                    for img_file in char_folder.glob("*.png"):
                        alternates.append(parent / img_file.name)
                    for img_file in char_folder.glob("*.jpg"):
                        alternates.append(parent / img_file.name)

                for alt_path_str in alternates:
                    alt_path = base_dir / alt_path_str
                    if alt_path.is_file():
                        return alt_path

        return None

    def load_reference_image(self, char_id: str, aspect_ratio: str = None) -> Optional[Dict]:
        """Load a character's reference image as inline_data for API.

        Priority order:
        1. character_reference_sheet (generated 16:9 sheet from Seedream 4.5)
        2. labeled_image (reference with name overlay)
        3. reference_image (original input)

        Args:
            char_id: Character/entity ID
            aspect_ratio: If provided, resize image to match this aspect ratio
                         ("16:9", "9:16", or "1:1"). Overwrites original dimensions.

        Returns dict with 'inline_data' key, or None if not found.
        """
        char = self.config.get(char_id)
        if not char:
            return None

        # Priority order for config keys
        config_keys = ["character_reference_sheet", "labeled_image", "reference_image"]

        ref_path = None
        for key in config_keys:
            ref_path_str = char.get(key)
            if ref_path_str:
                ref_path = self._find_reference_file(char_id, ref_path_str)
                if ref_path:
                    break

        if not ref_path:
            print(f"[CHAR] Reference image not found for: {char_id}")
            return None

        if aspect_ratio:
            print(f"[CHAR] Using reference: {ref_path.name} (resized to {aspect_ratio})")
        else:
            print(f"[CHAR] Using reference: {ref_path.name}")
        return self._encode_image(ref_path, target_aspect_ratio=aspect_ratio)

    def load_reference_images(self, char_id: str, aspect_ratio: str = "16:9") -> List[Dict]:
        """Load multiple reference images for style/branding/environment entries.

        Used for entries with 'reference_images' (plural) like:
        - style_mood_reference: returns a single mosaic image
        - branding: returns all brand images
        - environments/locations: returns all angle references for the location

        Reference images are resized to match the target aspect ratio.

        Args:
            char_id: Character/entity ID
            aspect_ratio: "16:9", "9:16", or "1:1" - images will be resized to match

        Returns list of inline_data dicts.
        """
        char = self.config.get(char_id)
        if not char:
            return []

        # Special handling for style moodboard - use mosaic
        if char_id == "style_mood_reference":
            return self._load_style_mosaic(aspect_ratio)

        # Check for plural reference_images (branding, environments)
        ref_paths = char.get("reference_images", [])
        if not ref_paths:
            # Fall back to single image (with aspect ratio resizing)
            single = self.load_reference_image(char_id, aspect_ratio=aspect_ratio)
            return [single] if single else []

        # Determine base directory based on char_id and category
        category = char.get("category", "")
        if char_id == "brand_logo":
            base_dir = self.project.branding_logo_dir
        elif char_id == "brand_logo_var":
            base_dir = self.project.branding_logo_var_dir
        elif char_id == "brand_product":
            base_dir = self.project.branding_products_dir
        elif category == "locations" or "(Environment)" in char.get("full_name", ""):
            # Environment/location references are in environment_dir
            base_dir = self.project.environment_dir
        else:
            base_dir = self.project.characters_dir

        images = []
        for ref_path_str in ref_paths:
            ref_path = base_dir / ref_path_str
            # Try labeled version first
            labeled_path = ref_path.parent / f"{ref_path.stem}_labeled{ref_path.suffix}"
            if labeled_path.is_file():
                ref_path = labeled_path

            if ref_path.is_file():
                # Resize to match target aspect ratio
                img = self._encode_image(ref_path, target_aspect_ratio=aspect_ratio)
                if img:
                    images.append(img)
                    print(f"[CHAR] Using reference: {ref_path.name} (resized to {aspect_ratio})")

        return images

    def _load_style_mosaic(self, aspect_ratio: str = "16:9") -> List[Dict]:
        """Load style moodboard as a single mosaic image.

        Uses moodboard_mosaic module to create/retrieve the mosaic.
        The mosaic is resized to match the target aspect ratio.
        """
        try:
            from moodboard_mosaic import get_mosaic_for_generation

            mosaic_path = get_mosaic_for_generation(self.project, aspect_ratio=aspect_ratio)

            if mosaic_path and mosaic_path.is_file():
                # Resize mosaic to match target aspect ratio
                img = self._encode_image(mosaic_path, target_aspect_ratio=aspect_ratio)
                if img:
                    print(f"[CHAR] Using style mosaic: {mosaic_path.name} (resized to {aspect_ratio})")
                    return [img]
        except ImportError:
            print("[WARN] moodboard_mosaic module not available, falling back to individual images")
        except Exception as e:
            print(f"[WARN] Failed to load style mosaic: {e}")

        # Fallback: load individual images (resized to target aspect ratio)
        ref_paths = self.config.get("style_mood_reference", {}).get("reference_images", [])
        images = []
        for ref_path_str in ref_paths:
            ref_path = self.project.style_moodboard_dir / ref_path_str
            if ref_path.is_file():
                img = self._encode_image(ref_path, target_aspect_ratio=aspect_ratio)
                if img:
                    images.append(img)
                    print(f"[CHAR] Using style reference: {ref_path.name} (resized to {aspect_ratio})")
        return images

    def _encode_image(self, ref_path: Path, target_aspect_ratio: str = None) -> Optional[Dict]:
        """Encode an image file to base64 inline_data format.

        Args:
            ref_path: Path to the image file
            target_aspect_ratio: If provided, resize image to match this aspect ratio
                                 ("16:9", "9:16", or "1:1")
        """
        if not ref_path.is_file():
            return None

        # Determine MIME type
        suffix = ref_path.suffix.lower()
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp"
        }
        mime_type = mime_map.get(suffix, "image/jpeg")

        # If target aspect ratio specified, resize the image
        if target_aspect_ratio:
            resized_data = self._resize_to_aspect_ratio(ref_path, target_aspect_ratio)
            if resized_data:
                return {"inline_data": {"mime_type": "image/png", "data": resized_data}}

        # Default: encode original image
        data_b64 = base64.b64encode(ref_path.read_bytes()).decode("ascii")
        return {"inline_data": {"mime_type": mime_type, "data": data_b64}}

    def _resize_to_aspect_ratio(self, ref_path: Path, target_aspect_ratio: str) -> Optional[str]:
        """Resize an image to match the target aspect ratio.

        Uses letterboxing (black bars) to preserve the original image content
        while matching the target aspect ratio.

        Args:
            ref_path: Path to the source image
            target_aspect_ratio: "16:9", "9:16", or "1:1"

        Returns:
            Base64 encoded PNG data, or None if resize failed
        """
        try:
            from PIL import Image
            import io

            # Target dimensions based on aspect ratio
            aspect_dimensions = {
                "16:9": (2560, 1440),
                "9:16": (1440, 2560),
                "1:1": (2048, 2048),
            }

            if target_aspect_ratio not in aspect_dimensions:
                return None

            target_w, target_h = aspect_dimensions[target_aspect_ratio]
            target_ratio = target_w / target_h

            # Load original image
            with Image.open(ref_path) as img:
                orig_w, orig_h = img.size
                orig_ratio = orig_w / orig_h

                # Check if already matches target aspect ratio (within tolerance)
                if abs(orig_ratio - target_ratio) < 0.01:
                    # Just resize to target dimensions
                    resized = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                else:
                    # Create letterboxed image
                    # Calculate scaling to fit within target while preserving aspect
                    if orig_ratio > target_ratio:
                        # Image is wider - fit to width
                        new_w = target_w
                        new_h = int(target_w / orig_ratio)
                    else:
                        # Image is taller - fit to height
                        new_h = target_h
                        new_w = int(target_h * orig_ratio)

                    # Resize original
                    scaled = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

                    # Create black canvas and paste centered
                    resized = Image.new('RGB', (target_w, target_h), (0, 0, 0))
                    paste_x = (target_w - new_w) // 2
                    paste_y = (target_h - new_h) // 2

                    # Handle RGBA images
                    if scaled.mode == 'RGBA':
                        resized.paste(scaled, (paste_x, paste_y), scaled)
                    else:
                        resized.paste(scaled, (paste_x, paste_y))

                # Encode to base64 PNG
                buffer = io.BytesIO()
                resized.save(buffer, format='PNG')
                return base64.b64encode(buffer.getvalue()).decode("ascii")

        except ImportError:
            print("[WARN] PIL not available, cannot resize reference images")
            return None
        except Exception as e:
            print(f"[WARN] Failed to resize {ref_path.name}: {e}")
            return None

    def get_character_description(self, char_id: str) -> str:
        """Get the description for a character."""
        char = self.config.get(char_id)
        if not char:
            return ""
        return char.get("description", "")

    def get_style_notes(self, char_id: str) -> str:
        """Get style notes for a character."""
        char = self.config.get(char_id)
        if not char:
            return ""
        return char.get("style_notes", "")

    def build_character_context(self, char_ids: List[str], include_style_guide: bool = True) -> str:
        """Build a concise character context for prompt injection.

        Uses minimal text since reference images provide visual details.
        Only includes:
        - Style guide (from project config)
        - Character name and rendering style
        - NO detailed descriptions (reference images handle that)
        """
        context_parts = []

        # Include project-specific style guide if available and requested
        if include_style_guide and self.style_guide:
            context_parts.append(self.style_guide)

        if not char_ids:
            if context_parts:
                return "\n".join(context_parts) + "\n\n---\n\n## SHOT\n\n"
            return ""

        # Build concise character reference section
        char_lines = []
        for char_id in char_ids:
            char = self.config.get(char_id)
            if not char:
                continue

            name = char.get("name", char_id)
            style = char.get("style", "")

            analysis = char.get("analysis", {})
            if analysis:
                rendering_style = analysis.get("rendering_style", style)
            else:
                rendering_style = style

            # Concise format: just name and rendering style
            # Reference images provide all visual details
            if rendering_style:
                char_lines.append(f"- **[{name.upper()}]**: {rendering_style}")
            else:
                char_lines.append(f"- **[{name.upper()}]**")

        if char_lines:
            context_parts.append("\n---\n\n## CHARACTERS\n\n" + "\n".join(char_lines) + "\n\n*(See reference images for visual details)*")

        if context_parts:
            return "\n".join(context_parts) + "\n\n---\n\n## SHOT\n\n"
        return ""

    def get_shot_tags(self, prompt: str) -> Dict[str, List[str]]:
        """Extract and categorize all tags from a shot prompt.

        Returns dict with keys: characters, locations, props, branding, style
        Each value is a list of character IDs (lowercase) that were detected.

        Uses canonical TagParser for consistent tag extraction.
        """
        # Find all [TAG] patterns using canonical TagParser
        parser = TagParser()
        found_tags = parser.extract_tags(prompt)

        categorized = {
            'characters': [],
            'locations': [],
            'props': [],
            'branding': [],
            'style': []
        }

        for tag in found_tags:
            tag_upper = tag.name.upper()
            tag_lower = tag.name.lower()

            # Check if this tag exists in our config
            char_id = self.tag_aliases.get(tag_upper, tag_lower)
            char_config = self.config.get(char_id, {})

            # Use category from config if available
            category = char_config.get('category', None)

            if category:
                if category in categorized:
                    categorized[category].append(char_id)
                else:
                    categorized['characters'].append(char_id)
            elif tag_upper == 'STYLE_MOOD_REFERENCE':
                categorized['style'].append('style_mood_reference')
            elif tag_upper.startswith('LOC_') or tag_upper.startswith('ENV_'):
                categorized['locations'].append(char_id)
            elif tag_upper.startswith('PROP_') or tag_upper.startswith('ITEM_'):
                categorized['props'].append(char_id)
            elif tag_upper.startswith('BRAND_') or tag_upper.startswith('LOGO_') or tag_upper.startswith('PRODUCT_'):
                categorized['branding'].append(char_id)
            else:
                # Default to character
                categorized['characters'].append(char_id)

        # Remove duplicates while preserving order
        for key in categorized:
            categorized[key] = list(dict.fromkeys(categorized[key]))

        return categorized

    def get_references_for_shot(self, prompt: str, include_moodboard: bool = False,
                                 aspect_ratio: str = "16:9") -> Tuple[List[str], List[Dict]]:
        """Calculate which reference images to send for a specific shot.

        This is the primary method for per-shot reference selection based on tags.

        Args:
            prompt: The shot prompt with [TAG] markers
            include_moodboard: If True, include style_mood_reference (optional)
            aspect_ratio: "16:9" or "9:16" for mosaic generation

        Returns:
            Tuple of (list of char_ids used, list of reference image dicts)
        """
        shot_tags = self.get_shot_tags(prompt)

        # Collect all relevant char_ids
        all_char_ids = []
        for category in ['characters', 'locations', 'props', 'branding', 'style']:
            all_char_ids.extend(shot_tags[category])

        # Only include style moodboard if explicitly requested or tagged
        if include_moodboard and 'style_mood_reference' in self.config:
            if 'style_mood_reference' not in all_char_ids:
                all_char_ids.append('style_mood_reference')

        # Remove duplicates
        all_char_ids = list(dict.fromkeys(all_char_ids))

        # Collect reference images
        ref_images = []
        valid_char_ids = []

        for char_id in all_char_ids:
            char = self.config.get(char_id, {})
            if not char:
                continue

            valid_char_ids.append(char_id)

            # Check if this entry has multiple reference images
            if char.get("reference_images"):
                imgs = self.load_reference_images(char_id, aspect_ratio=aspect_ratio)
                ref_images.extend(imgs)
            else:
                # Pass aspect ratio to resize reference to match output
                img = self.load_reference_image(char_id, aspect_ratio=aspect_ratio)
                if img:
                    ref_images.append(img)

        return valid_char_ids, ref_images

    def process_prompt(self, prompt: str, include_all_refs: bool = False,
                       include_style_guide: bool = True,
                       include_moodboard: bool = True,
                       aspect_ratio: str = "16:9") -> Tuple[str, List[Dict]]:
        """Process a prompt to inject character context and collect reference images.

        Args:
            prompt: The generation prompt with character tags
            include_all_refs: If True, include all character references
            include_style_guide: If True, include style guide in context
            include_moodboard: If True, include style_mood_reference (now optional)
            aspect_ratio: "16:9" or "9:16" - used for style mosaic generation

        Returns:
            Tuple of (enhanced_prompt, list of reference image dicts)
        """
        char_ids = self.detect_character_tags(prompt)

        if not char_ids and include_all_refs:
            char_ids = list(self.config.keys())

        # Only include style moodboard if explicitly requested (now optional)
        if include_moodboard and "style_mood_reference" in self.config and "style_mood_reference" not in char_ids:
            char_ids.append("style_mood_reference")

        ref_images = []
        for char_id in char_ids:
            char = self.config.get(char_id, {})
            # Check if this entry has multiple reference images (style/branding)
            if char.get("reference_images"):
                # Pass aspect ratio for mosaic generation and resizing
                imgs = self.load_reference_images(char_id, aspect_ratio=aspect_ratio)
                ref_images.extend(imgs)
            else:
                # Pass aspect ratio to resize reference to match output
                img = self.load_reference_image(char_id, aspect_ratio=aspect_ratio)
                if img:
                    ref_images.append(img)

        context = self.build_character_context(char_ids, include_style_guide)
        clean_prompt = re.sub(r'\[([A-Z_]+)\]', '', prompt).strip()

        enhanced_prompt = clean_prompt
        if context:
            enhanced_prompt = context + "\n" + clean_prompt

        return enhanced_prompt, ref_images

    def process_prompt_with_selection(self, prompt: str, selected_char_ids: List[str],
                                      include_style_guide: bool = True,
                                      include_moodboard: bool = True,
                                      aspect_ratio: str = "16:9") -> Tuple[str, List[Dict]]:
        """Process a prompt with a pre-selected list of characters.

        This is used when character selection has already been done by Gemini Flash.
        Reference images are resized to match the target aspect ratio.

        IMPORTANT:
        - Explicitly tagged locations, props, and branding (e.g., [LOC_STREET])
          are ALWAYS included, regardless of AI selection. AI selection is only for characters.
        - At least ONE location reference is ALWAYS included per shot. If no location
          is explicitly tagged, the first available location is used as fallback.

        Args:
            prompt: The generation prompt
            selected_char_ids: List of character IDs to include (from Gemini selection)
            include_style_guide: If True, include style guide in context
            include_moodboard: If True, include style_mood_reference (now optional)
            aspect_ratio: "16:9", "9:16", or "1:1" - reference images resized to match

        Returns:
            Tuple of (enhanced_prompt, list of reference image dicts)
        """
        char_ids = list(selected_char_ids)  # Copy to avoid mutation

        # ALWAYS include explicitly tagged locations, props, branding, and styles from the prompt
        # AI selection is only for characters - tagged environments/props/styles should always be included
        shot_tags = self.get_shot_tags(prompt)
        used_location = None  # Track which location is used in this shot
        for category in ['locations', 'props', 'branding', 'style']:
            for tag_id in shot_tags[category]:
                if tag_id not in char_ids and tag_id in self.config:
                    char_ids.append(tag_id)
                    category_name = category[:-1] if category != 'style' else 'style'
                    print(f"[CHAR] Including tagged {category_name}: {tag_id}")
                    if category == 'locations':
                        used_location = tag_id

        # ENSURE at least one location reference is always included
        # If no location was explicitly tagged, use the last used location for continuity
        has_location = any(
            char_id in char_ids
            for char_id in self.list_environments()
        )
        if not has_location:
            fallback_location = self.get_fallback_location()
            if fallback_location and fallback_location in self.config:
                char_ids.append(fallback_location)
                used_location = fallback_location
                print(f"[CHAR] Including fallback location (last used): {fallback_location}")

        # Update last used location for next shot's fallback
        if used_location:
            self.set_last_used_location(used_location)

        # Only include style moodboard if explicitly requested (now optional)
        if include_moodboard and "style_mood_reference" in self.config and "style_mood_reference" not in char_ids:
            char_ids.append("style_mood_reference")

        ref_images = []
        for char_id in char_ids:
            char = self.config.get(char_id, {})
            if not char:
                continue
            # Check if this entry has multiple reference images (style/branding)
            if char.get("reference_images"):
                # Pass aspect ratio for mosaic generation and resizing
                imgs = self.load_reference_images(char_id, aspect_ratio=aspect_ratio)
                ref_images.extend(imgs)
            else:
                # Pass aspect ratio to resize reference to match output
                img = self.load_reference_image(char_id, aspect_ratio=aspect_ratio)
                if img:
                    ref_images.append(img)

        context = self.build_character_context(char_ids, include_style_guide)
        clean_prompt = re.sub(r'\[([A-Z_]+)\]', '', prompt).strip()

        enhanced_prompt = clean_prompt
        if context:
            enhanced_prompt = context + "\n" + clean_prompt

        return enhanced_prompt, ref_images

    def get_all_reference_images(self, include_moodboard: bool = True) -> List[Dict]:
        """Get all available character reference images.

        Args:
            include_moodboard: If True, include style_mood_reference (optional)
        """
        images = []
        for char_id in self.config:
            # Skip moodboard if not requested
            if not include_moodboard and char_id == 'style_mood_reference':
                continue

            char = self.config.get(char_id, {})
            if char.get("reference_images"):
                imgs = self.load_reference_images(char_id)
                images.extend(imgs)
            else:
                img = self.load_reference_image(char_id)
                if img:
                    images.append(img)
        return images

    def has_characters(self) -> bool:
        """Check if any characters are configured."""
        return len(self.config) > 0

    def list_characters(self) -> List[str]:
        """List all configured character IDs."""
        return list(self.config.keys())

    def list_environments(self) -> List[str]:
        """List all configured environment/location IDs.

        Returns IDs of entries that are environments (have '(Environment)' in full_name
        or have tags starting with LOC_ or ENV_).
        """
        environments = []
        for char_id, char in self.config.items():
            # Check if it's an environment by full_name
            if "(Environment)" in char.get("full_name", ""):
                environments.append(char_id)
                continue
            # Check if any tag starts with LOC_ or ENV_
            for tag in char.get("tags", []):
                if tag.startswith("LOC_") or tag.startswith("ENV_"):
                    environments.append(char_id)
                    break
        return environments

    def get_fallback_location(self) -> Optional[str]:
        """Get the fallback location for shots without explicit location tags.

        Returns the last used location for scene continuity, or the first
        available location if no location has been used yet.
        Returns None if no environments are configured.
        """
        # Prefer last used location for continuity
        if self._last_used_location and self._last_used_location in self.config:
            return self._last_used_location

        # Fall back to first available
        environments = self.list_environments()
        return environments[0] if environments else None

    def set_last_used_location(self, location_id: str):
        """Update the last used location for fallback continuity."""
        if location_id in self.config:
            self._last_used_location = location_id

    def print_status(self):
        """Print current character configuration status."""
        print("\n" + "=" * 50)
        print("  CHARACTER MANAGER STATUS")
        print("=" * 50)

        if not self.config:
            print("  No characters configured!")
        else:
            # Group by type
            characters = []
            environments = []
            style_refs = []
            branding = []

            for char_id, char in self.config.items():
                if char_id in ["style_mood_reference"]:
                    style_refs.append((char_id, char))
                elif char_id in ["brand_logo", "brand_logo_var", "brand_product"]:
                    branding.append((char_id, char))
                elif "(Environment)" in char.get("full_name", ""):
                    environments.append((char_id, char))
                else:
                    characters.append((char_id, char))

            if characters:
                print("\n  CHARACTERS:")
                for char_id, char in characters:
                    name = char.get("name", char_id)
                    style = char.get("style", "unknown")
                    has_ref = bool(char.get("reference_image"))
                    ref_status = "✓" if has_ref else "✗"
                    tags = ", ".join(char.get("tags", []))
                    print(f"    [{ref_status}] {name} ({style}) - Tags: {tags}")

            if environments:
                print("\n  ENVIRONMENTS:")
                for char_id, char in environments:
                    name = char.get("name", char_id)
                    has_ref = bool(char.get("reference_image"))
                    ref_status = "✓" if has_ref else "✗"
                    tags = ", ".join(char.get("tags", []))
                    print(f"    [{ref_status}] {name} - Tags: {tags}")

            if style_refs:
                print("\n  STYLE REFERENCES:")
                for char_id, char in style_refs:
                    name = char.get("name", char_id)
                    ref_count = len(char.get("reference_images", []))
                    ref_status = "✓" if ref_count > 0 else "✗"
                    print(f"    [{ref_status}] {name} ({ref_count} images) - Tag: [STYLE_MOOD_REFERENCE]")

            if branding:
                print("\n  BRANDING:")
                for char_id, char in branding:
                    name = char.get("name", char_id)
                    ref_count = len(char.get("reference_images", []))
                    ref_status = "✓" if ref_count > 0 else "✗"
                    tags = ", ".join(char.get("tags", []))
                    print(f"    [{ref_status}] {name} ({ref_count} images) - Tags: {tags}")

        print("\n" + "=" * 50 + "\n")


if __name__ == "__main__":
    from project_config import ProjectConfig
    
    config = ProjectConfig.from_args()
    cm = CharacterManager(config)
    cm.print_status()
    
    # Test prompt processing
    test_prompt = "Show [MARCUS] working on his tablet while [KATY] appears on screen"
    enhanced, refs = cm.process_prompt(test_prompt)
    print(f"Original: {test_prompt}")
    print(f"Enhanced: {enhanced[:200]}...")
    print(f"Reference images: {len(refs)}")

