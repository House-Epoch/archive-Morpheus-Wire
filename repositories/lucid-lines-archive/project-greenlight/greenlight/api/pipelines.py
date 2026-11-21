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


# ---------------------------------------------------------------------------
# Module-level singleton — avoids re-instantiating StorageService per request
# ---------------------------------------------------------------------------

def _get_storage() -> StorageService:
    """Lazy singleton for admin storage."""
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = StorageService(get_admin_client())
    return _storage_instance

_storage_instance: StorageService | None = None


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


async def _add_log(run_id: str, message: str):
    """Add a log message to the pipeline run."""
    dal = AsyncDAL(get_admin_client())
    await dal.add_pipeline_log(run_id, message)


async def _set_stage(run_id: str, stage_name: str, status: str, message: str = None):
    """Update a stage's status within a pipeline run."""
    dal = AsyncDAL(get_admin_client())
    run = await dal.get_pipeline_status(run_id)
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
    await dal.update_pipeline_run(run_id, updates)


async def _set_progress(run_id: str, progress: float):
    """Update progress (0.0 to 1.0)."""
    dal = AsyncDAL(get_admin_client())
    await dal.update_pipeline_run(run_id, {
        "progress": min(1.0, max(0.0, progress)),
    })


async def _complete(run_id: str, success: bool = True, error: str = None):
    """Mark pipeline as complete."""
    dal = AsyncDAL(get_admin_client())
    if error:
        await dal.complete_pipeline_run(run_id, error=error)
    else:
        await dal.complete_pipeline_run(run_id)


async def _set_field_progress(run_id: str, completed_fields: int, total_fields: int):
    """Update field-based progress for World Builder."""
    dal = AsyncDAL(get_admin_client())
    updates = {
        "completed_fields": completed_fields,
        "total_fields": total_fields,
    }
    if total_fields > 0:
        updates["progress"] = min(0.95, 0.05 + (completed_fields / total_fields) * 0.90)
    await dal.update_pipeline_run(run_id, updates)


