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
from dataclasses import dataclass, field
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
    direction: str = None  # For directional location tags: N, E, S, W

    @property
    def id(self) -> str:
        """Get the tag ID (lowercase, underscores)."""
        return self.name.lower().replace(" ", "_")

    @property
    def is_directional(self) -> bool:
        """Check if this is a directional location tag."""
        return self.direction is not None

    @property
    def base_location_name(self) -> str:
        """Get the base location name without direction suffix."""
        if self.is_directional and self.name.endswith(f"_DIR_{self.direction}"):
            return self.name[:-6]  # Remove _DIR_X suffix
        return self.name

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
    # Directional location pattern: LOC_NAME_DIR_N/E/S/W
    DIRECTIONAL_LOC_PATTERN = re.compile(r'^LOC_(.+)_DIR_([NESW])$')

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

            tag_type, direction = self._classify_tag(name)
            tags.append(Tag(
                name=name,
                type=tag_type,
                raw=match.group(0),
                direction=direction
            ))

        return tags

    def _classify_tag(self, name: str) -> Tuple[TagType, Optional[str]]:
        """Classify a tag by its name.

        Returns:
            Tuple of (TagType, direction) where direction is N/E/S/W for directional
            location tags, or None for other tags.
        """
        # Check for directional location tags first (LOC_NAME_DIR_N/E/S/W)
        dir_match = self.DIRECTIONAL_LOC_PATTERN.match(name)
        if dir_match:
            return TagType.LOCATION, dir_match.group(2)

        # Check prefixes
        for prefix, tag_type in self.TYPE_PREFIXES.items():
            if name.startswith(prefix):
                return tag_type, None

        # Check if it's a known character
        if name in self.character_names:
            return TagType.CHARACTER, None

        # Default to character for unprefixed tags
        return TagType.CHARACTER, None

    def extract_by_type(self, text: str, tag_type: TagType) -> List[Tag]:
        """Extract only tags of a specific type."""
        return [t for t in self.extract_tags(text) if t.type == tag_type]

    def extract_characters(self, text: str) -> List[Tag]:
        """Extract only character tags."""
        return self.extract_by_type(text, TagType.CHARACTER)

    def extract_directional_locations(self, text: str) -> List[Tag]:
        """Extract only directional location tags (LOC_NAME_DIR_N/E/S/W)."""
        return [t for t in self.extract_tags(text) if t.type == TagType.LOCATION and t.is_directional]

    def extract_locations(self, text: str, include_directional: bool = True) -> List[Tag]:
        """Extract location tags.

        Args:
            text: Text containing tags
            include_directional: If True, include directional tags. If False, only base location tags.
        """
        locations = self.extract_by_type(text, TagType.LOCATION)
        if include_directional:
            return locations
        return [t for t in locations if not t.is_directional]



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


@dataclass
class ValidationResult:
    """Result of tag validation."""
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    corrections: Dict[str, str] = field(default_factory=dict)  # malformed -> corrected
    corrected_text: Optional[str] = None


