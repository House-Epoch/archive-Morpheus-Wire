"""
Pipelines API router — v2/beta (Clean Greenlight).

Greenlight owns: ingestion → world-builder → references.
Everything else moves to Morpheus / CineProAgent / Lucidboard in later sprints.

Auth pattern:
- User-facing endpoints: DAL(get_user_client(user.access_token)) for RLS
- Background tasks:      DAL(get_admin_client()) to bypass RLS
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# Fallback: hold strong references to in-process tasks to prevent GC.
# Used only when Redis/ARQ is unavailable.
_background_tasks: set[asyncio.Task] = set()

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, field_validator

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.cost_tracker import CostTracker
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.models import PipelineStatus, PipelineStage, StageInfo
from greenlight.core.pipeline_context import PipelineContext
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService

router = APIRouter()


# =============================================================================
# REQUEST / RESPONSE MODELS
# =============================================================================

def _validate_uuid(value: str) -> str:
    """Validate that a string is a valid UUID."""
    import uuid as _uuid
    try:
        _uuid.UUID(value)
    except ValueError:
        raise ValueError(f"Invalid project_id: must be a valid UUID, got '{value}'")
    return value


class PipelineRequest(BaseModel):
    """Request to start a pipeline."""
    project_id: str
    media_type: str = "standard"
    visual_style: str = "live_action"
    style_notes: str = ""
    entity_filter: Optional[list[str]] = None  # Generate only specific entity tags

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, v: str) -> str:
        return _validate_uuid(v)


class PipelineResponse(BaseModel):
    """Response from pipeline operations."""
    success: bool
    message: str
    pipeline_id: Optional[str] = None


# =============================================================================
# STATUS TRACKING HELPERS (DAL-backed, admin client for background tasks)
# =============================================================================

def _get_admin_dal() -> DAL:
    """Get a DAL instance using admin client (for background tasks)."""
    return DAL(get_admin_client())


async def _init_status(project_id: str, pipeline_type: str, stages: list[str]) -> str:
    """Initialize pipeline status in the database. Returns the run ID."""
    dal = AsyncDAL(get_admin_client())
    stage_records = [{"name": s, "status": PipelineStage.PENDING.value} for s in stages]
    run_id = await dal.create_pipeline_run(
        project_id=project_id,
        pipeline_type=pipeline_type,
        stages=stage_records,
    )
    await dal.update_pipeline_run(run_id, {
        "status": PipelineStage.RUNNING.value,
        "progress": 0.0,
        "started_at": datetime.now().isoformat(),
    })
    await dal.add_pipeline_log(run_id, f"Starting {pipeline_type} pipeline...")
    return run_id


async def _create_cost_tracker(run_id: str, project_id: str, pipeline_type: str) -> CostTracker:
    """Create a CostTracker for a pipeline run, resolving user_id from the project."""
    user_id = ""
    try:
        dal = AsyncDAL(get_admin_client())
        project = await dal.get_project(project_id)
        if project:
            user_id = project.get("user_id", "")
    except Exception:
        pass
    return CostTracker(
        pipeline_run_id=run_id,
        project_id=project_id,
        user_id=user_id,
        pipeline_type=pipeline_type,
    )


def _add_log(run_id: str, message: str):
    """Add a log message to the pipeline run."""
    dal = _get_admin_dal()
    dal.add_pipeline_log(run_id, message)


def _set_stage(run_id: str, stage_name: str, status: str, message: str = None):
    """Update a stage's status within a pipeline run."""
    dal = _get_admin_dal()
    run = dal.get_pipeline_status(run_id)
    if not run:
        return

    stages = run.get("stages", [])
    for stage in stages:
        if stage["name"] == stage_name:
            stage["status"] = status
            if message:
                stage["message"] = message
            if status == PipelineStage.RUNNING.value:
                stage["started_at"] = datetime.now().isoformat()
            elif status in [PipelineStage.COMPLETE.value, PipelineStage.ERROR.value]:
                stage["completed_at"] = datetime.now().isoformat()
            break

    updates = {"stages": stages}
    if status == PipelineStage.RUNNING.value:
        updates["current_stage"] = stage_name
    dal.update_pipeline_run(run_id, updates)


