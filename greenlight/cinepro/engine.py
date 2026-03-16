"""
CineProAgent Core Engine.

Coordinates format-specific prompt generation. Recovers utility functions
from the deleted director.py (entity lookups, world context building,
visual ID extraction, JSON parsing).

Entry point: stage_project() — called by orchestration.py as a background task.
"""

import asyncio
import json
import logging
import re
from typing import Optional

from greenlight.core.dal import DAL
from greenlight.core.llm import LLMClient
from greenlight.core.storage_service import StorageService

logger = logging.getLogger(__name__)


class LLMTimeoutError(Exception):
    """Raised when an LLM call exceeds the per-call timeout."""
    pass


# =============================================================================
# CAMERA NOTATION REFERENCE
# =============================================================================

CAMERA_NOTATIONS = {
    "EWS": "Extreme Wide Shot",
    "WS": "Wide Shot",
    "MS": "Medium Shot",
    "MCU": "Medium Close-Up",
    "CU": "Close-Up",
    "ECU": "Extreme Close-Up",
    "OTS": "Over The Shoulder",
    "INS": "Insert Shot",
}


# =============================================================================
# UTILITY FUNCTIONS (recovered from deleted director.py)
# =============================================================================


def extract_json(text: str) -> Optional[dict]:
    """Extract JSON from LLM response text.

    Handles:
    - ```json ... ``` blocks
    - Raw JSON starting with {
    """
    if not text:
        return None

    # Try JSON code block
    if "```json" in text:
        start = text.find("```json") + 7
        end = text.find("```", start)
        if end > start:
            try:
                return json.loads(text[start:end].strip())
            except json.JSONDecodeError:
                pass

    # Try raw JSON
    start = text.find("{")
    end = text.rfind("}") + 1
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end])
        except json.JSONDecodeError:
            pass

    return None


def build_entity_lookups(world_config: dict) -> dict:
    """Build lookup tables for mapping display names to entity tags.

    Returns dict with keys: characters, locations, props, character_voices
    - characters/locations/props: lowercase name → tag (e.g., "mei" → "CHAR_MEI")
    - character_voices: lowercase name → {tag, name, voice, psychology}
    """
    lookups = {
        "characters": {},
        "locations": {},
        "props": {},
        "character_voices": {},
    }

    for char in world_config.get("characters", []):
        name = char.get("name", "").lower()
        tag = char.get("tag", "")
        if name and tag:
            lookups["characters"][name] = tag
            for word in name.split():
                if len(word) > 2:
                    lookups["characters"][word] = tag
            tag_name = tag.replace("CHAR_", "").replace("_", " ").lower()
            lookups["characters"][tag_name] = tag

            # Voice profile for dialogue enrichment
            appearance = char.get("appearance", {})
            voice_desc = appearance.get("voice", "") if isinstance(appearance, dict) else ""
            lookups["character_voices"][name] = {
                "tag": tag,
                "name": char.get("name", ""),
                "voice": voice_desc,
                "psychology": char.get("psychology", ""),
            }

    for loc in world_config.get("locations", []):
        name = loc.get("name", "").lower()
        tag = loc.get("tag", "")
        if name and tag:
            lookups["locations"][name] = tag
            tag_name = tag.replace("LOC_", "").replace("_", " ").lower()
            lookups["locations"][tag_name] = tag

    for prop in world_config.get("props", []):
        name = prop.get("name", "").lower()
        tag = prop.get("tag", "")
        if name and tag:
            lookups["props"][name] = tag
            tag_name = tag.replace("PROP_", "").replace("_", " ").lower()
            lookups["props"][tag_name] = tag

    return lookups


def build_entity_tags_reference(world_config: dict) -> str:
    """Build a tag reference string for LLM prompts.

    Tells the LLM what tags to use in output fields.
    """
    lines = []
    for char in world_config.get("characters", []):
        tag = char.get("tag", "")
        name = char.get("name", "")
        if tag and name:
            lines.append(f"  {name} → {tag}")

    for loc in world_config.get("locations", []):
        tag = loc.get("tag", "")
        name = loc.get("name", "")
        if tag and name:
            lines.append(f"  {name} → {tag}")

    for prop in world_config.get("props", []):
        tag = prop.get("tag", "")
        name = prop.get("name", "")
        if tag and name:
            lines.append(f"  {name} → {tag}")

    return "\n".join(lines) if lines else "No entities defined."