class TagValidator:
    """Unified tag validation, normalization, and correction system.

    Centralizes all tag syntax checking to prevent malformed tags from
    flowing through the pipeline. Provides automated correction suggestions.
    """

    # Canonical pattern - used everywhere
    VALID_TAG_PATTERN = re.compile(r'\[([A-Z][A-Z0-9_]*)\]')

    # Detect all bracket patterns (valid and malformed)
    ALL_BRACKET_PATTERN = re.compile(r'\[([^\]]*)\]')

    def __init__(self, parser: Optional[TagParser] = None):
        """Initialize validator with optional parser for context.

        Args:
            parser: TagParser instance for character name context
        """
        self.parser = parser or TagParser()

    def validate_text(self, text: str) -> ValidationResult:
        """Validate all tags in text.

        Args:
            text: Text containing [TAG] markers

        Returns:
            ValidationResult with errors, warnings, and corrections
        """
        result = ValidationResult(is_valid=True)
        corrected = text

        # Find all bracket patterns
        for match in self.ALL_BRACKET_PATTERN.finditer(text):
            content = match.group(1)
            full_tag = match.group(0)

            # First, normalize [TYPE:Name] style to canonical [TYPE_NAME]
            normalized = self._normalize_colon_style_tag(content)
            if normalized is not None and normalized != full_tag:
                result.corrections[full_tag] = normalized
                corrected = corrected.replace(full_tag, normalized)
                content = normalized.strip("[]")
                full_tag = normalized

            # Check if it's valid canonical form
            if not self._is_valid_tag(content):
                result.is_valid = False
                result.errors.append(f"Invalid tag syntax: {full_tag}")

                # Try to correct it
                correction = self._suggest_correction(content)
                if correction:
                    result.corrections[full_tag] = correction
                    corrected = corrected.replace(full_tag, correction)

        if result.corrections:
            result.corrected_text = corrected

        return result

    def _normalize_colon_style_tag(self, content: str) -> Optional[str]:
        """Normalize [TYPE:Name] style tags into canonical [TYPE_NAME].

        Accepts inputs like:
          [CHAR:Mei] -> [CHAR_MEI]
          [LOC:Flower Shop] -> [LOC_FLOWER_SHOP]
          [PROP:Red Lantern] -> [PROP_RED_LANTERN]

        Returns the normalized tag including brackets, or None if not colon-style.
        """
        if ":" not in content:
            return None

        prefix, name = content.split(":", 1)
        prefix = prefix.strip().upper()
        name = name.strip()
        if not prefix or not name:
            return None

        # Replace spaces and punctuation in name with underscores, uppercase
        cleaned = []
        for ch in name:
            if ch.isalnum():
                cleaned.append(ch.upper())
            elif ch.isspace() or ch in "-_/":
                cleaned.append("_")
            # drop other punctuation

        normalized_name = "".join(cleaned).strip("_")
        if not normalized_name:
            return None

        return f"[{prefix}_{normalized_name}]"

    def _is_valid_tag(self, content: str) -> bool:
        """Check if tag content is valid.

        Valid format: [A-Z][A-Z0-9_]*
        """
        if not content:
            return False

        # Must start with uppercase letter
        if not content[0].isupper():
            return False

        # Rest must be uppercase letters, digits, or underscores
        return all(c.isupper() or c.isdigit() or c == '_' for c in content)

    def _suggest_correction(self, content: str) -> Optional[str]:
        """Suggest a correction for malformed tag content.

        Args:
            content: The malformed tag content (without brackets)

        Returns:
            Corrected tag with brackets, or None if uncorrectable
        """
        if not content:
            return None

        # Remove leading/trailing spaces
        content = content.strip()
        if not content:
            return None

        # Convert to uppercase
        corrected = content.upper()

        # Replace spaces and hyphens with underscores
        corrected = re.sub(r'[\s\-]+', '_', corrected)

        # Remove invalid characters
        corrected = re.sub(r'[^A-Z0-9_]', '', corrected)

        # Ensure starts with letter
        if corrected and not corrected[0].isalpha():
            corrected = 'TAG_' + corrected

        # If we have something valid, return it
        if corrected and self._is_valid_tag(corrected):
            return f'[{corrected}]'

        return None

    def correct_text(self, text: str) -> str:
        """Correct all malformed tags in text.

        Args:
            text: Text containing tags

        Returns:
            Text with corrected tags
        """
        result = self.validate_text(text)
        return result.corrected_text or text

    def count_tags_by_type(self, text: str) -> Dict[str, int]:
        """Count tags by type in text.

        Args:
            text: Text containing tags

        Returns:
            Dict with tag type counts
        """
        tags = self.parser.extract_tags(text)
        counts = {}
        for tag in tags:
            tag_type = tag.type.value
            counts[tag_type] = counts.get(tag_type, 0) + 1
        return counts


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


# Validator convenience functions
_default_validator: Optional[TagValidator] = None


def get_validator() -> TagValidator:
    """Get or create the default validator instance."""
    global _default_validator
    if _default_validator is None:
        _default_validator = TagValidator()
    return _default_validator


def validate_tags(text: str) -> ValidationResult:
    """Validate all tags in text using default validator."""
    return get_validator().validate_text(text)


def correct_tags(text: str) -> str:
    """Correct all malformed tags in text."""
    return get_validator().correct_text(text)


def count_tags(text: str) -> Dict[str, int]:
    """Count tags by type in text."""
    return get_validator().count_tags_by_type(text)


