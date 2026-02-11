"""
Production API router — CineProAgent + Lucidboard integration.

Follows the same background task pattern as pipelines.py:
  1. User-facing endpoint creates a production_run record
  2. Background task orchestrates CineProAgent → Lucidboard pipeline
  3. Frontend polls /status/{id} for progress updates

Auth pattern:
- User-facing endpoints: DAL(get_user_client(user.access_token)) for RLS
- Background tasks:      DAL(get_admin_client()) to bypass RLS
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, field_validator

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.core.external_services import (
    get_cinepro_client,
    get_lucidboard_client,
    ServiceError,
)
from greenlight.core.production_transform import (
    greenlight_to_cinepro,
    cinepro_to_lucidboard,
    lucidboard_assets_to_greenlight,
    build_reference_url_map,
)

logger = logging.getLogger(__name__)
router = APIRouter()

# Hold strong references to background tasks to prevent GC
_background_tasks: set[asyncio.Task] = set()


# =============================================================================
# HELPERS (mirrors pipelines.py pattern)
# =============================================================================

def _get_admin_dal() -> DAL:
    return DAL(get_admin_client())


def _add_log(run_id: str, message: str):
    dal = _get_admin_dal()
    dal.add_production_log(run_id, message)


def _set_progress(run_id: str, progress: float):
    dal = _get_admin_dal()
    dal.update_production_run(run_id, {"progress": min(1.0, max(0.0, progress))})


def _complete(run_id: str, success: bool = True, error: str = None):
    dal = _get_admin_dal()
    dal.complete_production_run(run_id, error=error if not success else None)


# =============================================================================
# REQUEST / RESPONSE MODELS
# =============================================================================

def _validate_uuid(value: str) -> str:
    import uuid as _uuid
    try:
        _uuid.UUID(value)
    except ValueError:
        raise ValueError(f"Invalid UUID: '{value}'")
    return value


class ProduceRequest(BaseModel):
    """Request to start full production pipeline."""
    project_id: str
    image_model: str = "flux_2_pro"
    video_model: str = "veo"
    audio_model: str = "elevenlabs"
    resolution: str = "2K"
    scene_filter: Optional[list[int]] = None

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, v: str) -> str:
        return _validate_uuid(v)


class EstimateRequest(BaseModel):
    """Request for cost estimate."""
    project_id: str

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, v: str) -> str:
        return _validate_uuid(v)


class GenerateRequest(BaseModel):
    """Request to start Lucidboard asset generation."""
    project_id: str
    image_model: str = "flux_2_pro"
    video_model: str = "veo"
    audio_model: str = "elevenlabs"
    resolution: str = "2K"
    frame_filter: Optional[list[str]] = None

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, v: str) -> str:
        return _validate_uuid(v)


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/produce")
async def start_production(
    request: ProduceRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Start full production pipeline: Director output → CineProAgent → Lucidboard.

    Returns the production run ID for status polling.
    """
    dal = DAL(get_user_client(user.access_token))
    project = dal.get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Verify visual_script exists (needed for CineProAgent)
    visual_script = dal.get_visual_script(request.project_id)
    if not visual_script or not visual_script.get("scenes"):
        raise HTTPException(
            status_code=400,
            detail="No visual script found. Run the Director pipeline first.",
        )

    # Create production run record
    admin_dal = _get_admin_dal()
    run_id = admin_dal.create_production_run(
        project_id=request.project_id,
        config={
            "image_model": request.image_model,
            "video_model": request.video_model,
            "audio_model": request.audio_model,
            "resolution": request.resolution,
            "scene_filter": request.scene_filter,
        },
    )

    admin_dal.update_production_run(run_id, {
        "status": "running",
        "started_at": datetime.now().isoformat(),
    })
    _add_log(run_id, "Starting production pipeline...")

    # Launch background task
    task = asyncio.create_task(
        _execute_production_pipeline(run_id, request)
    )
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    return {
        "success": True,
        "message": "Production pipeline started",
        "production_id": run_id,
    }