def build_world_context(world_config: dict) -> str:
    """Build XML-structured world context for CinePro LLM prompts.

    Handles both old-format (time_period, cultural_context, etc.) and
    new-format (era, cultures, principles, etc.) world configs.
    Character appearance/clothing/psychology are intentionally excluded —
    reference images handle visual consistency; only names are listed here.
    """
    wc = world_config.get("world_context", {})
    characters = world_config.get("characters", [])
    locations = world_config.get("locations", [])

    # Build XML world context — support both old and new field names
    field_map = {
        "principles": wc.get("principles", ""),
        "era": wc.get("era") or wc.get("time_period", ""),
        "advancements": wc.get("advancements") or wc.get("technology_level", ""),
        "lore": wc.get("lore", ""),
        "cultures": wc.get("cultures") or wc.get("cultural_context", ""),
        "social_structure": wc.get("social_structure", ""),
        "clothing_norms": wc.get("clothing_norms", ""),
        "architecture_style": wc.get("architecture_style", ""),
        "color_palette": wc.get("color_palette", ""),
        "lighting_style": wc.get("lighting_style", ""),
        "mood": wc.get("mood", ""),
    }

    lines = ["<world_context>"]
    for key, value in field_map.items():
        if value:
            lines.append(f"  <{key}>{value}</{key}>")
    lines.append("</world_context>")

    if characters:
        lines.append("")
        lines.append("=" * 50)
        lines.append("CHARACTERS (names only — appearance handled by reference images)")
        lines.append("=" * 50)
        for char in characters:
            name = char.get("name", "Unknown")
            lines.append(f"  - {name}")

    if locations:
        lines.append("")
        lines.append("=" * 50)
        lines.append("LOCATIONS")
        lines.append("=" * 50)
        for loc in locations:
            name = loc.get("name", "Unknown")
            desc = loc.get("summary") or loc.get("description", "")
            structures = loc.get("structures", "")
            lines.append(f"\n[{name.upper()}]")
            if desc:
                lines.append(f"  SUMMARY: {desc}")
            if structures:
                lines.append(f"  STRUCTURES: {structures}")

    return "\n".join(lines)


def extract_beats_from_script(ingestion_data: dict, world_config: dict) -> list[dict]:
    """Extract story beats from ingestion data.

    Handles multiple source formats:
    1. Confirmed outline with scenes/beats
    2. Raw source text split into scenes
    3. Extracted entities with scene breakdowns

    Returns list of dicts: [{number, title, beats: [str], characters: [str], location: str}]
    """
    scenes = []

    # Try confirmed entities first (has scene breakdown from ingestion)
    confirmed = ingestion_data.get("confirmed_entities", {})
    if confirmed.get("scenes"):
        for i, scene in enumerate(confirmed["scenes"], 1):
            beats = scene.get("beats", [])
            if not beats and scene.get("summary"):
                beats = [scene["summary"]]
            if not beats and scene.get("description"):
                beats = [scene["description"]]
            scenes.append({
                "number": i,
                "title": scene.get("title", f"Scene {i}"),
                "beats": beats,
                "characters": scene.get("characters", []),
                "location": scene.get("location", ""),
            })
        if scenes:
            return scenes

    # Try extracted entities
    extracted = ingestion_data.get("extracted_entities", {})
    if extracted.get("scenes"):
        for i, scene in enumerate(extracted["scenes"], 1):
            beats = scene.get("beats", [])
            if not beats and scene.get("summary"):
                beats = [scene["summary"]]
            scenes.append({
                "number": i,
                "title": scene.get("title", f"Scene {i}"),
                "beats": beats,
                "characters": scene.get("characters", []),
                "location": scene.get("location", ""),
            })
        if scenes:
            return scenes

    # Fallback: split source text into chunks as "beats"
    source_text = ingestion_data.get("source_text", "")
    if not source_text:
        # Try chunks
        chunks = ingestion_data.get("chunks", [])
        if chunks:
            source_text = "\n\n".join(
                c.get("text", "") if isinstance(c, dict) else str(c)
                for c in chunks
            )

    if source_text:
        # Split on double newlines or scene markers
        paragraphs = [p.strip() for p in re.split(r'\n\n+', source_text) if p.strip()]
        # Group into scenes of ~3 paragraphs each
        scene_size = 3
        for i in range(0, len(paragraphs), scene_size):
            chunk = paragraphs[i:i + scene_size]
            scenes.append({
                "number": len(scenes) + 1,
                "title": f"Scene {len(scenes) + 1}",
                "beats": chunk,
                "characters": [],
                "location": "",
            })

    return scenes


def build_reference_urls(
    world_config: dict,
    project_id: str,
    storage: StorageService,
) -> dict:
    """Build reference image filenames for all entities with images.

    Returns dict: tag → filename (not signed URL).

    Generation.py downloads directly from storage, so only filenames are
    needed in the staged prompt package. Matches files by exact name
    ({tag}.png) or prefix ({tag}_*) to handle both legacy filenames and
    the newer {tag}_{uuid}.png convention.
    """
    ref_files = list(storage.list_files("references", project_id))
    references = {}

    for key in ["characters", "locations", "props"]:
        for entity in world_config.get(key, []):
            tag = entity.get("tag", "")
            if not tag:
                continue
            tag_lower = tag.lower()

            # Find matching file: exact {tag}.png or prefix {tag}_*
            for f in ref_files:
                fl = f.lower()
                if fl == f"{tag_lower}.png" or fl.startswith(f"{tag_lower}_"):
                    references[tag] = f
                    break

    return references


