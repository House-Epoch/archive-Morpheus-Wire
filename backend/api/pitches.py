"""Pitches API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends

from core.supabase import get_supabase_client
from core.models import Pitch, PitchCreate
from core.auth import get_user_id

router = APIRouter()


@router.post("", response_model=Pitch)
async def create_pitch(pitch: PitchCreate, user_id: str = Depends(get_user_id)):
    """Create a new pitch."""
    supabase = get_supabase_client()
    data = pitch.model_dump()
    data["user_id"] = user_id
    
    result = supabase.table("morpheus_pitches").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create pitch")
    return result.data[0]


@router.get("", response_model=List[Pitch])
async def list_pitches(user_id: str = Depends(get_user_id)):
    """List user's pitches."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_pitches").select("*").eq("user_id", user_id).order("created_at", desc=True).execute()
    return result.data


@router.get("/{pitch_id}", response_model=Pitch)
async def get_pitch(pitch_id: UUID, user_id: str = Depends(get_user_id)):
    """Get pitch details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_pitches").select("*").eq("id", str(pitch_id)).eq("user_id", user_id).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Pitch not found")
    return result.data[0]


@router.delete("/{pitch_id}")
async def delete_pitch(pitch_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a pitch."""
    supabase = get_supabase_client()
    
    existing = supabase.table("morpheus_pitches").select("id").eq("id", str(pitch_id)).eq("user_id", user_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Pitch not found")
    
    supabase.table("morpheus_pitches").delete().eq("id", str(pitch_id)).execute()
    return {"message": "Pitch deleted"}

