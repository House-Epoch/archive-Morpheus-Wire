"""Outline Cards API endpoints."""
from typing import List, Dict, Any
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.models import OutlineCard, OutlineCardCreate
from core.auth import get_user_id

router = APIRouter()


class CardModification(BaseModel):
    """Model for card modification request."""
    emotional_point: str = None
    entity_added: str = None
    entity_removed: str = None
    stakes_changed: float = None
    summary: str = None


@router.post("", response_model=OutlineCard)
async def create_outline_card(
    card: OutlineCardCreate,
    user_id: str = Depends(get_user_id)
):
    """Create a new outline card."""
    supabase = get_supabase_client()
    data = card.model_dump()
    data["story_id"] = str(data["story_id"])
    data["scene_id"] = str(data["scene_id"])
    
    result = supabase.table("morpheus_outline_cards").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create outline card")
    return result.data[0]


@router.get("/by-story/{story_id}", response_model=List[OutlineCard])
async def list_outline_cards(story_id: UUID, user_id: str = Depends(get_user_id)):
    """List outline cards for a story."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_outline_cards").select("*").eq("story_id", str(story_id)).order("story_position").execute()
    return result.data


@router.get("/{card_id}", response_model=OutlineCard)
async def get_outline_card(card_id: UUID, user_id: str = Depends(get_user_id)):
    """Get outline card details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_outline_cards").select("*").eq("id", str(card_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Outline card not found")
    return result.data[0]


@router.put("/{card_id}", response_model=OutlineCard)
async def update_outline_card(
    card_id: UUID,
    modification: CardModification,
    user_id: str = Depends(get_user_id)
):
    """Update an outline card."""
    supabase = get_supabase_client()
    
    # Get current card
    current = supabase.table("morpheus_outline_cards").select("*").eq("id", str(card_id)).execute()
    if not current.data:
        raise HTTPException(status_code=404, detail="Outline card not found")
    
    update_data = {"updated_at": "now()"}
    user_mods = current.data[0].get("user_modifications", {})
    
    if modification.summary:
        update_data["summary"] = modification.summary
        user_mods["summary_modified"] = True
    
    if modification.stakes_changed is not None:
        update_data["stakes_level"] = modification.stakes_changed
        user_mods["stakes_modified"] = True
    
    update_data["user_modifications"] = user_mods
    
    result = supabase.table("morpheus_outline_cards").update(update_data).eq("id", str(card_id)).execute()
    return result.data[0]


@router.post("/{card_id}/infer-changes")
async def infer_changes(
    card_id: UUID,
    modification: CardModification,
    user_id: str = Depends(get_user_id)
):
    """Infer downstream changes from a card modification."""
    supabase = get_supabase_client()
    
    # Get the card and its story
    card = supabase.table("morpheus_outline_cards").select("*").eq("id", str(card_id)).execute()
    if not card.data:
        raise HTTPException(status_code=404, detail="Outline card not found")
    
    story_id = card.data[0]["story_id"]
    story_position = card.data[0]["story_position"]
    
    # Get subsequent cards
    subsequent = supabase.table("morpheus_outline_cards").select("*").eq("story_id", story_id).gt("story_position", story_position).order("story_position").execute()
    
    # Calculate affected cards (simplified inference)
    affected = []
    for subsequent_card in subsequent.data[:3]:  # Limit to next 3 cards
        affected.append({
            "card_id": subsequent_card["id"],
            "title": subsequent_card["title"],
            "suggested_changes": ["Review emotional continuity", "Check entity presence"]
        })
    
    return {
        "source_card": str(card_id),
        "modification": modification.model_dump(exclude_unset=True),
        "affected_cards": affected,
        "requires_regeneration": len(affected) > 2
    }

