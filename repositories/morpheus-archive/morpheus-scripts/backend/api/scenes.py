"""Scenes API endpoints."""
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends

from core.supabase import get_supabase_client
from core.models import Scene, SceneCreate, SceneUpdate
from core.auth import get_user_id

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
async def write_scene(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """Write scene prose using LLM."""
    supabase = get_supabase_client()

    # Update status to writing
    result = supabase.table("morpheus_scenes").update({
        "status": "writing"
    }).eq("id", str(scene_id)).execute()

    if not result.data:
        raise HTTPException(status_code=404, detail="Scene not found")

    # TODO: Implement actual scene writing with LLM
    # For now, just return the scene with updated status
    return result.data[0]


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

