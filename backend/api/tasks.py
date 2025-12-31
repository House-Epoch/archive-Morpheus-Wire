"""Agent Tasks API endpoints."""
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.supabase import get_supabase_client
from core.auth import get_user_id

router = APIRouter()


class TaskCreate(BaseModel):
    """Model for creating a task."""
    task_type: str
    target_entity: Optional[str] = None
    target_scene_id: Optional[str] = None
    description: str
    priority: int = 5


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
    
    data = task.model_dump()
    data["story_id"] = str(story_id)
    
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
    supabase = get_supabase_client()
    
    # Update task status to in_progress
    supabase.table("morpheus_agent_tasks").update({
        "status": "in_progress"
    }).eq("id", str(task_id)).execute()
    
    # TODO: Implement actual task execution with LLM
    
    # Mark as completed (placeholder)
    result = supabase.table("morpheus_agent_tasks").update({
        "status": "completed"
    }).eq("id", str(task_id)).execute()
    
    return {
        "message": "Task executed",
        "task_id": str(task_id),
        "result": result.data[0] if result.data else None
    }


@router.post("/story/{story_id}/run-all")
async def run_all_tasks(story_id: UUID, user_id: str = Depends(get_user_id)):
    """Run all pending tasks for a story."""
    supabase = get_supabase_client()
    
    # Get all pending tasks
    pending = supabase.table("morpheus_agent_tasks").select("*").eq("story_id", str(story_id)).eq("status", "pending").order("priority", desc=True).execute()
    
    results = []
    for task in pending.data:
        # TODO: Implement actual task execution
        supabase.table("morpheus_agent_tasks").update({
            "status": "completed"
        }).eq("id", task["id"]).execute()
        results.append({"task_id": task["id"], "status": "completed"})
    
    return {
        "message": f"Executed {len(results)} tasks",
        "story_id": str(story_id),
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
    
    result = supabase.table("morpheus_agent_tasks").update({
        "status": "dismissed"
    }).eq("id", str(task_id)).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"message": "Task dismissed", "task_id": str(task_id)}

