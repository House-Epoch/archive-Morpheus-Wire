"""Conflicts API endpoints."""
import logging
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id
from core.llm import resolve_conflict as llm_resolve_conflict

logger = logging.getLogger("morpheus.api.conflicts")
router = APIRouter()


class ConflictResolutionRequest(BaseModel):
    """Request model for conflict resolution."""
    conflict_type: str = "continuity"
    severity: str = "medium"
    description: str = ""
    details: Optional[str] = None


@router.get("/story/{story_id}")
async def get_conflicts(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Get all conflict flags for a story."""
    supabase = get_supabase_client()

    # Verify story ownership before returning conflict data; the service-key
    # Supabase client bypasses RLS so app-level checks are required.
    story_result = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")
    if story_result.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Get all acts for this story
    acts = supabase.table("morpheus_acts").select("id").eq("story_id", str(story_id)).execute()
    act_ids = [act["id"] for act in acts.data]

    if not act_ids:
        return {"story_id": str(story_id), "conflicts": []}

    # Get all scenes with conflict flags for these acts
    conflicts = []
    for act_id in act_ids:
        scenes = supabase.table("morpheus_scenes").select("id, scene_number, conflict_flags, act_id").eq("act_id", str(act_id)).execute()
        for scene in scenes.data:
            if scene.get("conflict_flags"):
                for i, flag in enumerate(scene["conflict_flags"]):
                    conflicts.append({
                        "conflict_id": f"{scene['id']}-{i}",
                        "scene_id": scene["id"],
                        "act_id": scene["act_id"],
                        "scene_number": scene["scene_number"],
                        **flag
                    })

    return {"story_id": str(story_id), "conflicts": conflicts}


@router.post("/story/{story_id}/scene/{scene_id}/resolve")
async def resolve_conflict(
    story_id: UUID,
    scene_id: UUID,
    conflict: ConflictResolutionRequest,
    user_id: str = Depends(get_user_id)
):
    """Auto-resolve a conflict using LLM."""
    import time
    start_time = time.time()

    logger.info("═" * 60)
    logger.info("[API] CONFLICT RESOLUTION REQUEST")
    logger.info(f"[API] Story ID: {story_id}")
    logger.info(f"[API] Scene ID: {scene_id}")
    logger.info(f"[API] Conflict type: {conflict.conflict_type}")

    supabase = get_supabase_client()

    # Get scene context
    scene_result = supabase.table("morpheus_scenes").select("*").eq("id", str(scene_id)).execute()
    if not scene_result.data:
        raise HTTPException(status_code=404, detail="Scene not found")

    scene = scene_result.data[0]

    # Ensure the scene actually belongs to an act of the specified story.
    act_result = supabase.table("morpheus_acts").select("story_id").eq("id", scene.get("act_id")).execute()
    if not act_result.data or str(act_result.data[0].get("story_id")) != str(story_id):
        raise HTTPException(status_code=404, detail="Scene not found for this story")

    # Get story for length tier
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before performing expensive LLM operation
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    length_tier = story.get("length_tier", "medium_production")

    # Get entities
    entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).execute()
    entities = entities_result.data or []

    try:
        # Call LLM for resolution
        resolution = await llm_resolve_conflict(
            conflict_data={
                "type": conflict.conflict_type,
                "severity": conflict.severity,
                "description": conflict.description,
                "details": conflict.details or conflict.description
            },
            scene_context={
                "scene_number": scene.get("scene_number"),
                "purpose": scene.get("purpose"),
                "location_tag": scene.get("location_tag")
            },
            entities=entities,
            length_tier=length_tier
        )

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Conflict resolved in {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return {
            "message": "Conflict resolved",
            "story_id": str(story_id),
            "scene_id": str(scene_id),
            "resolution": resolution
        }

    except Exception as e:
        logger.error(f"[API] ✗ Failed to resolve conflict: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to resolve conflict: {str(e)}")


@router.post("/story/{story_id}/conflict/{conflict_id}/dismiss")
async def dismiss_conflict(
    story_id: UUID,
    conflict_id: str,
    user_id: str = Depends(get_user_id)
):
    """Dismiss a conflict flag."""
    supabase = get_supabase_client()

    # Parse conflict_id (format: scene_id-index)
    parts = conflict_id.rsplit("-", 1)
    if len(parts) != 2:
        raise HTTPException(status_code=400, detail="Invalid conflict ID format")

    try:
        scene_id, conflict_index = parts[0], int(parts[1])
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid conflict ID format: index must be an integer"
        )

    # Verify story ownership before modifying its conflict flags.
    story_result = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")
    if story_result.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Get the scene and ensure it belongs to an act of this story.
    scene_result = supabase.table("morpheus_scenes").select("conflict_flags, act_id").eq("id", scene_id).execute()
    if not scene_result.data:
        raise HTTPException(status_code=404, detail="Scene not found")

    scene = scene_result.data[0]
    act_result = supabase.table("morpheus_acts").select("story_id").eq("id", scene.get("act_id")).execute()
    if not act_result.data or str(act_result.data[0].get("story_id")) != str(story_id):
        raise HTTPException(status_code=404, detail="Scene not found for this story")

    conflict_flags = scene.get("conflict_flags", []) or []

    if not (0 <= conflict_index < len(conflict_flags)):
        raise HTTPException(status_code=404, detail="Conflict not found at the specified index")

    conflict_flags.pop(conflict_index)

    # Update the scene
    supabase.table("morpheus_scenes").update({
        "conflict_flags": conflict_flags,
        "status": "pending" if not conflict_flags else "flagged"
    }).eq("id", scene_id).execute()

    logger.info(f"[API] Conflict dismissed: {conflict_id}")

    return {
        "message": "Conflict dismissed",
        "story_id": str(story_id),
        "conflict_id": conflict_id
    }

