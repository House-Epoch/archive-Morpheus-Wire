"""Stories API endpoints."""
import logging
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.models import Story, StoryCreate, StoryUpdate
from core.auth import get_user_id
from core.llm import generate_story_outline

logger = logging.getLogger("morpheus.api.stories")
router = APIRouter()


@router.post("", response_model=Story)
async def create_story(story: StoryCreate, user_id: str = Depends(get_user_id)):
    """Create a new story."""
    supabase = get_supabase_client()
    data = story.model_dump()
    data["user_id"] = user_id
    
    result = supabase.table("morpheus_stories").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create story")
    return result.data[0]


@router.get("", response_model=List[Story])
async def list_stories(
    status: Optional[str] = None,
    user_id: str = Depends(get_user_id)
):
    """List user's stories."""
    supabase = get_supabase_client()
    query = supabase.table("morpheus_stories").select("*").eq("user_id", user_id)
    
    if status:
        query = query.eq("status", status)
    
    result = query.order("created_at", desc=True).execute()
    return result.data


@router.get("/{story_id}", response_model=Story)
async def get_story(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Get story details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).eq("user_id", user_id).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Story not found")
    return result.data[0]


@router.put("/{story_id}", response_model=Story)
async def update_story(
    story_id: UUID,
    story: StoryUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a story."""
    supabase = get_supabase_client()
    
    # Verify ownership
    existing = supabase.table("morpheus_stories").select("id").eq("id", str(story_id)).eq("user_id", user_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Story not found")
    
    update_data = story.model_dump(exclude_unset=True)
    update_data["updated_at"] = "now()"
    
    result = supabase.table("morpheus_stories").update(update_data).eq("id", str(story_id)).execute()
    return result.data[0]


@router.delete("/{story_id}")
async def delete_story(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a story."""
    supabase = get_supabase_client()
    
    # Verify ownership
    existing = supabase.table("morpheus_stories").select("id").eq("id", str(story_id)).eq("user_id", user_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Story not found")
    
    supabase.table("morpheus_stories").delete().eq("id", str(story_id)).execute()
    return {"message": "Story deleted"}


@router.post("/{story_id}/generate-outline")
async def generate_outline(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Generate outline for a story using LLM."""
    import time
    start_time = time.time()

    logger.info("═" * 60)
    logger.info("[API] GENERATE OUTLINE REQUEST RECEIVED")
    logger.info(f"[API] Story ID: {story_id}")
    logger.info(f"[API] User ID: {user_id}")

    supabase = get_supabase_client()

    # Get the story
    logger.debug("[API] Fetching story from database...")
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).eq("user_id", user_id).execute()
    if not story_result.data:
        logger.error(f"[API] ✗ Story not found: {story_id}")
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]
    logger.info(f"[API] Story found: {story['title']}")
    logger.debug(f"[API] Genre: {story.get('genre', 'Not set')}")
    logger.debug(f"[API] Length tier: {story.get('length_tier', 'Not set')}")
    logger.debug(f"[API] Prompt: {story.get('prompt', 'Not set')[:100]}...")

    # Update story status to outlining
    logger.debug("[API] Updating story status to 'outlining'...")
    supabase.table("morpheus_stories").update({"status": "outlining"}).eq("id", str(story_id)).execute()

    try:
        # Generate outline using LLM
        logger.info("[API] Calling LLM for outline generation...")
        acts_data = await generate_story_outline(
            title=story["title"],
            prompt=story.get("prompt") or story["title"],
            genre=story.get("genre"),
            length_tier=story.get("length_tier"),
            world_config=story.get("world_config"),
        )

        logger.info(f"[API] LLM returned {len(acts_data)} acts")

        # Delete existing acts for this story (if regenerating)
        logger.debug("[API] Deleting existing acts (if any)...")
        supabase.table("morpheus_acts").delete().eq("story_id", str(story_id)).execute()

        # Insert new acts
        logger.debug("[API] Inserting new acts into database...")
        created_acts = []
        for act_data in acts_data:
            act_record = {
                "story_id": str(story_id),
                "act_number": act_data.get("act_number", 1),
                "version": 1,
                "content": {
                    "title": act_data.get("title", f"Act {act_data.get('act_number', 1)}"),
                    "summary": act_data.get("summary", ""),
                    "scenes": act_data.get("scenes", []),
                    "tensions": act_data.get("tensions", []),
                    "emotional_arc": act_data.get("emotional_arc", ""),
                    "four_questions": act_data.get("four_questions", {}),
                },
                "status": "pending",
                "is_current": True,
            }
            result = supabase.table("morpheus_acts").insert(act_record).execute()
            if result.data:
                created_acts.append(result.data[0])
                logger.debug(f"[API] Created act {act_data.get('act_number')}: {act_data.get('title')}")

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Created {len(created_acts)} acts for story {story_id}")
        logger.info(f"[API] Total request time: {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return {
            "message": "Outline generated successfully",
            "story_id": str(story_id),
            "acts_created": len(created_acts),
            "acts": created_acts,
        }

    except Exception as e:
        elapsed_ms = (time.time() - start_time) * 1000
        logger.error(f"[API] ✗ Failed to generate outline after {elapsed_ms:.0f}ms")
        logger.error(f"[API] Error: {e}")
        # Revert status on failure
        supabase.table("morpheus_stories").update({"status": "draft"}).eq("id", str(story_id)).execute()
        raise HTTPException(status_code=500, detail=f"Failed to generate outline: {str(e)}")


@router.post("/{story_id}/acts/{act_number}/approve")
async def approve_act(
    story_id: UUID,
    act_number: int,
    user_id: str = Depends(get_user_id)
):
    """Approve an act."""
    supabase = get_supabase_client()
    
    result = supabase.table("morpheus_acts").update({"status": "approved"}).eq("story_id", str(story_id)).eq("act_number", act_number).eq("is_current", True).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Act not found")
    return result.data[0]


class ActSpinRequest(BaseModel):
    """Request model for act respin."""
    user_guidance: Optional[str] = None


@router.post("/{story_id}/acts/{act_number}/spin")
async def spin_act(
    story_id: UUID,
    act_number: int,
    request: Optional[ActSpinRequest] = None,
    user_id: str = Depends(get_user_id)
):
    """Respin act options using LLM."""
    import time
    from core.llm import respin_act

    start_time = time.time()

    logger.info("═" * 60)
    logger.info("[API] ACT RESPIN REQUEST")
    logger.info(f"[API] Story ID: {story_id}")
    logger.info(f"[API] Act number: {act_number}")

    supabase = get_supabase_client()

    # Get the story
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).eq("user_id", user_id).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]
    length_tier = story.get("length_tier", "medium_production")

    # Get current act
    act_result = supabase.table("morpheus_acts").select("*").eq("story_id", str(story_id)).eq("act_number", act_number).eq("is_current", True).execute()
    if not act_result.data:
        raise HTTPException(status_code=404, detail="Act not found")

    current_act = act_result.data[0]
    current_version = current_act.get("version", 1)

    try:
        # Generate new act version
        new_act_data = await respin_act(
            act_data={
                "act_number": act_number,
                "title": current_act.get("content", {}).get("title", f"Act {act_number}"),
                "summary": current_act.get("content", {}).get("summary", "")
            },
            story_context={
                "title": story.get("title", "Untitled"),
                "genre": story.get("genre", "General Fiction"),
                "prompt": story.get("prompt", "")
            },
            user_guidance=request.user_guidance if request else None,
            length_tier=length_tier
        )

        # Create new act version first to ensure we never leave story without a current act
        new_act_record = {
            "story_id": str(story_id),
            "act_number": act_number,
            "version": current_version + 1,
            "content": {
                "title": new_act_data.get("title", f"Act {act_number}"),
                "summary": new_act_data.get("summary", ""),
                "scenes": new_act_data.get("scenes", []),
                "tensions": new_act_data.get("tensions", []),
                "emotional_arc": new_act_data.get("emotional_arc", ""),
                "four_questions": new_act_data.get("four_questions", {}),
                "differentiation": new_act_data.get("differentiation", "")
            },
            "status": "pending",
            "is_current": True
        }

        result = supabase.table("morpheus_acts").insert(new_act_record).execute()

        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create new act version")

        new_act_id = result.data[0].get("id")

        # Only after successful insert, mark old act as not current. If this
        # update fails, delete the just-inserted new act so we don't leave
        # two is_current=True rows for the same (story_id, act_number).
        try:
            supabase.table("morpheus_acts").update({"is_current": False}).eq("id", current_act["id"]).execute()
        except Exception as mark_err:
            logger.error(
                f"[API] Failed to demote previous current act {current_act['id']}: {mark_err}"
            )
            if new_act_id:
                try:
                    supabase.table("morpheus_acts").delete().eq("id", new_act_id).execute()
                except Exception as cleanup_err:
                    logger.error(
                        f"[API] CRITICAL: failed to clean up new act {new_act_id} "
                        f"after demote failure: {cleanup_err}"
                    )
            raise HTTPException(
                status_code=500,
                detail="Failed to finalize act respin; rolled back new act version",
            ) from mark_err

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Act respun in {elapsed_ms:.0f}ms")
        logger.info(f"[API] New version: {current_version + 1}")
        logger.info("═" * 60)

        return {
            "message": "Act respin complete",
            "story_id": str(story_id),
            "act_number": act_number,
            "new_version": current_version + 1,
            "act": result.data[0] if result.data else None
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[API] ✗ Failed to respin act: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to respin act: {str(e)}")

