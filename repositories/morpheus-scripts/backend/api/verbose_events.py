"""Verbose Events API endpoints."""
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id

router = APIRouter()


class VerboseEventCreate(BaseModel):
    """Model for creating a verbose event."""
    story_id: str
    scene_id: str
    primary_entity: str
    secondary_entities: Optional[List[str]] = []
    headline: str
    summary: str
    beat_type: str
    emotional_point_id: str
    color_vector_valence: float
    color_vector_arousal: float
    display_color: str
    arc_significance: float
    relationship_impacts: Optional[List[dict]] = []
    preconditions: Optional[List[str]] = []
    consequences: Optional[List[str]] = []


class VerboseEventUpdate(BaseModel):
    """Model for updating a verbose event."""
    headline: Optional[str] = None
    summary: Optional[str] = None
    is_locked: Optional[bool] = None
    user_notes: Optional[str] = None


@router.get("/by-story/{story_id}")
async def list_verbose_events(story_id: UUID, user_id: str = Depends(get_user_id)):
    """List verbose events for a story."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_verbose_events").select("*").eq("story_id", str(story_id)).order("created_at").execute()
    return result.data


@router.get("/by-scene/{scene_id}")
async def list_verbose_events_by_scene(scene_id: UUID, user_id: str = Depends(get_user_id)):
    """List verbose events for a scene."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_verbose_events").select("*").eq("scene_id", str(scene_id)).order("created_at").execute()
    return result.data


@router.get("/{event_id}")
async def get_verbose_event(event_id: UUID, user_id: str = Depends(get_user_id)):
    """Get verbose event details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_verbose_events").select("*").eq("id", str(event_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Verbose event not found")
    return result.data[0]


@router.post("")
async def create_verbose_event(event: VerboseEventCreate, user_id: str = Depends(get_user_id)):
    """Create a new verbose event."""
    supabase = get_supabase_client()
    data = event.model_dump()
    
    result = supabase.table("morpheus_verbose_events").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create verbose event")
    return result.data[0]


@router.put("/{event_id}")
async def update_verbose_event(
    event_id: UUID,
    event: VerboseEventUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a verbose event."""
    supabase = get_supabase_client()
    
    update_data = event.model_dump(exclude_unset=True)
    update_data["updated_at"] = "now()"
    
    result = supabase.table("morpheus_verbose_events").update(update_data).eq("id", str(event_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Verbose event not found")
    return result.data[0]


@router.post("/generate")
async def generate_verbose_events(
    story_id: str,
    scene_id: Optional[str] = None,
    user_id: str = Depends(get_user_id)
):
    """Generate verbose events for a story or scene."""
    # TODO: Implement with LLM
    return {
        "message": "Verbose event generation started",
        "story_id": story_id,
        "scene_id": scene_id
    }


@router.delete("/{event_id}")
async def delete_verbose_event(event_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a verbose event."""
    supabase = get_supabase_client()
    supabase.table("morpheus_verbose_events").delete().eq("id", str(event_id)).execute()
    return {"message": "Verbose event deleted"}


@router.post("/{event_id}/lock")
async def lock_verbose_event(event_id: UUID, user_id: str = Depends(get_user_id)):
    """Lock a verbose event to prevent changes."""
    supabase = get_supabase_client()
    
    result = supabase.table("morpheus_verbose_events").update({"is_locked": True}).eq("id", str(event_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Verbose event not found")
    return result.data[0]


@router.post("/{event_id}/unlock")
async def unlock_verbose_event(event_id: UUID, user_id: str = Depends(get_user_id)):
    """Unlock a verbose event."""
    supabase = get_supabase_client()
    
    result = supabase.table("morpheus_verbose_events").update({"is_locked": False}).eq("id", str(event_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Verbose event not found")
    return result.data[0]

