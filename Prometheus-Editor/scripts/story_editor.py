#!/usr/bin/env python3
"""Story Editor - Modify story/character/style documents and regenerate affected frames.

This is the EDIT function (distinct from GENERATE):
- User prompts changes to story, characters, scenes, or visual style
- Claude/Gemini processes changes to update relevant documents:
  - WORLD_BIBLE.json (characters, locations, sequences)
  - STORY_DOCUMENT.md (narrative content)
  - character_config.json (character references)
  - style_guide.txt (visual style)
  - Storyboard_Prompts.txt (image prompts)
- System re-ingests the changes
- Only affected frames are regenerated on the current storyboard

Scopes:
  --scope character  : Focus on character changes (appearance, personality, arc)
  --scope scene      : Focus on scene/location changes (setting, atmosphere)
  --scope style      : Focus on visual style changes (color, lighting, mood)
  --scope all        : Analyze all documents (default)

Usage:
    python story_editor.py <project_name>
    python story_editor.py <project_name> --change "Make the protagonist older"
    python story_editor.py <project_name> --change "Change to night setting" --scope scene
    python story_editor.py <project_name> --change "Make it more noir" --scope style
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from storyboard import parse_storyboard, Shot, ImageGenerator
from character_system import CharacterSystem


# ============================================================================
#  CONSTANTS
# ============================================================================

GEMINI_MODEL = "gemini-2.5-flash"  # Updated to Flash for speed
CLAUDE_MODEL = "claude-sonnet-4-5-20250929"  # Updated to Sonnet 4.5

# Valid edit scopes
VALID_SCOPES = ["character", "scene", "style", "all"]

# ============================================================================
#  ANALYSIS PROMPTS - Scope-specific
# ============================================================================

CHANGE_ANALYSIS_PROMPT_ALL = """You are a STORY CHANGE ANALYZER for a storyboard production system.

Given a user's requested change and the current project documents, analyze what needs to be modified.

The user wants to make this change:
"{change_request}"

=== WORLD BIBLE (characters, locations, sequences) ===
```json
{world_bible}
```

=== STORY DOCUMENT ===
```
{story_document}
```

=== CHARACTER CONFIG ===
```json
{character_config}
```

=== STYLE GUIDE ===
```
{style_guide}
```

=== STORYBOARD PROMPTS (frame references) ===
```
{storyboard_prompts}
```

