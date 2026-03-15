"""
Video format engine.

Uses the scene graph from staging + all 4 generators in parallel:
  - IMAGE (SCENE WRITER GPT) — visual poetry per frame
  - VIDEO (MOTION POET GPT) — temporal flow / motion choreography
  - DIALOGUE (VOICE DIRECTOR GPT) — ElevenLabs v3 tagged performance
  - SOUND (SOUND SCULPTOR GPT) — 3-layer sonic landscape

Output shape (DATA_CONTRACTS.md):
{
  "project_id": "uuid",
  "package_id": "uuid",
  "format": "video",
  "total_scenes": N,
  "scenes": [{scene_number, title, frames: [{
    frame_number, image_prompt, video_prompt, dialogue_prompt, sound_prompt,
    camera, duration, characters, location
  }]}],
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
    VIDEO_SYSTEM_PROMPT, VIDEO_USER_TEMPLATE,
    DIALOGUE_SYSTEM_PROMPT, DIALOGUE_USER_TEMPLATE,
    SOUND_SYSTEM_PROMPT, SOUND_USER_TEMPLATE,
)

logger = logging.getLogger(__name__)


def _build_frame_video_prompt(vdata: dict, image_prompt: dict, scene_fallback: str) -> str:
    """Build a unique per-frame video prompt from available data.

    Priority:
    1. Per-frame camera_motion + subject_motion from video generator
    2. Composition/shot hints from image prompt + scene fallback excerpt
    3. Empty string if nothing available
    """
    parts = []
    camera = vdata.get("camera_motion", "")
    subject = vdata.get("subject_motion", "")
    if camera:
        parts.append(camera)
    if subject:
        parts.append(subject)
    if parts:
        return ". ".join(parts)

    # Fallback: derive a unique hint from image prompt composition + scene choreography
    shot_type = image_prompt.get("composition", {}).get("shot_type", "")
    frame_id = image_prompt.get("frame_id", "")
    prompt_excerpt = image_prompt.get("prompt", "")[:120]
    if shot_type or prompt_excerpt:
        hint = f"{shot_type + ': ' if shot_type else ''}{prompt_excerpt}"
        return hint.strip()

    # Last resort: scene-level prompt (should rarely hit)
    return scene_fallback[:200] if scene_fallback else ""


def _build_dialogue_prompt(
    lines: list[dict],
    characters_in_frame: list[str],
    entity_lookups: dict,
) -> dict:
    """Build enriched dialogue_prompt from generator lines + entity voice profiles.

    Classifies each speaker as on_screen or off_screen based on the frame's
    characters list, and attaches voice descriptions from the world config
    so downstream TTS / video generation knows HOW each voice should sound.

    Returns a single dialogue_prompt dict with a `voices` array containing
    all dialogue lines for this frame, each with speaker, presence, voice
    profile, and the tagged/plain script.
    """
    voice_db = entity_lookups.get("character_voices", {})
    voices = []

    for line in lines:
        speaker = line.get("speaker", "")
        speaker_lower = speaker.lower()

        # Determine on/off screen
        on_screen = any(
            speaker_lower == c or speaker_lower in c or c in speaker_lower
            for c in characters_in_frame
        ) if characters_in_frame else False

        # Look up voice profile from entity dossier
        voice_profile = voice_db.get(speaker_lower, {})
        # Try partial match if exact fails
        if not voice_profile:
            for name_key, profile in voice_db.items():
                if name_key in speaker_lower or speaker_lower in name_key:
                    voice_profile = profile
                    break

        voices.append({
            "speaker": speaker,
            "presence": "on_screen" if on_screen else "off_screen",
            "line": line.get("script_plain", ""),
            "tagged": line.get("script_tagged", ""),
            "voice_description": voice_profile.get("voice", ""),
            "psychology": voice_profile.get("psychology", ""),
            "voice_settings": line.get("voice_settings", {}),
        })

    # Primary speaker (first on-screen, or first overall)
    primary = next((v for v in voices if v["presence"] == "on_screen"), voices[0] if voices else None)

    return {
        "character": primary["speaker"] if primary else "",
        "line": primary["line"] if primary else "",
        "tagged": primary["tagged"] if primary else "",
        "emotion": "",
        "voice_settings": primary["voice_settings"] if primary else {},
        "voices": voices,
    }


async def generate_video(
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
    Generate video-format StagedPromptPackage.

    For each scene in the scene graph, runs all 4 generators in parallel,
    then merges results into multi-modal frames.
    """
    llm = LLMClient()
    graph_scenes = scene_graph.get("scenes", [])

    dal.add_production_log(run_id, f"Video: running 4 generators on {len(graph_scenes)} scenes")
    dal.update_production_run(run_id, {
        "progress": 0.35,
        "image_prompts_count": 0,
        "video_prompts_count": 0,
        "dialogue_prompts_count": 0,
        "sound_prompts_count": 0,
    })

    async def run_generator(graph_scene: dict, system_prompt: str, user_template: str,
                            max_tokens: int = 16000, extra_fields: dict | None = None) -> dict | None:
        """Run a single generator on one scene."""
        scene_json = json.dumps(graph_scene, indent=2)
        fmt_fields = {
            "world_context": world_context,
            "scene_graph_json": scene_json,
        }
        if extra_fields:
            fmt_fields.update(extra_fields)
        user_prompt = user_template.format(**fmt_fields)
        try:
            response = await llm.generate(
                prompt=user_prompt,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                temperature=0.7,
            )
            return extract_json(response)
        except Exception as e:
            logger.error(f"Generator failed: {e}")
            return None

    async def process_scene(graph_scene: dict, scene_idx: int) -> dict | None:
        """Run all 4 generators in parallel on one scene, merge into video scene."""
        image_result, video_result, dialogue_result, sound_result = await asyncio.gather(
            run_generator(graph_scene, IMAGE_SYSTEM_PROMPT, IMAGE_USER_TEMPLATE,
                          extra_fields={"entity_tags": entity_tags}),
            run_generator(graph_scene, VIDEO_SYSTEM_PROMPT, VIDEO_USER_TEMPLATE),
            run_generator(graph_scene, DIALOGUE_SYSTEM_PROMPT, DIALOGUE_USER_TEMPLATE, max_tokens=8000),
            run_generator(graph_scene, SOUND_SYSTEM_PROMPT, SOUND_USER_TEMPLATE, max_tokens=8000),
        )

        if not image_result:
            logger.warning(f"Scene {scene_idx + 1}: no image result, skipping")
            return None

        image_prompts = image_result.get("image_prompts", [])

        # Build video prompt lookup — index by ref AND by normalized ref (strip brackets)
        video_lookup = {}
        if video_result:
            for vs in video_result.get("video_prompts", {}).get("scenes", []):
                for ft in vs.get("frame_timeline", []):
                    ref = ft.get("ref", "")
                    video_lookup[ref] = ft
                    # Also index without brackets for fuzzy matching
                    stripped = ref.strip("[]")
                    video_lookup[stripped] = ft

        # Build dialogue lookup — group multiple lines per frame
        dialogue_by_frame: dict[str, list[dict]] = {}
        if dialogue_result:
            for sd in dialogue_result.get("dialogue_prompts", {}).get("scenes", []):
                for line in sd.get("lines", []):
                    ref = line.get("frame_ref", "")
                    if ref:
                        dialogue_by_frame.setdefault(ref, []).append(line)

        # Build sound data (scene-level, not per-frame)
        scene_sound = None
        if sound_result:
            sound_scenes = sound_result.get("sound_prompts", {}).get("scenes", [])
            if sound_scenes:
                scene_sound = sound_scenes[0]

        # Get video sequence prompt (scene-level)
        scene_video_prompt = ""
        scene_video_detailed = ""
        if video_result:
            video_scenes = video_result.get("video_prompts", {}).get("scenes", [])
            if video_scenes:
                scene_video_prompt = video_scenes[0].get("sequence_prompt", "")
                scene_video_detailed = video_scenes[0].get("sequence_prompt_detailed", "")

        # Assemble frames
        frames = []
        for ip in image_prompts:
            frame_id = ip.get("frame_id", "")

            # Get video data for this frame — try exact match, then stripped
            vdata = video_lookup.get(frame_id, {})
            if not vdata:
                vdata = video_lookup.get(frame_id.strip("[]"), {})

            # Get dialogue for this frame — enrich with voice profiles
            characters_in_frame = [c.lower() for c in ip.get("subjects", [])]
            frame_lines = dialogue_by_frame.get(frame_id, [])
            if not frame_lines:
                # Try stripped ref
                frame_lines = dialogue_by_frame.get(frame_id.strip("[]"), [])

            ddata = None
            if frame_lines:
                ddata = _build_dialogue_prompt(
                    frame_lines, characters_in_frame, entity_lookups
                )
            else:
                # Fall back to scene graph dialogue
                bare_fid = frame_id.strip("[]")
                for gf in graph_scene.get("frames", []):
                    if gf.get("dialogue") and bare_fid.startswith(gf.get("id", "")):
                        ddata = {
                            "character": "",
                            "line": gf["dialogue"],
                            "tagged": gf["dialogue"],
                            "emotion": "",
                            "voice_settings": {},
                            "voices": [],
                        }
                        break

            # Get duration from video timeline or scene graph
            duration = vdata.get("duration", 4.0)
            if not duration:
                bare_dur_fid = frame_id.strip("[]")
                for gf in graph_scene.get("frames", []):
                    if gf.get("id") and bare_dur_fid.startswith(gf["id"]):
                        duration = gf.get("duration", 4.0)
                        break

            # Build sound prompt string from scene sound data
            sound_prompt = ""
            if scene_sound:
                ambient = scene_sound.get("ambient_bed", {}).get("description", "")
                music = scene_sound.get("music", {}).get("suno_prompt", "")
                sound_prompt = f"Ambient: {ambient}" if ambient else ""
                if music:
                    sound_prompt += f" | Music: {music}" if sound_prompt else f"Music: {music}"

            # Resolve location: prefer per-frame, fall back to scene-level, resolve to tag
            frame_location = ip.get("location", "") or graph_scene.get("location", "")
            if frame_location:
                resolved = entity_lookups.get("locations", {}).get(frame_location.lower(), "")
                if resolved:
                    frame_location = resolved

            frame = {
                "frame_number": len(frames) + 1,
                "image_prompt": ip.get("prompt", ""),
                "video_prompt": _build_frame_video_prompt(vdata, ip, scene_video_prompt),
                "dialogue_prompt": ddata if ddata else None,
                "sound_prompt": sound_prompt,
                "camera": ip.get("composition", {}).get("shot_type", "MS"),
                "duration": f"{duration}s" if isinstance(duration, (int, float)) else str(duration),
                "characters": ip.get("subjects", []),
                "props": ip.get("props", []),
                "location": frame_location,
            }
            frames.append(frame)

        if not frames:
            return None

        return {
            "scene_number": scene_idx + 1,
            "title": graph_scene.get("title", f"Scene {scene_idx + 1}"),
            "beat": graph_scene.get("summary", ""),
            "duration_estimate": f"{sum(float(str(f.get('duration', '4')).rstrip('s')) for f in frames):.0f}s",
            "frames": frames,
            "video_sequence": scene_video_prompt,
            "video_sequence_detailed": scene_video_detailed,
            "sound_design": scene_sound,
        }

    # Process all scenes in parallel
    tasks = [
        process_scene(gs, idx)
        for idx, gs in enumerate(graph_scenes)
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Collect scenes
    all_scenes = []
    image_count = 0
    video_count = 0
    dialogue_count = 0
    sound_count = 0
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

        result["scene_number"] = len(all_scenes) + 1
        frames = result.get("frames", [])
        for f in frames:
            if f.get("image_prompt"):
                image_count += 1
            if f.get("video_prompt"):
                video_count += 1
            if f.get("dialogue_prompt"):
                dialogue_count += 1
            if f.get("sound_prompt"):
                sound_count += 1

        all_scenes.append(result)
        completed += 1

        progress = 0.35 + (0.55 * (idx + 1) / len(graph_scenes))
        dal.update_production_run(run_id, {
            "progress": min(progress, 0.90),
            "image_prompts_count": image_count,
            "video_prompts_count": video_count,
            "dialogue_prompts_count": dialogue_count,
            "sound_prompts_count": sound_count,
        })

    dal.add_production_log(
        run_id,
        f"Video: {completed} scenes OK, {failed} failed. "
        f"Prompts: {image_count} image, {video_count} video, "
        f"{dialogue_count} dialogue, {sound_count} sound"
    )

    total_frames = sum(len(s.get("frames", [])) for s in all_scenes)

    package = {
        "project_id": project_id,
        "package_id": str(uuid.uuid4()),
        "format": "video",
        "total_scenes": len(all_scenes),
        "total_frames": total_frames,
        "scenes": all_scenes,
        "reference_urls": reference_urls,
        "contract_version": "2.0",
    }

    return package
