"""
Storyboard format engine.

Uses the scene graph from staging + IMAGE generator (SCENE WRITER GPT)
to produce flat frame-based storyboard prompts with visual poetry.

Output shape (DATA_CONTRACTS.md):
{
  "project_id": "uuid",
  "package_id": "uuid",
  "format": "storyboard",
  "total_frames": N,
  "frames": [{frame_number, scene, image_prompt, caption, camera, characters, location, notes}],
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
from greenlight.cinepro.prompts import IMAGE_SYSTEM_PROMPT, IMAGE_USER_TEMPLATE

logger = logging.getLogger(__name__)


async def generate_storyboard(
    scenes: list[dict],
    scene_graph: dict,
    world_context: str,
    entity_tags: str,
    entity_lookups: dict,
    reference_urls: dict,
    project_id: str,
    run_id: str,
    dal: DAL,
) -> dict:
    """
    Generate storyboard-format StagedPromptPackage.

    Sends scene graph to IMAGE generator (SCENE WRITER GPT) per scene,
    then flattens into storyboard frames.
    """
    llm = LLMClient()
    all_frames = []
    frame_counter = 1

    graph_scenes = scene_graph.get("scenes", [])
    dal.add_production_log(run_id, f"Storyboard: generating image prompts for {len(graph_scenes)} scenes")
    dal.update_production_run(run_id, {
        "progress": 0.35,
        "image_prompts_count": 0,
    })

    async def process_scene(graph_scene: dict, scene_idx: int) -> list[dict]:
        """Run IMAGE generator on a single scene from the scene graph."""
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

            result = extract_json(response)
            if not result:
                logger.warning(f"Scene {scene_idx + 1}: failed to parse image JSON")
                return []

            # Extract image prompts from response
            image_prompts = result.get("image_prompts", [])

            # Convert to storyboard frame format
            frames = []
            for ip in image_prompts:
                # Resolve location: prefer per-frame from IMAGE generator,
                # fall back to scene-level, then resolve display name → tag
                frame_location = ip.get("location", "") or graph_scene.get("location", "")
                if frame_location:
                    # Try resolving display name to entity tag via lookups
                    resolved = entity_lookups.get("locations", {}).get(frame_location.lower(), "")
                    if resolved:
                        frame_location = resolved

                frame = {
                    "image_prompt": ip.get("prompt", ""),
                    "caption": f"Scene {graph_scene.get('id', scene_idx + 1)}",
                    "camera": ip.get("composition", {}).get("shot_type", "MS"),
                    "characters": ip.get("subjects", []),
                    "props": ip.get("props", []),
                    "location": frame_location,
                    "notes": f"Frame: {ip.get('frame_id', '')}",
                    "dialogue": "",
                }
                # Add caption + dialogue from scene graph frame
                # Strip brackets from frame_id (e.g. "[S01.F02.MS-EL]" → "S01.F02.MS-EL")
                bare_frame_id = ip.get("frame_id", "").strip("[]")
                for gf in graph_scene.get("frames", []):
                    if gf.get("id") and bare_frame_id.startswith(gf["id"]):
                        frame["caption"] = gf.get("action", frame["caption"])
                        frame["beat"] = gf.get("action", "")
                        if gf.get("dialogue"):
                            frame["dialogue"] = gf["dialogue"]
                        break
                frames.append(frame)

            logger.info(f"Scene {scene_idx + 1}: generated {len(frames)} frames")
            return frames

        except Exception as e:
            logger.error(f"Scene {scene_idx + 1} image generation failed: {e}")
            return []

    # Launch all scenes in parallel
    tasks = [
        process_scene(gs, idx)
        for idx, gs in enumerate(graph_scenes)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Collect frames, renumber sequentially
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

        for frame in result:
            frame["frame_number"] = frame_counter
            frame["scene"] = idx + 1
            all_frames.append(frame)
            frame_counter += 1
        completed += 1

        progress = 0.35 + (0.55 * (idx + 1) / len(graph_scenes))
        dal.update_production_run(run_id, {
            "progress": min(progress, 0.90),
            "image_prompts_count": len(all_frames),
        })

    dal.add_production_log(
        run_id,
        f"Storyboard: {completed} scenes OK, {failed} failed, {len(all_frames)} total frames"
    )

    package = {
        "project_id": project_id,
        "package_id": str(uuid.uuid4()),
        "format": "storyboard",
        "total_frames": len(all_frames),
        "frames": all_frames,
        "reference_urls": reference_urls,
        "contract_version": "2.0",
    }

    return package
