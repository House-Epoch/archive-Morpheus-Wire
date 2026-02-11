"""
Pipelines API router.

Handles all pipeline operations: writer, director, references, storyboard.
All data persistence uses Supabase via the DAL and PipelineContext adapter.

Auth pattern:
- User-facing endpoints: DAL(get_user_client(user.access_token)) for RLS
- Background tasks:      DAL(get_admin_client()) to bypass RLS
"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Hold strong references to background tasks to prevent GC
_background_tasks: set[asyncio.Task] = set()

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, field_validator

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.cost_tracker import CostTracker
from greenlight.core.dal import DAL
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
    llm: str = "claude-haiku-4.5"
    image_model: str = "flux_2_pro"
    max_frames: Optional[int] = None
    media_type: str = "standard"
    visual_style: str = "live_action"
    style_notes: str = ""
    scene_filter: Optional[list[int]] = None  # Generate only specific scenes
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


class SelectVariantRequest(BaseModel):
    """Request to select an outline variant."""
    project_id: str
    variant_key: str


class UpdateBeatsRequest(BaseModel):
    """Request to update outline beats."""
    project_id: str
    beats: list[str] = []


class ConfirmOutlineRequest(BaseModel):
    """Request to confirm an outline."""
    project_id: str


class GenerateImageRequest(BaseModel):
    """Request to generate a single storyboard image."""
    project_id: str
    frame_id: str
    prompt: str
    model: str = "nano_banana_pro"  # nano_banana, nano_banana_pro, flux_2_pro
    aspect_ratio: str = "16:9"
    resolution: str = "2K"  # 1K, 2K, 4K (for Nano Banana Pro)
    reference_tags: list[str] = []  # Entity tags to include as references
    style_suffix: str = ""  # Additional style instructions


class EditImageRequest(BaseModel):
    """Request to edit/correct an existing storyboard image."""
    project_id: str
    frame_id: str
    edit_instruction: str  # What to change (semantic masking)
    model: str = "nano_banana_pro"
    additional_references: list[str] = []  # Extra reference images for the edit


# =============================================================================
# STATUS TRACKING HELPERS (DAL-backed, admin client for background tasks)
# =============================================================================

def _get_admin_dal() -> DAL:
    """Get a DAL instance using admin client (for background tasks)."""
    return DAL(get_admin_client())


def _init_status(project_id: str, pipeline_type: str, stages: list[str]) -> str:
    """Initialize pipeline status in the database. Returns the run ID."""
    dal = _get_admin_dal()
    stage_records = [{"name": s, "status": PipelineStage.PENDING.value} for s in stages]
    run_id = dal.create_pipeline_run(
        project_id=project_id,
        pipeline_type=pipeline_type,
        stages=stage_records,
    )
    dal.update_pipeline_run(run_id, {
        "status": PipelineStage.RUNNING.value,
        "progress": 0.0,
        "started_at": datetime.now().isoformat(),
    })
    dal.add_pipeline_log(run_id, f"Starting {pipeline_type} pipeline...")
    return run_id


def _create_cost_tracker(run_id: str, project_id: str, pipeline_type: str) -> CostTracker:
    """Create a CostTracker for a pipeline run, resolving user_id from the project."""
    user_id = ""
    try:
        dal = _get_admin_dal()
        project = dal.get_project(project_id)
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
        # Reserve 5% for init and 5% for save
        updates["progress"] = 0.05 + (completed_fields / total_fields) * 0.90
    dal.update_pipeline_run(run_id, updates)


def _set_item_progress(run_id: str, completed: int, total: int, current_item: str = None):
    """Update item-based progress (for Storyboard frames, etc.)."""
    dal = _get_admin_dal()
    updates = {
        "completed_items": completed,
        "total_items": total,
    }
    if current_item:
        updates["current_item"] = current_item
    if total > 0:
        # Reserve 10% for init and 5% for save
        updates["progress"] = 0.10 + (completed / total) * 0.85
    dal.update_pipeline_run(run_id, updates)


def _set_time_based_progress(run_id: str, estimated_duration_s: int = None):
    """Set time-based progress that pauses at 93% until completion.

    Used for Director pipeline where we can't easily track individual items.
    """
    dal = _get_admin_dal()
    run = dal.get_pipeline_status(run_id)
    if not run:
        return

    updates = {}

    if estimated_duration_s:
        updates["estimated_duration_s"] = estimated_duration_s

    est_duration = run.get("estimated_duration_s", estimated_duration_s or 120)
    started_at = run.get("started_at")

    if started_at:
        start_time = datetime.fromisoformat(started_at)
        # Use timezone-aware now() if the DB timestamp is timezone-aware
        now = datetime.now(start_time.tzinfo) if start_time.tzinfo else datetime.now()
        elapsed = (now - start_time).total_seconds()

        if elapsed < est_duration:
            raw_progress = elapsed / est_duration
            updates["progress"] = min(0.93, raw_progress * 0.93)
        else:
            updates["progress"] = 0.93

    if updates:
        dal.update_pipeline_run(run_id, updates)


def _auto_checkpoint(project_id: str, pipeline_name: str) -> bool:
    """Create an auto-checkpoint before running a pipeline if data exists."""
    dal = _get_admin_dal()

    has_data = False
    if pipeline_name == "world_builder":
        config = dal.get_world_config(project_id)
        has_data = bool(config.get("characters") or config.get("locations") or config.get("props"))
    elif pipeline_name == "director":
        script = dal.get_visual_script(project_id)
        has_data = bool(script.get("scenes"))
    elif pipeline_name == "outline":
        outline = dal.get_confirmed_outline(project_id)
        has_data = bool(outline)
    elif pipeline_name == "storyboard":
        storage = StorageService(get_admin_client())
        frames = storage.list_files("storyboard", project_id)
        has_data = len(frames) > 0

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
    dal = DAL(get_user_client(user.access_token))
    runs = dal.get_active_pipelines()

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
    dal = DAL(get_user_client(user.access_token))

    result = (
        dal.client.table("pipeline_runs")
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
    dal = DAL(get_user_client(user.access_token))
    run = dal.get_pipeline_status(pipeline_id)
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
    dal = DAL(get_user_client(user.access_token))
    run = dal.get_pipeline_status(pipeline_id)
    if run:
        current = run.get("status", "")
        if current in ["initializing", "running"]:
            # Use admin DAL to update since background task owns the row
            admin_dal = _get_admin_dal()
            admin_dal.update_pipeline_run(pipeline_id, {"status": PipelineStage.CANCELLED.value})
            _add_log(pipeline_id, "Cancellation requested by user")
            return {"success": True, "message": "Cancellation requested"}
        return {"success": False, "message": f"Pipeline not running (status: {current})"}
    return {"success": False, "message": "Pipeline not found"}


# =============================================================================
# WRITER PIPELINE
# =============================================================================

@router.post("/writer")
async def run_writer_pipeline(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Run the Writer pipeline.

    Generates world config and script from pitch.
    """
    run_id = _init_status(request.project_id, "writer", [
        "Load Pitch",
        "Extract World Config",
        "Generate Script",
        "Save Outputs"
    ])

    background_tasks.add_task(
        _execute_writer_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="Writer pipeline started",
        pipeline_id=run_id,
    )