Respond with ONLY valid JSON:
{{
    "analysis": "Brief explanation of the change impact",
    "world_bible_edits": [
        {{"path": "characters[0].description", "action": "replace", "new_value": "updated description"}}
    ],
    "story_document_edits": [
        {{"section": "section name", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "character_config_edits": [
        {{"character": "name", "field": "field_name", "new_value": "value"}}
    ],
    "style_guide_edits": [
        {{"section": "section name", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "storyboard_prompt_edits": [
        {{"frame": "1.1", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "affected_frames": ["1.1", "1.2", "2.3"],
    "frame_prompt_updates": [
        {{"frame": "1.1", "edit_instruction": "Update to reflect the change..."}}
    ]
}}
"""

CHANGE_ANALYSIS_PROMPT_CHARACTER = """You are a CHARACTER CHANGE ANALYZER for a storyboard production system.

Focus ONLY on character-related changes: appearance, personality, arc, relationships, visual keywords.

The user wants to make this change:
"{change_request}"

=== WORLD BIBLE CHARACTERS ===
```json
{world_bible_characters}
```

=== CHARACTER CONFIG ===
```json
{character_config}
```

=== STORYBOARD PROMPTS (for affected frames) ===
```
{storyboard_prompts}
```

Respond with ONLY valid JSON:
{{
    "analysis": "Brief explanation of the character change impact",
    "world_bible_edits": [
        {{"path": "characters[index]", "field": "field_name", "new_value": "value"}}
    ],
    "character_config_edits": [
        {{"character": "name", "field": "field_name", "new_value": "value"}}
    ],
    "affected_frames": ["1.1", "1.2"],
    "frame_prompt_updates": [
        {{"frame": "1.1", "edit_instruction": "Update character appearance..."}}
    ]
}}
"""

CHANGE_ANALYSIS_PROMPT_SCENE = """You are a SCENE/LOCATION CHANGE ANALYZER for a storyboard production system.

Focus ONLY on scene-related changes: locations, atmosphere, time of day, environment, props.

The user wants to make this change:
"{change_request}"

=== WORLD BIBLE LOCATIONS ===
```json
{world_bible_locations}
```

=== WORLD BIBLE SEQUENCES ===
```json
{world_bible_sequences}
```

=== STORY DOCUMENT ===
```
{story_document}
```

=== STORYBOARD PROMPTS ===
```
{storyboard_prompts}
```

Respond with ONLY valid JSON:
{{
    "analysis": "Brief explanation of the scene change impact",
    "world_bible_edits": [
        {{"path": "locations[index]", "field": "field_name", "new_value": "value"}}
    ],
    "story_document_edits": [
        {{"section": "section name", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "storyboard_prompt_edits": [
        {{"frame": "1.1", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "affected_frames": ["1.1", "1.2"],
    "frame_prompt_updates": [
        {{"frame": "1.1", "edit_instruction": "Update scene setting..."}}
    ]
}}
"""

CHANGE_ANALYSIS_PROMPT_STYLE = """You are a VISUAL STYLE CHANGE ANALYZER for a storyboard production system.

Focus ONLY on visual style changes: color palette, lighting, mood, artistic style, rendering approach.

The user wants to make this change:
"{change_request}"

=== CURRENT STYLE GUIDE ===
```
{style_guide}
```

=== WORLD BIBLE TONE/GENRE ===
```json
{world_bible_tone}
```

=== STORYBOARD PROMPTS (sample) ===
```
{storyboard_prompts}
```

Respond with ONLY valid JSON:
{{
    "analysis": "Brief explanation of the style change impact",
    "style_guide_edits": [
        {{"section": "section name", "old_text": "text to find", "new_text": "replacement text"}}
    ],
    "world_bible_edits": [
        {{"path": "tone", "action": "replace", "new_value": ["new", "tone", "values"]}}
    ],
    "storyboard_prompt_edits": [
        {{"frame": "all", "style_prefix": "New style instruction to prepend to all prompts"}}
    ],
    "affected_frames": ["all"],
    "frame_prompt_updates": [
        {{"frame": "all", "edit_instruction": "Apply new visual style..."}}
    ]
}}
"""

DOCUMENT_UPDATE_PROMPT = """You are a DOCUMENT EDITOR. Apply the following edits to the document precisely.

Original document:
```
{document}
```

Edits to apply:
{edits}

Return the COMPLETE updated document with all edits applied. Maintain the original formatting and structure.
Only output the document content, no explanations or markdown code blocks.
"""


# ============================================================================
#  API CLIENTS
# ============================================================================

def call_gemini(prompt: str, api_key: str) -> str:
    """Call Gemini 2.5 Flash for text generation."""
    import requests

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

    response = requests.post(
        url,
        params={"key": api_key},
        headers={"Content-Type": "application/json"},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3}
        },
        timeout=None  # No timeout - wait for completion
    )

    if response.status_code != 200:
        raise Exception(f"Gemini API error: {response.status_code} - {response.text}")

    data = response.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def call_claude(prompt: str, api_key: str) -> str:
    """Call Claude for text generation."""
    import requests

    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json"
        },
        json={
            "model": CLAUDE_MODEL,
            "max_tokens": 8192,
            "messages": [{"role": "user", "content": prompt}]
        },
        timeout=None  # No timeout - wait for completion
    )

    if response.status_code != 200:
        raise Exception(f"Claude API error: {response.status_code} - {response.text}")

    data = response.json()
    return data["content"][0]["text"]


def get_llm_client(project: ProjectConfig) -> Tuple[callable, str]:
    """Get the best available LLM client (prefer Claude, fallback to Gemini)."""
    claude_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
    gemini_key = project.get_api_key()

    if claude_key:
        return lambda p: call_claude(p, claude_key), "Claude"
    elif gemini_key:
        return lambda p: call_gemini(p, gemini_key), "Gemini"
    else:
        raise RuntimeError("No API key found. Set ANTHROPIC_API_KEY or GEMINI_API_KEY.")


# ============================================================================
#  DOCUMENT LOADING
# ============================================================================

def load_story_document(project: ProjectConfig) -> str:
    """Load the STORY_DOCUMENT.md content."""
    story_path = project.script_dir / "STORY_DOCUMENT.md"
    if not story_path.exists():
        return ""
    return story_path.read_text(encoding="utf-8")


def load_character_config(project: ProjectConfig) -> Dict:
    """Load the character_config.json."""
    if not project.character_config_path.exists():
        return {}
    return json.loads(project.character_config_path.read_text(encoding="utf-8"))


def load_storyboard_prompts(project: ProjectConfig) -> str:
    """Load the Storyboard_Prompts.txt content."""
    if not project.storyboard_prompts_path.exists():
        return ""
    return project.storyboard_prompts_path.read_text(encoding="utf-8")


def load_world_bible(project: ProjectConfig) -> Dict:
    """Load the WORLD_BIBLE.json content."""
    world_bible_path = project.script_dir / "WORLD_BIBLE.json"
    if not world_bible_path.exists():
        return {}
    try:
        return json.loads(world_bible_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def load_style_guide(project: ProjectConfig) -> str:
    """Load the style_guide.txt content."""
    # Check multiple possible locations
    style_paths = [
        project.config_dir / "style_guide.txt",
        project.script_dir / "style_guide.txt",
        project.inputs_dir / "style_guide.txt" if hasattr(project, 'inputs_dir') else None,
    ]

    for path in style_paths:
        if path and path.exists():
            return path.read_text(encoding="utf-8")

    # Also check character_config for embedded style_guide
    char_config = load_character_config(project)
    if "style_guide" in char_config:
        return char_config["style_guide"]

    return ""


def get_style_guide_path(project: ProjectConfig) -> Path:
    """Get the path where style_guide.txt should be saved."""
    return project.config_dir / "style_guide.txt"


def save_story_document(project: ProjectConfig, content: str):
    """Save updated STORY_DOCUMENT.md with backup to archive subfolder."""
    from archive_utils import archive_with_reason

    story_path = project.script_dir / "STORY_DOCUMENT.md"

    # Create backup in archive subfolder
    if story_path.exists():
        archive_with_reason(story_path, "backup", copy=True)

    story_path.write_text(content, encoding="utf-8")
    print(f"  ✓ Updated STORY_DOCUMENT.md")


def save_character_config(project: ProjectConfig, config: Dict):
    """Save updated character_config.json with backup to archive subfolder."""
    from archive_utils import archive_with_reason

    config_path = project.character_config_path

    # Create backup in archive subfolder
    if config_path.exists():
        archive_with_reason(config_path, "backup", copy=True)

    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(f"  ✓ Updated character_config.json")


def save_world_bible(project: ProjectConfig, world_bible: Dict):
    """Save updated WORLD_BIBLE.json with backup to archive subfolder."""
    from archive_utils import archive_with_reason

    world_bible_path = project.script_dir / "WORLD_BIBLE.json"

    # Create backup in archive subfolder
    if world_bible_path.exists():
        archive_with_reason(world_bible_path, "backup", copy=True)

    world_bible_path.write_text(json.dumps(world_bible, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  ✓ Updated WORLD_BIBLE.json")


def save_style_guide(project: ProjectConfig, content: str):
    """Save updated style_guide.txt with backup to archive subfolder."""
    from archive_utils import archive_with_reason

    style_path = get_style_guide_path(project)
    style_path.parent.mkdir(parents=True, exist_ok=True)

    # Create backup in archive subfolder
    if style_path.exists():
        archive_with_reason(style_path, "backup", copy=True)

    style_path.write_text(content, encoding="utf-8")
    print(f"  ✓ Updated style_guide.txt")


def save_storyboard_prompts(project: ProjectConfig, content: str):
    """Save updated Storyboard_Prompts.txt with backup to archive subfolder."""
    from archive_utils import archive_with_reason

    prompts_path = project.storyboard_prompts_path

    # Create backup in archive subfolder
    if prompts_path.exists():
        archive_with_reason(prompts_path, "backup", copy=True)

    prompts_path.write_text(content, encoding="utf-8")
    print(f"  ✓ Updated Storyboard_Prompts.txt")


# ============================================================================
#  CHANGE ANALYSIS
# ============================================================================

def analyze_change(project: ProjectConfig, change_request: str, llm_call: callable,
                   scope: str = "all") -> Dict:
    """Analyze the requested change and determine what needs to be modified.

    Args:
        project: Project configuration
        change_request: User's change request
        llm_call: Function to call LLM
        scope: One of "character", "scene", "style", or "all"
    """
    print(f"\n  Analyzing change request (scope: {scope})...")

    # Load all documents
    story_doc = load_story_document(project)
    char_config = load_character_config(project)
    storyboard = load_storyboard_prompts(project)
    world_bible = load_world_bible(project)
    style_guide = load_style_guide(project)

    # Build scope-specific prompt
    if scope == "character":
        prompt = CHANGE_ANALYSIS_PROMPT_CHARACTER.format(
            change_request=change_request,
            world_bible_characters=json.dumps(world_bible.get("characters", []), indent=2)[:6000],
            character_config=json.dumps(char_config, indent=2)[:4000],
            storyboard_prompts=storyboard[:3000]
        )
    elif scope == "scene":
        prompt = CHANGE_ANALYSIS_PROMPT_SCENE.format(
            change_request=change_request,
            world_bible_locations=json.dumps(world_bible.get("locations", []), indent=2)[:4000],
            world_bible_sequences=json.dumps(world_bible.get("sequence_seeds", []), indent=2)[:4000],
            story_document=story_doc[:6000],
            storyboard_prompts=storyboard[:3000]
        )
    elif scope == "style":
        prompt = CHANGE_ANALYSIS_PROMPT_STYLE.format(
            change_request=change_request,
            style_guide=style_guide[:4000] if style_guide else "(No style guide defined)",
            world_bible_tone=json.dumps({
                "genre": world_bible.get("genre", []),
                "tone": world_bible.get("tone", [])
            }, indent=2),
            storyboard_prompts=storyboard[:3000]
        )
    else:  # scope == "all"
        prompt = CHANGE_ANALYSIS_PROMPT_ALL.format(
            change_request=change_request,
            world_bible=json.dumps(world_bible, indent=2)[:8000] if world_bible else "{}",
            story_document=story_doc[:6000],
            character_config=json.dumps(char_config, indent=2)[:3000],
            style_guide=style_guide[:2000] if style_guide else "(No style guide)",
            storyboard_prompts=storyboard[:3000]
        )

    response = llm_call(prompt)

    # Parse JSON from response
    try:
        # Handle markdown code blocks
        if "```json" in response:
            response = response.split("```json")[1].split("```")[0]
        elif "```" in response:
            response = response.split("```")[1].split("```")[0]

        return json.loads(response.strip())
    except json.JSONDecodeError as e:
        print(f"  [ERROR] Failed to parse analysis: {e}")
        print(f"  Raw response: {response[:500]}...")
        return {}


def apply_story_edits(project: ProjectConfig, edits: List[Dict], llm_call: callable):
    """Apply edits to STORY_DOCUMENT.md."""
    if not edits:
        return

    print("\n  Applying story document edits...")

    story_doc = load_story_document(project)

    # Format edits for the LLM
    edit_instructions = "\n".join([
        f"- In section '{e.get('section', 'unknown')}': Replace \"{e.get('old_text', '')}\" with \"{e.get('new_text', '')}\""
        for e in edits
    ])

    prompt = DOCUMENT_UPDATE_PROMPT.format(
        document=story_doc,
        edits=edit_instructions
    )

    updated_doc = llm_call(prompt)
    save_story_document(project, updated_doc)


def apply_character_edits(project: ProjectConfig, edits: List[Dict]):
    """Apply edits to character_config.json."""
    if not edits:
        return

    print("\n  Applying character config edits...")

    config = load_character_config(project)

    for edit in edits:
        char_name = edit.get("character")
        field = edit.get("field")
        new_value = edit.get("new_value")

        if char_name and field and new_value is not None:
            if char_name not in config:
                config[char_name] = {}
            config[char_name][field] = new_value
            print(f"    {char_name}.{field} = {new_value}")

    save_character_config(project, config)


def apply_world_bible_edits(project: ProjectConfig, edits: List[Dict]):
    """Apply edits to WORLD_BIBLE.json."""
    if not edits:
        return

    print("\n  Applying world bible edits...")

    world_bible = load_world_bible(project)
    if not world_bible:
        print("  [WARN] No WORLD_BIBLE.json found, skipping")
        return

    for edit in edits:
        path = edit.get("path", "")
        field = edit.get("field")
        action = edit.get("action", "replace")
        new_value = edit.get("new_value")

        if not path:
            continue

        try:
            # Parse path like "characters[0].description" or "locations[1]"
            # Simple implementation for common patterns
            if "[" in path:
                # Array access: e.g., "characters[0]"
                base, rest = path.split("[", 1)
                idx_str, remainder = rest.split("]", 1)
                idx = int(idx_str)

                if base in world_bible and isinstance(world_bible[base], list):
                    if idx < len(world_bible[base]):
                        target = world_bible[base][idx]

                        # Handle nested field access
                        if remainder.startswith(".") and field:
                            target[field] = new_value
                            print(f"    {base}[{idx}].{field} updated")
                        elif field:
                            target[field] = new_value
                            print(f"    {base}[{idx}].{field} updated")
                        else:
                            # Replace entire object
                            world_bible[base][idx] = new_value
                            print(f"    {base}[{idx}] replaced")
            else:
                # Direct field access: e.g., "tone", "genre"
                if action == "replace":
                    world_bible[path] = new_value
                    print(f"    {path} = {new_value}")
                elif action == "append" and isinstance(world_bible.get(path), list):
                    world_bible[path].append(new_value)
                    print(f"    {path} += {new_value}")
        except (ValueError, KeyError, IndexError) as e:
            print(f"    [WARN] Failed to apply edit to {path}: {e}")

    save_world_bible(project, world_bible)


def apply_style_guide_edits(project: ProjectConfig, edits: List[Dict], llm_call: callable):
    """Apply edits to style_guide.txt."""
    if not edits:
        return

    print("\n  Applying style guide edits...")

    style_guide = load_style_guide(project)

    if not style_guide:
        # Create new style guide from edits
        new_sections = []
        for edit in edits:
            section = edit.get("section", "General")
            new_text = edit.get("new_text", "")
            if new_text:
                new_sections.append(f"## {section}\n{new_text}")

        if new_sections:
            style_guide = "# STYLE GUIDE\n\n" + "\n\n".join(new_sections)
            save_style_guide(project, style_guide)
        return

    # Format edits for the LLM
    edit_instructions = "\n".join([
        f"- In section '{e.get('section', 'unknown')}': Replace \"{e.get('old_text', '')}\" with \"{e.get('new_text', '')}\""
        for e in edits
    ])

    prompt = DOCUMENT_UPDATE_PROMPT.format(
        document=style_guide,
        edits=edit_instructions
    )

    updated_guide = llm_call(prompt)
    save_style_guide(project, updated_guide)


def apply_storyboard_prompt_edits(project: ProjectConfig, edits: List[Dict], llm_call: callable):
    """Apply edits to Storyboard_Prompts.txt."""
    if not edits:
        return

    print("\n  Applying storyboard prompt edits...")

    prompts = load_storyboard_prompts(project)
    if not prompts:
        print("  [WARN] No Storyboard_Prompts.txt found, skipping")
        return

    # Check for style prefix (applies to all prompts)
    style_prefix = None
    frame_edits = []

    for edit in edits:
        if edit.get("frame") == "all" and "style_prefix" in edit:
            style_prefix = edit["style_prefix"]
        elif edit.get("frame") and edit.get("old_text") and edit.get("new_text"):
            frame_edits.append(edit)

    # Apply style prefix to all prompts if specified
    if style_prefix:
        print(f"    Adding style prefix to all prompts: {style_prefix[:50]}...")
        # Insert style prefix after each "SHOT X.X" header
        import re
        def add_prefix(match):
            return match.group(0) + f"\n{style_prefix}\n"
        prompts = re.sub(r'(SHOT \d+\.\d+[^\n]*\n)', add_prefix, prompts)

    # Apply frame-specific edits
    if frame_edits:
        edit_instructions = "\n".join([
            f"- In frame {e.get('frame')}: Replace \"{e.get('old_text', '')}\" with \"{e.get('new_text', '')}\""
            for e in frame_edits
        ])

        prompt = DOCUMENT_UPDATE_PROMPT.format(
            document=prompts,
            edits=edit_instructions
        )

        prompts = llm_call(prompt)

    save_storyboard_prompts(project, prompts)


# ============================================================================
#  FRAME REGENERATION
# ============================================================================

def regenerate_affected_frames(
    project: ProjectConfig,
    affected_frames: List[str],
    frame_updates: List[Dict]
) -> int:
    """Regenerate only the frames affected by the story change.

    Uses Nano Banana with the original frame as input reference.
    """
    from storyboard import ImageGenerator
    import base64

    if not affected_frames:
        print("\n  No frames to regenerate")
        return 0

    print(f"\n  Regenerating {len(affected_frames)} affected frames...")

    api_key = project.get_api_key()
    if not api_key:
        print("  [ERROR] Gemini API key required for frame regeneration")
        return 0

    # Build frame update lookup
    update_lookup = {u["frame"]: u.get("edit_instruction", "") for u in frame_updates}

    regenerated = 0
    storyboard_dir = project.storyboard_images_dir
    iterations_dir = project.iterations_dir
    iterations_dir.mkdir(parents=True, exist_ok=True)

    for frame_id in affected_frames:
        # Find the frame file
        frame_pattern = f"shot_{frame_id.replace('.', '_')}*"
        matches = list(storyboard_dir.glob(frame_pattern))

        if not matches:
            print(f"  [SKIP] Frame {frame_id} not found")
            continue

        frame_path = matches[0]
        edit_instruction = update_lookup.get(frame_id, "Update to reflect story changes")

        print(f"\n  [{regenerated + 1}/{len(affected_frames)}] {frame_path.name}")
        print(f"    Edit: {edit_instruction[:60]}...")

        # Archive original to archive subfolder
        from archive_utils import archive_with_reason
        archive_with_reason(frame_path, "pre_edit", subfolder="archive", copy=True)

        # Load original as reference
        with open(frame_path, "rb") as f:
            img_data = base64.b64encode(f.read()).decode("utf-8")

        ext = frame_path.suffix.lower()
        mime_type = "image/png" if ext == ".png" else "image/jpeg"

        ref_images = [{
            "inline_data": {
                "mime_type": mime_type,
                "data": img_data
            }
        }]

        # Build edit prompt
        edit_prompt = f"Edit Image: {edit_instruction}\n\nMaintain all other elements exactly as shown in the input image."

        try:
            img_generator = ImageGenerator(
                generator_type="nano_banana",
                gemini_api_key=api_key
            )

            images = img_generator.generate(edit_prompt, ref_images, aspect_ratio="16:9")

            if images:
                b64_data, _ = images[0]
                img_bytes = base64.b64decode(b64_data)

                with open(frame_path, "wb") as f:
                    f.write(img_bytes)

                print(f"    ✓ Frame updated")
                regenerated += 1
            else:
                print(f"    [ERROR] No image generated")

        except Exception as e:
            print(f"    [ERROR] Regeneration failed: {e}")

    return regenerated


# ============================================================================
#  MAIN WORKFLOW
# ============================================================================

def run_story_edit(project: ProjectConfig, change_request: str, scope: str = "all",
                   regenerate: bool = True) -> bool:
    """Run the complete story edit workflow.

    Args:
        project: Project configuration
        change_request: User's change request
        scope: Edit scope - "character", "scene", "style", or "all"
        regenerate: Whether to regenerate affected frames
    """
    scope_labels = {
        "character": "CHARACTER EDITOR",
        "scene": "SCENE EDITOR",
        "style": "STYLE EDITOR",
        "all": "STORY EDITOR"
    }

    print("\n" + "=" * 60)
    print(f"  {scope_labels.get(scope, 'STORY EDITOR')}")
    print("=" * 60)
    print(f"\n  Project: {project.project_name}")
    print(f"  Scope: {scope}")
    print(f"  Change: {change_request}")

    # Get LLM client
    try:
        llm_call, llm_name = get_llm_client(project)
        print(f"  Using: {llm_name}")
    except RuntimeError as e:
        print(f"\n  [ERROR] {e}")
        return False

    # Step 1: Analyze the change with scope
    analysis = analyze_change(project, change_request, llm_call, scope=scope)

    if not analysis:
        print("\n  [ERROR] Failed to analyze change request")
        return False

    print(f"\n  Analysis: {analysis.get('analysis', 'No analysis')}")

    affected = analysis.get("affected_frames", [])
    if affected and affected != ["all"]:
        print(f"  Affected frames: {len(affected)}")
        print(f"    {', '.join(affected[:10])}{'...' if len(affected) > 10 else ''}")
    elif affected == ["all"]:
        print("  Affected frames: ALL")

    # Track what was updated
    updates = {"world_bible": 0, "story": 0, "character": 0, "style": 0, "prompts": 0}

    # Step 2: Apply world bible edits
    wb_edits = analysis.get("world_bible_edits", [])
    if wb_edits:
        apply_world_bible_edits(project, wb_edits)
        updates["world_bible"] = 1

    # Step 3: Apply story document edits
    story_edits = analysis.get("story_document_edits", [])
    if story_edits:
        apply_story_edits(project, story_edits, llm_call)
        updates["story"] = 1

    # Step 4: Apply character config edits
    char_edits = analysis.get("character_config_edits", [])
    if char_edits:
        apply_character_edits(project, char_edits)
        updates["character"] = 1

    # Step 5: Apply style guide edits
    style_edits = analysis.get("style_guide_edits", [])
    if style_edits:
        apply_style_guide_edits(project, style_edits, llm_call)
        updates["style"] = 1

    # Step 6: Apply storyboard prompt edits
    prompt_edits = analysis.get("storyboard_prompt_edits", [])
    if prompt_edits:
        apply_storyboard_prompt_edits(project, prompt_edits, llm_call)
        updates["prompts"] = 1

    # Step 7: Regenerate affected frames (if requested)
    regenerated = 0
    if regenerate and affected and affected != ["all"]:
        frame_updates = analysis.get("frame_prompt_updates", [])
        regenerated = regenerate_affected_frames(project, affected, frame_updates)
    elif affected == ["all"]:
        print("\n  [INFO] All frames affected - run full storyboard regeneration separately")

    # Summary
    print(f"\n  ✓ Edit complete")
    updated_docs = [k for k, v in updates.items() if v > 0]
    if updated_docs:
        print(f"    Documents updated: {', '.join(updated_docs)}")
    else:
        print("    No documents were modified")

    if regenerate and affected and affected != ["all"]:
        print(f"    Frames regenerated: {regenerated}/{len(affected)}")

    return True


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Story Editor - Modify story/character/style documents and regenerate affected frames",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python story_editor.py MyProject --change "Make the protagonist older"
  python story_editor.py MyProject --change "Change to night setting" --scope scene
  python story_editor.py MyProject --change "Make it more noir" --scope style
  python story_editor.py MyProject --change "Give Mei red hair" --scope character
  python story_editor.py MyProject  # Interactive mode
        """
    )
    parser.add_argument("project", help="Project name")
    parser.add_argument("--change", "-c", help="Change request (or enter interactively)")
    parser.add_argument(
        "--scope", "-s",
        choices=VALID_SCOPES,
        default="all",
        help="Edit scope: character, scene, style, or all (default: all)"
    )
    parser.add_argument(
        "--no-regenerate",
        action="store_true",
        help="Skip frame regeneration (only update documents)"
    )

    args = parser.parse_args()

    try:
        project = ProjectConfig(args.project)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(1)

    # Get change request
    if args.change:
        change_request = args.change
    else:
        scope_labels = {
            "character": "CHARACTER EDITOR",
            "scene": "SCENE EDITOR",
            "style": "STYLE EDITOR",
            "all": "STORY EDITOR"
        }

        print("\n" + "=" * 60)
        print(f"  {scope_labels.get(args.scope, 'STORY EDITOR')} - Interactive Mode")
        print("=" * 60)
        print(f"\n  Project: {project.project_name}")
        print(f"  Scope: {args.scope}")

        scope_hints = {
            "character": "(e.g., 'Make Mei older', 'Give the villain a scar')",
            "scene": "(e.g., 'Change to night setting', 'Add rain to outdoor scenes')",
            "style": "(e.g., 'Make it more noir', 'Use warmer colors')",
            "all": "(e.g., 'Make the protagonist older', 'Change the setting to night')"
        }

        print(f"\n  Describe the change you want to make:")
        print(f"  {scope_hints.get(args.scope, '')}")
        print()
        change_request = input("  > ").strip()

        if not change_request:
            print("\n  [CANCELLED] No change specified")
            sys.exit(0)

    success = run_story_edit(
        project,
        change_request,
        scope=args.scope,
        regenerate=not args.no_regenerate
    )
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

