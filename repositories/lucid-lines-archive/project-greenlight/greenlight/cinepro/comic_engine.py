"""
Comic format engine.

Uses the scene graph from staging + IMAGE generator (SCENE WRITER GPT)
+ DIALOGUE generator (VOICE DIRECTOR GPT) to produce page-based comic panels.

Output shape (DATA_CONTRACTS.md):
{
  "project_id": "uuid",
  "package_id": "uuid",
  "format": "comic",
  "total_pages": N,
  "aspect_ratio": "3:4",
  "pages": [{page_number, panels: [{panel_number, beat, image_prompt, dialogue, camera, characters, location}]}],
  "style_guide": {art_style, color_palette, text_style},
  "reference_urls": {tag: url}
}
"""

import asyncio
import json
import logging
import uuid

from greenlight.core.dal import DAL
from greenlight.core.llm import LLMClient
from greenlight.cinepro.engine import extract_json
from greenlight.cinepro.prompts import (
    IMAGE_SYSTEM_PROMPT, IMAGE_USER_TEMPLATE,
    DIALOGUE_SYSTEM_PROMPT, DIALOGUE_USER_TEMPLATE,
)

logger = logging.getLogger(__name__)

# Panels per page (configurable 2-5, default 4)
DEFAULT_PAGE_SIZE = 4
MIN_PAGE_SIZE = 2
MAX_PAGE_SIZE = 5

# Default image model for comic format
DEFAULT_COMIC_MODEL = "nano_banana_pro_2"


