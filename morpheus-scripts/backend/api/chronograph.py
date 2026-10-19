"""Chronograph API endpoints - Visual Story Editor."""
from typing import Dict, Any
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id

router = APIRouter()


class ModificationPreview(BaseModel):
    """Model for modification preview request."""
    card_id: str
    modification_type: str
    new_value: Any


@router.get("/story/{story_id}/data")
async def get_chronograph_data(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Get full chronograph data for a story."""
    supabase = get_supabase_client()
    
    # Fetch all required data in parallel-like manner
    entity_profiles = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).execute()
    relationship_lines = supabase.table("morpheus_relationship_lines").select("*").eq("story_id", str(story_id)).execute()
    outline_cards = supabase.table("morpheus_outline_cards").select("*").eq("story_id", str(story_id)).order("story_position").execute()
    verbose_events = supabase.table("morpheus_verbose_events").select("*").eq("story_id", str(story_id)).execute()
    
    # Build entity lanes
    entity_lanes = []
    for profile in entity_profiles.data:
        points = supabase.table("morpheus_entity_narrative_points").select("*").eq("entity_profile_id", profile["id"]).order("story_position").execute()
        entity_lanes.append({
            "entity": profile,
            "points": points.data
        })
    
    # Build relationship lanes
    relationship_lanes = []
    for rel in relationship_lines.data:
        points = supabase.table("morpheus_relationship_points").select("*").eq("relationship_line_id", rel["id"]).order("story_position").execute()
        relationship_lanes.append({
            "relationship": rel,
            "points": points.data
        })
    
    return {
        "story_id": str(story_id),
        "entity_lanes": entity_lanes,
        "relationship_lanes": relationship_lanes,
        "outline_cards": outline_cards.data,
        "verbose_events": verbose_events.data
    }


@router.get("/story/{story_id}/entity/{entity_id}")
async def get_entity_focus_view(
    story_id: UUID,
    entity_id: str,
    user_id: str = Depends(get_user_id)
):
    """Get entity focus view for chronograph."""
    supabase = get_supabase_client()
    
    # Get entity profile
    profile = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).eq("entity_id", entity_id).execute()
    if not profile.data:
        raise HTTPException(status_code=404, detail="Entity not found")
    
    profile_id = profile.data[0]["id"]
    
    # Get narrative points
    points = supabase.table("morpheus_entity_narrative_points").select("*").eq("entity_profile_id", profile_id).order("story_position").execute()
    
    # Get verbose events for this entity
    events = supabase.table("morpheus_verbose_events").select("*").eq("story_id", str(story_id)).eq("primary_entity", entity_id).order("created_at").execute()
    
    # Get relationships involving this entity
    relationships_a = supabase.table("morpheus_relationship_lines").select("*").eq("story_id", str(story_id)).eq("entity_a_id", entity_id).execute()
    relationships_b = supabase.table("morpheus_relationship_lines").select("*").eq("story_id", str(story_id)).eq("entity_b_id", entity_id).execute()

    # Combine and deduplicate relationships
    all_relationships = {r["id"]: r for r in relationships_a.data + relationships_b.data}
    relationships_data = list(all_relationships.values())
    
    return {
        "entity": profile.data[0],
        "narrative_points": points.data,
        "verbose_events": events.data,
        "relationships": relationships_data
    }


@router.post("/story/{story_id}/preview-modification")
async def preview_modification(
    story_id: UUID,
    preview: ModificationPreview,
    user_id: str = Depends(get_user_id)
):
    """Preview the effects of a modification before applying."""
    supabase = get_supabase_client()
    
    # Get the card being modified
    card = supabase.table("morpheus_outline_cards").select("*").eq("id", preview.card_id).execute()
    if not card.data:
        raise HTTPException(status_code=404, detail="Card not found")
    
    # Get subsequent cards for ripple effect preview
    story_position = card.data[0]["story_position"]
    subsequent = supabase.table("morpheus_outline_cards").select("*").eq("story_id", str(story_id)).gt("story_position", story_position).order("story_position").limit(5).execute()
    
    # Calculate preview effects
    effects = []
    for subsequent_card in subsequent.data:
        effects.append({
            "card_id": subsequent_card["id"],
            "card_title": subsequent_card["title"],
            "effect_type": "potential_update",
            "description": f"May need adjustment based on {preview.modification_type} change"
        })
    
    return {
        "original_card": card.data[0],
        "modification": preview.model_dump(),
        "ripple_effects": effects,
        "confidence": 0.7
    }


@router.post("/story/{story_id}/export")
async def export_chronograph(
    story_id: UUID,
    format: str = "json",
    user_id: str = Depends(get_user_id)
):
    """Export chronograph data."""
    data = await get_chronograph_data(story_id, user_id)
    
    if format == "json":
        return data
    else:
        return {"message": f"Export format '{format}' not yet implemented", "data": data}

