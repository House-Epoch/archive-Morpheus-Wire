"""
Data format converters between Greenlight, CineProAgent, and Lucidboard.

Three main transforms:
  greenlight_to_cinepro     — Prep visual_script + world_config for CineProAgent staging
  cinepro_to_lucidboard     — Convert CineProAgent output to Lucidboard import format
  lucidboard_assets_to_greenlight — Convert Lucidboard assets back for Greenlight display

All transforms use canonical entity tags: CHAR_*, LOC_*, PROP_*
Reference images are passed as signed Supabase URLs.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


# ===========================================================================
# Greenlight → CineProAgent
# ===========================================================================

def greenlight_to_cinepro(
    visual_script: dict,
    world_config: dict,
    entities: list[dict] | None = None,
    reference_urls: dict[str, str] | None = None,
) -> dict:
    """
    Convert Greenlight data into CineProAgent input format.

    CineProAgent expects:
    {
        "visual_script": {scenes with frames, camera, dialogue},
        "world_config": {style, entities, context fields},
        "entities": [flat list of entity dicts],
        "reference_urls": {tag: signed_url},
    }
    """
    scenes = visual_script.get("scenes", [])

    # Build scene graph with frame-level data
    cinepro_scenes = []
    for scene in scenes:
        scene_num = scene.get("scene_number", 0)
        frames = []
        for frame in scene.get("frames", []):
            frame_data = {
                "frame_id": frame.get("frame_id", ""),
                "shot_type": frame.get("shot_type", "MS"),
                "camera_angle": frame.get("camera_angle", "eye_level"),
                "camera_movement": frame.get("camera_movement", "static"),
                "description": frame.get("description", ""),
                "dialogue": frame.get("dialogue", ""),
                "characters": frame.get("characters", []),
                "location": frame.get("location", ""),
                "props": frame.get("props", []),
                "lighting": frame.get("lighting", ""),
                "mood": frame.get("mood", ""),
            }
            frames.append(frame_data)

        cinepro_scenes.append({
            "scene_number": scene_num,
            "heading": scene.get("heading", ""),
            "location": scene.get("location", ""),
            "time_of_day": scene.get("time_of_day", ""),
            "description": scene.get("description", ""),
            "frames": frames,
        })

    # Extract entity list from world_config if not provided separately
    if not entities:
        entities = _extract_entities_from_world(world_config)

    # Build world context
    world_context = {
        "visual_style": world_config.get("visual_style", "live_action"),
        "setting": world_config.get("setting", ""),
        "time_period": world_config.get("time_period", ""),
        "cultural_context": world_config.get("cultural_context", ""),
        "color_palette": world_config.get("color_palette", ""),
        "lighting_style": world_config.get("lighting_style", ""),
        "mood": world_config.get("mood", ""),
        "architecture_style": world_config.get("architecture_style", ""),
    }

    return {
        "visual_script": {"scenes": cinepro_scenes},
        "world_config": world_context,
        "entities": entities,
        "reference_urls": reference_urls or {},
    }


def _extract_entities_from_world(world_config: dict) -> list[dict]:
    """
    Extract a flat entity list from world_config.

    Greenlight's world_config stores entities nested under
    characters[], locations[], props[] with canonical tags.
    """
    entities = []

    for char in world_config.get("characters", []):
        entities.append({
            "tag": char.get("tag", ""),
            "type": "CHARACTER",
            "name": char.get("name", ""),
            "description": char.get("description", ""),
            "visual_description": char.get("visual_description", ""),
            "role": char.get("role", ""),
        })

    for loc in world_config.get("locations", []):
        entities.append({
            "tag": loc.get("tag", ""),
            "type": "LOCATION",
            "name": loc.get("name", ""),
            "description": loc.get("description", ""),
            "visual_description": loc.get("visual_description", ""),
        })

    for prop in world_config.get("props", []):
        entities.append({
            "tag": prop.get("tag", ""),
            "type": "PROP",
            "name": prop.get("name", ""),
            "description": prop.get("description", ""),
            "visual_description": prop.get("visual_description", ""),
        })

    return entities


# ===========================================================================
# CineProAgent → Lucidboard
# ===========================================================================

def cinepro_to_lucidboard(
    cinepro_output: dict,
    entity_data: list[dict] | None = None,
) -> dict:
    """
    Convert CineProAgent session output into Lucidboard import format.

    CineProAgent output (from get_session) contains:
    {
        prompts: {
            image: [{frame_id, prompt, tags, ...}],
            video: [{frame_id, prompt, tags, ...}],
            dialogue: [{frame_id, text, speaker, ...}],
            sound: [{frame_id, description, ...}],
        },
        scenes: [staged scene data],
        ...
    }

    Lucidboard expects:
    {
        storyboard: {title, scenes, metadata},
        frame_prompts: [{frame_id, image, video, dialogue, sound}],
        frame_tags: {frame_id: [tags]},
    }
    """
    prompts = cinepro_output.get("prompts", {})
    scenes = cinepro_output.get("scenes", [])

    # Build per-frame prompt map
    frame_prompt_map: dict[str, dict[str, Any]] = {}

    for img_prompt in prompts.get("image", []):
        fid = img_prompt.get("frame_id", "")
        if fid not in frame_prompt_map:
            frame_prompt_map[fid] = {"frame_id": fid}
        frame_prompt_map[fid]["image_prompt"] = img_prompt.get("prompt", "")
        frame_prompt_map[fid]["image_config"] = {
            "aspect_ratio": img_prompt.get("aspect_ratio", "16:9"),
            "style_suffix": img_prompt.get("style_suffix", ""),
        }

    for vid_prompt in prompts.get("video", []):
        fid = vid_prompt.get("frame_id", "")
        if fid not in frame_prompt_map:
            frame_prompt_map[fid] = {"frame_id": fid}
        frame_prompt_map[fid]["video_prompt"] = vid_prompt.get("prompt", "")
        frame_prompt_map[fid]["video_config"] = {
            "duration_s": vid_prompt.get("duration_s", 4),
            "motion": vid_prompt.get("motion", ""),
        }

    for dlg_prompt in prompts.get("dialogue", []):
        fid = dlg_prompt.get("frame_id", "")
        if fid not in frame_prompt_map:
            frame_prompt_map[fid] = {"frame_id": fid}
        frame_prompt_map[fid]["dialogue_text"] = dlg_prompt.get("text", "")
        frame_prompt_map[fid]["dialogue_speaker"] = dlg_prompt.get("speaker", "")
        frame_prompt_map[fid]["dialogue_config"] = {
            "voice": dlg_prompt.get("voice", ""),
            "emotion": dlg_prompt.get("emotion", "neutral"),
        }

    for snd_prompt in prompts.get("sound", []):
        fid = snd_prompt.get("frame_id", "")
        if fid not in frame_prompt_map:
            frame_prompt_map[fid] = {"frame_id": fid}
        frame_prompt_map[fid]["sound_description"] = snd_prompt.get("description", "")
        frame_prompt_map[fid]["sound_config"] = {
            "type": snd_prompt.get("type", "sfx"),  # sfx, ambiance, music
            "duration_s": snd_prompt.get("duration_s", 4),
        }

    # Build frame_tags map from image prompts (they have the most tag data)
    frame_tags: dict[str, list[str]] = {}
    for img_prompt in prompts.get("image", []):
        fid = img_prompt.get("frame_id", "")
        tags = img_prompt.get("tags", [])
        if fid and tags:
            frame_tags[fid] = tags

    # Build storyboard structure for Lucidboard
    lb_scenes = []
    for scene in scenes:
        lb_scenes.append({
            "scene_number": scene.get("scene_number", 0),
            "heading": scene.get("heading", ""),
            "location": scene.get("location", ""),
            "frame_ids": [f.get("frame_id", "") for f in scene.get("frames", [])],
        })

    storyboard = {
        "title": cinepro_output.get("title", "Untitled"),
        "scenes": lb_scenes,
        "metadata": {
            "cinepro_session_id": cinepro_output.get("session_id", ""),
            "prompt_types": list(prompts.keys()),
            "total_frames": len(frame_prompt_map),
        },
    }

    return {
        "storyboard": storyboard,
        "frame_prompts": list(frame_prompt_map.values()),
        "frame_tags": frame_tags,
    }


# ===========================================================================
# Lucidboard → Greenlight (display)
# ===========================================================================

def lucidboard_assets_to_greenlight(lucidboard_data: dict) -> dict:
    """
    Convert Lucidboard storyboard + assets data into Greenlight's
    frame display format.

    Lucidboard storyboard data:
    {
        frames: [{frame_id, image_url, video_url, audio_url, status, ...}],
        jobs: [{job_id, type, frame_id, status, progress}],
        costs: {total, by_type, per_frame},
    }

    Returns Greenlight-compatible format:
    {
        frames: [{id, scene, frame, camera, assets, status, cost}],
        total_cost: float,
        generation_jobs: [{...}],
    }
    """
    frames_data = lucidboard_data.get("frames", [])
    jobs_data = lucidboard_data.get("jobs", [])
    costs_data = lucidboard_data.get("costs", {})
    per_frame_costs = costs_data.get("per_frame", {})

    frames = []
    for frame in frames_data:
        frame_id = frame.get("frame_id", "")
        clean_id = frame_id.strip("[]")
        parts = clean_id.split(".")
        scene_num = int(parts[0]) if parts else 1
        frame_num = int(parts[1]) if len(parts) > 1 else 1
        camera = parts[2] if len(parts) > 2 else "cA"

        assets = {
            "image": _build_asset_info(frame, "image"),
            "video": _build_asset_info(frame, "video"),
            "dialogue": _build_asset_info(frame, "dialogue"),
            "sound": _build_asset_info(frame, "sound"),
        }

        # Compute frame-level status from asset statuses
        asset_statuses = [a.get("status", "pending") for a in assets.values()]
        if all(s == "complete" for s in asset_statuses):
            frame_status = "complete"
        elif any(s == "error" for s in asset_statuses):
            frame_status = "error"
        elif any(s == "generating" for s in asset_statuses):
            frame_status = "generating"
        else:
            frame_status = "pending"

        frames.append({
            "id": frame_id,
            "scene": scene_num,
            "frame": frame_num,
            "camera": camera,
            "assets": assets,
            "status": frame_status,
            "cost": per_frame_costs.get(frame_id, 0.0),
            "tags": frame.get("tags", []),
        })

    # Map jobs to Greenlight format
    generation_jobs = []
    for job in jobs_data:
        generation_jobs.append({
            "job_id": job.get("job_id", ""),
            "type": job.get("type", ""),
            "frame_id": job.get("frame_id", ""),
            "status": job.get("status", "pending"),
            "progress": job.get("progress", 0.0),
            "model": job.get("model", ""),
            "cost": job.get("cost", 0.0),
            "error": job.get("error"),
        })

    return {
        "frames": frames,
        "total_cost": costs_data.get("total", 0.0),
        "cost_by_type": costs_data.get("by_type", {}),
        "generation_jobs": generation_jobs,
    }


def _build_asset_info(frame: dict, asset_type: str) -> dict:
    """Build asset info for a single type (image/video/dialogue/sound)."""
    url_key = f"{asset_type}_url"
    status_key = f"{asset_type}_status"
    model_key = f"{asset_type}_model"

    return {
        "url": frame.get(url_key),
        "status": frame.get(status_key, "pending"),
        "model": frame.get(model_key, ""),
    }


# ===========================================================================
# Utility — Build reference URL map
# ===========================================================================

def build_reference_url_map(
    world_config: dict,
    storage_service: Any,
    project_id: str,
) -> dict[str, str]:
    """
    Build a {tag: signed_url} map from world_config entities.

    Iterates characters, locations, props and creates signed URLs
    for any entity that has a reference image.
    """
    ref_urls: dict[str, str] = {}

    for entity_type in ("characters", "locations", "props"):
        for entity in world_config.get(entity_type, []):
            tag = entity.get("tag", "")
            ref_image = entity.get("reference_image", "")
            if tag and ref_image:
                # ref_image is stored as the filename in references bucket
                try:
                    url = storage_service.get_signed_url(
                        "references", f"{project_id}/{ref_image}"
                    )
                    if url:
                        ref_urls[tag] = url
                except Exception as exc:
                    logger.warning(f"Failed to get signed URL for {tag}: {exc}")

    return ref_urls