async def generate_comic(
    scenes: list[dict],
    scene_graph: dict,
    world_context: str,
    entity_tags: str,
    entity_lookups: dict,
    reference_urls: dict,
    project_id: str,
    run_id: str,
    dal: DAL,
    page_size: int = DEFAULT_PAGE_SIZE,
    image_model: str = DEFAULT_COMIC_MODEL,
) -> dict:
    """
    Generate comic-format StagedPromptPackage.

    Runs IMAGE and DIALOGUE generators in parallel per scene from scene graph,
    then assembles into pages with panels.
    """
    llm = LLMClient()
    graph_scenes = scene_graph.get("scenes", [])

    dal.add_production_log(run_id, f"Comic: processing {len(graph_scenes)} scenes (image + dialogue)")
    dal.update_production_run(run_id, {
        "progress": 0.35,
        "image_prompts_count": 0,
    })

    async def run_image_generator(graph_scene: dict) -> dict | None:
        """Run IMAGE generator on one scene."""
        scene_json = json.dumps(graph_scene, indent=2)
        user_prompt = IMAGE_USER_TEMPLATE.format(
            world_context=world_context,
            scene_graph_json=scene_json,
            entity_tags=entity_tags,
        )
        try:
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=IMAGE_SYSTEM_PROMPT,
                max_tokens=16000,
                temperature=0.7,
            )
            return extract_json(response)
        except Exception as e:
            logger.error(f"Image generator failed: {e}")
            return None

    async def run_dialogue_generator(graph_scene: dict) -> dict | None:
        """Run DIALOGUE generator on one scene."""
        scene_json = json.dumps(graph_scene, indent=2)
        user_prompt = DIALOGUE_USER_TEMPLATE.format(
            world_context=world_context,
            scene_graph_json=scene_json,
        )
        try:
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=DIALOGUE_SYSTEM_PROMPT,
                max_tokens=8000,
                temperature=0.7,
            )
            return extract_json(response)
        except Exception as e:
            logger.error(f"Dialogue generator failed: {e}")
            return None

    async def process_scene(graph_scene: dict, scene_idx: int) -> list[dict]:
        """Run IMAGE + DIALOGUE generators in parallel, merge into panels."""
        image_result, dialogue_result = await asyncio.gather(
            run_image_generator(graph_scene),
            run_dialogue_generator(graph_scene),
        )

        if not image_result:
            return []

        image_prompts = image_result.get("image_prompts", [])

        # Build dialogue lookup: frame_ref -> tagged dialogue
        dialogue_lookup = {}
        if dialogue_result:
            for scene_d in dialogue_result.get("dialogue_prompts", {}).get("scenes", []):
                for line in scene_d.get("lines", []):
                    ref = line.get("frame_ref", "")
                    speaker = line.get("speaker", "")
                    plain = line.get("script_plain", "")
                    if ref and plain:
                        dialogue_lookup[ref] = f"{speaker}: {plain}"

        # Build panels from image prompts + dialogue
        panels = []
        for ip in image_prompts:
            frame_id = ip.get("frame_id", "")

            # Find dialogue for this frame
            dialogue_text = dialogue_lookup.get(frame_id, "")
            # Also try without brackets for dialogue lookup
            bare_frame_id = frame_id.strip("[]")
            if not dialogue_text:
                dialogue_text = dialogue_lookup.get(bare_frame_id, "")
            if not dialogue_text:
                for gf in graph_scene.get("frames", []):
                    if gf.get("dialogue") and bare_frame_id.startswith(gf.get("id", "")):
                        dialogue_text = gf["dialogue"]
                        break

            # Get beat/action from scene graph
            beat_text = ""
            for gf in graph_scene.get("frames", []):
                if gf.get("id") and bare_frame_id.startswith(gf["id"]):
                    beat_text = gf.get("action", "")
                    break

            # Append comic style tag to prompt
            prompt = ip.get("prompt", "")
            if prompt and "3:4 aspect ratio" not in prompt:
                prompt = prompt.rstrip('"').rstrip()
                if not prompt.endswith(";"):
                    prompt += ";"
                prompt += " 3:4 aspect ratio, comic panel art"

            # Resolve location: prefer per-frame, fall back to scene-level, resolve to tag
            panel_location = ip.get("location", "") or graph_scene.get("location", "")
            if panel_location:
                resolved = entity_lookups.get("locations", {}).get(panel_location.lower(), "")
                if resolved:
                    panel_location = resolved

            panels.append({
                "beat": beat_text,
                "image_prompt": prompt,
                "dialogue": dialogue_text or "",
                "camera": ip.get("composition", {}).get("shot_type", "MS"),
                "characters": ip.get("subjects", []),
                "props": ip.get("props", []),
                "location": panel_location,
            })

        return panels

    # Process all scenes in parallel
    tasks = [
        process_scene(gs, idx)
        for idx, gs in enumerate(graph_scenes)
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Collect all panels across scenes, then group into pages
    all_panels = []
    completed = 0
    failed = 0

    for idx, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error(f"Scene {idx + 1}: exception - {result}")
            failed += 1
            continue
        if not result:
            failed += 1
            continue

        all_panels.extend(result)
        completed += 1

        progress = 0.35 + (0.55 * (idx + 1) / len(graph_scenes))
        dal.update_production_run(run_id, {
            "progress": min(progress, 0.90),
            "image_prompts_count": len(all_panels),
        })

    dal.add_production_log(
        run_id,
        f"Comic: {completed} scenes OK, {failed} failed, {len(all_panels)} total panels"
    )

    # Clamp page_size to valid range
    page_size = max(MIN_PAGE_SIZE, min(MAX_PAGE_SIZE, page_size))

    # Group panels into pages
    pages = []
    for i in range(0, len(all_panels), page_size):
        page_panels = all_panels[i:i + page_size]
        for j, panel in enumerate(page_panels):
            panel["panel_number"] = j + 1
        pages.append({
            "page_number": len(pages) + 1,
            "panels": page_panels,
        })

    package = {
        "project_id": project_id,
        "package_id": str(uuid.uuid4()),
        "format": "comic",
        "total_pages": len(pages),
        "aspect_ratio": "3:4",
        "pages": pages,
        "style_guide": {
            "art_style": "Semi-realistic cinematic comic art",
            "color_palette": "Based on world config visual style",
            "text_style": "Hand-lettered dialogue, italic narration",
        },
        "reference_urls": reference_urls,
        "contract_version": "2.0",
    }

    return package
