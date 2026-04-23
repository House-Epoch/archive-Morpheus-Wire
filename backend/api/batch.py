"""
Batch Operations API for Morpheus Scripts.

Provides endpoints for bulk operations:
- Batch scene writing
- Batch event generation
- Batch entity updates
- Batch conflict resolution
"""
import asyncio
import logging
import time
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel, Field

from core.supabase import get_supabase_client
from core.auth import get_user_id
from core.cache import invalidate_story_cache

logger = logging.getLogger("morpheus.api.batch")
router = APIRouter()


# ═══════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════

class BatchSceneWriteRequest(BaseModel):
    """Request for batch scene writing."""
    scene_ids: List[str]
    parallel: bool = True
    # Bounded to keep asyncio.Semaphore(max_concurrent) from deadlocking at 0
    # or crashing at negative values, and to cap fan-out to LLM calls.
    max_concurrent: int = Field(default=3, ge=1, le=20)


class BatchEventGenerateRequest(BaseModel):
    """Request for batch event generation."""
    scene_ids: Optional[List[str]] = None  # If None, generate for all scenes
    regenerate_existing: bool = False


# Fields on morpheus_entity_profiles that clients may update in bulk. Anything
# outside this allowlist (id, story_id, entity_id, created_at, ...) is
# silently dropped to prevent an authenticated user from reassigning an
# entity's story ownership or corrupting primary/foreign keys by spreading
# arbitrary input into the update payload.
ENTITY_UPDATE_ALLOWED_FIELDS = frozenset({
    "name",
    "symbol",
    "symbol_color",
    "entity_type",
    "arc_type",
    "arc_template",
    "current_emotional_point",
    "current_stakes",
    "current_arc_position",
})


class BatchEntityUpdateRequest(BaseModel):
    """Request for batch entity updates."""
    entity_ids: List[str]
    updates: dict  # Common updates to apply to all


class BatchOperationResult(BaseModel):
    """Result of a batch operation."""
    total: int
    successful: int
    failed: int
    results: List[dict]
    elapsed_ms: float


# ═══════════════════════════════════════════════════════════════════
# BATCH SCENE WRITING
# ═══════════════════════════════════════════════════════════════════

