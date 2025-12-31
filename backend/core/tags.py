"""Canonical tag system for Morpheus Script v2."""
import re
from typing import Optional, Tuple
from enum import Enum


class EntityCategory(Enum):
    """Entity category prefixes."""
    CHARACTER = "CHAR_"
    LOCATION = "LOC_"
    PROP = "PROP_"
    POLITICAL = "POLITICAL_"
    SPECIES = "SPECIES_"
    BIOME = "BIOME_"
    CELESTIAL = "CELESTIAL_"
    TECH = "TECH_"
    STYLE = "STYLE_"
    CULTURE = "CULTURE_"


VALID_PREFIXES = [e.value for e in EntityCategory]

# Strict pattern: [PREFIX_NAME] where NAME is uppercase alphanumeric + underscores
TAG_PATTERN = re.compile(r'^\[([A-Z]+)_([A-Z0-9_]+)\]$')

# Extraction pattern: finds tags in prose
TAG_EXTRACT_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')


def validate_tag(tag: str) -> Tuple[bool, Optional[str]]:
    """Validate a canonical tag. Returns (is_valid, error_message)."""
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


def parse_tag(tag: str) -> Optional[dict]:
    """Parse a valid tag into components."""
    is_valid, _ = validate_tag(tag)
    if not is_valid:
        return None
    
    inner = tag[1:-1]
    parts = inner.split('_', 1)
    prefix = parts[0] + '_'
    name = parts[1] if len(parts) > 1 else ''
    
    return {
        'tag': tag,
        'prefix': prefix,
        'category': EntityCategory(prefix).name,
        'name': name,
        'parent_tag': get_parent_tag(tag),
        'display_name': name.replace('_', ' ').title()
    }


def get_parent_tag(tag: str) -> Optional[str]:
    """Extract parent tag from hierarchical tag."""
    inner = tag[1:-1]
    parts = inner.split('_')
    prefix = parts[0] + '_'
    name_parts = parts[1:]
    
    if len(name_parts) <= 1:
        return None
    
    parent_name = '_'.join(name_parts[:-1])
    return f"[{prefix}{parent_name}]"


def generate_tag(name: str, category: EntityCategory) -> str:
    """Generate a canonical tag from a human-readable name."""
    cleaned = re.sub(r'^(the|a|an)\s+', '', name, flags=re.IGNORECASE)
    cleaned = re.sub(r'[^a-zA-Z0-9]+', '_', cleaned)
    cleaned = cleaned.upper().strip('_')
    cleaned = re.sub(r'_+', '_', cleaned)
    return f"[{category.value}{cleaned}]"


def extract_tags_from_text(text: str) -> list[str]:
    """Extract all canonical tags from prose text."""
    matches = TAG_EXTRACT_PATTERN.findall(text)
    return [f"[{m}]" for m in matches]


# Category colors for UI
CATEGORY_COLORS = {
    "CHAR_": "#4A90D9",
    "LOC_": "#7CB342",
    "PROP_": "#FFB300",
    "POLITICAL_": "#E53935",
    "SPECIES_": "#8E24AA",
    "BIOME_": "#00897B",
    "CELESTIAL_": "#3949AB",
    "TECH_": "#F4511E",
    "STYLE_": "#D81B60",
    "CULTURE_": "#6D4C41",
}


def get_tag_display_color(prefix: str) -> str:
    """Get UI color for tag category."""
    return CATEGORY_COLORS.get(prefix, "#757575")

