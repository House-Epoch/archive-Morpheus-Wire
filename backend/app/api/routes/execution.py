"""Execution routes for running edits via Nano Banana Pro."""
from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Optional
import uuid

from ...models.prompts import EditPrompt, EditResult
from ...services.prompt_service import PromptService
from ...services.execution_service import ExecutionService
from ...services.reference_service import ReferenceService
from ...services.database_service import DatabaseService
from .analysis import analyses_db

router = APIRouter(prefix="/execution", tags=["execution"])

# In-memory storage
prompts_db: dict[str, EditPrompt] = {}
results_db: dict[str, EditResult] = {}

# Services
db_service = DatabaseService()
reference_service = ReferenceService()
prompt_service = PromptService(reference_service)
execution_service = ExecutionService()


@router.post("/generate-prompts/{production_id}")
async def generate_prompts(production_id: str):
    """Generate edit prompts for all analyzed frames with discrepancies."""
    analyses = [a for a in analyses_db.values() 
                if a.production_id == production_id and a.discrepancies]
    
    if not analyses:
        return {"message": "No frames with discrepancies found", "prompts_generated": 0}
    
    prompts = prompt_service.batch_generate_prompts(analyses)
    
    for prompt in prompts:
        prompt.id = str(uuid.uuid4())
        prompts_db[prompt.id] = prompt
    
    return {
        "message": f"Generated {len(prompts)} edit prompts",
        "prompts_generated": len(prompts),
        "prompt_ids": [p.id for p in prompts]
    }


@router.get("/prompts", response_model=list[EditPrompt])
async def list_prompts(
    production_id: Optional[str] = None,
    status: Optional[str] = None
):
    """List edit prompts."""
    prompts = list(prompts_db.values())

    if status:
        prompts = [p for p in prompts if p.status == status]

    # Filter by production via frame
    if production_id:
        frames = await db_service.get_frames_by_project(production_id)
        prod_frame_ids = {f.id for f in frames}
        prompts = [p for p in prompts if p.frame_id in prod_frame_ids]

    return prompts


@router.get("/prompts/{prompt_id}", response_model=EditPrompt)
async def get_prompt(prompt_id: str):
    """Get a specific edit prompt."""
    if prompt_id not in prompts_db:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return prompts_db[prompt_id]


@router.post("/execute/{prompt_id}")
async def execute_prompt(prompt_id: str, background_tasks: BackgroundTasks):
    """Execute a single edit prompt."""
    if prompt_id not in prompts_db:
        raise HTTPException(status_code=404, detail="Prompt not found")

    prompt = prompts_db[prompt_id]

    # Get frame from database
    result = db_service.client.table("frames").select("*").eq("id", prompt.frame_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Frame not found")

    frame = result.data[0]

    # Update statuses
    prompt.status = "executing"
    await db_service.update_frame(prompt.frame_id, status="editing")

    # Run in background
    background_tasks.add_task(run_edit, prompt_id, frame["file_path"])

    return {"message": "Edit execution started", "prompt_id": prompt_id}


async def run_edit(prompt_id: str, frame_path: str):
    """Background task to execute edit."""
    prompt = prompts_db.get(prompt_id)
    if not prompt:
        return

    result = await execution_service.execute_with_retry(prompt, frame_path)
    result.id = str(uuid.uuid4())
    results_db[result.id] = result

    if result.status == "success":
        prompt.status = "completed"
        await db_service.update_frame(prompt.frame_id, status="verified")
    else:
        prompt.status = "failed"
        await db_service.update_frame(prompt.frame_id, status="needs_edit")


@router.post("/execute-batch/{production_id}")
async def execute_batch(production_id: str, background_tasks: BackgroundTasks):
    """Execute all pending prompts for a production."""
    frames = await db_service.get_frames_by_project(production_id)
    prod_frame_ids = {f.id for f in frames}
    pending_prompts = [p for p in prompts_db.values()
                       if p.frame_id in prod_frame_ids and p.status == "pending"]

    if not pending_prompts:
        return {"message": "No pending prompts to execute", "count": 0}

    for prompt in pending_prompts:
        execution_service.add_to_queue(prompt)

    # Build lookup dicts
    prompts_lookup = {p.id: p for p in pending_prompts}
    frames_lookup = {f.id: f.file_path for f in frames if f.id in prod_frame_ids}

    background_tasks.add_task(
        execution_service.process_queue,
        prompts_lookup,
        frames_lookup
    )

    return {"message": f"Queued {len(pending_prompts)} prompts for execution", "count": len(pending_prompts)}


@router.get("/results", response_model=list[EditResult])
async def list_results(status: Optional[str] = None):
    """List edit results."""
    results = list(results_db.values())
    if status:
        results = [r for r in results if r.status == status]
    return results


@router.get("/results/{result_id}", response_model=EditResult)
async def get_result(result_id: str):
    """Get a specific edit result."""
    if result_id not in results_db:
        raise HTTPException(status_code=404, detail="Result not found")
    return results_db[result_id]


@router.get("/queue")
async def get_queue_status():
    """Get current execution queue status."""
    return execution_service.get_queue_status()