@router.post("/story/{story_id}/write-scenes", response_model=BatchOperationResult)
async def batch_write_scenes(
    story_id: UUID,
    request: BatchSceneWriteRequest,
    user_id: str = Depends(get_user_id)
):
    """
    Write multiple scenes in batch.

    Can run in parallel (faster) or sequential (more predictable).
    """
    from core.llm import write_scene

    start_time = time.time()
    logger.info("═" * 60)
    logger.info(f"[BATCH] Starting batch scene write for story {story_id}")
    logger.info(f"[BATCH] Scenes: {len(request.scene_ids)}, Parallel: {request.parallel}")

    supabase = get_supabase_client()

    # Get story for length tier
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before performing expensive LLM operations
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    length_tier = story.get("length_tier", "medium_production")

    # Pre-compute the set of act IDs that belong to this story so each scene
    # fetched by ID can be verified to actually live under this story (the
    # Supabase service key bypasses RLS, so app-level scoping is required).
    story_acts_result = supabase.table("morpheus_acts").select("id").eq("story_id", str(story_id)).execute()
    story_act_ids = {act["id"] for act in (story_acts_result.data or [])}

    results = []
    successful = 0
    failed = 0

    async def write_single_scene(scene_id: str) -> dict:
        """Write a single scene and update database."""
        nonlocal successful, failed

        try:
            # Get scene data
            scene_result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
            if not scene_result.data:
                failed += 1
                return {"scene_id": scene_id, "success": False, "error": "Scene not found"}

            scene = scene_result.data[0]

            # Reject scenes that don't belong to an act of this story.
            if scene.get("act_id") not in story_act_ids:
                failed += 1
                return {
                    "scene_id": scene_id,
                    "success": False,
                    "error": "Scene does not belong to this story",
                }

            # Skip if already written
            if scene.get("status") == "complete" and scene.get("prose"):
                successful += 1
                return {"scene_id": scene_id, "success": True, "skipped": True, "word_count": scene.get("word_count", 0)}

            # Write the scene
            prose = await write_scene(
                scene_data=scene,
                context="",  # Will be built by the function
                length_tier=length_tier
            )

            # Update scene
            word_count = len(prose.split())
            supabase.table("morpheus_scenes").update({
                "prose": prose,
                "word_count": word_count,
                "status": "review"
            }).eq("id", scene_id).execute()

            successful += 1
            return {
                "scene_id": scene_id,
                "success": True,
                "word_count": word_count
            }

        except Exception as e:
            failed += 1
            logger.error(f"[BATCH] Failed to write scene {scene_id}: {e}")
            return {
                "scene_id": scene_id,
                "success": False,
                "error": str(e)
            }

    if request.parallel:
        # Run in parallel with semaphore for concurrency control
        semaphore = asyncio.Semaphore(request.max_concurrent)

        async def limited_write(scene_id: str):
            async with semaphore:
                return await write_single_scene(scene_id)

        results = await asyncio.gather(*[
            limited_write(scene_id) for scene_id in request.scene_ids
        ])
    else:
        # Run sequentially
        for scene_id in request.scene_ids:
            result = await write_single_scene(scene_id)
            results.append(result)

    elapsed_ms = (time.time() - start_time) * 1000

    # Invalidate cache for this story
    invalidate_story_cache(str(story_id))

    logger.info(f"[BATCH] Completed: {successful} successful, {failed} failed in {elapsed_ms:.0f}ms")
    logger.info("═" * 60)

    return BatchOperationResult(
        total=len(request.scene_ids),
        successful=successful,
        failed=failed,
        results=list(results),
        elapsed_ms=elapsed_ms
    )


# ═══════════════════════════════════════════════════════════════════
# BATCH EVENT GENERATION
# ═══════════════════════════════════════════════════════════════════

