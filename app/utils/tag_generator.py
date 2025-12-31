"""Tag generation and validation utilities.

CANONICAL PREFIXES (from morpheus-notation-bible.md):
CHAR_, LOC_, PROP_, POLITICAL_, SPECIES_, BIOME_, CELESTIAL_, TECH_, STYLE_, CULTURE_

Tag format: [PREFIX_NAME] where NAME is uppercase with underscores
"""

import re
from typing import Optional, Tuple


# Canonical prefixes from morpheus-notation-bible.md
VALID_PREFIXES = [
    "CHAR_", "LOC_", "PROP_", "POLITICAL_", "SPECIES_",
    "BIOME_", "CELESTIAL_", "TECH_", "STYLE_", "CULTURE_"
]

# Pattern for canonical tags: [PREFIX_NAME]
TAG_PATTERN = re.compile(r'^\[([A-Z]+)_([A-Z0-9_]+)\]$')
TAG_EXTRACT_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')


def generate_tag(category_prefix: str, name: str) -> str:
    """Generate a canonical tag from category prefix and name.

    Examples:
        generate_tag("CHAR_", "Lord Zhang Wei") -> "[CHAR_LORD_ZHANG_WEI]"
        generate_tag("LOC_", "The Jade Pavilion") -> "[LOC_JADE_PAVILION]"
    """
    # Ensure prefix ends with underscore
    if not category_prefix.endswith("_"):
        category_prefix = category_prefix + "_"

    if category_prefix not in VALID_PREFIXES:
        raise ValueError(f"Invalid category prefix: {category_prefix}. Valid: {VALID_PREFIXES}")

    # Remove articles
    cleaned = re.sub(r'^(the|a|an)\s+', '', name, flags=re.IGNORECASE)

    # Replace non-alphanumeric with underscore
    cleaned = re.sub(r'[^a-zA-Z0-9]+', '_', cleaned)

    # Uppercase and strip edge underscores
    cleaned = cleaned.upper().strip('_')

    # Collapse multiple underscores
    cleaned = re.sub(r'_+', '_', cleaned)

    return f"[{category_prefix}{cleaned}]"


def validate_tag(tag: str) -> Tuple[bool, Optional[str]]:
    """Validate a canonical tag format.

    Valid format: [PREFIX_NAME] where PREFIX is a valid category prefix
    and NAME is uppercase alphanumeric with underscores.

    Returns (is_valid, error_message)
    """
    if not tag:
        return False, "Tag is empty"

    if not tag.startswith('[') or not tag.endswith(']'):
        return False, "Tag must be wrapped in square brackets"

    match = TAG_PATTERN.match(tag)
    if not match:
        return False, "Tag must match pattern [PREFIX_NAME] with uppercase letters"

    prefix = match.group(1) + '_'
    if prefix not in VALID_PREFIXES:
        return False, f"Invalid prefix '{prefix}'. Valid: {VALID_PREFIXES}"

    name = match.group(2)
    if name.startswith('_') or name.endswith('_'):
        return False, "Name cannot start or end with underscore"

    if '__' in name:
        return False, "Name cannot contain double underscores"

    return True, None


def extract_prefix(tag: str) -> Optional[str]:
    """Extract the category prefix from a canonical tag."""
    is_valid, _ = validate_tag(tag)
    if not is_valid:
        return None

    inner = tag[1:-1]  # Remove brackets
    parts = inner.split('_', 1)
    return parts[0] + '_'


def extract_name(tag: str) -> Optional[str]:
    """Extract the name portion from a canonical tag."""
    is_valid, _ = validate_tag(tag)
    if not is_valid:
        return None

    inner = tag[1:-1]  # Remove brackets
    parts = inner.split('_', 1)
    return parts[1] if len(parts) > 1 else None


def extract_tags_from_text(text: str) -> list:
    """Extract all canonical tags from prose text."""
    return TAG_EXTRACT_PATTERN.findall(text)