def tag_to_folder_name(tag_name: str) -> str:
    """Convert a tag name to a consistent folder name.

    This function ensures that tags are converted to folder names consistently
    across the entire application (extract_characters, character_manager, etc).

    Rules:
    - Remove brackets if present: [TAG] -> TAG
    - Uppercase the tag name
    - Remove type prefixes (LOC_, ENV_, PROP_, BRAND_, STYLE_)
    - Lowercase the result
    - Replace spaces with underscores

    Examples:
        "[CHAR_MEI]" -> "char_mei"
        "[LOC_FLOWER_SHOP]" -> "flower_shop"
        "[ENV_PAVILION]" -> "pavilion"
        "[PROP_LANTERN]" -> "lantern"
        "[BRAND_LOGO]" -> "logo"
        "MARCUS" -> "marcus"
        "loc_garden" -> "garden"

    Args:
        tag_name: The tag name (with or without brackets)

    Returns:
        Normalized folder name (lowercase, no prefixes)
    """
    # Remove brackets if present
    clean_tag = tag_name.strip("[]").upper()

    # Remove type prefixes
    prefixes_to_remove = ("LOC_", "ENV_", "LOCATION_", "ENVIRONMENT_",
                         "PROP_", "ITEM_", "BRAND_", "LOGO_", "PRODUCT_",
                         "STYLE_")
    for prefix in prefixes_to_remove:
        if clean_tag.startswith(prefix):
            clean_tag = clean_tag[len(prefix):]
            break

    # Lowercase and replace spaces with underscores
    folder_name = clean_tag.lower().replace(" ", "_")

    return folder_name


def tag_to_labeled_filename(tag_name: str, extension: str = ".png") -> str:
    """Convert a tag name to a labeled reference filename.

    This function creates consistent labeled reference filenames using the
    canonical tag format. The labeled file is used for storyboard generation
    to help the image generator identify entities.

    Rules:
    - Remove brackets if present: [TAG] -> TAG
    - Uppercase the tag name (canonical format)
    - Append '_labeled' suffix
    - Add file extension

    Examples:
        "[CHAR_LEO]" -> "CHAR_LEO_labeled.png"
        "[LOC_SUBURBAN_STREET]" -> "LOC_SUBURBAN_STREET_labeled.png"
        "[LOC_TOWN_PARK_DIR_N]" -> "LOC_TOWN_PARK_DIR_N_labeled.png"
        "[PROP_RIVER_STONE]" -> "PROP_RIVER_STONE_labeled.png"
        "CHAR_WHISKERS" -> "CHAR_WHISKERS_labeled.png"

    Args:
        tag_name: The tag name (with or without brackets)
        extension: File extension (default: ".png")

    Returns:
        Labeled filename in format {TAG}_labeled{extension}
    """
    # Remove brackets if present and uppercase
    clean_tag = tag_name.strip("[]").upper()

    # Replace spaces with underscores (shouldn't happen with proper tags)
    clean_tag = clean_tag.replace(" ", "_")

    # Ensure extension starts with dot
    if not extension.startswith("."):
        extension = "." + extension

    return f"{clean_tag}_labeled{extension}"


def get_canonical_tag(char_id: str, category: str = None) -> str:
    """Get the canonical tag for a character/entity ID.

    Derives the proper prefixed tag from a char_id and optional category.

    Examples:
        ("char_leo", None) -> "CHAR_LEO"
        ("suburban_street", "locations") -> "LOC_SUBURBAN_STREET"
        ("river_stone", "props") -> "PROP_RIVER_STONE"
        ("brand_logo", "branding") -> "BRAND_LOGO"

    Args:
        char_id: The character/entity ID (e.g., "char_leo", "suburban_street")
        category: Optional category hint ("locations", "props", "branding", "characters")

    Returns:
        Canonical tag in uppercase with proper prefix
    """
    char_id_upper = char_id.upper()

    # If already has a proper prefix, just return uppercase
    if any(char_id_upper.startswith(p) for p in ("CHAR_", "LOC_", "PROP_", "BRAND_", "STYLE_")):
        return char_id_upper

    # Derive prefix from category
    if category == "locations":
        return f"LOC_{char_id_upper}"
    elif category == "props":
        return f"PROP_{char_id_upper}"
    elif category == "branding":
        return f"BRAND_{char_id_upper}"
    elif char_id.startswith("char_"):
        # Remove char_ prefix and add CHAR_ prefix
        return f"CHAR_{char_id[5:].upper()}"
    else:
        # Default: assume character if no category
        return f"CHAR_{char_id_upper}"