@router.post("/story/{story_id}/generate-events", response_model=BatchOperationResult)
async def batch_generate_events(
    story_id: UUID,
    request: BatchEventGenerateRequest,
    user_id: str = Depends(get_user_id)
):
    """
    Generate verbose events for multiple scenes.
    """
    from core.llm import generate_verbose_events
    from core.colors import valence_arousal_to_hex

    start_time = time.time()
    logger.info("═" * 60)
    logger.info(f"[BATCH] Starting batch event generation for story {story_id}")

    supabase = get_supabase_client()

    # Get story
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before performing expensive LLM operations
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    length_tier = story.get("length_tier", "medium_production")

    # Get entities
    entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", str(story_id)).execute()
    entities = entities_result.data or []

    # Collect the story's act IDs up front so we can restrict any user-supplied
    # scene IDs to scenes that actually belong to this story (service key
    # bypasses RLS, so app-level scoping is required). Keep the full set for
    # authorization of user-supplied scene_ids (a scene under an older act
    # version still belongs to this user), and a current-only set for
    # enumeration so bulk generation doesn't touch superseded acts.
    acts_result = supabase.table("morpheus_acts").select("id, is_current").eq("story_id", str(story_id)).execute()
    story_act_ids = {act["id"] for act in (acts_result.data or [])}
    current_story_act_ids = {
        act["id"] for act in (acts_result.data or []) if act.get("is_current")
    }

    # Get scenes to process
    if request.scene_ids:
        scenes = []
        for scene_id in request.scene_ids:
            result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
            for scene in result.data or []:
                if scene.get("act_id") in story_act_ids:
                    scenes.append(scene)
                else:
                    logger.warning(
                        f"[BATCH] Skipping scene {scene_id}: does not belong to story {story_id}"
                    )
    else:
        # Enumerate scenes under current act versions only.
        scenes = []
        for act_id in current_story_act_ids:
            result = supabase.table("morpheus_scenes").select("*").eq("act_id", act_id).execute()
            scenes.extend(result.data or [])

    results = []
    successful = 0
    failed = 0
    events_created = 0

    for scene in scenes:
        try:
            # Check for existing events
            existing = supabase.table("morpheus_verbose_events").select("id").eq("scene_id", scene["id"]).execute()
            existing_count = len(existing.data or [])

            if existing_count and not request.regenerate_existing:
                results.append({
                    "scene_id": scene["id"],
                    "success": True,
                    "skipped": True,
                    "existing_events": existing_count
                })
                successful += 1
                continue

            # When regenerating, clear the previous events for this scene so
            # repeated calls do not accumulate duplicates.
            if existing_count and request.regenerate_existing:
                supabase.table("morpheus_verbose_events").delete().eq("scene_id", scene["id"]).execute()

            # Generate events
            scene_data = {
                "scene_number": scene.get("scene_number", 1),
                "location_tag": scene.get("location_tag", "Unknown"),
                "purpose": scene.get("purpose", ""),
                "summary": (scene.get("prose", "") or "")[:500]
            }

            events = await generate_verbose_events(
                scene_data=scene_data,
                entities=entities,
                length_tier=length_tier
            )

            # Insert events
            scene_events_created = 0
            for event in events:
                valence = event.get("emotional_valence", 0.0)
                arousal = event.get("emotional_arousal", 0.5)
                display_color = valence_arousal_to_hex(valence, arousal)

                event_record = {
                    "story_id": str(story_id),
                    "scene_id": scene["id"],
                    "primary_entity": event.get("primary_entity", ""),
                    "secondary_entities": event.get("secondary_entities", []),
                    "headline": event.get("headline", "Event"),
                    "summary": event.get("summary", ""),
                    "beat_type": event.get("beat_type", "rising"),
                    "emotional_point_id": f"generated_{scene['id']}_{scene_events_created}",
                    "color_vector_valence": valence,
                    "color_vector_arousal": arousal,
                    "display_color": display_color,
                    "arc_significance": event.get("arc_significance", 0.5)
                }

                supabase.table("morpheus_verbose_events").insert(event_record).execute()
                scene_events_created += 1

            events_created += scene_events_created
            successful += 1
            results.append({
                "scene_id": scene["id"],
                "success": True,
                "events_created": scene_events_created
            })

        except Exception as e:
            failed += 1
            logger.error(f"[BATCH] Failed to generate events for scene {scene['id']}: {e}")
            results.append({
                "scene_id": scene["id"],
                "success": False,
                "error": str(e)
            })

    elapsed_ms = (time.time() - start_time) * 1000

    logger.info(f"[BATCH] Completed: {events_created} events created in {elapsed_ms:.0f}ms")
    logger.info("═" * 60)

    return BatchOperationResult(
        total=len(scenes),
        successful=successful,
        failed=failed,
        results=results,
        elapsed_ms=elapsed_ms
    )


# ═══════════════════════════════════════════════════════════════════
# BATCH ENTITY UPDATES
# ═══════════════════════════════════════════════════════════════════