def _set_progress(run_id: str, progress: float):
    """Update progress (0.0 to 1.0)."""
    dal = _get_admin_dal()
    dal.update_pipeline_run(run_id, {
        "progress": min(1.0, max(0.0, progress)),
    })


def _complete(run_id: str, success: bool = True, error: str = None):
    """Mark pipeline as complete."""
    dal = _get_admin_dal()
    if error:
        dal.complete_pipeline_run(run_id, error=error)
    else:
        dal.complete_pipeline_run(run_id)


def _set_field_progress(run_id: str, completed_fields: int, total_fields: int):
    """Update field-based progress for World Builder."""
    dal = _get_admin_dal()
    updates = {
        "completed_fields": completed_fields,
        "total_fields": total_fields,
    }
    if total_fields > 0:
        updates["progress"] = min(0.95, 0.05 + (completed_fields / total_fields) * 0.90)
    dal.update_pipeline_run(run_id, updates)


def _auto_checkpoint(project_id: str, pipeline_name: str) -> bool:
    """Create an auto-checkpoint before running a pipeline if data exists."""
    dal = _get_admin_dal()

    has_data = False
    if pipeline_name == "world_builder":
        config = dal.get_world_config(project_id)
        has_data = bool(config.get("characters") or config.get("locations") or config.get("props"))

    if has_data:
        try:
            dal.create_checkpoint(
                project_id=project_id,
                name=f"Before {pipeline_name.replace('_', ' ').title()}",
                description=f"Auto-checkpoint before re-running {pipeline_name}",
                checkpoint_type="auto",
            )
            return True
        except Exception as e:
            logger.warning(f"Auto-checkpoint failed: {e}")
            return False
    return False


# =============================================================================
# STATUS ENDPOINTS
# =============================================================================

@router.get("/active")
async def get_active_pipelines(user: UserContext = Depends(get_current_user)):
    """Get all active (running) pipelines."""
    dal = AsyncDAL(get_user_client(user.access_token))
    runs = await dal.get_active_pipelines()

    active = []
    for run in runs:
        if run.get("status") in ["initializing", "running"]:
            active.append({
                "id": run["id"],
                "name": run.get("pipeline_type", ""),
                "status": run.get("status"),
                "progress": run.get("progress", 0),
                "message": (run.get("logs", []) or [""])[-1] if run.get("logs") else "",
                "current_stage": run.get("current_stage"),
            })
    return {"active_pipelines": active, "count": len(active)}


@router.get("/all")
async def get_all_pipelines(user: UserContext = Depends(get_current_user)):
    """Get status of all tracked pipelines."""
    dal = AsyncDAL(get_user_client(user.access_token))

    result = await asyncio.to_thread(
        lambda: dal.client.table("pipeline_runs")
        .select("*")
        .order("started_at", desc=True)
        .limit(50)
        .execute()
    )
    runs = result.data or []

    pipelines = []
    for run in runs:
        pipelines.append({
            "id": run["id"],
            "name": run.get("pipeline_type", ""),
            "status": run.get("status"),
            "progress": run.get("progress", 0),
            "message": (run.get("logs", []) or [""])[-1] if run.get("logs") else "",
        })
    return {"pipelines": pipelines, "count": len(pipelines)}


