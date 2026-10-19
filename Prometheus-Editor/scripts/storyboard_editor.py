#!/usr/bin/env python3
"""Storyboard Editor - Visual consistency analysis and refinement system.

This module provides:
1. Batch analysis of storyboard images (5 at a time) with character references
2. Document generation recording inconsistencies
3. Refinement prompt creation for flagged frames
4. Regeneration with original image + tagged character references

Usage:
    python storyboard_editor.py <project_name> [--analyze] [--regenerate]
"""

import os
import sys
import json
import base64
import argparse
import re
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Any

# Add scripts directory to path
SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from project_config import ProjectConfig
from character_system import CharacterSystem

# Configuration
BATCH_SIZE = 5  # Analyze 5 images at a time
GEMINI_ANALYSIS_MODEL = "gemini-2.5-flash"  # For visual analysis
GEMINI_IMAGE_MODEL = "gemini-3-pro-image-preview"  # For regeneration (Nano Banana)


def load_api_key() -> str:
    """Load Gemini API key from environment."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY environment variable required")
    return api_key


def encode_image_to_base64(image_path: Path) -> Dict:
    """Encode an image file to base64 inline_data format."""
    with open(image_path, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")

    suffix = image_path.suffix.lower()
    mime_types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    mime_type = mime_types.get(suffix, "image/jpeg")

    return {"inline_data": {"mime_type": mime_type, "data": data}}


def get_storyboard_images(project: ProjectConfig) -> List[Path]:
    """Get all storyboard images sorted by name."""
    storyboard_dir = project.storyboard_images_dir
    if not storyboard_dir.exists():
        return []

    extensions = {".jpg", ".jpeg", ".png", ".webp"}
    images = [f for f in storyboard_dir.iterdir() if f.suffix.lower() in extensions]
    return sorted(images, key=lambda x: x.name)


def load_enhanced_prompts(project: ProjectConfig) -> Dict[str, str]:
    """Load enhanced prompts and map them to shot names."""
    prompts_file = project.script_dir / "Enhanced_Prompts.txt"
    if not prompts_file.exists():
        print(f"[WARN] Enhanced prompts not found: {prompts_file}")
        return {}

    prompts = {}
    current_shot = None
    current_prompt = []

    with open(prompts_file, "r", encoding="utf-8") as f:
        for line in f:
            # Match shot headers like "SHOT 1.1d | The Greedy Touch"
            shot_match = re.match(r"SHOT\s+([\d.]+[a-z]?)\s*\|\s*(.+)", line.strip())
            if shot_match:
                # Save previous shot
                if current_shot and current_prompt:
                    prompts[current_shot] = "\n".join(current_prompt)
                current_shot = f"shot_{shot_match.group(1).replace('.', '_')}_{shot_match.group(2).lower().replace(' ', '-')}"
                current_prompt = []
            elif line.startswith("Prompt:"):
                continue  # Skip the "Prompt:" label
            elif current_shot and line.strip() and not line.startswith("---") and not line.startswith("Aspect Ratio:"):
                if not line.startswith("Mood:") and not line.startswith("Colors:") and not line.startswith("Style:"):
                    current_prompt.append(line.strip())

        # Save last shot
        if current_shot and current_prompt:
            prompts[current_shot] = "\n".join(current_prompt)

    return prompts


def detect_characters_from_prompt(prompt: str, char_manager: CharacterManager) -> List[str]:
    """Detect character IDs from a prompt using CharacterManager."""
    return char_manager.detect_character_tags(prompt)


def match_image_to_prompt(image_name: str, prompts: Dict[str, str]) -> Optional[str]:
    """Match an image filename to its corresponding prompt."""
    # Image names like: shot_1_1a_the-gilded-cage_1.jpg
    # Prompt keys like: shot_1_1a_the-gilded-cage
    base_name = image_name.rsplit("_", 1)[0]  # Remove iteration suffix
    base_name = Path(base_name).stem  # Remove extension if any

    for key in prompts:
        if base_name.startswith(key) or key.startswith(base_name):
            return prompts[key]

    # Fuzzy match - try partial matching
    for key, prompt in prompts.items():
        if base_name[:15] in key or key[:15] in base_name:
            return prompt

    return None


def get_characters_for_batch(
    batch_images: List[Path],
    prompts: Dict[str, str],
    char_manager: CharacterManager
) -> Tuple[List[str], List[Dict]]:
    """Get unique characters appearing in a batch and their reference images."""
    all_char_ids = set()

    for img_path in batch_images:
        prompt = match_image_to_prompt(img_path.name, prompts)
        if prompt:
            char_ids = detect_characters_from_prompt(prompt, char_manager)
            all_char_ids.update(char_ids)

    # Load reference images for detected characters
    ref_images = []
    valid_char_ids = []

    for char_id in sorted(all_char_ids):
        ref_img = char_manager.load_reference_image(char_id)
        if ref_img:
            valid_char_ids.append(char_id)
            ref_images.append(ref_img)

    return valid_char_ids, ref_images


def build_analysis_prompt(batch_images: List[Path], char_ids: List[str], char_manager: CharacterManager) -> str:
    """Build the analysis prompt for Gemini."""
    char_descriptions = []
    for char_id in char_ids:
        char_config = char_manager.config.get(char_id, {})
        name = char_config.get("name", char_id)
        desc = char_config.get("description", "")
        if desc:
            char_descriptions.append(f"- **{name}** ({char_id}): {desc[:300]}...")

    char_section = "\n".join(char_descriptions) if char_descriptions else "No specific characters detected."

    image_list = "\n".join([f"- Image {i+1}: {img.name}" for i, img in enumerate(batch_images)])

    return f"""You are a visual consistency analyst for a storyboard. Analyze the following {len(batch_images)} storyboard frames for visual inconsistencies.