@router.post("/story/{story_id}/update-entities", response_model=BatchOperationResult)
async def batch_update_entities(
    story_id: UUID,
    request: BatchEntityUpdateRequest,
    user_id: str = Depends(get_user_id)
):
    """
    Update multiple entities with common values.
    """
    start_time = time.time()
    logger.info(f"[BATCH] Starting batch entity update for story {story_id}")

    supabase = get_supabase_client()

    # Verify ownership before modifying entities
    story_result = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")
    if story_result.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Only forward fields on the allowlist; silently drop anything else so a
    # caller cannot move entities to another story or clobber PKs.
    safe_updates = {
        k: v for k, v in request.updates.items()
        if k in ENTITY_UPDATE_ALLOWED_FIELDS
    }
    rejected_fields = sorted(set(request.updates) - set(safe_updates))
    if rejected_fields:
        logger.warning(
            f"[BATCH] Dropping non-allowlisted entity update fields: {rejected_fields}"
        )
    if not safe_updates:
        raise HTTPException(
            status_code=400,
            detail=(
                "No updatable fields provided. Allowed fields: "
                f"{sorted(ENTITY_UPDATE_ALLOWED_FIELDS)}"
            ),
        )

    results = []
    successful = 0
    failed = 0

    for entity_id in request.entity_ids:
        try:
            update_data = {**safe_updates, "updated_at": "now()"}
            result = supabase.table("morpheus_entity_profiles").update(
                update_data
            ).eq("id", entity_id).eq("story_id", str(story_id)).execute()

            if result.data:
                successful += 1
                results.append({"entity_id": entity_id, "success": True})
            else:
                failed += 1
                results.append({"entity_id": entity_id, "success": False, "error": "Entity not found"})

        except Exception as e:
            failed += 1
            results.append({"entity_id": entity_id, "success": False, "error": str(e)})

    elapsed_ms = (time.time() - start_time) * 1000

    # Invalidate cache
    invalidate_story_cache(str(story_id))

    return BatchOperationResult(
        total=len(request.entity_ids),
        successful=successful,
        failed=failed,
        results=results,
        elapsed_ms=elapsed_ms
    )


# ═══════════════════════════════════════════════════════════════════
# BATCH STATUS CHECK
# ═══════════════════════════════════════════════════════════════════

@router.get("/story/{story_id}/status")
async def get_batch_status(
    story_id: UUID,
    user_id: str = Depends(get_user_id)
):
    """
    Get overall story status for batch operations.

    Returns counts of scenes by status, pending tasks, etc.
    """
    supabase = get_supabase_client()

    # Get story
    story_result = supabase.table("morpheus_stories").select("*").eq("id", str(story_id)).execute()
    if not story_result.data:
        raise HTTPException(status_code=404, detail="Story not found")

    story = story_result.data[0]

    # Verify ownership before returning status
    if story.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Get acts and scenes
    acts_result = supabase.table("morpheus_acts").select("*").eq("story_id", str(story_id)).eq("is_current", True).execute()
    acts = acts_result.data or []

    scenes_by_status = {"pending": 0, "writing": 0, "review": 0, "complete": 0, "flagged": 0}
    total_word_count = 0

    for act in acts:
        scenes_result = supabase.table("morpheus_scenes").select("status, word_count").eq("act_id", act["id"]).execute()
        for scene in scenes_result.data:
            status = scene.get("status", "pending")
            scenes_by_status[status] = scenes_by_status.get(status, 0) + 1
            total_word_count += scene.get("word_count", 0)

    # Get pending tasks
    tasks_result = supabase.table("morpheus_agent_tasks").select("id").eq("story_id", str(story_id)).eq("status", "pending").execute()

    # Get entity count
    entities_result = supabase.table("morpheus_entity_profiles").select("id").eq("story_id", str(story_id)).execute()

    # Get events count
    events_result = supabase.table("morpheus_verbose_events").select("id").eq("story_id", str(story_id)).execute()

    total_scenes = sum(scenes_by_status.values())
    completion = (scenes_by_status.get("complete", 0) / total_scenes * 100) if total_scenes > 0 else 0

    return {
        "story_id": str(story_id),
        "story_status": story.get("status", "draft"),
        "acts_count": len(acts),
        "scenes_by_status": scenes_by_status,
        "total_scenes": total_scenes,
        "completion_percent": round(completion, 2),
        "total_word_count": total_word_count,
        "pending_tasks": len(tasks_result.data or []),
        "entities_count": len(entities_result.data or []),
        "events_count": len(events_result.data or [])
    }