async def _auto_checkpoint(project_id: str, pipeline_name: str) -> bool:
    """Create an auto-checkpoint before running a pipeline if data exists."""
    dal = AsyncDAL(get_admin_client())

    has_data = False
    if pipeline_name == "world_builder":
        config = await dal.get_world_config(project_id)
        has_data = bool(config.get("characters") or config.get("locations") or config.get("props"))

    if has_data:
        try:
            await dal.create_checkpoint(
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
        if await _auto_checkpoint(request.project_id, "world_builder"):
            await _add_log(run_id, "Archived existing world bible before regeneration")

        await ctx.setup(needed=[
            "ingestion/confirmed_entities.json",
            "ingestion/source_text.json",
        ])

        field_updates = []
        completed_fields = 0
        total_fields = [0]

        async def field_callback(field_name: str, value: str, status: str):
            nonlocal completed_fields
            field_updates.append({
                "field": field_name,
                "value": value[:100] + "..." if len(value) > 100 else value,
                "status": status,
            })
            completed_fields += 1
            await _set_field_progress(run_id, completed_fields, total_fields[0])
            await dal.update_pipeline_run(run_id, {"current_item": field_name})
            await _add_log(run_id, f"[OK] {field_name}")

        async def update_total_fields(char_count: int, loc_count: int, prop_count: int):
            total_fields[0] = 11 + (char_count * 6) + (loc_count * 6) + (prop_count * 2)
            await dal.update_pipeline_run(run_id, {"total_fields": total_fields[0]})
            await _add_log(run_id, f"Will populate {total_fields[0]} fields ({char_count} chars, {loc_count} locs, {prop_count} props)")

        pipeline = WorldBuilderPipeline(
            project_path=ctx.project_path,
            visual_style=request.visual_style,
            log_callback=lambda msg: _add_log(run_id, msg),
            progress_callback=lambda p: None,
            field_callback=field_callback,
            total_fields_callback=update_total_fields,
        )

        await _set_stage(run_id, "Load Confirmed Entities", PipelineStage.RUNNING.value)

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_back(outputs=["world_bible/world_config.json"])
            await _add_log(run_id, f"World Bible complete! "
                    f"{result.get('characters', 0)} characters, "
                    f"{result.get('locations', 0)} locations, "
                    f"{result.get('props', 0)} props")
            await dal.update_pipeline_run(run_id, {"field_updates": field_updates})
            # Status stays 'initializing' until reference images are all generated
            await _complete(run_id, success=True)

            # Auto-start reference image generation
            await _add_log(run_id, "Starting automatic reference image generation...")
            from greenlight.core.worker import enqueue as _arq_enqueue
            enqueued = await _arq_enqueue(
                "run_auto_references_task",
                request.project_id,
                request.visual_style,
                "p_image",
                run_id,
            )
            if not enqueued:
                try:
                    task = asyncio.create_task(_auto_generate_references(
                        project_id=request.project_id,
                        visual_style=request.visual_style,
                        image_model="p_image",
                        parent_run_id=run_id,
                    ))
                    _background_tasks.add(task)
                    task.add_done_callback(_background_tasks.discard)
                except Exception as ref_err:
                    logger.error(f"Failed to start auto-references: {ref_err}")
                    await dal.update_project_status(request.project_id, "ready")
        else:
            await _add_log(run_id, f"World Builder failed: {result.get('error')}")
            await dal.update_project_status(request.project_id, "error")
            await _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        await _add_log(run_id, f"Error: {str(e)}")
        await dal.update_project_status(request.project_id, "error")
        await _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


async def _auto_generate_references(
    project_id: str, visual_style: str, image_model: str,
    parent_run_id: str | None = None,
):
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

        # Link auto-references pipeline back to the parent world builder run
        # so the frontend can discover and poll it.
        if parent_run_id:
            admin_dal = AsyncDAL(get_admin_client())
            await admin_dal.update_pipeline_run(parent_run_id, {
                "linked_ref_pipeline_id": ref_run_id,
            })

        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=image_model,
            log_callback=lambda msg: asyncio.create_task(_add_log(ref_run_id, msg)),
            progress_callback=lambda p: asyncio.create_task(_set_progress(ref_run_id, p)),
            stage_callback=lambda name, status, msg=None: asyncio.create_task(_set_stage(ref_run_id, name, status, msg)),
        )
        pipeline.visual_style = visual_style

        result = await pipeline.run()

        if result.get("success"):
            # Before syncing, check which entities the user has already uploaded
            # images for (userUploaded flag in world config). Skip those to
            # avoid overwriting user uploads with auto-generated images.
            skip_tags: set[str] = set()
            try:
                admin_dal = AsyncDAL(get_admin_client())
                fresh_config = await admin_dal.get_world_config(project_id)
                for category in ["characters", "locations", "props"]:
                    for entity in fresh_config.get(category, []):
                        if entity.get("userUploaded"):
                            skip_tags.add(entity["tag"])
                if skip_tags:
                    _add_log(ref_run_id, f"Skipping sync for user-uploaded entities: {', '.join(sorted(skip_tags))}")
            except Exception as e:
                logger.warning(f"Could not check userUploaded flags: {e}")

            await ctx.sync_reference_images(skip_tags=skip_tags or None)
            await _add_log(ref_run_id, f"References complete! "
                    f"{result.get('characters', 0)} characters, "
                    f"{result.get('locations', 0)} locations, "
                    f"{result.get('props', 0)} props")
            await _complete(ref_run_id, success=True)
            # All entity images generated — project is now ready
            await dal.update_project_status(project_id, "ready")
        else:
            await _add_log(ref_run_id, f"References failed: {result.get('error')}")
            await _complete(ref_run_id, success=False, error=result.get("error", "Unknown error"))
            await dal.update_project_status(project_id, "error")

    except Exception as e:
        if ref_run_id:
            await _add_log(ref_run_id, f"Auto-reference error: {str(e)}")
            await _complete(ref_run_id, success=False, error=str(e))
        await dal.update_project_status(project_id, "error")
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
            image_model="p_image",
            entity_filter=request.entity_filter,
            log_callback=lambda msg: asyncio.create_task(_add_log(run_id, msg)),
            stage_callback=lambda name, status, msg=None: asyncio.create_task(_set_stage(run_id, name, status, msg)),
            progress_callback=lambda p: asyncio.create_task(_set_progress(run_id, p)),
        )

        result = await pipeline.run()

        if result["success"]:
            # Check for user-uploaded entities to avoid overwriting them
            skip_tags: set[str] = set()
            try:
                admin_dal = AsyncDAL(get_admin_client())
                fresh_config = await admin_dal.get_world_config(request.project_id)
                for category in ["characters", "locations", "props"]:
                    for entity in fresh_config.get(category, []):
                        if entity.get("userUploaded"):
                            skip_tags.add(entity["tag"])
                if skip_tags:
                    _add_log(run_id, f"Skipping sync for user-uploaded entities: {', '.join(sorted(skip_tags))}")
            except Exception as e:
                logger.warning(f"Could not check userUploaded flags: {e}")

            await ctx.sync_reference_images(skip_tags=skip_tags or None)
            await _add_log(run_id, f"References complete! {result.get('generated', 0)} images generated.")
            await _complete(run_id, success=True)
        else:
            await _add_log(run_id, f"References pipeline failed: {result.get('error')}")
            await _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        await _add_log(run_id, f"Error: {str(e)}")
        await _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


# =============================================================================
# REFERENCE IMAGE MANAGEMENT ENDPOINTS
# =============================================================================

@router.delete("/references/{project_id}/{tag}")
async def delete_reference(
    project_id: str,
    tag: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a reference image."""
    storage = _get_storage()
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
    storage = _get_storage()

    project = await dal.get_project(project_id)
    if not project:
        return {"project_exists": False, "pipelines": {}}

    # Fetch independent data in parallel
    project_status, ingestion, ref_files, upload_files = await asyncio.gather(
        dal.get_project_status(project_id),
        dal.get_ingestion_data(project_id),
        asyncio.to_thread(storage.list_files, "references", project_id),
        asyncio.to_thread(storage.list_files, "uploads", project_id),
    )

    has_world_config = project_status.get("has_world_config", False)
    has_confirmed_entities = bool(ingestion.get("confirmed_entities"))
    has_references = len(ref_files) > 0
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
