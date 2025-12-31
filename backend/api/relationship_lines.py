"""Relationship Lines API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.models import RelationshipLine, RelationshipLineCreate
from core.auth import get_user_id

router = APIRouter()


@router.post("", response_model=RelationshipLine)
async def create_relationship_line(
    relationship: RelationshipLineCreate,
    user_id: str = Depends(get_user_id)
):
    """Create a new relationship line."""
    supabase = get_supabase_client()
    data = relationship.model_dump()
    data["story_id"] = str(data["story_id"])
    
    result = supabase.table("morpheus_relationship_lines").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create relationship line")
    return result.data[0]


@router.get("/by-story/{story_id}", response_model=List[RelationshipLine])
async def list_relationship_lines(story_id: UUID, user_id: str = Depends(get_user_id)):
    """List relationship lines for a story."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_relationship_lines").select("*").eq("story_id", str(story_id)).order("created_at").execute()
    return result.data


@router.get("/{rel_id}", response_model=RelationshipLine)
async def get_relationship_line(rel_id: UUID, user_id: str = Depends(get_user_id)):
    """Get relationship line details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_relationship_lines").select("*").eq("id", str(rel_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Relationship line not found")
    return result.data[0]


class RelationshipLineUpdate(BaseModel):
    """Model for updating a relationship line."""
    current_valence: float | None = None
    current_intensity: float | None = None
    current_power_balance: float | None = None


@router.put("/{rel_id}", response_model=RelationshipLine)
async def update_relationship_line(
    rel_id: UUID,
    update: RelationshipLineUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a relationship line."""
    supabase = get_supabase_client()

    update_data = {"updated_at": "now()"}
    if update.current_valence is not None:
        update_data["current_valence"] = update.current_valence
    if update.current_intensity is not None:
        update_data["current_intensity"] = update.current_intensity
    if update.current_power_balance is not None:
        update_data["current_power_balance"] = update.current_power_balance

    result = supabase.table("morpheus_relationship_lines").update(update_data).eq("id", str(rel_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Relationship line not found")
    return result.data[0]


@router.get("/{rel_id}/points")
async def get_relationship_points(rel_id: UUID, user_id: str = Depends(get_user_id)):
    """Get relationship points over time."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_relationship_points").select("*").eq("relationship_line_id", str(rel_id)).order("story_position").execute()
    return {"relationship_id": str(rel_id), "points": result.data}


@router.delete("/{rel_id}")
async def delete_relationship_line(rel_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a relationship line."""
    supabase = get_supabase_client()
    supabase.table("morpheus_relationship_lines").delete().eq("id", str(rel_id)).execute()
    return {"message": "Relationship line deleted"}

