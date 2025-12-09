#!/usr/bin/env python3
"""Unified reference extraction pipeline for all tag types.

Handles characters, environments, and props with a single cohesive workflow:
1. Extract tags from prompts
2. Categorize into characters/environments/props
3. Create reference folders
4. Scan for existing media
5. Generate descriptions with Gemini
6. Generate reference sheets with Nano Banana
7. Save to character_config.json

This replaces the character-centric extract_characters.py with a unified,
type-agnostic pipeline that treats all tag types equally.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from tag_extraction import (
    extract_tags_from_prompts,
    categorize_tags,
    extract_tag_context_from_prompts,
)
from reference_manager import (
    create_reference_folders,
    scan_existing_media,
    archive_unlisted_folders,
)


def _extract_tags_from_world_bible(project: ProjectConfig) -> tuple:
    """Extract tags from WORLD_BIBLE.json as source of truth.

    Returns (characters_dict, environments_dict, props_dict) where each dict
    maps tag_name -> list of shot appearances (empty list for world bible tags).
    """
    import json

    characters = {}
    environments = {}
    props = {}

    world_bible_path = project.script_dir / "WORLD_BIBLE.json"
    if not world_bible_path.exists():
        return characters, environments, props

    try:
        data = json.loads(world_bible_path.read_text(encoding='utf-8'))

        # Extract character tags
        for char in data.get('characters', []):
            tag_id = char.get('id', '').upper()
            if tag_id:
                characters[tag_id] = []

        # Extract location/environment tags
        for loc in data.get('locations', []):
            tag_id = loc.get('id', '').upper()
            if tag_id:
                environments[tag_id] = []

        # Extract prop tags
        for prop in data.get('props_resources', []):
            tag_id = prop.get('id', '').upper()
            if tag_id:
                props[tag_id] = []

    except Exception as e:
        print(f"[WARN] Failed to load WORLD_BIBLE.json: {e}")

    return characters, environments, props


def extract_references(project: ProjectConfig, generate_sheets: bool = False) -> None:
    """Main unified reference extraction pipeline.

    Processes all tag types (characters, environments, props) through a single
    cohesive workflow.

    Args:
        project: ProjectConfig instance
        generate_sheets: If True, generate Nano Banana reference sheets
    """
    print(f"\n{'='*60}")
    print(f"  UNIFIED REFERENCE EXTRACTION")
    print(f"  Project: {project.project_name}")
    print(f"{'='*60}\n")

    # Archive old config
    config_path = project.character_config_path
    if config_path.exists():
        content = config_path.read_text(encoding='utf-8').strip()
        if content:
            from archive_utils import archive_file
            archive_file(config_path, subfolder="archive", copy=False)
            print("[RESET] Starting with fresh character_config.json\n")

    # STEP 1: Extract tags from WORLD_BIBLE (source of truth)
    print("[STEP 1] Loading tags from WORLD_BIBLE.json...")
    characters, environments, props = _extract_tags_from_world_bible(project)

    # STEP 2: Merge with tags from Storyboard_Prompts.txt for context
    print("[STEP 2] Merging with Storyboard_Prompts.txt for context...")
    prompt_tags = extract_tags_from_prompts(project.storyboard_prompts_path)

    if prompt_tags:
        prompt_chars, prompt_envs, prompt_props = categorize_tags(prompt_tags)
        # Merge shot appearances from prompts into world bible tags
        for tag, shots in prompt_chars.items():
            if tag in characters:
                characters[tag] = shots
            else:
                # Add tags from prompts that aren't in world bible
                characters[tag] = shots
        for tag, shots in prompt_envs.items():
            if tag in environments:
                environments[tag] = shots
            else:
                # Add tags from prompts that aren't in world bible
                environments[tag] = shots
        for tag, shots in prompt_props.items():
            if tag in props:
                props[tag] = shots
            else:
                # Add tags from prompts that aren't in world bible
                props[tag] = shots

    total_tags = len(characters) + len(environments) + len(props)
    if total_tags == 0:
        print("[WARN] No tags found in WORLD_BIBLE.json.")
        return

    print(f"  Found {total_tags} unique tags from WORLD_BIBLE\n")

    print(f"  Characters: {len(characters)}")
    for tag, shots in sorted(characters.items()):
        print(f"    [{tag}] - appears in {len(shots)} shots")

    print(f"\n  Environments: {len(environments)}")
    for tag, shots in sorted(environments.items()):
        print(f"    [{tag}] - appears in {len(shots)} shots")

    print(f"\n  Props: {len(props)}")
    for tag, shots in sorted(props.items()):
        print(f"    [{tag}] - appears in {len(shots)} shots\n")

    # STEP 3: Create reference folders
    print("[STEP 3] Creating reference folders...")
    create_reference_folders(project, characters, environments, props)
    print()

    # STEP 4: Scan for existing media
    print("[STEP 4] Scanning for existing reference images...")
    existing_media = scan_existing_media(project, characters, environments, props)
    if not existing_media:
        print("  (No existing reference images found)\n")
    else:
        print()

    # STEP 5: Archive unlisted folders
    print("[STEP 5] Archiving unlisted folders...")
    archived = archive_unlisted_folders(project, characters, environments, props)
    if archived:
        for folder in archived:
            print(f"  [ARCHIVED] {folder}")
    else:
        print("  (No folders to archive)")
    print()

    # STEP 6: Generate descriptions with Gemini
    print("[STEP 6] Generating descriptions with Gemini...")
    from extract_characters import (
        generate_tag_descriptions_with_gemini,
        save_tag_descriptions_to_config,
    )
    descriptions = generate_tag_descriptions_with_gemini(
        project, characters, environments, props, existing_media
    )
    save_tag_descriptions_to_config(project, descriptions)
    print()

    # STEP 7: Generate reference sheets (optional)
    if generate_sheets:
        print("[STEP 7] Generating reference sheets with Nano Banana...")
        from extract_characters import generate_reference_sheets_for_empty_folders
        chars_gen, envs_gen, props_gen = generate_reference_sheets_for_empty_folders(
            project, characters, environments, props, existing_media
        )
        print(f"\n  Generated {chars_gen} character sheets")
        print(f"  Generated {envs_gen} environment sheets")
        print(f"  Generated {props_gen} prop sheets\n")

        # Run character labeler
        print("[STEP 8] Running character labeler...")
        from extract_characters import run_character_labeler
        run_character_labeler(project)
    else:
        print("[STEP 7] Skipping reference sheet generation (use --generate-sheets to enable)\n")

    print(f"{'='*60}")
    print(f"  EXTRACTION COMPLETE")
    print("  Reference folders and descriptions are ready for use")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    generate_sheets = "--generate-sheets" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]

    if not args:
        print("Usage: python extract_references.py <project_name> [--generate-sheets]")
        print("\nThis unified pipeline:")
        print("  1. Scans Storyboard_Prompts.txt for [TAG] markers")
        print("  2. Categorizes tags into characters, environments, and props")
        print("  3. Creates folders for each tag type")
        print("  4. Scans for existing reference images")
        print("  5. Archives unlisted folders")
        print("  6. Generates descriptions with Gemini")
        print("  7. Generates reference sheets with Nano Banana (with --generate-sheets)")
        print("  8. Runs character labeler to finalize configuration")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)

    config = ProjectConfig(args[0])
    config.print_status()

    extract_references(config, generate_sheets=generate_sheets)

