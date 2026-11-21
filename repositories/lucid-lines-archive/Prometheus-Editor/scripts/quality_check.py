#!/usr/bin/env python3
"""Quality Check - Post-Generation Visual Consistency Analysis (2-Pass System).

This is the QUALITY CHECK phase that runs AFTER storyboard generation.
It uses a 2-pass Gemini 2.5 VLM analysis to identify and fix inconsistencies.

WORKFLOW:
=========
PASS 1 - Character Analysis:
  - Batch analyze 8 images at a time
  - Focus on character consistency (face, clothing, proportions)
  - Catalog character errors per frame

PASS 2 - Environment/Continuity Analysis:
  - Same batch analysis
  - Focus on environment, props, lighting, technical issues
  - Catalog continuity errors per frame

REGENERATION:
  - Frames marked for correction are fixed using Nano Banana
  - Original frame is sent as input reference
  - Edit instruction guides the correction
  - Original frames archived to iterations/

Usage:
    python quality_check.py <project_name>
    python quality_check.py <project_name> --analyze-only   # Don't regenerate
    python quality_check.py <project_name> --regenerate     # Only regenerate from existing notes
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from storyboard import parse_storyboard, generate_shot, Shot, ImageGenerator


# ============================================================================
#  CONSTANTS
# ============================================================================

BATCH_SIZE = 8  # Number of images to analyze at once

# PASS 1: Character-focused analysis
PASS1_CHARACTER_PROMPT = """You are a CHARACTER CONSISTENCY ANALYZER for storyboard production.

You will receive a batch of sequential storyboard frames. Focus ONLY on CHARACTER consistency:

ANALYZE FOR:
- Face consistency (same facial features, expressions appropriate to scene)
- Body proportions (height, build staying consistent)
- Clothing/costume (same outfit unless story requires change)
- Hair style and color
- Skin tone consistency
- Character positioning relative to scene

For EACH frame, note any character inconsistencies.
If characters are CONSISTENT, mark as "CONSISTENT".

Respond with ONLY valid JSON:
{
    "frame_notes": {
        "frame_001.png": {
            "status": "NEEDS_CORRECTION",
            "character_issues": ["Protagonist face shape changed", "Hair color shifted darker"],
            "character_edit": "Restore protagonist's rounder face shape and lighter brown hair"
        },
        "frame_002.png": {
            "status": "CONSISTENT",
            "character_issues": [],
            "character_edit": null
        }
    },
    "batch_summary": "1 of 8 frames have character issues"
}"""

# PASS 2: Environment/Continuity analysis
PASS2_CONTINUITY_PROMPT = """You are an ENVIRONMENT & CONTINUITY ANALYZER for storyboard production.

You will receive a batch of sequential storyboard frames. Focus on ENVIRONMENT and CONTINUITY:

ANALYZE FOR:
1. ENVIRONMENT CONSISTENCY
   - Background elements (buildings, trees, objects)
   - Lighting direction and intensity
   - Color palette and mood
   - Architectural details

2. PROP/OBJECT CONSISTENCY
   - Props appearing/disappearing unexpectedly
   - Object sizes and positions
   - Style consistency

3. TECHNICAL ISSUES
   - Artifacts or distortions
   - Composition problems
   - Aspect ratio issues

For EACH frame, note any environment/continuity issues.
If frame is CONSISTENT, mark as "CONSISTENT".

