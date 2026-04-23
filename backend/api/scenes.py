"""Scenes API endpoints."""
import logging
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends

from core.supabase import get_supabase_client
from core.models import Scene, SceneCreate, SceneUpdate
from core.auth import get_user_id
from core.llm import write_scene
from core.context_engine import ContextEngine

logger = logging.getLogger("morpheus.api.scenes")
router = APIRouter()


@router.post("", response_model=Scene)
async def create_scene(scene: SceneCreate, user_id: str = Depends(get_user_id)):
    """Create a new scene."""
    supabase = get_supabase_client()
    data = scene.model_dump()
    data["act_id"] = str(data["act_id"])

    result = supabase.table("morpheus_scenes").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create scene")
    return result.data[0]


@router.get("/by-act/{act_id}", response_model=List[Scene])
async def list_scenes_by_act(act_id: UUID, user_id: str = Depends(get_user_id)):
    """List scenes for an act."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_scenes").select("*").eq("act_id", str(act_id)).order("scene_number").execute()
    return result.data


@router.get("/{scene_id}", response_model=Scene)
async def get_scene(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """Get scene details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_scenes").select("*").eq("id", str(scene_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Scene not found")
    return result.data[0]


@router.put("/{scene_id}", response_model=Scene)
async def update_scene(
    scene_id: UUID,
    scene: SceneUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a scene."""
    supabase = get_supabase_client()
    
    update_data = scene.model_dump(exclude_unset=True)
    if "prose" in update_data and update_data["prose"]:
        update_data["word_count"] = len(update_data["prose"].split())
    
    result = supabase.table("morpheus_scenes").update(update_data).eq("id", str(scene_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Scene not found")
    return result.data[0]


@router.post("/{scene_id}/write", response_model=Scene)
async def write_scene_prose(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """Write scene prose using LLM."""
    import time
    start_time = time.time()

    logger.info("═" * 60)
    logger.info("[API] SCENE WRITE REQUEST RECEIVED")
    logger.info(f"[API] Scene ID: {scene_id}")

    supabase = get_supabase_client()

    # Get the scene
    scene_result = supabase.table("morpheus_scenes").select("*").eq("id", str(scene_id)).execute()
    if not scene_result.data:
        raise HTTPException(status_code=404, detail="Scene not found")

    scene = scene_result.data[0]
    act_id = scene["act_id"]

    # Get the act and story for context
    act_result = supabase.table("morpheus_acts").select("*").eq("id", str(act_id)).execute()
    if not act_result.data:
        raise HTTPException(status_code=404, detail="Act not found")

    act = act_result.data[0]
    story_id = act["story_id"]

    # Get story for length tier
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before performing expensive LLM operation
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    length_tier = story.get("length_tier", "medium_production")

    logger.info(f"[API] Story: {story.get('title', 'Unknown')}")
    logger.info(f"[API] Length tier: {length_tier}")

    # Update status to writing
    supabase.table("morpheus_scenes").update({"status": "writing"}).eq("id", str(scene_id)).execute()

    try:
        # Get entities for context
        entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).execute()
        entities = entities_result.data or []

        # Get relationships for context
        relationships_result = supabase.table("morpheus_relationship_lines").select("*").eq("story_id", str(story_id)).execute()
        relationships = relationships_result.data or []

        # Build context using context engine
        context_engine = ContextEngine(story_id=str(story_id), length_tier=length_tier)
        cva = context_engine.build_cva(
            entities=entities,
            relationships=relationships,
            location=scene.get("location_tag", ""),
            time_of_day=scene.get("time_of_day", ""),
            pov_character=scene.get("pov_character", ""),
            target_emotional_point=scene.get("target_emotional_point"),
            target_stakes=scene.get("target_stakes", 0.5)
        )
        context = context_engine.to_prompt_context(cva)

        # Get previous scene prose for continuity
        previous_prose = None
        if scene.get("scene_number", 1) > 1:
            prev_scenes = supabase.table("morpheus_scenes").select("prose").eq("act_id", str(act_id)).eq("scene_number", scene["scene_number"] - 1).execute()
            if prev_scenes.data and prev_scenes.data[0].get("prose"):
                previous_prose = prev_scenes.data[0]["prose"]

        # Build scene data from act content if available
        act_content = act.get("content", {})
        act_scenes = act_content.get("scenes", [])
        scene_info = next((s for s in act_scenes if s.get("scene_number") == scene["scene_number"]), {})

        scene_data = {
            "scene_number": scene.get("scene_number", 1),
            "title": scene_info.get("title", f"Scene {scene.get('scene_number', 1)}"),
            "location_tag": scene.get("location_tag") or scene_info.get("location", "Unknown"),
            "time_of_day": scene.get("time_of_day", "Day"),
            "pov_character": scene.get("pov_character") or scene_info.get("pov", ""),
            "characters": scene.get("characters") or scene_info.get("characters", []),
            "purpose": scene.get("purpose") or scene_info.get("purpose", ""),
            "beats": scene.get("beats") or scene_info.get("beats", ["Opening", "Development", "Resolution"]),
            "target_emotional_point": scene.get("target_emotional_point", "Tension"),
            "target_stakes": scene.get("target_stakes", 0.5),
        }

        logger.info(f"[API] Calling LLM for scene writing...")

        # Generate prose
        prose = await write_scene(
            scene_data=scene_data,
            context=context,
            previous_prose=previous_prose,
            length_tier=length_tier
        )

        word_count = len(prose.split())

        # Update scene with prose
        update_result = supabase.table("morpheus_scenes").update({
            "prose": prose,
            "word_count": word_count,
            "status": "review",
            "context_vectors": {
                "entities": len(cva.entities),
                "relationships": len(cva.relationships),
                "build_time_ms": cva.build_time_ms
            }
        }).eq("id", str(scene_id)).execute()

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Scene written: {word_count} words")
        logger.info(f"[API] Total request time: {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return update_result.data[0]

    except Exception as e:
        elapsed_ms = (time.time() - start_time) * 1000
        logger.error(f"[API] ✗ Failed to write scene after {elapsed_ms:.0f}ms")
        logger.error(f"[API] Error: {e}")
        # Revert status on failure
        supabase.table("morpheus_scenes").update({"status": "pending"}).eq("id", str(scene_id)).execute()
        raise HTTPException(status_code=500, detail=f"Failed to write scene: {str(e)}")


@router.post("/{scene_id}/accept")
async def accept_scene(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """Accept scene prose."""
    supabase = get_supabase_client()

    result = supabase.table("morpheus_scenes").update({
        "status": "complete",
        "auto_accepted": False
    }).eq("id", str(scene_id)).execute()

    if not result.data:
        raise HTTPException(status_code=404, detail="Scene not found")
    return result.data[0]


@router.delete("/{scene_id}")
async def delete_scene(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a scene."""
    supabase = get_supabase_client()
    supabase.table("morpheus_scenes").delete().eq("id", str(scene_id)).execute()
    return {"message": "Scene deleted"}

