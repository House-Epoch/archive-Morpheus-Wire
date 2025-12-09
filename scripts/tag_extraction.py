#!/usr/bin/env python3
"""Tag extraction and categorization for reference generation.

Unified module for extracting tags from prompts and categorizing them
into characters, environments, and props.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tag_system import TagParser

# Use canonical TagParser for tag extraction
_tag_parser = TagParser()

# System/style tags to ignore (not content references)
SYSTEM_TAGS = {
    'STYLE_MOOD_REFERENCE', 'STYLE_REF', 'STYLE',
    'BRAND_LOGO', 'BRAND_REFERENCE', 'BRAND',
    'REFERENCE', 'MOOD', 'TONE'
}

# Prefixes that indicate environment/location (not character)
ENVIRONMENT_PREFIXES = ('LOC_', 'ENV_', 'LOCATION_', 'ENVIRONMENT_')


def is_system_tag(tag: str) -> bool:
    """Check if a tag is a system/style tag to ignore."""
    for sys_tag in SYSTEM_TAGS:
        if tag == sys_tag or tag.startswith(sys_tag):
            return True
    return False


def is_environment_tag(tag: str) -> bool:
    """Check if a tag is an environment/location tag."""
    for prefix in ENVIRONMENT_PREFIXES:
        if tag.startswith(prefix):
            return True
    return False


def extract_tags_from_prompts(prompts_path: Path) -> Dict[str, List[str]]:
    """Extract all unique tags from storyboard prompts file.
    
    Returns dict mapping tag -> list of shot IDs where it appears.
    """
    if not prompts_path.exists():
        print(f"[ERROR] Prompts file not found: {prompts_path}")
        return {}

    content = prompts_path.read_text(encoding='utf-8')
    
    # Track tags and their shot appearances
    tag_shots: Dict[str, List[str]] = defaultdict(list)
    
    # Parse shot by shot
    current_shot = None
    for line in content.split('\n'):
        # Detect shot headers like "SHOT 1.1 | THE FINAL STROKE"
        shot_match = re.match(r'SHOT\s+(\d+\.\d+)', line)
        if shot_match:
            current_shot = shot_match.group(1)
            continue

        # Extract tags from this line using canonical TagParser
        tags = _tag_parser.extract_tags(line)
        for tag in tags:
            if current_shot and current_shot not in tag_shots[tag.name]:
                tag_shots[tag.name].append(current_shot)

    return dict(tag_shots)


def categorize_tags(
    tags: Dict[str, List[str]]
) -> Tuple[Dict[str, List[str]], Dict[str, List[str]], Dict[str, List[str]]]:
    """Categorize tags into characters, environments, and props.

    Returns (characters, environments, props) dicts.
    """
    characters: Dict[str, List[str]] = {}
    environments: Dict[str, List[str]] = {}
    props: Dict[str, List[str]] = {}
    
    for tag, shots in tags.items():
        if is_system_tag(tag):
            continue  # Skip system/meta tags entirely
        
        if is_environment_tag(tag):
            environments[tag] = shots
        elif tag.startswith('PROP_') or tag.startswith('PROPS_'):
            props[tag] = shots
        else:
            characters[tag] = shots
    
    return characters, environments, props


def extract_tag_context_from_prompts(prompts_path: Path, tag: str) -> str:
    """Extract all context about a tag from prompts file.

    Returns raw text snippets mentioning this tag for Gemini to analyze.
    """
    if not prompts_path.exists():
        return ""

    content = prompts_path.read_text(encoding='utf-8')
    tag_pattern = f"\\[{tag}\\]"

    # Find all lines containing this tag
    mentions = []
    for line in content.split('\n'):
        if re.search(tag_pattern, line):
            mentions.append(line.strip())

    return "\n".join(mentions[:10])  # Max 10 mentions