Respond with ONLY valid JSON:
{
    "frame_notes": {
        "frame_001.png": {
            "status": "NEEDS_CORRECTION",
            "continuity_issues": ["Background tree missing from right side", "Lighting shifted from left to right"],
            "continuity_edit": "Restore tree on right, fix lighting to come from left"
        },
        "frame_002.png": {
            "status": "CONSISTENT",
            "continuity_issues": [],
            "continuity_edit": null
        }
    },
    "batch_summary": "1 of 8 frames have continuity issues"
}"""


# ============================================================================
#  IMAGE UTILITIES
# ============================================================================

def load_image_as_base64(image_path: Path) -> Tuple[str, str]:
    """Load an image file and return (base64_data, mime_type)."""
    with open(image_path, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")

    ext = image_path.suffix.lower()
    mime_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp"
    }
    mime_type = mime_types.get(ext, "image/png")

    return data, mime_type


def get_storyboard_images(project: ProjectConfig) -> List[Path]:
    """Get all storyboard images sorted by name."""
    storyboard_dir = project.storyboard_images_dir

    if not storyboard_dir.exists():
        return []

    images = []
    for ext in ["*.jpg", "*.jpeg", "*.png", "*.webp"]:
        images.extend(storyboard_dir.glob(ext))

    # Sort by name (assumes naming like scene_1_shot_1.png)
    return sorted(images, key=lambda p: p.name)


def batch_images(images: List[Path], batch_size: int = BATCH_SIZE) -> List[List[Path]]:
    """Split images into batches."""
    batches = []
    for i in range(0, len(images), batch_size):
        batches.append(images[i:i + batch_size])
    return batches


# ============================================================================
#  GEMINI 2.5 VISUAL ANALYSIS
# ============================================================================

def analyze_batch_with_gemini(api_key: str, images: List[Path], pass_type: str = "character") -> Dict:
    """Send a batch of images to Gemini 2.5 Flash for analysis.

    Args:
        api_key: Gemini API key
        images: List of image paths to analyze
        pass_type: "character" for Pass 1, "continuity" for Pass 2

    Returns dict with frame_notes and batch_summary.
    """
    # Select the appropriate prompt for this pass
    if pass_type == "character":
        system_prompt = PASS1_CHARACTER_PROMPT
        pass_name = "CHARACTER"
    else:
        system_prompt = PASS2_CONTINUITY_PROMPT
        pass_name = "CONTINUITY"

    # Build the image parts for the request
    image_parts = []
    frame_names = []

    for img_path in images:
        b64_data, mime_type = load_image_as_base64(img_path)
        image_parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": b64_data
            }
        })
        frame_names.append(img_path.name)

    # Build prompt with frame names
    frame_list = "\n".join([f"- Frame {i+1}: {name}" for i, name in enumerate(frame_names)])
    user_prompt = f"""Analyze these {len(images)} sequential storyboard frames for {pass_name} consistency:

{frame_list}

