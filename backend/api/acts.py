"""Acts API endpoints with spin/regeneration support."""
import logging
import time
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends, Body
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id
from core.agents import GenerationAgent, CreativeLens
from core.llm import call_grok

logger = logging.getLogger("morpheus.api.acts")
router = APIRouter()


class ActCreate(BaseModel):
    """Model for creating an act."""
    story_id: str
    act_number: int
    content: dict
    user_guidance: Optional[str] = None
    operator_mode: Optional[str] = None


class ActUpdate(BaseModel):
    """Model for updating an act."""
    content: Optional[dict] = None
    status: Optional[str] = None
    user_guidance: Optional[str] = None
    operator_mode: Optional[str] = None


@router.post("")
async def create_act(act: ActCreate, user_id: str = Depends(get_user_id)):
    """Create a new act."""
    supabase = get_supabase_client()
    data = act.model_dump()
    
    result = supabase.table("morpheus_acts").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create act")
    return result.data[0]


@router.get("/by-story/{story_id}")
async def list_acts_by_story(story_id: UUID, user_id: str = Depends(get_user_id)):
    """List acts for a story."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_acts").select("*").eq("story_id", str(story_id)).eq("is_current", True).order("act_number").execute()
    return result.data


@router.get("/{act_id}")
async def get_act(act_id: UUID, user_id: str = Depends(get_user_id)):
    """Get act details."""
    supabase = get_supabase_client()
    result = supabase.table("morpheus_acts").select("*").eq("id", str(act_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Act not found")
    return result.data[0]


@router.put("/{act_id}")
async def update_act(act_id: UUID, act: ActUpdate, user_id: str = Depends(get_user_id)):
    """Update an act."""
    supabase = get_supabase_client()
    
    update_data = act.model_dump(exclude_unset=True)
    
    result = supabase.table("morpheus_acts").update(update_data).eq("id", str(act_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Act not found")
    return result.data[0]


@router.post("/{act_id}/approve")
async def approve_act(act_id: UUID, user_id: str = Depends(get_user_id)):
    """Approve an act."""
    supabase = get_supabase_client()
    
    result = supabase.table("morpheus_acts").update({"status": "approved"}).eq("id", str(act_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Act not found")
    return result.data[0]


@router.post("/{act_id}/reject")
async def reject_act(act_id: UUID, user_id: str = Depends(get_user_id)):
    """Reject an act."""
    supabase = get_supabase_client()
    
    result = supabase.table("morpheus_acts").update({"status": "rejected"}).eq("id", str(act_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Act not found")
    return result.data[0]


class SpinRequest(BaseModel):
    """Optional parameters for spin."""
    lens: Optional[str] = None  # "expected", "character", "unexpected"
    guidance: Optional[str] = None


@router.post("/{act_id}/spin")
async def spin_act(
    act_id: UUID,
    user_id: str = Depends(get_user_id),
    spin_request: Optional[SpinRequest] = Body(default=None)
):
    """
    Respin act - generate a new version using a different creative lens.

    The Three Lenses:
    - expected: What the audience expects to happen
    - character: What the character would naturally do
    - unexpected: A surprising but logical twist
    """
    import json
    start_time = time.time()

    logger.info("═" * 60)
    logger.info(f"[SPIN] Act spin requested: {act_id}")

    supabase = get_supabase_client()

    # Get current act
    current = supabase.table("morpheus_acts").select("*").eq("id", str(act_id)).execute()
    if not current.data:
        raise HTTPException(status_code=404, detail="Act not found")

    act = current.data[0]
    story_id = act["story_id"]
    act_number = act["act_number"]
    current_version = act.get("version", 1)
    current_content = act.get("content", {})

    logger.info(f"[SPIN] Story: {story_id}, Act: {act_number}, Current version: {current_version}")

    # Get story for context
    story_result = supabase.table("morpheus_stories").select("*").eq("id", story_id).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]
    logger.info(f"[SPIN] Story: {story['title']}")

    # Determine which lens to use (cycle through or use specified)
    lens_map = {
        "expected": CreativeLens.EXPECTED,
        "character": CreativeLens.CHARACTER,
        "unexpected": CreativeLens.UNEXPECTED,
    }

    # Cycle through lenses based on version number
    lens_cycle = [CreativeLens.EXPECTED, CreativeLens.CHARACTER, CreativeLens.UNEXPECTED]

    if spin_request and spin_request.lens:
        lens = lens_map.get(spin_request.lens.lower(), lens_cycle[current_version % 3])
    else:
        lens = lens_cycle[current_version % 3]

    logger.info(f"[SPIN] Using lens: {lens.value}")

    # Create agent and build prompt for single act regeneration
    agent = GenerationAgent(story_id=story_id, length_tier=story.get("length_tier", "medium_production"))

    # Build a focused prompt for regenerating just this act
    system_prompt = f"""You are a master storyteller regenerating Act {act_number} of a story.

