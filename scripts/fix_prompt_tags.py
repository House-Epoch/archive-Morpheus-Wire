#!/usr/bin/env python3
"""Fix Storyboard_Prompts.txt tags to match WORLD_BIBLE.json tags."""

from pathlib import Path
import re

# Define the tag mapping from prompts to WORLD_BIBLE
tag_mapping = {
    'LOC_ALLEYWAY': 'LOC_BROWNSTONE_STREET',
    'LOC_ROOFTOP': 'LOC_FIRE_ESCAPE',
    'LOC_LEDGE': 'LOC_FIRE_ESCAPE',
    'LOC_STREET': 'LOC_BROWNSTONE_STREET',
    'LOC_FENCE_LINE': 'LOC_CENTRAL_PARK',
    'LOC_SIDEWALK': 'LOC_BROWNSTONE_STREET',
}

def fix_prompt_tags(project_name: str):
    """Fix tags in Storyboard_Prompts.txt to match WORLD_BIBLE.json."""
    prompts_path = Path(f'projects/{project_name}/inputs/script/Storyboard_Prompts.txt')
    
    if not prompts_path.exists():
        print(f"[ERROR] Prompts file not found: {prompts_path}")
        return
    
    content = prompts_path.read_text()
    original_content = content
    
    print(f"Fixing tags in {prompts_path.name}...")
    print("\nTag Mapping:")
    
    for old_tag, new_tag in tag_mapping.items():
        count = content.count(f'[{old_tag}]')
        if count > 0:
            print(f"  [{old_tag}] -> [{new_tag}] ({count} occurrences)")
            content = content.replace(f'[{old_tag}]', f'[{new_tag}]')
    
    if content != original_content:
        prompts_path.write_text(content)
        print(f"\n✅ Updated {prompts_path.name}")
    else:
        print("\n✅ No changes needed - tags already match WORLD_BIBLE")

if __name__ == '__main__':
    import sys
    project = sys.argv[1] if len(sys.argv) > 1 else 'Test'
    fix_prompt_tags(project)