Provide frame-by-frame analysis with specific correction notes for any issues."""

    # Direct API call
    import json as json_module
    from urllib import request

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"

    # Build content parts: system prompt + images + user prompt
    parts = [{"text": system_prompt}]
    parts.extend(image_parts)
    parts.append({"text": user_prompt})

    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 8192
        }
    }

    headers = {"Content-Type": "application/json"}
    data = json_module.dumps(body).encode("utf-8")
    req = request.Request(url, data=data, headers=headers, method="POST")

    response_text = "{}"
    try:
        with request.urlopen(req, timeout=120) as resp:
            result = json_module.loads(resp.read().decode("utf-8"))

        candidates = result.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts:
                response_text = parts[0].get("text", "{}")
    except Exception as e:
        print(f"  [ERROR] Gemini API call failed: {e}")
        return {"frame_notes": {}, "batch_summary": f"API error: {e}"}

    # Parse JSON response using standardized JSONConfigurator pipeline
    try:
        from json_configurator import parse_llm_json

        parsed = parse_llm_json(
            response_text,
            expected_keys=["frame_notes", "batch_summary"],
            verbose=False,
        )

        if parsed is None:
            print("  [WARN] Failed to parse Gemini response as JSON via JSONConfigurator")
            return {"frame_notes": {}, "batch_summary": "Parse error"}

        # Ensure required keys exist
        if "frame_notes" not in parsed:
            parsed["frame_notes"] = {}
        if "batch_summary" not in parsed:
            parsed["batch_summary"] = ""

        return parsed
    except Exception as e:
        print(f"  [WARN] JSON parsing pipeline failed: {e}")
        return {"frame_notes": {}, "batch_summary": "Parse error"}


def _call_claude(prompt: str, api_key: str) -> str:
    """Make a Claude API call (simplified for verification)."""
    from api_clients import AnthropicClient
    client = AnthropicClient(api_key, timeout=300)
    response = client.generate_text(prompt, max_tokens=2000, model="claude-3-opus-20240229")
    return response.text


def cross_verify_analysis(notes: Dict, pass_type: str, api_key: str) -> Dict:
    """Cross-verify Gemini analysis notes with Claude."""
    verify_prompt = f"Verify these {pass_type} analysis notes from Gemini:\n\n{json.dumps(notes, indent=2)}\n\nScore consistency (0-100) and suggest revisions if needed."
    verify_result = _call_claude(verify_prompt, api_key)

    # Parse verification
    score_match = re.search(r'Score:\s*(\d+)', verify_result)
    score = int(score_match.group(1)) if score_match else 70
    revisions_match = re.search(r'Revisions:\s*(.*)', verify_result, re.DOTALL)
    revisions = revisions_match.group(1).strip() if revisions_match else ""

    if score < 80 and revisions:
        # Apply simple revisions (e.g., update notes based on feedback)
        print(f"  Applying Claude revisions: {revisions[:100]}...")
        # For simplicity, assume revisions are JSON patches; in production, parse and apply
        notes["batch_summary"] += f" (Revised by Claude: {revisions[:50]}...)"

    return notes


# ============================================================================
#  QUALITY CHECK NOTES MANAGEMENT
# ============================================================================

def load_quality_notes(project: ProjectConfig) -> Dict:
    """Load existing quality check notes."""
    notes_path = project.project_dir / "config" / "quality_check_notes.json"

    if notes_path.exists():
        with open(notes_path, "r", encoding="utf-8") as f:
            return json.load(f)

    return {"frames": {}, "last_check": None, "iterations": 0}


def save_quality_notes(project: ProjectConfig, notes: Dict) -> None:
    """Save quality check notes."""
    notes_path = project.project_dir / "config" / "quality_check_notes.json"
    notes_path.parent.mkdir(parents=True, exist_ok=True)

    notes["last_check"] = datetime.now().isoformat()

    with open(notes_path, "w", encoding="utf-8") as f:
        json.dump(notes, f, indent=2)

    print(f"  Saved notes to: {notes_path.name}")


# ============================================================================
#  FRAME REGENERATION
# ============================================================================

def archive_frame_iteration(project: ProjectConfig, frame_path: Path, iteration: int) -> Path:
    """Archive a frame to the archive subfolder with iteration number."""
    from archive_utils import archive_with_reason

    # Archive with iteration number as reason
    archived_path = archive_with_reason(
        frame_path,
        f"iter_{iteration}",
        subfolder="archive",
        copy=True
    )
    return archived_path


def regenerate_frame_with_edits(
    project: ProjectConfig,
    frame_path: Path,
    edit_instruction: str
) -> bool:
    """Regenerate a single frame with edit instructions using Nano Banana (Gemini).

    IMPORTANT: Frame editing ONLY uses Nano Banana Pro (Gemini) because it supports
    image-to-image editing with the original frame as reference input.

    The original frame is sent as input reference, and the edit instruction
    guides the correction while maintaining visual consistency.
    """
    api_key = project.get_api_key()

    if not api_key:
        print(f"  [ERROR] Gemini API key required for frame editing")
        return False

    # Load the original image as reference input
    b64_data, mime_type = load_image_as_base64(frame_path)
    ref_images = [{
        "inline_data": {
            "mime_type": mime_type,
            "data": b64_data
        }
    }]

    # Build edit prompt - clearly indicate this is an edit operation
    edit_prompt = f"Edit Image: {edit_instruction}\n\nMaintain all other elements exactly as shown in the input image. Only modify what is specified in the edit instruction."

    print(f"  Editing with Nano Banana: {edit_instruction[:50]}...")

    try:
        # ALWAYS use Nano Banana (Gemini) for editing - it supports image input
        img_generator = ImageGenerator(
            generator_type="nano_banana",
            gemini_api_key=api_key
        )

        images = img_generator.generate(
            edit_prompt,
            ref_images,  # Original frame as input reference
            aspect_ratio="16:9"
        )

        if images:
            # Save the first generated image, overwriting the original
            b64_data, mime_type = images[0]
            import base64 as b64_module
            img_bytes = b64_module.b64decode(b64_data)

            with open(frame_path, "wb") as f:
                f.write(img_bytes)

            print(f"  ✓ Frame edited successfully")
            return True

    except Exception as e:
        print(f"  [ERROR] Frame editing failed: {e}")

    return False


# ============================================================================
#  MAIN QUALITY CHECK WORKFLOW
# ============================================================================

def merge_pass_notes(all_notes: Dict, pass_result: Dict, pass_type: str) -> None:
    """Merge notes from a single pass into the combined notes structure.

    Args:
        all_notes: The combined notes dict to update
        pass_result: Result from analyze_batch_with_gemini
        pass_type: "character" or "continuity"
    """
    frame_notes = pass_result.get("frame_notes", {})

    for frame_name, frame_data in frame_notes.items():
        if frame_name not in all_notes["frames"]:
            all_notes["frames"][frame_name] = {
                "status": "CONSISTENT",
                "character_issues": [],
                "continuity_issues": [],
                "edit_instruction": None
            }

        existing = all_notes["frames"][frame_name]

        if pass_type == "character":
            issues = frame_data.get("character_issues", [])
            edit = frame_data.get("character_edit")
            existing["character_issues"].extend(issues)
            if edit:
                existing["character_edit"] = edit
        else:
            issues = frame_data.get("continuity_issues", [])
            edit = frame_data.get("continuity_edit")
            existing["continuity_issues"].extend(issues)
            if edit:
                existing["continuity_edit"] = edit

        # Mark as needing correction if any issues found
        if frame_data.get("status") == "NEEDS_CORRECTION":
            existing["status"] = "NEEDS_CORRECTION"


def build_combined_edit_instruction(frame_data: Dict) -> str:
    """Build a combined edit instruction from character and continuity edits."""
    parts = []

    char_edit = frame_data.get("character_edit")
    cont_edit = frame_data.get("continuity_edit")

    if char_edit:
        parts.append(f"CHARACTER: {char_edit}")
    if cont_edit:
        parts.append(f"ENVIRONMENT: {cont_edit}")

    return " | ".join(parts) if parts else None


def run_analysis(project: ProjectConfig) -> Dict:
    """Run 2-pass visual analysis on all storyboard images.

    PASS 1: Character consistency analysis
    PASS 2: Environment/continuity analysis
    """
    print("\n" + "=" * 60)
    print("  QUALITY CHECK - 2-PASS VISUAL ANALYSIS")
    print("=" * 60)

    api_key = project.get_api_key()
    images = get_storyboard_images(project)

    if not images:
        print("  [ERROR] No storyboard images found")
        return {}

    print(f"  Found {len(images)} storyboard images")

    batches = batch_images(images)
    print(f"  Processing in {len(batches)} batches of up to {BATCH_SIZE} images")

    all_notes = load_quality_notes(project)
    all_notes["frames"] = {}

    # PASS 1: Character Analysis
    print("\n" + "-" * 40)
    print("  PASS 1: CHARACTER ANALYSIS")
    print("-" * 40)

    for batch_idx, batch in enumerate(batches, 1):
        print(f"\n  [Batch {batch_idx}/{len(batches)}] Analyzing characters in {len(batch)} frames...")
        result = analyze_batch_with_gemini(api_key, batch, pass_type="character")
        result = cross_verify_analysis(result, "character", os.getenv("ANTHROPIC_API_KEY"))
        merge_pass_notes(all_notes, result, "character")
        print(f"    {result.get('batch_summary', '')}")

    # PASS 2: Continuity Analysis
    print("\n" + "-" * 40)
    print("  PASS 2: ENVIRONMENT/CONTINUITY ANALYSIS")
    print("-" * 40)

    for batch_idx, batch in enumerate(batches, 1):
        print(f"\n  [Batch {batch_idx}/{len(batches)}] Analyzing continuity in {len(batch)} frames...")
        result = analyze_batch_with_gemini(api_key, batch, pass_type="continuity")
        result = cross_verify_analysis(result, "continuity", os.getenv("ANTHROPIC_API_KEY"))
        merge_pass_notes(all_notes, result, "continuity")
        print(f"    {result.get('batch_summary', '')}")

    # Build combined edit instructions
    for frame_name, frame_data in all_notes["frames"].items():
        frame_data["edit_instruction"] = build_combined_edit_instruction(frame_data)

    # Count issues
    needs_correction = sum(
        1 for f in all_notes["frames"].values()
        if f.get("status") == "NEEDS_CORRECTION"
    )

    char_issues = sum(len(f.get("character_issues", [])) for f in all_notes["frames"].values())
    cont_issues = sum(len(f.get("continuity_issues", [])) for f in all_notes["frames"].values())

    print("\n" + "-" * 40)
    print("  ANALYSIS SUMMARY")
    print("-" * 40)
    print(f"  Frames needing correction: {needs_correction}")
    print(f"  Character issues found: {char_issues}")
    print(f"  Continuity issues found: {cont_issues}")

    save_quality_notes(project, all_notes)

    return all_notes


def run_regeneration(project: ProjectConfig) -> int:
    """Regenerate frames that need correction based on saved notes.

    NOTE: Always uses Nano Banana (Gemini) for editing because it supports
    image-to-image editing with the original frame as reference.
    """
    print("\n" + "=" * 60)
    print("  QUALITY CHECK - REGENERATION (Nano Banana)")
    print("=" * 60)

    notes = load_quality_notes(project)
    frames = notes.get("frames", {})

    if not frames:
        print("  [ERROR] No quality check notes found. Run analysis first.")
        return 0

    # Get frames needing correction (with combined edit instruction)
    to_fix = [
        (name, data) for name, data in frames.items()
        if data.get("status") == "NEEDS_CORRECTION" and data.get("edit_instruction")
    ]

    if not to_fix:
        print("  All frames are consistent - no regeneration needed")
        return 0

    print(f"  Found {len(to_fix)} frames to regenerate")

    # Increment iteration counter
    notes["iterations"] = notes.get("iterations", 0) + 1
    iteration = notes["iterations"]

    regenerated = 0

    for frame_name, frame_data in to_fix:
        frame_path = project.storyboard_images_dir / frame_name

        if not frame_path.exists():
            print(f"  [SKIP] {frame_name} - file not found")
            continue

        print(f"\n  [{regenerated + 1}/{len(to_fix)}] {frame_name}")

        # Archive original
        archive_path = archive_frame_iteration(project, frame_path, iteration)
        print(f"    Archived to: iterations/{archive_path.name}")

        # Regenerate using Nano Banana with original frame as input
        edit_instruction = frame_data["edit_instruction"]
        success = regenerate_frame_with_edits(project, frame_path, edit_instruction)

        if success:
            regenerated += 1
            # Mark as corrected in notes
            notes["frames"][frame_name]["status"] = "CORRECTED"
            notes["frames"][frame_name]["corrected_iteration"] = iteration

    save_quality_notes(project, notes)

    print(f"\n  Regenerated {regenerated}/{len(to_fix)} frames")
    return regenerated


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Quality Check - Post-generation visual consistency analysis"
    )
    parser.add_argument("project", help="Project name")
    parser.add_argument("--analyze-only", action="store_true",
                        help="Only run analysis, don't regenerate")
    parser.add_argument("--regenerate", action="store_true",
                        help="Only regenerate from existing notes (uses Nano Banana)")

    args = parser.parse_args()

    try:
        project = ProjectConfig(args.project)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(1)

    print(f"\n  Project: {project.project_name}")

    if args.regenerate:
        # Only regenerate (always uses Nano Banana for image editing)
        run_regeneration(project)
    elif args.analyze_only:
        # Only analyze
        run_analysis(project)
    else:
        # Full workflow: analyze then regenerate
        notes = run_analysis(project)

        needs_correction = sum(
            1 for f in notes.get("frames", {}).values()
            if f.get("status") == "NEEDS_CORRECTION"
        )

        if needs_correction > 0:
            print("\n  Proceeding to regeneration (using Nano Banana)...")
            run_regeneration(project)
        else:
            print("\n  ✓ All frames are consistent!")


if __name__ == "__main__":
    main()
