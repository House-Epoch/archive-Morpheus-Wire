"""Conflicts API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends

from core.supabase import get_supabase_client
from core.auth import get_user_id

router = APIRouter()


@router.get("/story/{story_id}")
async def get_conflicts(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Get all conflict flags for a story."""
    supabase = get_supabase_client()
    
    # Get all scenes with conflict flags
    scenes = supabase.table("morpheus_scenes").select("id, scene_number, conflict_flags").eq("status", "flagged").execute()
    
    # Filter scenes belonging to this story's acts
    acts = supabase.table("morpheus_acts").select("id").eq("story_id", str(story_id)).execute()
    act_ids = [act["id"] for act in acts.data]
    
    conflicts = []
    for scene in scenes.data:
        if scene.get("conflict_flags"):
            for flag in scene["conflict_flags"]:
                conflicts.append({
                    "scene_id": scene["id"],
                    "scene_number": scene["scene_number"],
                    **flag
                })
    
    return {"story_id": str(story_id), "conflicts": conflicts}


@router.post("/story/{story_id}/conflict/{conflict_id}/resolve")
async def resolve_conflict(
    story_id: UUID,
    conflict_id: str,
    user_id: str = Depends(get_user_id)
):
    """Auto-resolve a conflict."""
    # TODO: Implement conflict resolution with LLM
    return {
        "message": "Conflict resolution started",
        "story_id": str(story_id),
        "conflict_id": conflict_id
    }


@router.post("/story/{story_id}/conflict/{conflict_id}/dismiss")
async def dismiss_conflict(
    story_id: UUID,
    conflict_id: str,
    user_id: str = Depends(get_user_id)
):
    """Dismiss a conflict flag."""
    # TODO: Implement conflict dismissal
    return {
        "message": "Conflict dismissed",
        "story_id": str(story_id),
        "conflict_id": conflict_id
    }