## CHARACTER REFERENCES PROVIDED
The following character reference images are provided BEFORE the storyboard frames. Use these as the ground truth for how each character should look:
{char_section}

## STORYBOARD FRAMES TO ANALYZE
{image_list}

## ANALYSIS INSTRUCTIONS
For each storyboard frame, compare against the character references and identify:
1. **Character Consistency**: Does each character match their reference? Check face, hair, clothing, accessories, body type.
2. **Environment Continuity**: Are backgrounds/settings consistent between sequential frames?
3. **Technical Issues**: Artifacts, distortions, missing elements, wrong proportions.

## OUTPUT FORMAT
Return a JSON object with this exact structure:
```json
{{
  "batch_summary": "Brief overall assessment of this batch",
  "frames": {{
    "<filename>": {{
      "status": "CONSISTENT" | "NEEDS_CORRECTION",
      "issues": ["List of specific issues found"],
      "characters_present": ["char_id1", "char_id2"],
      "refinement_prompt": "If NEEDS_CORRECTION, provide a specific edit instruction to fix the issues. Start with 'Edit Image:' followed by clear corrections."
    }}
  }}
}}
```

Be specific about what needs to change. Reference the character names when describing issues.
Only mark as NEEDS_CORRECTION if there are actual visual problems that deviate from the references."""


def analyze_batch_with_gemini(
    batch_images: List[Path],
    char_ids: List[str],
    char_ref_images: List[Dict],
    char_manager: CharacterManager,
    api_key: str
) -> Dict:
    """Send batch to Gemini for analysis with character references."""
    import requests

    # Build content parts: character refs first, then storyboard images
    parts = []

    # Add character reference images with labels
    for i, (char_id, ref_img) in enumerate(zip(char_ids, char_ref_images)):
        char_name = char_manager.config.get(char_id, {}).get("name", char_id)
        parts.append({"text": f"[CHARACTER REFERENCE: {char_name} ({char_id})]"})
        parts.append(ref_img)

    # Add separator
    parts.append({"text": "\n--- STORYBOARD FRAMES TO ANALYZE ---\n"})

    # Add storyboard images
    for img_path in batch_images:
        parts.append({"text": f"[FRAME: {img_path.name}]"})
        parts.append(encode_image_to_base64(img_path))

    # Add analysis prompt
    analysis_prompt = build_analysis_prompt(batch_images, char_ids, char_manager)
    parts.append({"text": analysis_prompt})

    # Call Gemini API
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_ANALYSIS_MODEL}:generateContent?key={api_key}"

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json"
        }
    }

    print(f"  Sending {len(batch_images)} frames + {len(char_ids)} character refs to Gemini...")

    response = requests.post(url, json=payload, timeout=120)
    response.raise_for_status()

    result = response.json()

    # Extract JSON from response
    try:
        text = result["candidates"][0]["content"]["parts"][0]["text"]
        # Clean up markdown code blocks if present
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]
        return json.loads(text.strip())
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        print(f"  [ERROR] Failed to parse Gemini response: {e}")
        return {"error": str(e), "raw_response": result}



def generate_inconsistency_report(
    all_results: Dict[str, Dict],
    project: ProjectConfig,
    char_manager: CharacterManager
) -> Path:
    """Generate a markdown document recording all inconsistencies."""
    report_path = project.output_dir / "inconsistency_report.md"

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "# Storyboard Inconsistency Report",
        f"**Project:** {project.project_name}",
        f"**Generated:** {timestamp}",
        f"**Total Frames Analyzed:** {len(all_results)}",
        "",
        "---",
        ""
    ]

    # Count statistics
    needs_correction = sum(1 for r in all_results.values() if r.get("status") == "NEEDS_CORRECTION")
    consistent = len(all_results) - needs_correction

    lines.extend([
        "## Summary",
        f"- ✅ Consistent frames: {consistent}",
        f"- ⚠️ Frames needing correction: {needs_correction}",
        "",
        "---",
        ""
    ])

    # Group by batch for readability
    batch_num = 0
    frame_count = 0

    for frame_name, result in all_results.items():
        if frame_count % BATCH_SIZE == 0:
            batch_num += 1
            lines.append(f"## Batch {batch_num}")
            lines.append("")

        status = result.get("status", "UNKNOWN")
        status_icon = "✅" if status == "CONSISTENT" else "⚠️"

        lines.append(f"### {status_icon} {frame_name}")
        lines.append(f"**Status:** {status}")

        # Characters present
        chars = result.get("characters_present", [])
        if chars:
            char_names = [char_manager.config.get(c, {}).get("name", c) for c in chars]
            lines.append(f"**Characters:** {', '.join(char_names)}")

        # Issues
        issues = result.get("issues", [])
        if issues:
            lines.append("**Issues:**")
            for issue in issues:
                lines.append(f"- {issue}")

        # Refinement prompt
        refinement = result.get("refinement_prompt", "")
        if refinement and status == "NEEDS_CORRECTION":
            lines.append("")
            lines.append("**Refinement Prompt:**")
            lines.append(f"```")
            lines.append(refinement)
            lines.append(f"```")

        lines.append("")
        frame_count += 1

    # Write report
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"\n[REPORT] Inconsistency report saved to: {report_path}")
    return report_path


def save_analysis_json(all_results: Dict[str, Dict], project: ProjectConfig) -> Path:
    """Save raw analysis results as JSON for regeneration."""
    json_path = project.output_dir / "analysis_results.json"

    output = {
        "generated": datetime.now().isoformat(),
        "project": project.project_name,
        "batch_size": BATCH_SIZE,
        "frames": all_results
    }

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"[JSON] Analysis results saved to: {json_path}")
    return json_path


def run_analysis(project: ProjectConfig) -> Dict[str, Dict]:
    """Run full storyboard analysis."""
    print("\n" + "=" * 60)
    print("  STORYBOARD EDITOR - ANALYSIS MODE")
    print("=" * 60)

    api_key = load_api_key()
    char_manager = CharacterManager(project)

    # Load prompts for character detection
    prompts = load_enhanced_prompts(project)
    print(f"[INFO] Loaded {len(prompts)} enhanced prompts")

    # Get storyboard images
    images = get_storyboard_images(project)
    if not images:
        print("[ERROR] No storyboard images found!")
        return {}

    print(f"[INFO] Found {len(images)} storyboard images")
    print(f"[INFO] Analyzing in batches of {BATCH_SIZE}")

    all_results = {}

    # Process in batches
    for batch_start in range(0, len(images), BATCH_SIZE):
        batch_end = min(batch_start + BATCH_SIZE, len(images))
        batch_images = images[batch_start:batch_end]
        batch_num = (batch_start // BATCH_SIZE) + 1

        print(f"\n[BATCH {batch_num}] Analyzing frames {batch_start + 1}-{batch_end}...")

        # Detect characters for this batch
        char_ids, char_ref_images = get_characters_for_batch(batch_images, prompts, char_manager)
        print(f"  Characters detected: {', '.join(char_ids) if char_ids else 'None'}")

        # Analyze with Gemini
        result = analyze_batch_with_gemini(
            batch_images, char_ids, char_ref_images, char_manager, api_key
        )

        # Extract frame results
        if "frames" in result:
            for frame_name, frame_result in result["frames"].items():
                all_results[frame_name] = frame_result
        elif "error" not in result:
            # Handle case where result is directly the frames dict
            for frame_name, frame_result in result.items():
                if frame_name != "batch_summary":
                    all_results[frame_name] = frame_result

        # Print batch summary
        if "batch_summary" in result:
            print(f"  Summary: {result['batch_summary']}")

    # Generate outputs
    generate_inconsistency_report(all_results, project, char_manager)
    save_analysis_json(all_results, project)

    # Print final summary
    needs_correction = sum(1 for r in all_results.values() if r.get("status") == "NEEDS_CORRECTION")
    print(f"\n[COMPLETE] Analysis finished!")
    print(f"  Total frames: {len(all_results)}")
    print(f"  Needs correction: {needs_correction}")
    print(f"  Consistent: {len(all_results) - needs_correction}")

    return all_results



def regenerate_frame(
    frame_path: Path,
    refinement_prompt: str,
    char_ids: List[str],
    char_manager: CharacterManager,
    api_key: str,
    project: ProjectConfig
) -> Optional[Path]:
    """Regenerate a single frame with original + character references.

    Uses the centralized nano_banana module for API calls.
    """
    import shutil
    from nano_banana import NanoBananaClient

    print(f"\n[REGEN] Processing: {frame_path.name}")

    # Archive original to archive subfolder
    from archive_utils import archive_with_reason
    archive_with_reason(frame_path, "pre_regen", copy=True)

    # Build reference images list
    ref_images = []

    # Add original frame as first reference
    original_img = encode_image_to_base64(frame_path)
    ref_images.append(original_img)

    # Add character references
    ref_count = 1
    for char_id in char_ids:
        ref_img = char_manager.load_reference_image(char_id)
        if ref_img:
            ref_images.append(ref_img)
            ref_count += 1

    # Build edit prompt
    edit_prompt = refinement_prompt
    if not edit_prompt.startswith("Edit Image:"):
        edit_prompt = f"Edit Image: {edit_prompt}"

    # Add reference instructions
    if char_ids:
        char_refs = ", ".join([f"[REF: {c}]" for c in char_ids])
        edit_prompt += f"\n\nUse the character references to ensure accurate character appearance. Maintain all other elements exactly as shown in the original frame."

    print(f"  Sending edit request with {ref_count} images...")

    try:
        client = NanoBananaClient(api_key=api_key, timeout=180)
        response = client.generate(edit_prompt, ref_images, aspect_ratio="16:9", add_prefix=True)

        if response.success:
            image_data, _ = response.images[0]

            # Save regenerated image (overwrite original)
            with open(frame_path, "wb") as f:
                f.write(image_data)

            print(f"  ✅ Regenerated: {frame_path.name}")
            return frame_path

        print(f"  [ERROR] No image in response")
        return None

    except Exception as e:
        print(f"  [ERROR] Regeneration failed: {e}")
        return None


def run_regeneration(project: ProjectConfig) -> int:
    """Run regeneration for all flagged frames."""
    print("\n" + "=" * 60)
    print("  STORYBOARD EDITOR - REGENERATION MODE")
    print("=" * 60)

    api_key = load_api_key()
    char_manager = CharacterManager(project)

    # Load analysis results
    json_path = project.output_dir / "analysis_results.json"
    if not json_path.exists():
        print("[ERROR] No analysis_results.json found. Run --analyze first.")
        return 0

    with open(json_path, "r", encoding="utf-8") as f:
        analysis = json.load(f)

    frames = analysis.get("frames", {})

    # Find frames needing correction
    to_regenerate = {
        name: data for name, data in frames.items()
        if data.get("status") == "NEEDS_CORRECTION" and data.get("refinement_prompt")
    }

    if not to_regenerate:
        print("[INFO] No frames need regeneration!")
        return 0

    print(f"[INFO] Found {len(to_regenerate)} frames to regenerate")

    # Load prompts for character detection
    prompts = load_enhanced_prompts(project)

    regenerated = 0
    for frame_name, frame_data in to_regenerate.items():
        # Find the actual image file
        storyboard_dir = project.storyboard_images_dir
        matching = list(storyboard_dir.glob(f"{frame_name}*"))

        if not matching:
            # Try without extension
            matching = list(storyboard_dir.glob(f"{Path(frame_name).stem}*"))

        if not matching:
            print(f"[WARN] Image not found: {frame_name}")
            continue

        frame_path = matching[0]

        # Get characters for this frame
        prompt = match_image_to_prompt(frame_path.name, prompts)
        char_ids = detect_characters_from_prompt(prompt, char_manager) if prompt else []

        # Also use characters detected during analysis
        analysis_chars = frame_data.get("characters_present", [])
        char_ids = list(set(char_ids + analysis_chars))

        # Regenerate
        result = regenerate_frame(
            frame_path,
            frame_data["refinement_prompt"],
            char_ids,
            char_manager,
            api_key,
            project
        )

        if result:
            regenerated += 1

    print(f"\n[COMPLETE] Regenerated {regenerated}/{len(to_regenerate)} frames")
    return regenerated



def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Storyboard Editor - Visual consistency analysis and refinement"
    )
    parser.add_argument("project", help="Project name (folder in projects/)")
    parser.add_argument("--analyze", action="store_true", help="Run visual analysis")
    parser.add_argument("--regenerate", action="store_true", help="Regenerate flagged frames")
    parser.add_argument("--batch-size", type=int, default=5, help="Images per batch (default: 5)")

    args = parser.parse_args()

    # Update batch size if specified
    global BATCH_SIZE
    BATCH_SIZE = args.batch_size

    # Load project
    try:
        project = ProjectConfig(args.project)
    except Exception as e:
        print(f"[ERROR] Failed to load project '{args.project}': {e}")
        sys.exit(1)

    print(f"\n[PROJECT] {project.project_name}")
    print(f"[PATH] {project.project_dir}")

    # Run requested mode(s)
    if args.analyze:
        run_analysis(project)

    if args.regenerate:
        run_regeneration(project)

    if not args.analyze and not args.regenerate:
        print("\n[INFO] No action specified. Use --analyze and/or --regenerate")
        print("  Example: python storyboard_editor.py Tester --analyze")
        print("  Example: python storyboard_editor.py Tester --regenerate")
        print("  Example: python storyboard_editor.py Tester --analyze --regenerate")


if __name__ == "__main__":
    main()