@router.get("/{run_id}/status")
async def get_production_status(
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Poll production run status."""
    dal = DAL(get_user_client(user.access_token))
    status = dal.get_production_status(run_id)
    if not status:
        raise HTTPException(status_code=404, detail="Production run not found")
    return status


@router.post("/{run_id}/cancel")
async def cancel_production(
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Cancel a running production."""
    admin_dal = _get_admin_dal()
    status = admin_dal.get_production_status(run_id)
    if not status:
        raise HTTPException(status_code=404, detail="Production run not found")

    if status.get("status") in ("complete", "error"):
        return {"success": False, "message": "Production already finished"}

    admin_dal.update_production_run(run_id, {
        "status": "cancelled",
        "completed_at": datetime.now().isoformat(),
    })
    _add_log(run_id, "Production cancelled by user")

    return {"success": True, "message": "Production cancelled"}


@router.post("/estimate")
async def get_estimate(
    request: EstimateRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Get cost estimate from CineProAgent before committing.

    Returns estimated costs, token counts, scene/frame counts.
    """
    dal = DAL(get_user_client(user.access_token))
    visual_script = dal.get_visual_script(request.project_id)
    if not visual_script or not visual_script.get("scenes"):
        raise HTTPException(status_code=400, detail="No visual script found")

    world_config = dal.get_world_config(request.project_id)

    try:
        cinepro = get_cinepro_client()
        estimate = await cinepro.estimate(visual_script, world_config)
        return {"success": True, "estimate": estimate}
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=f"CineProAgent error: {e}")


@router.get("/{project_id}/sessions")
async def list_sessions(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List production runs for a project."""
    dal = DAL(get_user_client(user.access_token))
    runs = dal.get_production_runs(project_id)
    return {"sessions": runs, "count": len(runs)}


@router.get("/{project_id}/storyboard")
async def get_lucidboard_storyboard(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get Lucidboard storyboard data for a project."""
    dal = DAL(get_user_client(user.access_token))
    mapping = dal.get_production_mapping(project_id)
    if not mapping or not mapping.get("lucidboard_storyboard_id"):
        raise HTTPException(status_code=404, detail="No Lucidboard storyboard linked")

    try:
        lucidboard = get_lucidboard_client()
        data = await lucidboard.get_storyboard(mapping["lucidboard_storyboard_id"])
        return {"success": True, "storyboard": data}
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=f"Lucidboard error: {e}")


@router.get("/{project_id}/assets/{frame_id}")
async def get_frame_assets(
    project_id: str,
    frame_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get generated assets for a specific frame from Lucidboard."""
    dal = DAL(get_user_client(user.access_token))
    mapping = dal.get_production_mapping(project_id)
    if not mapping or not mapping.get("lucidboard_storyboard_id"):
        raise HTTPException(status_code=404, detail="No Lucidboard storyboard linked")

    try:
        lucidboard = get_lucidboard_client()
        assets = await lucidboard.get_frame_assets(
            mapping["lucidboard_storyboard_id"], frame_id
        )
        return {"success": True, "assets": assets}
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=f"Lucidboard error: {e}")


@router.post("/{project_id}/generate")
async def start_generation(
    project_id: str,
    request: GenerateRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Start Lucidboard asset generation (after CineProAgent has produced prompts)."""
    dal = DAL(get_user_client(user.access_token))
    mapping = dal.get_production_mapping(project_id)
    if not mapping or not mapping.get("lucidboard_storyboard_id"):
        raise HTTPException(status_code=400, detail="No Lucidboard storyboard. Run production first.")

    try:
        lucidboard = get_lucidboard_client()
        result = await lucidboard.start_generation(
            mapping["lucidboard_storyboard_id"],
            config={
                "image_model": request.image_model,
                "video_model": request.video_model,
                "audio_model": request.audio_model,
                "resolution": request.resolution,
                "frame_filter": request.frame_filter,
            },
        )
        return {"success": True, "result": result}
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=f"Lucidboard error: {e}")


@router.get("/{project_id}/jobs")
async def get_jobs(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get generation job statuses from Lucidboard."""
    dal = DAL(get_user_client(user.access_token))
    mapping = dal.get_production_mapping(project_id)
    if not mapping or not mapping.get("lucidboard_storyboard_id"):
        raise HTTPException(status_code=404, detail="No Lucidboard storyboard linked")

    try:
        lucidboard = get_lucidboard_client()
        jobs = await lucidboard.get_jobs(mapping["lucidboard_storyboard_id"])
        return {"success": True, "jobs": jobs}
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=f"Lucidboard error: {e}")


@router.get("/{project_id}/costs")
async def get_costs(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get combined cost breakdown (CineProAgent + Lucidboard)."""
    dal = DAL(get_user_client(user.access_token))
    mapping = dal.get_production_mapping(project_id)

    result: dict = {"cinepro": {}, "lucidboard": {}, "total": 0.0}

    # Get CineProAgent costs from our production_runs
    runs = dal.get_production_runs(project_id)
    cinepro_total = sum(float(r.get("cinepro_cost", 0)) for r in runs)
    lucidboard_total_from_runs = sum(float(r.get("lucidboard_cost", 0)) for r in runs)
    result["cinepro"] = {"total": cinepro_total}

    # Get live Lucidboard costs if available
    if mapping and mapping.get("lucidboard_storyboard_id"):
        try:
            lucidboard = get_lucidboard_client()
            lb_costs = await lucidboard.get_costs(mapping["lucidboard_storyboard_id"])
            result["lucidboard"] = lb_costs
            lucidboard_total_from_runs = lb_costs.get("total", lucidboard_total_from_runs)
        except ServiceError:
            result["lucidboard"] = {"total": lucidboard_total_from_runs}
    else:
        result["lucidboard"] = {"total": lucidboard_total_from_runs}

    result["total"] = cinepro_total + lucidboard_total_from_runs
    return result


# =============================================================================
# BACKGROUND TASK — Full Production Pipeline
# =============================================================================

async def _execute_production_pipeline(run_id: str, request: ProduceRequest):
    """
    Execute the full production pipeline in the background:
      1. Load visual_script + world_config from Greenlight
      2. Transform to CineProAgent format
      3. Stage with CineProAgent (Claude Haiku)
      4. Generate prompts with CineProAgent (Grok 4.1 Fast)
      5. Transform CineProAgent output to Lucidboard format
      6. Import storyboard into Lucidboard
      7. Start Lucidboard asset generation
      8. Poll until complete
    """
    dal = _get_admin_dal()
    cinepro = get_cinepro_client()
    lucidboard = get_lucidboard_client()
    storage = StorageService(get_admin_client())

    try:
        # --- Step 1: Load data from Greenlight ---
        _add_log(run_id, "Loading project data...")
        _set_progress(run_id, 0.05)

        visual_script = dal.get_visual_script(request.project_id)
        world_config = dal.get_world_config(request.project_id)

        if not visual_script or not visual_script.get("scenes"):
            raise ValueError("No visual script found")

        scene_count = len(visual_script.get("scenes", []))
        frame_count = sum(
            len(s.get("frames", [])) for s in visual_script.get("scenes", [])
        )
        _add_log(run_id, f"Loaded {scene_count} scenes, {frame_count} frames")

        # --- Step 2: Build reference URL map ---
        _add_log(run_id, "Preparing reference images...")
        ref_urls = build_reference_url_map(world_config, storage, request.project_id)
        _add_log(run_id, f"Found {len(ref_urls)} reference images")

        # --- Step 3: Transform to CineProAgent format ---
        _add_log(run_id, "Transforming data for CineProAgent...")
        cinepro_input = greenlight_to_cinepro(
            visual_script, world_config, reference_urls=ref_urls
        )
        _set_progress(run_id, 0.10)

        # --- Step 4: Stage with CineProAgent ---
        _add_log(run_id, "Staging with CineProAgent (Claude Haiku)...")
        dal.update_production_run(run_id, {"cinepro_status": "staging"})

        stage_result = await cinepro.stage(
            visual_script=cinepro_input["visual_script"],
            world_config=cinepro_input["world_config"],
            entities=cinepro_input["entities"],
            reference_urls=cinepro_input["reference_urls"],
        )

        session_id = stage_result.get("session_id", "")
        if not session_id:
            raise ValueError("CineProAgent staging failed — no session_id returned")

        dal.update_production_run(run_id, {"cinepro_session_id": session_id})
        dal.save_production_mapping(
            request.project_id, cinepro_session_id=session_id
        )
        _add_log(run_id, f"Staged successfully: session {session_id}")
        _set_progress(run_id, 0.20)

        # --- Step 5: Generate prompts with CineProAgent ---
        _add_log(run_id, "Generating prompts with CineProAgent (Grok 4.1 Fast)...")
        dal.update_production_run(run_id, {"cinepro_status": "generating"})

        await cinepro.generate(session_id, config={
            "image_model": request.image_model,
            "scene_filter": request.scene_filter,
        })

        # Poll CineProAgent until complete
        cinepro_complete = False
        while not cinepro_complete:
            await asyncio.sleep(2)
            session_data = await cinepro.get_session(session_id)
            cp_status = session_data.get("status", "")

            if cp_status == "complete":
                cinepro_complete = True
                prompts = session_data.get("prompts", {})
                dal.update_production_run(run_id, {
                    "cinepro_status": "complete",
                    "cinepro_cost": session_data.get("cost", 0),
                    "image_prompts_count": len(prompts.get("image", [])),
                    "video_prompts_count": len(prompts.get("video", [])),
                    "dialogue_prompts_count": len(prompts.get("dialogue", [])),
                    "sound_prompts_count": len(prompts.get("sound", [])),
                })
                _add_log(run_id, f"CineProAgent complete! "
                         f"{len(prompts.get('image', []))} image, "
                         f"{len(prompts.get('video', []))} video, "
                         f"{len(prompts.get('dialogue', []))} dialogue, "
                         f"{len(prompts.get('sound', []))} sound prompts")
            elif cp_status == "error":
                raise ValueError(f"CineProAgent error: {session_data.get('error', 'Unknown')}")
            else:
                progress = session_data.get("progress", 0)
                _set_progress(run_id, 0.20 + progress * 0.25)

        _set_progress(run_id, 0.45)

        # --- Step 6: Transform CineProAgent output → Lucidboard format ---
        _add_log(run_id, "Transforming for Lucidboard import...")
        cinepro_session = await cinepro.get_session(session_id)
        lb_import = cinepro_to_lucidboard(cinepro_session)
        _set_progress(run_id, 0.50)

        # --- Step 7: Import into Lucidboard ---
        _add_log(run_id, "Importing storyboard into Lucidboard...")
        dal.update_production_run(run_id, {"lucidboard_status": "importing"})

        import_result = await lucidboard.import_storyboard(
            storyboard_data=lb_import["storyboard"],
            frame_prompts=lb_import["frame_prompts"],
            frame_tags=lb_import["frame_tags"],
        )

        storyboard_id = import_result.get("storyboard_id", "")
        if not storyboard_id:
            raise ValueError("Lucidboard import failed — no storyboard_id returned")

        dal.update_production_run(run_id, {"lucidboard_storyboard_id": storyboard_id})
        dal.save_production_mapping(
            request.project_id, lucidboard_storyboard_id=storyboard_id
        )
        _add_log(run_id, f"Imported into Lucidboard: storyboard {storyboard_id}")
        _set_progress(run_id, 0.55)

        # --- Step 8: Start Lucidboard generation ---
        _add_log(run_id, "Starting asset generation in Lucidboard...")
        dal.update_production_run(run_id, {"lucidboard_status": "generating"})

        await lucidboard.start_generation(storyboard_id, config={
            "image_model": request.image_model,
            "video_model": request.video_model,
            "audio_model": request.audio_model,
            "resolution": request.resolution,
        })

        # --- Step 9: Poll Lucidboard until complete ---
        lb_complete = False
        while not lb_complete:
            await asyncio.sleep(3)
            jobs_data = await lucidboard.get_jobs(storyboard_id)
            jobs = jobs_data.get("jobs", [])

            if not jobs:
                await asyncio.sleep(2)
                continue

            total_jobs = len(jobs)
            completed_jobs = sum(1 for j in jobs if j.get("status") == "complete")
            failed_jobs = sum(1 for j in jobs if j.get("status") == "error")

            # Update asset counts
            images_done = sum(1 for j in jobs if j.get("type") == "image" and j.get("status") == "complete")
            videos_done = sum(1 for j in jobs if j.get("type") == "video" and j.get("status") == "complete")
            audio_done = sum(1 for j in jobs if j.get("type") in ("dialogue", "sound") and j.get("status") == "complete")

            dal.update_production_run(run_id, {
                "images_generated": images_done,
                "videos_generated": videos_done,
                "audio_generated": audio_done,
            })

            if completed_jobs + failed_jobs >= total_jobs:
                lb_complete = True
                # Get final costs
                try:
                    costs = await lucidboard.get_costs(storyboard_id)
                    dal.update_production_run(run_id, {
                        "lucidboard_cost": costs.get("total", 0),
                    })
                except ServiceError:
                    pass

                dal.update_production_run(run_id, {"lucidboard_status": "complete"})
                _add_log(run_id, f"Lucidboard generation complete! "
                         f"{images_done} images, {videos_done} videos, "
                         f"{audio_done} audio clips"
                         f"{f', {failed_jobs} failed' if failed_jobs else ''}")
            else:
                gen_progress = completed_jobs / total_jobs if total_jobs else 0
                _set_progress(run_id, 0.55 + gen_progress * 0.40)

        _set_progress(run_id, 0.95)

        # --- Done! ---
        _add_log(run_id, "Production pipeline complete!")
        _complete(run_id, success=True)

    except ServiceError as e:
        _add_log(run_id, f"Service error: {e}")
        _complete(run_id, success=False, error=str(e))
    except Exception as e:
        logger.exception(f"Production pipeline error: {e}")
        _add_log(run_id, f"Error: {e}")
        _complete(run_id, success=False, error=str(e))