CREATIVE LENS: {lens.value}
{f"USER GUIDANCE: {spin_request.guidance}" if spin_request and spin_request.guidance else ""}

Apply the Four Questions to this act:
1. WANT: What does the protagonist want in this act?
2. OBSTACLE: What stands in their way?
3. STAKES: What happens if they fail?
4. SURPRISE: What unexpected element changes everything?

Return ONLY valid JSON with this structure:
{{
  "act_number": {act_number},
  "title": "Act Title",
  "summary": "2-3 sentence summary",
  "scenes": [
    {{"scene_number": 1, "title": "Scene Title", "summary": "1-2 sentences", "location": "Where", "characters": ["Name1", "Name2"]}},
    ...
  ],
  "tensions": ["Key tension 1", "Key tension 2"],
  "emotional_arc": "The emotional journey of this act",
  "four_questions": {{"want": "...", "obstacle": "...", "stakes": "...", "surprise": "..."}}
}}"""

    user_prompt = f"""Regenerate Act {act_number} for this story:

STORY: {story['title']}
PREMISE: {story.get('prompt', 'No premise provided')}
GENRE: {story.get('genre', 'General Fiction')}

PREVIOUS VERSION (for reference - create something DIFFERENT):
Title: {current_content.get('title', 'Untitled')}
Summary: {current_content.get('summary', 'No summary')}

Using the {lens.value} lens, create a fresh take on this act that:
- Maintains story continuity
- Offers a different perspective or approach
- Keeps the same act position in the narrative arc

Return ONLY the JSON object, no markdown or explanation."""

    try:
        logger.info("[SPIN] Calling LLM for regeneration...")
        response = await call_grok(
            prompt=user_prompt,
            system_prompt=system_prompt,
            temperature=0.8,  # Higher temperature for more variance
            max_tokens=2000,
        )

        # Parse response
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("```")[1]
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        cleaned = cleaned.strip()

        new_content = json.loads(cleaned)
        logger.info(f"[SPIN] Generated new content: {new_content.get('title', 'Untitled')}")

        # Mark current version as not current
        supabase.table("morpheus_acts").update({"is_current": False}).eq("id", str(act_id)).execute()

        # Create new version
        # Note: operator_mode is for context management (add_context/restrict_context/neutral)
        # The creative lens used is stored in the content's metadata
        new_content["lens_used"] = lens.name.lower()

        new_act = {
            "story_id": story_id,
            "act_number": act_number,
            "version": current_version + 1,
            "content": new_content,
            "status": "pending",
            "is_current": True,
            "user_guidance": spin_request.guidance if spin_request else None,
            "operator_mode": "neutral",  # Default for spins
        }

        result = supabase.table("morpheus_acts").insert(new_act).execute()

        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create new act version")

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[SPIN] ✓ Created version {current_version + 1} in {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return result.data[0]

    except json.JSONDecodeError as e:
        logger.error(f"[SPIN] ✗ Failed to parse LLM response: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to parse LLM response: {e}")
    except Exception as e:
        logger.error(f"[SPIN] ✗ Spin failed: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to spin act: {e}")


@router.get("/{act_id}/versions")
async def get_act_versions(act_id: UUID, user_id: str = Depends(get_user_id)):
    """Get all versions of an act."""
    supabase = get_supabase_client()
    
    # Get the act to find story_id and act_number
    act = supabase.table("morpheus_acts").select("story_id, act_number").eq("id", str(act_id)).execute()
    if not act.data:
        raise HTTPException(status_code=404, detail="Act not found")
    
    story_id = act.data[0]["story_id"]
    act_number = act.data[0]["act_number"]
    
    # Get all versions
    versions = supabase.table("morpheus_acts").select("*").eq("story_id", story_id).eq("act_number", act_number).order("version", desc=True).execute()
    
    return {"act_id": str(act_id), "versions": versions.data}


@router.delete("/{act_id}")
async def delete_act(act_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete an act."""
    supabase = get_supabase_client()
    supabase.table("morpheus_acts").delete().eq("id", str(act_id)).execute()
    return {"message": "Act deleted"}

