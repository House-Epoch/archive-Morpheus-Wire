#!/usr/bin/env python3
"""Tag System - Unified agnostic tagging for visual continuity.

Implements the tagging system from LEAD_DESIGNER_INSTRUCTION.md:

Tag Format:
- Characters: [CHARACTER_NAME] - e.g., [MARCUS], [KATY]
- Environments: [LOC_NAME] or [ENV_NAME] - e.g., [LOC_LIGHTHOUSE], [ENV_FOREST]
- Props: [PROP_NAME] - e.g., [PROP_LANTERN], [PROP_BOOK]
- Brands: [BRAND_NAME] - e.g., [BRAND_LOGO], [BRAND_PRODUCT]

Key Principles:
1. Tag Integrity: Same tag = same visual appearance across all shots
2. Completeness: Every element needing reference images gets a tag
3. Hierarchy: Characters > Locations > Props > Branding
4. Persistence: Tags persist across the entire project

Usage:
    from tag_system import TagParser, TagType

    parser = TagParser()
    tags = parser.extract_tags(prompt)
    # Returns: [Tag(name='MARCUS', type=TagType.CHARACTER), ...]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple


class TagType(Enum):
    """Types of tags in the system."""
    CHARACTER = "character"
    LOCATION = "location"
    ENVIRONMENT = "environment"
    PROP = "prop"
    BRAND = "brand"
    STYLE = "style"
    UNKNOWN = "unknown"


@dataclass
class Tag:
    """A parsed tag from a prompt."""
    name: str
    type: TagType
    raw: str  # Original text including brackets

    @property
    def id(self) -> str:
        """Get the tag ID (lowercase, underscores)."""
        return self.name.lower().replace(" ", "_")

    def __hash__(self):
        return hash(self.name.upper())

    def __eq__(self, other):
        if isinstance(other, Tag):
            return self.name.upper() == other.name.upper()
        return False


class TagParser:
    """Parser for extracting and classifying tags from prompts."""

    # Tag patterns
    TAG_PATTERN = re.compile(r'\[([A-Z][A-Z0-9_]*)\]')

    # Prefix mappings for tag type detection
    TYPE_PREFIXES = {
        "LOC_": TagType.LOCATION,
        "ENV_": TagType.ENVIRONMENT,
        "PROP_": TagType.PROP,
        "BRAND_": TagType.BRAND,
        "STYLE_": TagType.STYLE,
    }

    def __init__(self, character_names: Set[str] = None):
        """Initialize parser with optional known character names.

        Args:
            character_names: Set of known character tag names (uppercase)
        """
        self.character_names = character_names or set()

    def extract_tags(self, text: str) -> List[Tag]:
        """Extract all tags from text.

        Args:
            text: Text containing [TAG] markers

        Returns:
            List of Tag objects in order of appearance
        """
        tags = []
        seen = set()

        for match in self.TAG_PATTERN.finditer(text):
            name = match.group(1)
            if name in seen:
                continue
            seen.add(name)

            tag_type = self._classify_tag(name)
            tags.append(Tag(
                name=name,
                type=tag_type,
                raw=match.group(0)
            ))

        return tags

    def _classify_tag(self, name: str) -> TagType:
        """Classify a tag by its name."""
        # Check prefixes first
        for prefix, tag_type in self.TYPE_PREFIXES.items():
            if name.startswith(prefix):
                return tag_type

        # Check if it's a known character
        if name in self.character_names:
            return TagType.CHARACTER

        # Default to character for unprefixed tags
        return TagType.CHARACTER

    def extract_by_type(self, text: str, tag_type: TagType) -> List[Tag]:
        """Extract only tags of a specific type."""
        return [t for t in self.extract_tags(text) if t.type == tag_type]

    def extract_characters(self, text: str) -> List[Tag]:
        """Extract only character tags."""
        return self.extract_by_type(text, TagType.CHARACTER)



    def format_tag(self, name: str, tag_type: TagType = None) -> str:
        """Format a name as a proper tag.

        Args:
            name: The name to format (e.g., "Marcus", "lighthouse lamp room")
            tag_type: Optional type to add prefix

        Returns:
            Formatted tag string (e.g., "[MARCUS]", "[LOC_LIGHTHOUSE_LAMP_ROOM]")
        """
        # Normalize: uppercase, replace spaces with underscores
        formatted = name.upper().replace(" ", "_").replace("-", "_")

        # Remove any existing brackets
        formatted = formatted.strip("[]")

        # Add prefix if type specified and not already present
        if tag_type:
            prefix_map = {
                TagType.LOCATION: "LOC_",
                TagType.ENVIRONMENT: "ENV_",
                TagType.PROP: "PROP_",
                TagType.BRAND: "BRAND_",
                TagType.STYLE: "STYLE_",
            }
            prefix = prefix_map.get(tag_type, "")
            if prefix and not formatted.startswith(prefix):
                formatted = prefix + formatted

        return f"[{formatted}]"

    def validate_tags(self, text: str) -> Tuple[List[Tag], List[str]]:
        """Validate tags in text and return any issues.

        Returns:
            Tuple of (valid_tags, issues)
        """
        tags = self.extract_tags(text)
        issues = []

        for tag in tags:
            # Check for lowercase (should be uppercase)
            if tag.name != tag.name.upper():
                issues.append(f"Tag '{tag.raw}' should be uppercase")

            # Check for spaces (should use underscores)
            if " " in tag.name:
                issues.append(f"Tag '{tag.raw}' should use underscores instead of spaces")

        return tags, issues


class TagRegistry:
    """Registry for tracking all tags in a project."""

    def __init__(self):
        self.tags: Dict[str, Tag] = {}
        self.references: Dict[str, str] = {}  # tag_name -> reference_path

    def register(self, tag: Tag, reference_path: str = None):
        """Register a tag with optional reference path."""
        self.tags[tag.name] = tag
        if reference_path:
            self.references[tag.name] = reference_path

    def get(self, name: str) -> Optional[Tag]:
        """Get a registered tag by name."""
        return self.tags.get(name.upper())

    def get_reference(self, name: str) -> Optional[str]:
        """Get the reference path for a tag."""
        return self.references.get(name.upper())

    def list_by_type(self, tag_type: TagType) -> List[Tag]:
        """List all tags of a specific type."""
        return [t for t in self.tags.values() if t.type == tag_type]

    def to_dict(self) -> Dict:
        """Export registry to dictionary."""
        return {
            "tags": {
                name: {"type": tag.type.value, "reference": self.references.get(name)}
                for name, tag in self.tags.items()
            }
        }

    @classmethod
    def from_character_config(cls, config: Dict) -> "TagRegistry":
        """Create registry from character_config.json data."""
        registry = cls()

        characters = config.get("characters", {})
        aliases = config.get("tag_aliases", {})

        # Register each character
        for char_id, char_data in characters.items():
            # Determine tag type from char_id
            if char_id.startswith("loc_") or char_id.startswith("env_"):
                tag_type = TagType.LOCATION
            elif char_id.startswith("prop_"):
                tag_type = TagType.PROP
            elif char_id.startswith("brand_"):
                tag_type = TagType.BRAND
            elif char_id.startswith("style_"):
                tag_type = TagType.STYLE
            else:
                tag_type = TagType.CHARACTER

            # Find the tag name from aliases
            tag_name = None
            for alias, cid in aliases.items():
                if cid == char_id:
                    tag_name = alias
                    break

            if not tag_name:
                tag_name = char_id.upper()

            tag = Tag(name=tag_name, type=tag_type, raw=f"[{tag_name}]")
            ref_path = (
                char_data.get("character_reference_sheet") or
                char_data.get("labeled_image") or
                char_data.get("reference_image")
            )
            registry.register(tag, ref_path)

        return registry


# Convenience functions
def extract_tags(text: str) -> List[Tag]:
    """Extract all tags from text using default parser."""
    return TagParser().extract_tags(text)


def extract_character_tags(text: str) -> List[str]:
    """Extract character tag names from text."""
    return [t.name for t in TagParser().extract_characters(text)]


def format_tag(name: str, tag_type: TagType = None) -> str:
    """Format a name as a proper tag."""
    return TagParser().format_tag(name, tag_type)