async def _execute_writer_pipeline(run_id: str, request: PipelineRequest):
    """Execute the writer pipeline in the background (admin client)."""
    from greenlight.pipelines.writer import WriterPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "writer")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/pitch.md"])

        pipeline = WriterPipeline(
            project_path=ctx.project_path,
            llm_model=request.llm,
            visual_style=request.visual_style,
            style_notes=request.style_notes,
            media_type=request.media_type,
            log_callback=lambda msg: _add_log(run_id, msg),
            stage_callback=lambda name, status, msg=None: _set_stage(run_id, name, status, msg),
            progress_callback=lambda p: _set_progress(run_id, p),
        )

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_back(outputs=[
                "world_bible/world_config.json",
            ])
            _add_log(run_id, "Writer pipeline complete!")
            _complete(run_id, success=True)
        else:
            _add_log(run_id, f"Writer pipeline failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


# =============================================================================
# DIRECTOR PIPELINE
# =============================================================================

@router.post("/director")
async def run_director_pipeline(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Run the Director pipeline.

    Transforms confirmed outline beats into visual frames with cinematic prompts.
    Each beat becomes a scene with 2-5 frames for image generation.
    """
    run_id = _init_status(request.project_id, "director", [
        "Load Confirmed Outline",
        "Load World Config",
        "Generate Frames",
        "Save Outputs"
    ])

    background_tasks.add_task(
        _execute_director_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="Director pipeline started",
        pipeline_id=run_id,
    )


async def _execute_director_pipeline(run_id: str, request: PipelineRequest):
    """Execute the director pipeline in the background (admin client)."""
    from greenlight.pipelines.director import DirectorPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "director")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        # Auto-checkpoint existing data before regenerating
        if _auto_checkpoint(request.project_id, "director"):
            _add_log(run_id, "Archived existing visual script before regeneration")

        await ctx.setup(needed=[
            "outlines/confirmed_outline.json",
            "world_bible/world_config.json",
        ])

        def scene_callback(scene_num: int, total: int, message: str = None):
            """Track scene-by-scene progress (single source of truth for progress)."""
            progress = min(0.93, 0.05 + (scene_num / max(total, 1)) * 0.88)
            _set_progress(run_id, progress)
            if message:
                _add_log(run_id, f"[Scene {scene_num}/{total}] {message}")
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {
                "current_item": f"Scene {scene_num}/{total}",
                "completed_items": scene_num,
                "total_items": total,
            })

        pipeline = DirectorPipeline(
            project_path=ctx.project_path,
            llm_model=request.llm,
            max_frames=request.max_frames,
            log_callback=lambda msg: _add_log(run_id, msg),
            stage_callback=lambda name, status, msg=None: _set_stage(run_id, name, status, msg),
            progress_callback=lambda p: None,  # Ignore pipeline-class progress; scene_callback drives it
            scene_callback=scene_callback,
        )

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_back(outputs=[
                "storyboard/visual_script.json",
            ])
            _add_log(run_id, f"Director complete! {result.get('total_frames', 0)} frames generated.")
            _complete(run_id, success=True)
        else:
            _add_log(run_id, f"Director pipeline failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _complete(run_id, success=False, error=str(e))
        _add_log(run_id, f"Error: {str(e)}")
    finally:
        tracker.save()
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
    """
    Run the References pipeline.

    Generates reference images for characters, locations, and props.
    """
    run_id = _init_status(request.project_id, "references", [
        "Load World Config",
        "Character References",
        "Location References",
        "Prop References"
    ])

    background_tasks.add_task(
        _execute_references_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="References pipeline started",
        pipeline_id=run_id,
    )


async def _execute_references_pipeline(run_id: str, request: PipelineRequest):
    """Execute the references pipeline in the background (admin client)."""
    from greenlight.pipelines.references import ReferencesPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "references")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=request.image_model,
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
# STORYBOARD PIPELINE
# =============================================================================

@router.post("/storyboard")
async def run_storyboard_pipeline(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Run the Storyboard pipeline.

    Generates storyboard images from visual script.
    """
    run_id = _init_status(request.project_id, "storyboard", [
        "Load Visual Script",
        "Prepare Prompts",
        "Generate Images",
        "Save Outputs"
    ])

    background_tasks.add_task(
        _execute_storyboard_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="Storyboard pipeline started",
        pipeline_id=run_id,
    )


async def _execute_storyboard_pipeline(run_id: str, request: PipelineRequest):
    """Execute the storyboard pipeline in the background (admin client)."""
    from greenlight.pipelines.storyboard import StoryboardPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "storyboard")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        # Auto-checkpoint existing frames before regenerating
        if _auto_checkpoint(request.project_id, "storyboard"):
            _add_log(run_id, "Archived existing storyboard frames before regeneration")

        await ctx.setup(needed=[
            "storyboard/visual_script.json",
            "storyboard/prompts.json",
            "world_bible/world_config.json",
        ])
        await ctx.download_all_references()

        def update_item_progress(completed: int, total: int, current: str = None):
            _set_item_progress(run_id, completed, total, current)
            if current:
                _add_log(run_id, f"[Frame {completed}/{total}] {current}")

        pipeline = StoryboardPipeline(
            project_path=ctx.project_path,
            image_model=request.image_model,
            max_frames=request.max_frames,
            scene_filter=request.scene_filter,
            log_callback=lambda msg: _add_log(run_id, msg),
            stage_callback=lambda name, status, msg=None: _set_stage(run_id, name, status, msg),
            progress_callback=lambda p: None,  # Ignore pipeline-class progress; item_callback drives it
            item_callback=update_item_progress,
        )

        # Check for cancellation during execution
        def check_cancelled():
            dal = _get_admin_dal()
            run = dal.get_pipeline_status(run_id)
            return run and run.get("status") == PipelineStage.CANCELLED.value

        result = await pipeline.run(check_cancelled=check_cancelled)

        if result.get("cancelled"):
            _add_log(run_id, f"Storyboard cancelled after {result.get('completed', 0)} frames.")
            _complete(run_id, success=False, error="Cancelled by user")
        elif result["success"]:
            await ctx.sync_generated_images()
            _add_log(run_id, f"Storyboard complete! {result.get('completed', 0)}/{result.get('total', 0)} frames generated.")
            _complete(run_id, success=True)
        else:
            _add_log(run_id, f"Storyboard pipeline failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


# =============================================================================
# OUTLINE GENERATOR PIPELINE
# =============================================================================

@router.post("/outline-generator")
async def run_outline_generator(
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Generate 3 story outline variants from world_config.json.

    Each variant uses a different narrative approach:
    - Dramatic Arc: Classic three-act structure
    - Mystery Unfolding: Revelation-based progression
    - Character Journey: Internal transformation focus

    Requires: world_config.json from World Builder phase.
    Outputs: outline_variants.json with 3 variants for user selection.
    """
    run_id = _init_status(request.project_id, "outline_generator", [
        "Load World Config",
        "Generate Dramatic Arc",
        "Generate Mystery Unfolding",
        "Generate Character Journey",
        "Save Variants"
    ])

    background_tasks.add_task(
        _execute_outline_generator,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="Outline Generator started",
        pipeline_id=run_id,
    )


async def _execute_outline_generator(run_id: str, request: PipelineRequest):
    """Execute the outline generator pipeline in the background (admin client)."""
    from greenlight.pipelines.outline_generator import OutlineGeneratorPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "outline_generator")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        # Set estimated duration for time-based progress (outline gen typically takes 30-60s)
        _set_time_based_progress(run_id, estimated_duration_s=45)

        # Auto-checkpoint existing outline before regenerating
        if _auto_checkpoint(request.project_id, "outline"):
            _add_log(run_id, "Archived existing outline before regeneration")

        await ctx.setup(needed=["world_bible/world_config.json"])

        # Track variant completion
        variants_completed = [0]  # Use list for closure access

        def variant_callback(name: str, description: str, beats: list):
            variants_completed[0] += 1
            _add_log(run_id, f"[OK] {name}: {len(beats)} beats")
            progress = min(0.90, 0.10 + (variants_completed[0] / 3) * 0.80)
            _set_progress(run_id, progress)

        pipeline = OutlineGeneratorPipeline(
            project_path=ctx.project_path,
            log_callback=lambda msg: _add_log(run_id, msg),
            progress_callback=lambda p: None,  # Ignore pipeline-class progress; variant_callback drives it
            variant_callback=variant_callback,
        )

        _set_stage(run_id, "Load World Config", PipelineStage.RUNNING.value)

        result = await pipeline.run()

        if result["success"]:
            await ctx.sync_back(outputs=["outlines/outline_variants.json"])
            variants_info = result.get("variants", {})
            total_beats = sum(v.get("beat_count", 0) for v in variants_info.values())
            _add_log(run_id, f"Generated 3 variants with {total_beats} total beats")
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {"variants": variants_info})
            _complete(run_id, success=True)
        else:
            _add_log(run_id, f"Outline generation failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


# =============================================================================
# OUTLINE MANAGEMENT ENDPOINTS (user-scoped DAL)
# =============================================================================

@router.get("/outlines/{project_id}")
async def get_outline_variants(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the generated outline variants for selection."""
    dal = DAL(get_user_client(user.access_token))
    data = dal.get_outlines(project_id)

    if not data.get("variants"):
        return {
            "success": False,
            "error": "No outlines found. Run outline generator first.",
        }

    return {
        "success": True,
        "data": data,
    }


@router.post("/outlines/select")
async def select_outline_variant(
    request: SelectVariantRequest,
    user: UserContext = Depends(get_current_user),
):
    """Select a variant as the starting point for editing."""
    dal = DAL(get_user_client(user.access_token))
    data = dal.get_outlines(request.project_id)

    if not data.get("variants"):
        return {"success": False, "error": "No outlines found"}

    variant_key = request.variant_key
    if variant_key not in data.get("variants", {}):
        return {"success": False, "error": f"Unknown variant: {variant_key}"}

    # Set selected variant and copy beats to confirmed_beats
    data["selected_variant"] = variant_key
    data["confirmed_beats"] = data["variants"][variant_key]["beats"].copy()
    data["status"] = "editing"

    dal.save_outlines(request.project_id, data)

    return {
        "success": True,
        "message": f"Selected {variant_key} variant",
        "beats": data["confirmed_beats"],
    }


@router.post("/outlines/update-beats")
async def update_outline_beats(
    request: UpdateBeatsRequest,
    user: UserContext = Depends(get_current_user),
):
    """Update the confirmed beats (after user editing)."""
    dal = DAL(get_user_client(user.access_token))
    data = dal.get_outlines(request.project_id)

    if not data.get("variants"):
        return {"success": False, "error": "No outlines found"}

    data["confirmed_beats"] = request.beats
    data["status"] = "editing"

    dal.save_outlines(request.project_id, data)

    return {
        "success": True,
        "message": f"Updated {len(request.beats)} beats",
    }


@router.post("/outlines/confirm")
async def confirm_outline(
    request: ConfirmOutlineRequest,
    user: UserContext = Depends(get_current_user),
):
    """Confirm the outline and prepare for Director pipeline."""
    dal = DAL(get_user_client(user.access_token))
    data = dal.get_outlines(request.project_id)

    if not data.get("variants"):
        return {"success": False, "error": "No outlines found"}

    if not data.get("confirmed_beats"):
        return {"success": False, "error": "No beats to confirm. Select a variant first."}

    # Mark as confirmed
    now = datetime.now().isoformat()
    data["status"] = "confirmed"
    data["confirmed_at"] = now

    dal.save_outlines(request.project_id, data)

    # Save a clean confirmed_outline for Director
    confirmed_outline = {
        "title": data.get("title", "Untitled"),
        "beats": data["confirmed_beats"],
        "confirmed_at": now,
    }
    dal.save_confirmed_outline(request.project_id, confirmed_outline)

    return {
        "success": True,
        "message": f"Outline confirmed with {len(data['confirmed_beats'])} beats",
    }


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

    Requires: confirmed_entities.json from ingestion phase.
    Outputs: world_config.json in world_bible directory.
    """
    run_id = _init_status(request.project_id, "world_builder", [
        "Load Confirmed Entities",
        "Generate World Context",
        "Generate Character Descriptions",
        "Generate Location Descriptions",
        "Generate Prop Descriptions",
        "Save World Config"
    ])

    background_tasks.add_task(
        _execute_world_builder_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message="World Builder pipeline started",
        pipeline_id=run_id,
    )


async def _execute_world_builder_pipeline(run_id: str, request: PipelineRequest):
    """Execute the world builder pipeline in the background (admin client)."""
    from greenlight.pipelines.world_builder import WorldBuilderPipeline

    tracker = _create_cost_tracker(run_id, request.project_id, "world_builder")
    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        # Auto-checkpoint existing data before regenerating
        if _auto_checkpoint(request.project_id, "world_builder"):
            _add_log(run_id, "Archived existing world bible before regeneration")

        await ctx.setup(needed=["ingestion/confirmed_entities.json"])

        # Track field updates for real-time UI
        field_updates = []
        completed_fields = 0

        # Will be updated once we load the entities
        total_fields = [0]  # Use list to allow modification in closure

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
            """Calculate total fields to populate based on entity counts."""
            # World context: 10 fields
            # Characters: 4 fields each (appearance, clothing, personality, summary)
            # Locations: 5 fields each (description, view_north/east/south/west)
            # Props: 1 field each (description)
            total_fields[0] = 10 + (char_count * 4) + (loc_count * 5) + prop_count
            dal = _get_admin_dal()
            dal.update_pipeline_run(run_id, {"total_fields": total_fields[0]})
            _add_log(run_id, f"Will populate {total_fields[0]} fields ({char_count} chars, {loc_count} locs, {prop_count} props)")

        pipeline = WorldBuilderPipeline(
            project_path=ctx.project_path,
            visual_style=request.visual_style,
            log_callback=lambda msg: _add_log(run_id, msg),
            progress_callback=lambda p: None,  # Ignore pipeline-class progress; field_callback drives it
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
            _complete(run_id, success=True)

            # Auto-start reference image generation in background
            _add_log(run_id, "Starting automatic reference image generation...")
            task = asyncio.create_task(_auto_generate_references(
                project_id=request.project_id,
                visual_style=request.visual_style,
                image_model=request.image_model or "z_image_turbo",
            ))
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
        else:
            _add_log(run_id, f"World Builder failed: {result.get('error')}")
            _complete(run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        _add_log(run_id, f"Error: {str(e)}")
        _complete(run_id, success=False, error=str(e))
    finally:
        tracker.save()
        await ctx.cleanup()


async def _auto_generate_references(project_id: str, visual_style: str, image_model: str):
    """Auto-generate reference images after world builder completes (admin client)."""
    from greenlight.pipelines.references import ReferencesPipeline

    ref_run_id = None
    ref_tracker = None
    ctx = PipelineContext(project_id, get_admin_client())
    try:
        ref_run_id = _init_status(project_id, "auto_references", [
            "Character References",
            "Location References",
            "Prop References"
        ])

        ref_tracker = _create_cost_tracker(ref_run_id, project_id, "auto_references")

        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        def log_callback(msg: str):
            _add_log(ref_run_id, msg)

        def progress_callback(p: float):
            _set_progress(ref_run_id, p)

        def stage_callback(name: str, status: str, msg: str = None):
            _set_stage(ref_run_id, name, status, msg)

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=image_model,
            log_callback=log_callback,
            progress_callback=progress_callback,
            stage_callback=stage_callback,
        )

        pipeline.visual_style = visual_style

        _add_log(ref_run_id, "Starting automatic reference generation...")

        result = await pipeline.run()

        if result.get("success"):
            await ctx.sync_reference_images()
            _add_log(ref_run_id, f"References complete! "
                    f"{result.get('characters', 0)} characters, "
                    f"{result.get('locations', 0)} locations, "
                    f"{result.get('props', 0)} props")
            _complete(ref_run_id, success=True)
        else:
            _add_log(ref_run_id, f"References failed: {result.get('error')}")
            _complete(ref_run_id, success=False, error=result.get("error", "Unknown error"))

    except Exception as e:
        if ref_run_id:
            _add_log(ref_run_id, f"Auto-reference error: {str(e)}")
            _complete(ref_run_id, success=False, error=str(e))
    finally:
        if ref_tracker:
            ref_tracker.save()
        await ctx.cleanup()


# =============================================================================
# STORYBOARD SCENE/FRAME ENDPOINTS
# =============================================================================

@router.post("/storyboard/scene/{scene_number}")
async def run_storyboard_scene(
    scene_number: int,
    request: PipelineRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> PipelineResponse:
    """
    Generate storyboard for a single scene.

    Useful for chunked generation - generate one scene at a time.
    """
    # Override scene_filter to target specific scene
    request.scene_filter = [scene_number]

    run_id = _init_status(request.project_id, f"storyboard_scene_{scene_number}", [
        "Load Visual Script",
        "Prepare References",
        "Generate Images",
        "Save Outputs"
    ])

    background_tasks.add_task(
        _execute_storyboard_pipeline,
        run_id,
        request,
    )

    return PipelineResponse(
        success=True,
        message=f"Storyboard generation started for scene {scene_number}",
        pipeline_id=run_id,
    )


@router.post("/storyboard/frame/{frame_id}")
async def regenerate_storyboard_frame(
    frame_id: str,
    project_id: str = "",
    image_model: str = "flux_2_pro",
    force: bool = True,
    user: UserContext = Depends(get_current_user),
):
    """
    Regenerate a single storyboard frame.

    Useful for regenerating specific frames after prompt edits.
    Set force=True to regenerate even if image exists.
    """
    from greenlight.pipelines.storyboard import StoryboardPipeline

    if not project_id:
        return {"success": False, "error": "project_id is required"}

    ctx = PipelineContext(project_id, get_admin_client())
    try:
        await ctx.setup(needed=[
            "storyboard/visual_script.json",
            "storyboard/prompts.json",
            "world_bible/world_config.json",
        ])
        await ctx.download_all_references()

        pipeline = StoryboardPipeline(
            project_path=ctx.project_path,
            image_model=image_model,
        )

        result = await pipeline.generate_single_frame(frame_id, force=force)

        if result.get("success"):
            await ctx.sync_generated_images()

        return result

    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


# =============================================================================
# PROMPT EDITING ENDPOINTS (user-scoped DAL)
# =============================================================================

@router.get("/prompts/{project_id}")
async def get_prompts(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Get frame prompts for editing.

    Returns prompts from storyboard_prompts table if they exist,
    otherwise generates from visual_script.
    """
    dal = DAL(get_user_client(user.access_token))

    # Try saved prompts first (user-edited version)
    prompts = dal.get_prompts(project_id)
    if prompts:
        return {
            "success": True,
            "source": "prompts",
            "prompts": prompts,
        }

    # Fall back to visual script
    vs = dal.get_visual_script(project_id)
    if vs.get("frames"):
        prompts = [
            {
                "frame_id": f.get("frame_id", ""),
                "scene_number": f.get("scene_number", 1),
                "prompt": f.get("prompt", ""),
                "visual_description": f.get("visual_description", ""),
                "camera_notation": f.get("camera_notation", ""),
                "tags": f.get("tags", {}),
                "location_direction": f.get("location_direction", "NORTH"),
            }
            for f in vs["frames"]
        ]

        return {
            "success": True,
            "source": "visual_script",
            "prompts": prompts,
        }

    return {
        "success": False,
        "error": "No visual script found. Run Director pipeline first.",
    }


@router.put("/prompts/{project_id}")
async def save_prompts(
    project_id: str,
    body: dict,
    user: UserContext = Depends(get_current_user),
):
    """
    Save edited prompts.

    Saves to storyboard_prompts table which takes priority over visual_script
    for storyboard generation.
    """
    dal = DAL(get_user_client(user.access_token))

    prompts = body.get("prompts", [])
    if not prompts:
        return {"success": False, "error": "No prompts provided"}

    try:
        dal.save_prompts(project_id, prompts)
        return {
            "success": True,
            "message": f"Saved {len(prompts)} prompts",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.put("/prompts/{project_id}/frame/{frame_id}")
async def update_single_prompt(
    project_id: str,
    frame_id: str,
    body: dict,
    user: UserContext = Depends(get_current_user),
):
    """
    Update a single frame's prompt.

    Updates the prompt in the storyboard_prompts table (creates if doesn't exist).
    """
    dal = DAL(get_user_client(user.access_token))

    # Load existing prompts or create from visual_script
    prompts = dal.get_prompts(project_id)
    if not prompts:
        vs = dal.get_visual_script(project_id)
        if vs.get("frames"):
            prompts = [
                {
                    "frame_id": f.get("frame_id", ""),
                    "scene_number": f.get("scene_number", 1),
                    "prompt": f.get("prompt", ""),
                    "tags": f.get("tags", {}),
                    "location_direction": f.get("location_direction", "NORTH"),
                }
                for f in vs.get("frames", [])
            ]
        else:
            return {"success": False, "error": "No prompts or visual_script found"}

    # Find and update the frame
    updated = False
    for prompt in prompts:
        if prompt.get("frame_id") == frame_id:
            if "prompt" in body:
                prompt["prompt"] = body["prompt"]
            if "tags" in body:
                prompt["tags"] = body["tags"]
            updated = True
            break

    if not updated:
        return {"success": False, "error": f"Frame {frame_id} not found"}

    dal.save_prompts(project_id, prompts)

    return {
        "success": True,
        "message": f"Updated prompt for {frame_id}",
    }


# =============================================================================
# REFERENCE IMAGE MANAGEMENT ENDPOINTS (user-scoped DAL + admin StorageService)
# =============================================================================

@router.get("/references/{project_id}")
async def list_references(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    List all reference images in a project.

    Returns list of entity tags with their reference image status.
    """
    dal = DAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    world_config = dal.get_world_config(project_id)
    if not (world_config.get("characters") or world_config.get("locations") or world_config.get("props")):
        return {"success": False, "error": "No world_config found"}

    # Get list of existing reference images from storage
    ref_files = set(storage.list_files("references", project_id))

    references = []

    # Check characters
    for char in world_config.get("characters", []):
        tag = char.get("tag", "")
        filename = f"{tag}.png"
        has_ref = filename in ref_files
        references.append({
            "tag": tag,
            "name": char.get("name", ""),
            "type": "character",
            "has_reference": has_ref,
            "url": storage.get_signed_url("references", f"{project_id}/{filename}") if has_ref else None,
        })

    # Check locations
    for loc in world_config.get("locations", []):
        tag = loc.get("tag", "")
        filename = f"{tag}.png"
        has_ref = filename in ref_files
        references.append({
            "tag": tag,
            "name": loc.get("name", ""),
            "type": "location",
            "has_reference": has_ref,
            "url": storage.get_signed_url("references", f"{project_id}/{filename}") if has_ref else None,
        })

    # Check props
    for prop in world_config.get("props", []):
        tag = prop.get("tag", "")
        filename = f"{tag}.png"
        has_ref = filename in ref_files
        references.append({
            "tag": tag,
            "name": prop.get("name", ""),
            "type": "prop",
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
    image_model: str = "z_image_turbo",
    user: UserContext = Depends(get_current_user),
):
    """
    Regenerate a single entity's reference image.

    Deletes existing reference and generates a new one.
    """
    from greenlight.pipelines.references import ReferencesPipeline

    dal = DAL(get_user_client(user.access_token))
    world_config = dal.get_world_config(project_id)

    # Determine entity type
    entity_type = None
    for char in world_config.get("characters", []):
        if char.get("tag") == tag:
            entity_type = "character"
            break
    if not entity_type:
        for loc in world_config.get("locations", []):
            if loc.get("tag") == tag:
                entity_type = "location"
                break
    if not entity_type:
        for prop in world_config.get("props", []):
            if prop.get("tag") == tag:
                entity_type = "prop"
                break

    if not entity_type:
        return {"success": False, "error": f"Entity {tag} not found"}

    ctx = PipelineContext(project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=image_model,
        )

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
    """
    Generate a single entity's reference image.

    Body should contain:
    - tag: entity tag (e.g., CHAR_MARCUS)
    - model: image model to use (default: z_image_turbo)
    - overwrite: whether to overwrite existing (default: false)
    """
    from greenlight.pipelines.references import ReferencesPipeline

    dal = DAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    tag = body.get("tag", "")
    model = body.get("model", "z_image_turbo")
    overwrite = body.get("overwrite", False)

    if not tag:
        return {"success": False, "error": "tag is required"}

    world_config = dal.get_world_config(project_id)

    # Determine entity type
    entity_type = None
    for char in world_config.get("characters", []):
        if char.get("tag") == tag:
            entity_type = "character"
            break
    if not entity_type:
        for loc in world_config.get("locations", []):
            if loc.get("tag") == tag:
                entity_type = "location"
                break
    if not entity_type:
        for prop in world_config.get("props", []):
            if prop.get("tag") == tag:
                entity_type = "prop"
                break

    if not entity_type:
        return {"success": False, "error": f"Entity {tag} not found"}

    # Check if reference already exists
    ref_files = set(storage.list_files("references", project_id))
    filename = f"{tag}.png"
    if filename in ref_files and not overwrite:
        url = storage.get_signed_url("references", f"{project_id}/{filename}")
        return {"success": True, "message": "Reference already exists", "url": url}

    ctx = PipelineContext(project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model=model,
        )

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
    """
    Delete a reference image.

    This allows regeneration on next pipeline run.
    """
    storage = StorageService(get_admin_client())

    try:
        path = f"{project_id}/{tag}.png"
        storage.delete_image("references", path)
        return {
            "success": True,
            "message": f"Deleted reference for {tag}",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# STORYBOARD IMAGE GENERATION (NANO BANANA PRO)
# =============================================================================

@router.post("/generate-image")
async def generate_storyboard_image(
    request: GenerateImageRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Generate a single storyboard image using Nano Banana Pro.

    Uses Gemini's native image generation for high-quality storyboard frames.
    Supports up to 14 reference images for character/location consistency.

    Features:
    - High-resolution output (1K, 2K, 4K)
    - Reference image injection for consistency
    - Style suffix for visual customization
    """
    from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel

    ctx = PipelineContext(request.project_id, get_admin_client())
    try:
        await ctx.setup(needed=["world_bible/world_config.json"])

        # Download reference images based on tags
        for tag in request.reference_tags:
            await ctx._download_file(f"references/{tag}.png")

        # Gather reference images
        refs_dir = ctx.project_path / "references"
        reference_images = []
        for tag in request.reference_tags:
            ref_path = refs_dir / f"{tag}.png"
            if ref_path.exists():
                reference_images.append(ref_path)

        # Map model name to enum
        model_map = {
            "nano_banana": ImageModel.NANO_BANANA,
            "nano_banana_pro": ImageModel.NANO_BANANA_PRO,
            "flux_2_pro": ImageModel.FLUX_2_PRO,
            "seedream": ImageModel.SEEDREAM,
        }
        model = model_map.get(request.model, ImageModel.NANO_BANANA_PRO)

        # Prepare output path in temp dir
        output_dir = ctx.project_path / "storyboard_output" / "generated"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{request.frame_id}.png"

        generator = ImageGenerator(project_path=ctx.project_path)

        img_request = ImageRequest(
            prompt=request.prompt,
            model=model,
            aspect_ratio=request.aspect_ratio,
            reference_images=reference_images,
            output_path=output_path,
            tag=request.frame_id,
            prefix_type="generate",
            add_clean_suffix=True,
            style_suffix=request.style_suffix,
            resolution=request.resolution,
        )

        result = await generator.generate(img_request)

        if result.success:
            # Sync generated image back to Supabase storage
            await ctx.sync_generated_images()

            return {
                "success": True,
                "frame_id": request.frame_id,
                "model_used": result.model_used,
                "generation_time_ms": result.generation_time_ms,
                "references_used": len(reference_images),
            }
        else:
            return {
                "success": False,
                "error": result.error,
                "frame_id": request.frame_id,
            }

    except Exception as e:
        return {"success": False, "error": str(e), "frame_id": request.frame_id}
    finally:
        await ctx.cleanup()


@router.post("/edit-image")
async def edit_storyboard_image(
    request: EditImageRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Edit/correct an existing storyboard image using Nano Banana Pro.

    Uses Gemini's semantic masking to edit specific parts of an image
    while preserving the rest. Ideal for:
    - Fixing character appearance issues
    - Adjusting lighting/mood
    - Adding/removing elements
    - Style corrections
    - Color grading changes

    The model understands natural language instructions like:
    - "Change the sky to sunset colors"
    - "Make the character's hair darker"
    - "Remove the car in the background"
    - "Add a sword to the character's hand"
    """
    from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel

    storage = StorageService(get_admin_client())
    ctx = PipelineContext(request.project_id, get_admin_client())

    try:
        await ctx.setup()

        # Download the source frame image from storage
        frame_filename = f"{request.frame_id}.png"
        source_path = ctx.project_path / "storyboard_output" / "generated" / frame_filename

        try:
            image_data = storage.download_image(
                "storyboard", f"{request.project_id}/{frame_filename}"
            )
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_bytes(image_data)
        except Exception:
            return {
                "success": False,
                "error": f"Source image not found: {request.frame_id}",
                "hint": "Generate the image first using /generate-image",
            }

        # Download additional reference images
        for tag in request.additional_references:
            await ctx._download_file(f"references/{tag}.png")

        refs_dir = ctx.project_path / "references"
        reference_images = []
        for tag in request.additional_references:
            ref_path = refs_dir / f"{tag}.png"
            if ref_path.exists():
                reference_images.append(ref_path)

        # Create backup of original in storage
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"backups/{request.frame_id}_{timestamp}.png"
        storage.upload_image(
            "storyboard", request.project_id, backup_filename, image_data
        )

        generator = ImageGenerator(project_path=ctx.project_path)

        img_request = ImageRequest(
            prompt=request.edit_instruction,
            model=ImageModel.NANO_BANANA_PRO,  # Always use Pro for edits
            source_image=source_path,
            edit_instruction=request.edit_instruction,
            output_path=source_path,  # Overwrite the original
            reference_images=reference_images,
            prefix_type="edit",
        )

        result = await generator.edit_image(img_request)

        if result.success:
            # Sync edited image back to storage
            await ctx.sync_generated_images()

            return {
                "success": True,
                "frame_id": request.frame_id,
                "model_used": result.model_used,
                "generation_time_ms": result.generation_time_ms,
                "edit_instruction": request.edit_instruction,
                "backup_filename": backup_filename,
            }
        else:
            return {
                "success": False,
                "error": result.error,
                "frame_id": request.frame_id,
                "backup_filename": backup_filename,  # Still have backup
            }

    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "frame_id": request.frame_id,
        }
    finally:
        await ctx.cleanup()


@router.post("/restore-image")
async def restore_image_from_backup(
    project_id: str,
    frame_id: str,
    backup_filename: Optional[str] = None,
    user: UserContext = Depends(get_current_user),
):
    """
    Restore an image from its backup.

    If backup_filename is not provided, restores the most recent backup.
    """
    storage = StorageService(get_admin_client())

    try:
        if backup_filename:
            backup_path = f"{project_id}/{backup_filename}"
        else:
            # List backup files for this frame
            backup_files = storage.list_files("storyboard", project_id, prefix="backups")
            frame_backups = sorted(
                [f for f in backup_files if f.startswith(f"{frame_id}_")],
                reverse=True,
            )
            if not frame_backups:
                return {"success": False, "error": f"No backups found for {frame_id}"}
            backup_path = f"{project_id}/backups/{frame_backups[0]}"

        # Download backup
        backup_data = storage.download_image("storyboard", backup_path)

        # Upload as the current frame
        storage.upload_image("storyboard", project_id, f"{frame_id}.png", backup_data)

        return {
            "success": True,
            "message": "Restored from backup",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/image-backups/{project_id}/{frame_id}")
async def list_image_backups(
    project_id: str,
    frame_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List all backups for a specific frame."""
    storage = StorageService(get_admin_client())

    try:
        backup_files = storage.list_files("storyboard", project_id, prefix="backups")
        frame_backups = sorted(
            [f for f in backup_files if f.startswith(f"{frame_id}_")],
            reverse=True,
        )

        backups = []
        for filename in frame_backups:
            backups.append({
                "filename": filename,
                "path": f"backups/{filename}",
            })

        return {
            "success": True,
            "frame_id": frame_id,
            "backups": backups,
            "total": len(backups),
        }
    except Exception as e:
        return {"success": True, "backups": [], "total": 0}


# =============================================================================
# PIPELINE VALIDATION ENDPOINT (user-scoped DAL)
# =============================================================================

@router.get("/validate/{project_id}")
async def validate_pipeline_readiness(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Validate what pipelines can be run based on current project state.

    Returns which pipelines are ready and which have missing prerequisites.
    """
    dal = DAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    # Check project existence
    project = dal.get_project(project_id)
    if not project:
        return {
            "project_exists": False,
            "pipelines": {},
        }

    # Check what data exists
    project_status = dal.get_project_status(project_id)

    has_pitch = project_status.get("has_pitch", False)
    has_world_config = project_status.get("has_world_config", False)
    has_visual_script = project_status.get("has_visual_script", False)
    has_storyboard = project_status.get("has_storyboard", False)

    # Check outline-related data
    outlines = dal.get_outlines(project_id)
    has_outline_variants = bool(outlines.get("variants"))
    has_confirmed_outline = bool(dal.get_confirmed_outline(project_id))

    # Check ingestion data
    ingestion = dal.get_ingestion_data(project_id)
    has_confirmed_entities = bool(ingestion.get("confirmed_entities"))

    # Check for reference images
    ref_files = storage.list_files("references", project_id)
    has_references = len(ref_files) > 0

    # Check for uploads
    upload_files = storage.list_files("uploads", project_id)
    has_uploads = len(upload_files) > 0

    # Build pipeline readiness info
    pipelines = {
        "writer": {
            "ready": has_pitch,
            "missing_requirements": [] if has_pitch else ["pitch"],
            "outputs_exist": ["world_config"] if has_world_config else [],
            "complete": has_world_config,
        },
        "ingestion": {
            "ready": has_uploads,
            "missing_requirements": [] if has_uploads else ["uploads"],
            "outputs_exist": ["confirmed_entities"] if has_confirmed_entities else [],
            "complete": has_confirmed_entities,
        },
        "world_builder": {
            "ready": has_confirmed_entities,
            "missing_requirements": [] if has_confirmed_entities else ["confirmed_entities"],
            "outputs_exist": ["world_config"] if has_world_config else [],
            "complete": has_world_config,
        },
        "outline_generator": {
            "ready": has_world_config,
            "missing_requirements": [] if has_world_config else ["world_config"],
            "outputs_exist": ["outline_variants"] if has_outline_variants else [],
            "complete": has_outline_variants,
        },
        "director": {
            "ready": has_confirmed_outline and has_world_config,
            "missing_requirements": (
                ([] if has_confirmed_outline else ["confirmed_outline"])
                + ([] if has_world_config else ["world_config"])
            ),
            "outputs_exist": ["visual_script"] if has_visual_script else [],
            "complete": has_visual_script,
        },
        "references": {
            "ready": has_world_config,
            "missing_requirements": [] if has_world_config else ["world_config"],
            "outputs_exist": ["references"] if has_references else [],
            "complete": has_references,
        },
        "storyboard": {
            "ready": has_visual_script and has_references,
            "missing_requirements": (
                ([] if has_visual_script else ["visual_script"])
                + ([] if has_references else ["references"])
            ),
            "outputs_exist": ["storyboard_frames"] if has_storyboard else [],
            "complete": has_storyboard,
        },
    }

    return {
        "project_exists": True,
        "pipelines": pipelines,
    }
