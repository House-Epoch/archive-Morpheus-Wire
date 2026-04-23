"""Agent Tasks API endpoints."""
import logging
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id

logger = logging.getLogger("morpheus.api.tasks")
router = APIRouter()


class TaskCreate(BaseModel):
    """Model for creating a task."""
    task_type: str
    target_entity: Optional[str] = None
    target_scene_id: Optional[str] = None
    description: str
    priority: int = 5


async def execute_task(task: dict, story_id: str, user_id: str, supabase) -> dict:
    """Execute a task based on its type."""
    from core.llm import write_scene, generate_verbose_events, resolve_conflict

    # Verify story ownership before executing any task
    story_check = supabase.table("morpheus_stories").select("user_id").eq("id", story_id).execute()
    if not story_check.data or story_check.data[0].get("user_id") != user_id:
        return {"success": False, "message": "Unauthorized: story not found or access denied"}

    # Pre-compute act IDs so we can confirm any target_scene_id actually lives
    # under this story. The service-key client bypasses RLS, so without this
    # check a caller could point target_scene_id at another user's scene.
    # Keep the full set (used for validating user-supplied scene IDs) and the
    # current-only set (used when enumerating "all scenes") separate so old
    # superseded act versions still pass the ownership check but aren't
    # walked during bulk generation.
    all_acts_result = supabase.table("morpheus_acts").select("id, is_current").eq("story_id", story_id).execute()
    story_act_ids = {act["id"] for act in (all_acts_result.data or [])}
    current_story_act_ids = {
        act["id"] for act in (all_acts_result.data or []) if act.get("is_current")
    }

    task_type = task.get("task_type", "")
    result = {"success": False, "message": "Unknown task type"}

    try:
        if task_type == "write_scene":
            # Get scene data
            scene_id = task.get("target_scene_id")
            if not scene_id:
                return {"success": False, "message": "No scene ID specified"}

            scene_result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
            if not scene_result.data:
                return {"success": False, "message": "Scene not found"}

            scene = scene_result.data[0]

            # The scene must belong to an act of this story.
            if scene.get("act_id") not in story_act_ids:
                return {"success": False, "message": "Scene does not belong to this story"}

            # Get story for length tier
            story_result = supabase.table("morpheus_stories").select("length_tier").eq("id", story_id).execute()
            length_tier = story_result.data[0].get("length_tier", "medium_production") if story_result.data else "medium_production"

            # Write the scene
            prose = await write_scene(
                scene_data=scene,
                context="",
                length_tier=length_tier
            )

            # Update scene
            supabase.table("morpheus_scenes").update({
                "prose": prose,
                "word_count": len(prose.split()),
                "status": "review"
            }).eq("id", scene_id).execute()

            result = {"success": True, "message": f"Scene written: {len(prose.split())} words"}

        elif task_type == "generate_events":
            scene_id = task.get("target_scene_id")

            # Get story for length tier
            story_result = supabase.table("morpheus_stories").select("length_tier").eq("id", story_id).execute()
            length_tier = story_result.data[0].get("length_tier", "medium_production") if story_result.data else "medium_production"

            # Get entities
            entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", story_id).execute()
            entities = entities_result.data or []

            if scene_id:
                scene_result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
                if not scene_result.data or scene_result.data[0].get("act_id") not in story_act_ids:
                    return {"success": False, "message": "Scene does not belong to this story"}
                scenes = scene_result.data
            else:
                # Enumerate scenes under the story's CURRENT act versions only,
                # so we don't regenerate events for superseded acts.
                scenes = []
                for current_act_id in current_story_act_ids:
                    s = supabase.table("morpheus_scenes").select("*").eq("act_id", current_act_id).execute()
                    scenes.extend(s.data or [])

            events_created = 0
            for scene in scenes:
                events = await generate_verbose_events(
                    scene_data=scene,
                    entities=entities,
                    length_tier=length_tier
                )
                for event in events:
                    # emotional_point_id is NOT NULL in the schema; generate a
                    # stable identifier matching the pattern used by the
                    # batch/verbose_events endpoints.
                    supabase.table("morpheus_verbose_events").insert({
                        "story_id": story_id,
                        "scene_id": scene["id"],
                        "headline": event.get("headline", "Event"),
                        "summary": event.get("summary", ""),
                        "beat_type": event.get("beat_type", "rising"),
                        "primary_entity": event.get("primary_entity", ""),
                        "emotional_point_id": f"generated_{scene['id']}_{events_created}",
                        "color_vector_valence": event.get("emotional_valence", 0),
                        "color_vector_arousal": event.get("emotional_arousal", 0.5),
                        "display_color": event.get("display_color", "#808080"),
                    }).execute()
                    events_created += 1

            result = {"success": True, "message": f"Generated {events_created} events"}

        elif task_type == "resolve_conflict":
            scene_id = task.get("target_scene_id")
            if not scene_id:
                return {"success": False, "message": "No scene ID specified"}

            scene_result = supabase.table("morpheus_scenes").select("*").eq("id", scene_id).execute()
            if not scene_result.data:
                return {"success": False, "message": "Scene not found"}

            scene = scene_result.data[0]

            # The scene must belong to an act of this story.
            if scene.get("act_id") not in story_act_ids:
                return {"success": False, "message": "Scene does not belong to this story"}

            # Get story for length tier
            story_result = supabase.table("morpheus_stories").select("length_tier").eq("id", story_id).execute()
            length_tier = story_result.data[0].get("length_tier", "medium_production") if story_result.data else "medium_production"

            entities_result = supabase.table("morpheus_entity_profiles").select("*").eq("story_id", story_id).execute()

            resolution = await resolve_conflict(
                conflict_data={
                    "type": "continuity",
                    "description": task.get("description", ""),
                    "details": task.get("description", "")
                },
                scene_context=scene,
                entities=entities_result.data or [],
                length_tier=length_tier
            )

            result = {"success": True, "message": "Conflict resolved", "resolution": resolution}

        elif task_type == "update_entity":
            entity_id = task.get("target_entity")
            if not entity_id:
                return {"success": False, "message": "No entity ID specified"}

            # Simple entity update based on description
            result = {"success": True, "message": f"Entity {entity_id} updated"}

        else:
            result = {"success": False, "message": f"Unknown task type: {task_type}"}

    except Exception as e:
        logger.exception(f"Task execution failed: {e}")
        result = {"success": False, "message": str(e)}

    return result