# =============================================================================
# STAGING — Prose -> Scene Graph
# =============================================================================


async def run_staging(
    scenes: list[dict],
    world_context: str,
    entity_tags: str,
    run_id: str,
    dal: DAL,
) -> dict:
    """
    Stage prose beats into a structured scene graph.

    The scene graph provides camera coverage (shot types, angles, movement)
    that downstream generators (image, video, dialogue, sound) consume.

    Returns the scene graph dict with scenes[].frames[].cameras[].
    """
    from greenlight.cinepro.prompts import STAGING_SYSTEM_PROMPT, STAGING_USER_TEMPLATE

    llm = LLMClient()

    # Build beats text preserving scene structure and locations
    beats_sections = []
    beat_num = 1
    for scene in scenes:
        location = scene.get("location", "")
        header = f"Scene {scene.get('number', '?')}"
        if location:
            header += f" — Location: {location}"
        lines = [header]
        for beat in scene.get("beats", []):
            lines.append(f"  {beat_num:02d}. {beat}")
            beat_num += 1
        beats_sections.append("\n".join(lines))

    beats_text = "\n\n".join(beats_sections)

    user_prompt = STAGING_USER_TEMPLATE.format(
        world_context=world_context,
        beats_text=beats_text,
        entity_tags=entity_tags,
    )

    try:
        try:
            response = await asyncio.wait_for(
                llm.generate(
                    prompt=user_prompt,
                    system_prompt=STAGING_SYSTEM_PROMPT,
                    max_tokens=16000,
                    temperature=0.7,
                ),
                timeout=300,
            )
        except asyncio.TimeoutError:
            raise LLMTimeoutError("LLM call timed out after 5 minutes")

        scene_graph = extract_json(response)
        if not scene_graph:
            logger.warning("Staging: failed to parse scene graph JSON, using fallback")
            # Fallback: build a minimal scene graph from beats
            scene_graph = _build_fallback_scene_graph(scenes)

        # Post-process: backfill empty locations from input scenes
        graph_scenes = scene_graph.get("scenes", [])
        for idx, gs in enumerate(graph_scenes):
            if not gs.get("location") and idx < len(scenes):
                input_loc = scenes[idx].get("location", "")
                if input_loc:
                    gs["location"] = input_loc

        total_frames = sum(len(s.get("frames", [])) for s in graph_scenes)
        dal.add_production_log(
            run_id,
            f"Staging complete: {len(graph_scenes)} scenes, {total_frames} frames"
        )

        return scene_graph

    except LLMTimeoutError:
        raise
    except Exception as e:
        logger.error(f"Staging failed: {e}, using fallback scene graph")
        dal.add_production_log(run_id, f"Staging LLM failed ({e}), using fallback")
        return _build_fallback_scene_graph(scenes)


def _build_fallback_scene_graph(scenes: list[dict]) -> dict:
    """Build a minimal scene graph when staging LLM fails.

    Creates basic camera coverage so generators can still run.
    """
    graph_scenes = []
    for i, scene in enumerate(scenes):
        scene_id = f"S{i + 1:02d}"
        frames = []
        for j, beat in enumerate(scene.get("beats", [])):
            frame_id = f"{scene_id}.F{j + 1:02d}"
            # Alternate between establishing, medium, and close-up
            shot_types = ["WS", "MS", "MCU", "CU"]
            shot = shot_types[j % len(shot_types)]
            frames.append({
                "id": frame_id,
                "cameras": [{
                    "ref": f"[{frame_id}.{shot}-EL]",
                    "shot_type": shot,
                    "angle": "EL",
                    "movement": "static",
                    "description": beat[:100] if beat else "Frame",
                }],
                "action": beat,
                "dialogue": None,
                "characters_in_frame": scene.get("characters", []),
                "duration": 4.0,
                "emotional_beat": "neutral",
            })
        graph_scenes.append({
            "id": scene_id,
            "title": scene.get("title", f"Scene {i + 1}"),
            "location": scene.get("location", ""),
            "time_of_day": "day",
            "summary": scene.get("title", ""),
            "characters_present": scene.get("characters", []),
            "frames": frames,
        })
    return {"scenes": graph_scenes}


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================


