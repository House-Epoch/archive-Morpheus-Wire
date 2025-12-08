#!/usr/bin/env python3
"""Character System - Unified character management and reference system.

Consolidates character_manager.py, character_labeler.py, and extract_characters.py
into a single comprehensive character management system.

Provides:
1. Character reference loading and injection
2. Character image analysis and labeling
3. Character tag extraction from prompts
4. Character folder and config management
5. World Bible integration
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from project_config import ProjectConfig

from verbose_logger import VerboseLogger
from prometheus_exceptions import FileError, ValidationError


# Tag pattern for extraction
TAG_PATTERN = re.compile(r'\[([A-Z][A-Z0-9_]*)\]')

# Prefixes that indicate environment/location (not character)
ENVIRONMENT_PREFIXES = ('LOC_', 'ENV_', 'LOCATION_', 'ENVIRONMENT_')

# System/style tags to ignore
SYSTEM_TAGS = {
    'STYLE_MOOD_REFERENCE', 'STYLE_REF', 'STYLE',
    'BRAND_LOGO', 'BRAND_LOGO_VAR', 'BRAND_PRODUCT',
    'PROP_', 'PROPS_'
}


class CharacterSystem:
    """Unified character management system."""

    def __init__(self, project_config: "ProjectConfig", verbose: bool = False):
        """Initialize character system.

        Args:
            project_config: ProjectConfig instance
            verbose: Enable verbose logging
        """
        self.project = project_config
        self.logger = VerboseLogger("CharacterSystem", verbose=verbose)
        self.config: Dict = {}
        self.tag_aliases: Dict[str, str] = {}
        self.style_guide: str = ""
        self.suggested_tags: Dict = {}  # Writer-suggested tags for context
        self._last_used_location: Optional[str] = None
        self._load_config()

    def _load_config(self) -> None:
        """Load character configuration from JSON file."""
        if not self.project.character_config_path.exists():
            self.logger.warning(f"No character config found at {self.project.character_config_path}")
            return

        try:
            data = self.project.load_character_config()
            self.config = data.get("characters", {})
            self.tag_aliases = data.get("tag_aliases", {})
            self.style_guide = data.get("style_guide", "")
            self.suggested_tags = data.get("suggested_tags", {})
            self.logger.success(f"Loaded {len(self.config)} characters from config")
            if self.style_guide:
                self.logger.log('info', "Project style guide loaded")
            if self.suggested_tags:
                # Count non-metadata suggested tags
                tag_count = len([k for k in self.suggested_tags.keys() if not k.startswith("_")])
                if tag_count > 0:
                    self.logger.log('info', f"Loaded {tag_count} suggested tags for context")
        except Exception as e:
            self.logger.error(f"Error loading config: {e}")

    def reload_config(self) -> None:
        """Reload configuration from disk."""
        self._load_config()

    def add_suggested_tag(self, tag_name: str, description: str,
                         suggested_by: str = "writer", status: str = "pending") -> bool:
        """Add a writer-suggested tag to the config.

        Args:
            tag_name: The tag name (e.g., "PROP_LANTERN", "STYLE_MYSTICAL")
            description: Description of what this tag represents
            suggested_by: Who suggested this tag (default: "writer")
            status: Status of the tag - "pending", "approved", "rejected", "implemented"

        Returns:
            True if successful, False otherwise
        """
        from datetime import datetime

        try:
            # Ensure suggested_tags dict exists
            if not self.suggested_tags:
                self.suggested_tags = {}

            # Don't overwrite metadata keys
            if tag_name.startswith("_"):
                self.logger.warning(f"Cannot add tag starting with underscore: {tag_name}")
                return False

            # Add the suggested tag
            self.suggested_tags[tag_name] = {
                "description": description,
                "suggested_by": suggested_by,
                "date_added": datetime.now().isoformat(),
                "status": status
            }

            self.logger.success(f"Added suggested tag: {tag_name}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to add suggested tag: {e}")
            return False

    def get_suggested_tags(self, status: str = None) -> Dict[str, Dict]:
        """Get suggested tags, optionally filtered by status.

        Args:
            status: Optional status filter ("pending", "approved", "rejected", "implemented")

        Returns:
            Dictionary of suggested tags
        """
        if not self.suggested_tags:
            return {}

        # Filter out metadata keys
        tags = {k: v for k, v in self.suggested_tags.items() if not k.startswith("_")}

        if status:
            tags = {k: v for k, v in tags.items() if v.get("status") == status}

        return tags

    def get_character(self, char_id: str) -> Optional[Dict]:
        """Get character info by ID."""
        return self.config.get(char_id)

    def get_character_by_tag(self, tag: str) -> Optional[Dict]:
        """Get character info by tag."""
        tag_upper = tag.upper().strip()
        char_id = self.tag_aliases.get(tag_upper)
        if char_id:
            return self.get_character(char_id)
        return None

    def has_characters(self) -> bool:
        """Check if any characters are configured."""
        return len(self.config) > 0

    def extract_tags_from_prompt(self, prompt: str) -> Set[str]:
        """Extract all tags from a prompt.
        
        Args:
            prompt: Text to scan for tags
            
        Returns:
            Set of unique tags found
        """
        tags = set(TAG_PATTERN.findall(prompt))
        return tags

    def classify_tags(self, tags: Set[str]) -> Tuple[Set[str], Set[str]]:
        """Classify tags as characters or environments.
        
        Args:
            tags: Set of tags to classify
            
        Returns:
            Tuple of (character_tags, environment_tags)
        """
        character_tags = set()
        environment_tags = set()

        for tag in tags:
            if tag in SYSTEM_TAGS:
                continue
            if any(tag.startswith(prefix) for prefix in ENVIRONMENT_PREFIXES):
                environment_tags.add(tag)
            else:
                character_tags.add(tag)

        return character_tags, environment_tags

    def process_prompt(self, prompt: str) -> Tuple[str, List[Dict]]:
        """Process prompt with character injection.
        
        Args:
            prompt: Original prompt text
            
        Returns:
            Tuple of (enhanced_prompt, reference_images)
        """
        tags = self.extract_tags_from_prompt(prompt)
        enhanced_prompt = prompt
        reference_images = []

        for tag in tags:
            char_info = self.get_character_by_tag(tag)
            if char_info:
                # Inject character reference
                if char_info.get("reference_image"):
                    reference_images.append(char_info)
                # Enhance prompt with character description
                if char_info.get("description"):
                    enhanced_prompt += f"\n\n[Character: {tag}]\n{char_info['description']}"

        return enhanced_prompt, reference_images

    def save_config(self) -> bool:
        """Save character configuration to disk.

        Returns:
            True if successful, False otherwise
        """
        try:
            config_data = {
                "characters": self.config,
                "tag_aliases": self.tag_aliases,
                "style_guide": self.style_guide,
                "suggested_tags": self.suggested_tags
            }
            self.project.character_config_path.write_text(
                json.dumps(config_data, indent=2),
                encoding='utf-8'
            )
            self.logger.success("Character config saved")
            return True
        except Exception as e:
            self.logger.error(f"Failed to save config: {e}")
            return False