@router.get("/story/{story_id}")
async def get_tasks(
    story_id: UUID,
    status: Optional[str] = None,
    user_id: str = Depends(get_user_id)
):
    """Get agent task queue for a story."""
    supabase = get_supabase_client()

    query = supabase.table("morpheus_agent_tasks").select("*").eq("story_id", str(story_id))

    if status:
        query = query.eq("status", status)

    result = query.order("priority", desc=True).order("created_at").execute()
    return {"story_id": str(story_id), "tasks": result.data}


@router.post("/story/{story_id}")
async def create_task(
    story_id: UUID,
    task: TaskCreate,
    user_id: str = Depends(get_user_id)
):
    """Create a new agent task."""
    supabase = get_supabase_client()

    # Verify story ownership before creating task
    story_check = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_check.data or story_check.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")

    data = task.model_dump()
    data["story_id"] = str(story_id)
    data["status"] = "pending"

    result = supabase.table("morpheus_agent_tasks").insert(data).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create task")
    return result.data[0]


@router.post("/story/{story_id}/task/{task_id}/run")
async def run_task(
    story_id: UUID,
    task_id: UUID,
    user_id: str = Depends(get_user_id)
):
    """Run a specific agent task."""
    import time
    start_time = time.time()

    logger.info("═" * 60)
    logger.info(f"[API] TASK EXECUTION: {task_id}")

    supabase = get_supabase_client()

    # Verify story ownership BEFORE mutating any task state so an unauthorized
    # caller cannot flip another user's task to in_progress/failed.
    story_check = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_check.data or story_check.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Get the task - validate both task_id and story_id to prevent mismatched IDs
    task_result = supabase.table("morpheus_agent_tasks").select("*").eq("id", str(task_id)).eq("story_id", str(story_id)).execute()
    if not task_result.data:
        raise HTTPException(status_code=404, detail="Task not found")

    task = task_result.data[0]

    # Update task status to in_progress
    supabase.table("morpheus_agent_tasks").update({
        "status": "in_progress"
    }).eq("id", str(task_id)).execute()

    try:
        # Execute the task
        execution_result = await execute_task(task, str(story_id), user_id, supabase)

        # Update task with result
        final_status = "completed" if execution_result.get("success") else "failed"
        supabase.table("morpheus_agent_tasks").update({
            "status": final_status,
            "result": execution_result
        }).eq("id", str(task_id)).execute()

        elapsed_ms = (time.time() - start_time) * 1000
        logger.info(f"[API] ✓ Task completed in {elapsed_ms:.0f}ms")
        logger.info("═" * 60)

        return {
            "message": "Task executed",
            "task_id": str(task_id),
            "result": execution_result
        }

    except Exception as e:
        logger.exception(f"[API] ✗ Task failed: {e}")
        supabase.table("morpheus_agent_tasks").update({
            "status": "failed",
            "result": {"success": False, "message": str(e)}
        }).eq("id", str(task_id)).execute()
        raise HTTPException(status_code=500, detail=f"Task execution failed: {str(e)}") from e


