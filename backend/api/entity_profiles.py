"""Entity Profiles API endpoints."""
import re
from typing import List
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends

from core.supabase import get_supabase_client
from core.models import EntityProfile, EntityProfileCreate, EntityProfileUpdate
from core.auth import get_user_id

router = APIRouter()

# Valid entity prefixes for canonical tag format
VALID_PREFIXES = [
    "CHAR_", "LOC_", "PROP_", "POLITICAL_", "SPECIES_",
    "BIOME_", "CELESTIAL_", "TECH_", "STYLE_", "CULTURE_"
]


def validate_entity_id(entity_id: str) -> bool:
    """Validate entity_id follows canonical tag format [PREFIX_NAME]."""
    pattern = r"^\[(" + "|".join(VALID_PREFIXES) + r")[A-Z0-9_]+\]$"
    return bool(re.match(pattern, entity_id))


@router.post("", response_model=EntityProfile)
async def create_entity_profile(
    profile: EntityProfileCreate,
    user_id: str = Depends(get_user_id)
):
    """Create a new entity profile."""
    # Validate entity_id format
    if not validate_entity_id(profile.entity_id):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid entity_id format. Must be [PREFIX_NAME] where PREFIX is one of: {', '.join(VALID_PREFIXES)}"
        )

    supabase = get_supabase_client()
    data = profile.model_dump()
    data["story_id"] = str(data["story_id"])

    result = supabase.table("morpheus_entity_profiles").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create entity profile")
    return result.data[0]


@router.get("/by-story/{story_id}", response_model=List[EntityProfile])
async def list_entity_profiles(story_id: UUID, user_id: str = Depends(get_user_id)):
    """List entity profiles for a story."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).order("created_at").execute()
    return result.data


@router.get("/{profile_id}", response_model=EntityProfile)
async def get_entity_profile(profile_id: UUID, user_id: str = Depends(get_user_id)):
    """Get entity profile details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_entity_profiles").select("*").eq("id", str(profile_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Entity profile not found")
    return result.data[0]


@router.put("/{profile_id}", response_model=EntityProfile)
async def update_entity_profile(
    profile_id: UUID,
    profile: EntityProfileUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update an entity profile."""
    supabase = get_supabase_client()
    
    update_data = profile.model_dump(exclude_unset=True)
    update_data["updated_at"] = "now()"
    
    result = supabase.table("morpheus_entity_profiles").update(update_data).eq("id", str(profile_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Entity profile not found")
    return result.data[0]


@router.delete("/{profile_id}")
async def delete_entity_profile(profile_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete an entity profile."""
    supabase = get_supabase_client()
    supabase.table("morpheus_entity_profiles").delete().eq("id", str(profile_id)).execute()
    return {"message": "Entity profile deleted"}


@router.get("/{profile_id}/narrative-line")
async def get_narrative_line(profile_id: UUID, user_id: str = Depends(get_user_id)):
    """Get narrative line for an entity."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_entity_narrative_points").select("*").eq("entity_profile_id", str(profile_id)).order("story_position").execute()
    return {"profile_id": str(profile_id), "points": result.data}


@router.get("/{profile_id}/projected-arc")
async def get_projected_arc(profile_id: UUID, user_id: str = Depends(get_user_id)):
    """Get projected arc for an entity."""
    supabase = get_supabase_client()
    
    # Get profile with arc template
    profile = supabase.table("morpheus_entity_profiles").select("*").eq("id", str(profile_id)).execute()
    if not profile.data:
        raise HTTPException(status_code=404, detail="Entity profile not found")
    
    # Get existing points
    points = supabase.table("morpheus_entity_narrative_points").select("*").eq("entity_profile_id", str(profile_id)).order("story_position").execute()
    
    return {
        "profile": profile.data[0],
        "existing_points": points.data,
        "projected_arc": profile.data[0].get("arc_template", {})
    }