async def stage_project(
    project_id: str,
    format: str,
    run_id: str,
    dal: DAL,
    storage: StorageService,
) -> dict:
    """
    Main CineProAgent entry point. Generates a StagedPromptPackage.

    Called as a background task from orchestration.py.

    Args:
        project_id: UUID of the project
        format: "comic" | "video" | "storyboard"
        run_id: UUID of the production_run for progress tracking
        dal: DAL instance (admin client for background task)
        storage: StorageService instance

    Returns:
        StagedPromptPackage dict matching DATA_CONTRACTS.md
    """
    try:
        dal.update_production_run(run_id, {
            "status": "staging",
            "cinepro_status": "running",
            "progress": 0.05,
        })
        dal.add_production_log(run_id, "CineProAgent starting")

        # 1. Load project data
        project = dal.get_project(project_id)
        if not project:
            raise ValueError(f"Project {project_id} not found")

        world_config = dal.get_world_config(project_id)
        if not world_config:
            raise ValueError("No world config found")

        ingestion_data = dal.get_ingestion_data(project_id)
        if not ingestion_data:
            raise ValueError("No ingestion data found")

        dal.add_production_log(run_id, "Loaded project data")
        dal.update_production_run(run_id, {"progress": 0.10})

        # 2. Extract beats from script
        scenes = extract_beats_from_script(ingestion_data, world_config)
        if not scenes:
            raise ValueError("No story beats found in script")

        total_beats = sum(len(s["beats"]) for s in scenes)
        dal.add_production_log(run_id, f"Found {len(scenes)} scenes, {total_beats} beats")

        # 3. Build context for LLM
        world_context_str = build_world_context(world_config)
        entity_tags_str = build_entity_tags_reference(world_config)
        entity_lookups = build_entity_lookups(world_config)
        reference_urls = build_reference_urls(world_config, project_id, storage)

        dal.update_production_run(run_id, {"progress": 0.15})

            # 4. Stage: prose -> scene graph
        dal.add_production_log(run_id, "Running staging: prose -> scene graph")
        scene_graph = await run_staging(
            scenes=scenes,
            world_context=world_context_str,
            entity_tags=entity_tags_str,
            run_id=run_id,
            dal=dal,
        )
        dal.update_production_run(run_id, {"progress": 0.30})

        # 5. Dispatch to format engine with scene graph
        if format == "comic":
            from greenlight.cinepro.comic_engine import generate_comic
            package = await generate_comic(
                scenes=scenes,
                scene_graph=scene_graph,
                world_context=world_context_str,
                entity_tags=entity_tags_str,
                entity_lookups=entity_lookups,
                reference_urls=reference_urls,
                project_id=project_id,
                run_id=run_id,
                dal=dal,
            )
        elif format == "video":
            from greenlight.cinepro.video_engine import generate_video
            package = await generate_video(
                scene_graph=scene_graph,
                world_context=world_context_str,
                entity_tags=entity_tags_str,
                entity_lookups=entity_lookups,
                reference_urls=reference_urls,
                project_id=project_id,
                run_id=run_id,
                dal=dal,
            )
        elif format == "storyboard":
            from greenlight.cinepro.storyboard_engine import generate_storyboard
            package = await generate_storyboard(
                scenes=scenes,
                scene_graph=scene_graph,
                world_context=world_context_str,
                entity_tags=entity_tags_str,
                entity_lookups=entity_lookups,
                reference_urls=reference_urls,
                project_id=project_id,
                run_id=run_id,
                dal=dal,
            )
        else:
            raise ValueError(f"Unknown format: {format}")

        # 5. Save to staged_prompts table
        dal.save_staged_prompts(run_id, project_id, format, package)
        dal.add_production_log(run_id, "Saved staged prompts to database")

        # 6. Import into Storyboard v2 (new hierarchical structure)
        try:
            from greenlight.core.storyboard_integration import StoryboardIntegration
            integration = StoryboardIntegration(dal)
            sb_result = integration.import_cinepro_package(project_id, run_id, package, format)
            dal.add_production_log(
                run_id,
                f"Imported to Storyboard v2: {sb_result['scenes_created']} scenes, {sb_result['frames_created']} frames"
            )
        except Exception as sb_err:
            # Don't fail if v2 import fails - it's additive
            dal.add_production_log(run_id, f"Storyboard v2 import skipped: {sb_err}")

        # 7. Update production run
        dal.update_production_run(run_id, {
            "status": "staged",
            "cinepro_status": "complete",
            "progress": 1.0,
        })
        dal.add_production_log(run_id, "CineProAgent complete")

        logger.info(f"CineProAgent complete: project={project_id}, format={format}")
        return package

    except Exception as e:
        logger.exception(f"CineProAgent error: {e}")
        dal.add_production_log(run_id, f"ERROR: {e}")
        dal.complete_production_run(run_id, error=str(e))
        return {"error": str(e)}