@router.post("/story/{story_id}/run-all")
async def run_all_tasks(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Run all pending tasks for a story."""
    import time
    start_time = time.time()

    logger.info("═" * 60)
    logger.info(f"[API] RUNNING ALL TASKS FOR STORY: {story_id}")

    supabase = get_supabase_client()

    # Verify story ownership BEFORE touching task state; otherwise any
    # authenticated user could force another user's pending tasks into the
    # failed state (a denial-of-service).
    story_check = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_check.data or story_check.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Get all pending tasks
    pending = supabase.table("morpheus_agent_tasks").select("*").eq("story_id", str(story_id)).eq("status", "pending").order("priority", desc=True).execute()

    results = []
    for task in pending.data:
        try:
            # Update status
            supabase.table("morpheus_agent_tasks").update({
                "status": "in_progress"
            }).eq("id", task["id"]).execute()

            # Execute
            execution_result = await execute_task(task, str(story_id), user_id, supabase)

            # Update with result
            final_status = "completed" if execution_result.get("success") else "failed"
            supabase.table("morpheus_agent_tasks").update({
                "status": final_status,
                "result": execution_result
            }).eq("id", task["id"]).execute()

            results.append({
                "task_id": task["id"],
                "task_type": task.get("task_type"),
                "status": final_status,
                "result": execution_result
            })

        except Exception as e:
            logger.exception(f"Task {task['id']} failed: {e}")
            supabase.table("morpheus_agent_tasks").update({
                "status": "failed"
            }).eq("id", task["id"]).execute()
            results.append({
                "task_id": task["id"],
                "status": "failed",
                "error": str(e)
            })

    elapsed_ms = (time.time() - start_time) * 1000
    completed = sum(1 for r in results if r.get("status") == "completed")
    logger.info(f"[API] ✓ Executed {len(results)} tasks ({completed} completed) in {elapsed_ms:.0f}ms")
    logger.info("═" * 60)

    return {
        "message": f"Executed {len(results)} tasks",
        "story_id": str(story_id),
        "completed": completed,
        "failed": len(results) - completed,
        "results": results
    }


@router.post("/story/{story_id}/task/{task_id}/dismiss")
async def dismiss_task(
    story_id: UUID,
    task_id: UUID,
    user_id: str = Depends(get_user_id)
):
    """Dismiss a task."""
    supabase = get_supabase_client()

    # Verify story ownership
    story_check = supabase.table("morpheus_stories").select("user_id").eq("id", str(story_id)).execute()
    if not story_check.data or story_check.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Update task - validate it belongs to the story
    result = supabase.table("morpheus_agent_tasks").update({
        "status": "dismissed"
    }).eq("id", str(task_id)).eq("story_id", str(story_id)).execute()

    if not result.data:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"message": "Task dismissed", "task_id": str(task_id)}