@router.get("/status/{pipeline_id}")
async def get_pipeline_status(
    pipeline_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get status of a pipeline by ID."""
    dal = AsyncDAL(get_user_client(user.access_token))
    run = await dal.get_pipeline_status(pipeline_id)
    if run:
        return run
    return {
        "name": pipeline_id,
        "status": PipelineStage.IDLE.value,
        "progress": 0,
        "message": "",
        "logs": [],
    }


@router.post("/cancel/{pipeline_id}")
async def cancel_pipeline(
    pipeline_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Cancel a running pipeline."""
    dal = AsyncDAL(get_user_client(user.access_token))
    run = await dal.get_pipeline_status(pipeline_id)
    if run:
        current = run.get("status", "")
        if current in ["initializing", "running"]:
            admin_dal = AsyncDAL(get_admin_client())
            await admin_dal.update_pipeline_run(pipeline_id, {"status": PipelineStage.CANCELLED.value})
            _add_log(pipeline_id, "Cancellation requested by user")
            return {"success": True, "message": "Cancellation requested"}
        return {"success": False, "message": f"Pipeline not running (status: {current})"}
    return {"success": False, "message": "Pipeline not found"}


# =============================================================================
# WORLD BUILDER PIPELINE
# =============================================================================

@router.post("/world-builder")
async def run_world_builder_pipeline(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Run the World Builder pipeline.

    Takes confirmed entities from ingestion and generates the complete
    world bible with progressive field population.
    """
    run_id = await _init_status(request.project_id, "world_builder", [
        "Load Confirmed Entities",
        "Generate World Context",
        "Generate Character Descriptions",
        "Generate Location Descriptions",
        "Generate Prop Descriptions",
        "Save World Config"
    ])

    from greenlight.core.worker import enqueue as _arq_enqueue
    enqueued = await _arq_enqueue(
        "run_world_builder_task",
        run_id,
        request.project_id,
        request.visual_style,
        request.style_notes,
        request.entity_filter,
    )
    if not enqueued:
        background_tasks.add_task(_execute_world_builder_pipeline, run_id, request)

    return PipelineResponse(
        success=True,
        message="World Builder pipeline started",
        pipeline_id=run_id,
    )


async def _execute_world_builder_pipeline(run_id: str, request: PipelineRequest):
    """Execute the world builder pipeline in the background (admin client)."""
    from greenlight.pipelines.world_builder import WorldBuilderPipeline

    tracker = await _create_cost_tracker(run_id, request.project_id, "world_builder")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        if _auto_checkpoint(request.project_id, "world_builder"):
            _add_log(run_id, "Archived existing world bible before regeneration")

        await ctx.setup(needed=[
            "ingestion/confirmed_entities.json",
            "ingestion/source_text.json",
        ])

        field_updates = []
        completed_fields = 0
        total_fields = [0]

        def field_callback(field_name: str, value: str, status: str):
            nonlocal completed_fields
            field_updates.append({
                "field": field_name,
                "value": value[:100] + "..." if len(value) > 100 else value,
                "status": status,
            })
            completed_fields += 1
            _set_field_progress(run_id, completed_fields, total_fields[0])
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {"current_item": field_name})
            _add_log(run_id, f"[OK] {field_name}")

        def update_total_fields(char_count: int, loc_count: int, prop_count: int):
            total_fields[0] = 11 + (char_count * 6) + (loc_count * 6) + (prop_count * 2)
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {"total_fields": total_fields[0]})
            _add_log(run_id, f"Will populate {total_fields[0]} fields ({char_count} chars, {loc_count} locs, {prop_count} props)")

        pipeline = WorldBuilderPipeline(
            project_path=ctx.project_path,
            visual_style=request.visual_style,
            log_callback=lambda msg: _add_log(run_id, msg),
            progress_callback=lambda p: None,
            field_callback=field_callback,
            total_fields_callback=update_total_fields,
        )

        _set_stage(run_id, "Load Confirmed Entities", PipelineStage.RUNNING.value)

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_back(outputs=["world_bible/world_config.json"])
            _add_log(run_id, f"World Bible complete! "
                    f"{result.get('characters', 0)} characters, "
                    f"{result.get('locations', 0)} locations, "
                    f"{result.get('props', 0)} props")
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {"field_updates": field_updates})
            # Status stays 'initializing' until reference images are all generated
            _complete(run_id, success=True)

            # Auto-start reference image generation
            _add_log(run_id, "Starting automatic reference image generation (nano-banana-2)...")
            from greenlight.core.worker import enqueue as _arq_enqueue
            enqueued = await _arq_enqueue(
                "run_auto_references_task",
                request.project_id,
                request.visual_style,
                "nano_banana",
            )
            if not enqueued:
                task = asyncio.create_task(_auto_generate_references(
                    project_id=request.project_id,
                    visual_style=request.visual_style,
                    image_model="nano_banana",
                ))
                _background_tasks.add(task)
                task.add_done_callback(_background_tasks.discard)
        else:
            _add_log(run_id, f"World Builder failed: {result.get('error')}")
            _get_admin_dal().update_project_status(request.project_id, "error")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _get_admin_dal().update_project_status(request.project_id, "error")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


async def _auto_generate_references(project_id: str, visual_style: str, image_model: str):
    """Auto-generate reference images after world builder completes."""
    from greenlight.pipelines.references import ReferencesPipeline

    ref_run_id = None
    ref_tracker = None
    ctx = PipelineContext(project_id, get_admin_client())
    try:
        ref_run_id = await _init_status(project_id, "auto_references", [
            "Character References",
            "Location References",
            "Prop References"
        ])
        ref_tracker = await _create_cost_tracker(ref_run_id, project_id, "auto_references")

        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=image_model,
            log_callback=lambda msg: _add_log(ref_run_id, msg),
            progress_callback=lambda p: _set_progress(ref_run_id, p),
            stage_callback=lambda name, status, msg=None: _set_stage(ref_run_id, name, status, msg),
        )
        pipeline.visual_style = visual_style

        result = await pipeline.run()

        if result.get("success"):
            await ctx.sync_reference_images()
            _add_log(ref_run_id, f"References complete! "
                    f"{result.get('characters', 0)} characters, "
                    f"{result.get('locations', 0)} locations, "
                    f"{result.get('props', 0)} props")
            _complete(ref_run_id, success=True)
            # All entity images generated — project is now ready
            _get_admin_dal().update_project_status(project_id, "ready")
        else:
            _add_log(ref_run_id, f"References failed: {result.get('error')}")
            _complete(ref_run_id, success=False, error=result.get("error", "Unknown error"))
            _get_admin_dal().update_project_status(project_id, "error")

    except Exception as e:
        if ref_run_id:
            _add_log(ref_run_id, f"Auto-reference error: {str(e)}")
            _complete(ref_run_id, success=False, error=str(e))
        _get_admin_dal().update_project_status(project_id, "error")
    finally:
        if ref_tracker:
            ref_tracker.save()
        await ctx.cleanup()


# =============================================================================
# REFERENCES PIPELINE
# =============================================================================

@router.post("/references")
async def run_references_pipeline(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """Run the References pipeline. Generates reference images for entities."""
    run_id = await _init_status(request.project_id, "references", [
        "Load World Config",
        "Character References",
        "Location References",
        "Prop References"
    ])

    from greenlight.core.worker import enqueue as _arq_enqueue
    enqueued = await _arq_enqueue(
        "run_references_task",
        run_id,
        request.project_id,
        request.visual_style,
        request.style_notes,
        request.entity_filter,
    )
    if not enqueued:
        background_tasks.add_task(_execute_references_pipeline, run_id, request)

    return PipelineResponse(
        success=True,
        message="References pipeline started",
        pipeline_id=run_id,
    )


async def _execute_references_pipeline(run_id: str, request: PipelineRequest):
    """Execute the references pipeline in the background."""
    from greenlight.pipelines.references import ReferencesPipeline

    tracker = await _create_cost_tracker(run_id, request.project_id, "references")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model="nano_banana_pro",
            entity_filter=request.entity_filter,
            log_callback=lambda msg: _add_log(run_id, msg),
            stage_callback=lambda name, status, msg=None: _set_stage(run_id, name, status, msg),
            progress_callback=lambda p: _set_progress(run_id, p),
        )

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_reference_images()
            _add_log(run_id, f"References complete! {result.get('generated', 0)} images generated.")
            _complete(run_id, success=True)
        else:
            _add_log(run_id, f"References pipeline failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


# =============================================================================
# REFERENCE IMAGE MANAGEMENT ENDPOINTS
# =============================================================================

@router.get("/references/{project_id}")
async def list_references(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List all reference images in a project."""
    dal = AsyncDAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    world_config = await dal.get_world_config(project_id)
    if not (world_config.get("characters") or world_config.get("locations") or world_config.get("props")):
        return {"success": False, "error": "No world_config found"}

    ref_files = set(storage.list_files("references", project_id))
    references = []

    for entity_type, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
        for entity in world_config.get(key, []):
            tag = entity.get("tag", "")
            filename = f"{tag}.png"
            has_ref = filename in ref_files
            references.append({
                "tag": tag,
                "name": entity.get("name", ""),
                "type": entity_type,
                "has_reference": has_ref,
                "url": storage.get_signed_url("references", f"{project_id}/{filename}") if has_ref else None,
            })

    return {
        "success": True,
        "references": references,
        "total": len(references),
        "generated": sum(1 for r in references if r["has_reference"]),
    }


@router.post("/references/{project_id}/regenerate/{tag}")
async def regenerate_reference(
    project_id: str,
    tag: str,
    user: UserContext = Depends(get_current_user),
):
    """Regenerate a single entity's reference image."""
    from greenlight.pipelines.references import ReferencesPipeline

    dal = AsyncDAL(get_user_client(user.access_token))
    world_config = await dal.get_world_config(project_id)

    entity_type = None
    for etype, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
        for entity in world_config.get(key, []):
            if entity.get("tag") == tag:
                entity_type = etype
                break
        if entity_type:
            break

    if not entity_type:
        return {"success": False, "error": f"Entity {tag} not found"}

    ctx = PipelineContext(project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(project_path=ctx.project_path, image_model="nano_banana_pro")
        result = await pipeline.generate_single(entity_type, tag)

        if result.get("success"):
            await ctx.sync_reference_images()
        return result
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


@router.post("/references/{project_id}/generate")
async def generate_single_reference(
    project_id: str,
    body: dict,
    user: UserContext = Depends(get_current_user),
):
    """Generate a single entity's reference image."""
    from greenlight.pipelines.references import ReferencesPipeline

    dal = AsyncDAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    tag = body.get("tag", "")
    overwrite = body.get("overwrite", False)

    if not tag:
        return {"success": False, "error": "tag is required"}

    world_config = await dal.get_world_config(project_id)

    entity_type = None
    for etype, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
        for entity in world_config.get(key, []):
            if entity.get("tag") == tag:
                entity_type = etype
                break
        if entity_type:
            break

    if not entity_type:
        return {"success": False, "error": f"Entity {tag} not found"}

    ref_files = set(storage.list_files("references", project_id))
    filename = f"{tag}.png"
    if filename in ref_files and not overwrite:
        url = storage.get_signed_url("references", f"{project_id}/{filename}")
        return {"success": True, "message": "Reference already exists", "url": url}

    ctx = PipelineContext(project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(project_path=ctx.project_path, image_model="nano_banana_pro")
        result = await pipeline.generate_single(entity_type, tag)

        if result.get("success"):
            await ctx.sync_reference_images()
        return result
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


@router.delete("/references/{project_id}/{tag}")
async def delete_reference(
    project_id: str,
    tag: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a reference image."""
    storage = StorageService(get_admin_client())
    try:
        storage.delete_image("references", f"{project_id}/{tag}.png")
        return {"success": True, "message": f"Deleted reference for {tag}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# PIPELINE VALIDATION ENDPOINT
# =============================================================================

@router.get("/validate/{project_id}")
async def validate_pipeline_readiness(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Validate what pipelines can be run based on current project state."""
    dal = AsyncDAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    project = await dal.get_project(project_id)
    if not project:
        return {"project_exists": False, "pipelines": {}}

    project_status = await dal.get_project_status(project_id)
    has_world_config = project_status.get("has_world_config", False)

    ingestion = await dal.get_ingestion_data(project_id)
    has_confirmed_entities = bool(ingestion.get("confirmed_entities"))

    ref_files = storage.list_files("references", project_id)
    has_references = len(ref_files) > 0

    upload_files = storage.list_files("uploads", project_id)
    has_uploads = len(upload_files) > 0

    pipelines = {
        "ingestion": {
            "ready": has_uploads,
            "missing_requirements": [] if has_uploads else ["uploads"],
            "complete": has_confirmed_entities,
        },
        "world_builder": {
            "ready": has_confirmed_entities,
            "missing_requirements": [] if has_confirmed_entities else ["confirmed_entities"],
            "complete": has_world_config,
        },
        "references": {
            "ready": has_world_config,
            "missing_requirements": [] if has_world_config else ["world_config"],
            "complete": has_references,
        },
    }

    return {"project_exists": True, "pipelines": pipelines}
