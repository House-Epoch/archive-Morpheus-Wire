#!/usr/bin/env python3
"""Add character tags to storyboard prompts for consistent character detection.

This script scans Storyboard_Prompts.txt for character name variations and
adds explicit [TAG] markers to ensure the character system always detects them.

Usage:
    python add_character_tags.py <project_name>
    python add_character_tags.py Genscape_Journey_of_Creator_and_IP
    python add_character_tags.py Genscape_Journey_of_Creator_and_IP --dry-run
"""

import argparse
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

from tag_system import TagParser, TagValidator, correct_tags

# Character detection patterns - maps regex patterns to their canonical tag
# Order matters: more specific patterns should come first
CHARACTER_PATTERNS: Dict[str, List[str]] = {
    "ANYTHING_KATY": [
        r'"Anything Katy"',
        r"'Anything Katy'",
        r'animated "Anything Katy"',
        r"animated Katy",
        r"Anything Katy",
        r"\bKaty\b(?!'s)",  # Katy but not Katy's (possessive handled separately)
        r"Katy's",
    ],
    "MARCUS": [
        r"real Marcus",
        r"Marcus's",
        r"\bMarcus\b",
        r"the creator",
        r"the artist",
        r"young Black male digital artist",
    ],
    "SHADOWY_FIGURES": [
        r"SHADOWY FIGURES",
        r"shadowy figures",
        r"STALKER FIGURES",
        r"stalker figures",
        r"Stalker Figures",
        r"Shadowy Figures",
        r"camera-lens eyes",
        r"CAMERA-LENS EYES",
        r"the figures",
        r"The figures",
    ],
    "BUTLER": [
        r"Genscape Butler",
        r"GENSCAPE BUTLER",
        r"the Butler",
        r"Butler",
    ],
    "GENSCAPE_ISLAND": [
        r"Genscape Island",
        r"GENSCAPE ISLAND",
        r"Genscape island",
        r"floating island",
        r"FLOATING ISLAND",
    ],
}


def detect_characters_in_text(text: str) -> Set[str]:
    """Detect which characters are mentioned in a text block.

    Returns set of character tags found.
    """
    found = set()

    for tag, patterns in CHARACTER_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, text, re.IGNORECASE):
                found.add(tag)
                break  # Found this character, move to next

    return found


def extract_existing_tags(text: str) -> Set[str]:
    """Extract any existing [TAG] markers from text using TagParser.

    Uses the canonical TagParser pattern for consistency.
    """
    parser = TagParser()
    tags = parser.extract_tags(text)
    return {tag.name for tag in tags}


def add_tags_to_prompt(prompt: str, tags: Set[str]) -> str:
    """Add missing tags to the beginning of a prompt.

    Also validates and corrects any malformed tags in the prompt.
    """
    # First, correct any malformed tags in the prompt
    corrected_prompt = correct_tags(prompt)

    existing = extract_existing_tags(corrected_prompt)
    missing = tags - existing

    if not missing:
        return corrected_prompt  # All tags already present

    # Build tag string
    tag_str = " ".join(f"[{tag}]" for tag in sorted(missing))

    # Add tags at the beginning of the prompt
    return f"{tag_str} {corrected_prompt}"


def process_storyboard_file(filepath: Path, dry_run: bool = False) -> Tuple[int, int]:
    """Process a storyboard file and add character tags.
    
    Returns (prompts_modified, tags_added) counts.
    """
    with filepath.open("r", encoding="utf-8") as f:
        content = f.read()
    
    lines = content.split("\n")
    modified_lines = []
    prompts_modified = 0
    tags_added = 0
    
    i = 0
    while i < len(lines):
        line = lines[i]
        
        # Check if this is a "Prompt:" line
        if line.strip().startswith("Prompt:"):
            # Collect the full prompt (may span multiple lines)
            prompt_lines = [line]
            j = i + 1
            
            # Collect lines until we hit a blank line or metadata line
            while j < len(lines):
                next_line = lines[j]
                stripped = next_line.strip()
                
                # Stop at blank line, Aspect Ratio, Mood, Colors, Style, or new section
                if (not stripped or 
                    stripped.startswith("Aspect Ratio:") or
                    stripped.startswith("Mood:") or
                    stripped.startswith("Colors:") or
                    stripped.startswith("Style:") or
                    stripped.startswith("---") or
                    stripped.startswith("===")):
                    break
                
                prompt_lines.append(next_line)
                j += 1
            
            # Join prompt lines and detect characters
            full_prompt = "\n".join(prompt_lines)
            prompt_text = full_prompt.replace("Prompt:\n", "").replace("Prompt: ", "")
            
            detected = detect_characters_in_text(prompt_text)
            existing = extract_existing_tags(prompt_text)
            missing = detected - existing
            
            if missing:
                # Add tags to the first line after "Prompt:"
                tag_str = " ".join(f"[{tag}]" for tag in sorted(missing))
                
                # Find where to insert tags
                if prompt_lines[0].strip() == "Prompt:":
                    # Tags go at start of next line
                    if len(prompt_lines) > 1:
                        prompt_lines[1] = tag_str + " " + prompt_lines[1]
                    else:
                        prompt_lines.append(tag_str)
                else:
                    # "Prompt: <text>" format - insert after "Prompt: "
                    prompt_lines[0] = prompt_lines[0].replace("Prompt: ", f"Prompt:\n{tag_str} ", 1)
                
                prompts_modified += 1
                tags_added += len(missing)
                
                if dry_run:
                    shot_line = ""
                    # Find the shot header
                    for k in range(i - 1, max(0, i - 10), -1):
                        if lines[k].strip().startswith("SHOT"):
                            shot_line = lines[k].strip()
                            break
                    print(f"  {shot_line}")
                    print(f"    + Adding: {', '.join(sorted(missing))}")
            
            # Add processed prompt lines
            modified_lines.extend(prompt_lines)
            i = j
            continue
        
        modified_lines.append(line)
        i += 1
    
    if not dry_run and prompts_modified > 0:
        with filepath.open("w", encoding="utf-8") as f:
            f.write("\n".join(modified_lines))
    
    return prompts_modified, tags_added


def main():
    parser = argparse.ArgumentParser(
        description="Add character tags to storyboard prompts"
    )
    parser.add_argument("project", help="Project name")
    parser.add_argument(
        "--dry-run", "-n",
        action="store_true",
        help="Show what would be changed without modifying files"
    )
    args = parser.parse_args()
    
    # Find project directory
    script_dir = Path(__file__).resolve().parent
    workspace_root = script_dir.parent
    project_dir = workspace_root / "projects" / args.project
    
    if not project_dir.exists():
        print(f"[ERROR] Project not found: {project_dir}")
        return 1
    
    # Find storyboard file
    storyboard_path = project_dir / "inputs" / "script" / "Storyboard_Prompts.txt"
    
    if not storyboard_path.exists():
        print(f"[ERROR] Storyboard not found: {storyboard_path}")
        return 1
    
    print(f"[INFO] Processing: {storyboard_path}")
    print(f"[INFO] Dry run: {args.dry_run}")
    print()
    
    if args.dry_run:
        print("[DRY RUN] Would add the following tags:")
        print()
    
    prompts_modified, tags_added = process_storyboard_file(
        storyboard_path, 
        dry_run=args.dry_run
    )
    
    print()
    print(f"[SUMMARY] Prompts modified: {prompts_modified}")
    print(f"[SUMMARY] Tags added: {tags_added}")
    
    if args.dry_run and prompts_modified > 0:
        print()
        print("[INFO] Run without --dry-run to apply changes")
    
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

