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
async def generate_verbose_events_endpoint(
    story_id: str,
    scene_id: Optional[str] = None,
    user_id: str = Depends(get_user_id)
):
    """Generate verbose events for a story or scene using LLM."""
    import time
    import logging
    from core.llm import generate_verbose_events
    from core.colors import valence_arousal_to_hex

    logger = logging.getLogger("morpheus.api.verbose_events")
    start_time = time.time()

    logger.info("═" * 60)
    logger.info("[API] VERBOSE EVENT GENERATION REQUEST")
    logger.info(f"[API] Story ID: {story_id}")
    logger.info(f"[API] Scene ID: {scene_id or 'all scenes'}")

    supabase = get_supabase_client()

    # Get story for length tier
    story_result = supabase.table("morpheus_stories").select("*").eq("id", story_id).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before performing expensive LLM operations
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    length_tier = story.get("length_tier", "medium_production")

    # Get entities
    entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", story_id).execute()
    entities = entities_result.data or []

    # Get existing events for this story/scene
    if scene_id:
        existing_result = supabase.table("morpheus_verbose_events").select("*").eq("scene_id", scene_id).execute()
    else:
        existing_result = supabase.table("morpheus_verbose_events").select("*").eq("story_id", story_id).execute()
    existing_events = existing_result.data or []

    # Collect the story's act IDs so any user-supplied scene_id can be checked
    # to belong to an act of this story (service key bypasses RLS). Keep the
    # full set for authorization, and a current-only set for enumeration so we
    # don't regenerate events for superseded act versions.
    acts_result = supabase.table("morpheus_acts").select("id, is_current").eq("story_id", story_id).execute()
    story_act_ids = {act["id"] for act in (acts_result.data or [])}
    current_story_act_ids = {
        act["id"] for act in (acts_result.data or []) if act.get("is_current")
    }

    # Get scenes to process
    if scene_id:
        scene_result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
        if not scene_result.data or scene_result.data[0].get("act_id") not in story_act_ids:
            raise HTTPException(status_code=404, detail="Scene not found for this story")
        scenes = scene_result.data
    else:
        # Enumerate scenes under the story's current act versions only.
        scenes = []
        for current_act_id in current_story_act_ids:
            result = supabase.table("morpheus_scenes").select("*").eq("act_id", str(current_act_id)).execute()
            scenes.extend(result.data or [])

    if not scenes:
        return {"message": "No scenes found", "story_id": story_id, "events_created": 0}

    try:
        all_created_events = []

        for scene in scenes:
            scene_data = {
                "scene_number": scene.get("scene_number", 1),
                "location_tag": scene.get("location_tag", "Unknown"),
                "purpose": scene.get("purpose", ""),
                "summary": scene.get("prose", "")[:500] if scene.get("prose") else ""
            }

            # Generate events for this scene
            events = await generate_verbose_events(
                scene_data=scene_data,
                entities=entities,
                existing_events=[e for e in existing_events if e.get("scene_id") == scene["id"]],
                length_tier=length_tier
            )

            # Insert generated events
            for event in events:
                # Calculate color from valence/arousal
                valence = event.get("emotional_valence", 0.0)
                arousal = event.get("emotional_arousal", 0.5)
                display_color = valence_arousal_to_hex(valence, arousal)

                event_record = {
                    "story_id": story_id,
                    "scene_id": scene["id"],
                    "primary_entity": event.get("primary_entity", ""),
                    "secondary_entities": event.get("secondary_entities", []),
                    "headline": event.get("headline", "Event"),
                    "summary": event.get("summary", ""),
                    "beat_type": event.get("beat_type", "rising"),
                    "emotional_point_id": f"generated_{scene['id']}_{len(all_created_events)}",
                    "color_vector_valence": valence,
                    "color_vector_arousal": arousal,
                    "display_color": display_color,
                    "arc_significance": event.get("arc_significance", 0.5),
                    "relationship_impacts": event.get("relationship_impacts", [])
                }

                result = supabase.table("morpheus_verbose_events").insert(event_record).execute()
                if result.data:
                    all_created_events.append(result.data[0])

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Generated {len(all_created_events)} verbose events in {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return {
            "message": "Verbose events generated",
            "story_id": story_id,
            "scene_id": scene_id,
            "events_created": len(all_created_events),
            "events": all_created_events
        }

    except Exception as e:
        logger.error(f"[API] ✗ Failed to generate verbose events: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate verbose events: {str(e)}")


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

