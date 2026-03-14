"""
Orchestration API — v2/beta.

Handles the "Produce" action: user selects a format, Greenlight assembles
a ConfirmedPackage and routes it to CineProAgent for prompt staging.

Sprint 2: CineProAgent runs as an internal module (not a separate service).
The produce endpoint launches staging as a background task.
"""

import asyncio
import logging
import traceback
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, field_validator

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.cinepro.engine import stage_project

logger = logging.getLogger(__name__)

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
# MODELS
# =============================================================================

class ProduceRequest(BaseModel):
    """Request to start production for a project."""
    format: str  # "comic" | "video" | "storyboard"

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        allowed = {"comic", "video", "storyboard"}
        if v not in allowed:
            raise ValueError(f"format must be one of {allowed}, got '{v}'")
        return v


class PromptUpdateRequest(BaseModel):
    """Request to update a single prompt item."""
    updates: dict


# =============================================================================
# BACKGROUND TASK
# =============================================================================

async def _run_staging(project_id: str, format: str, run_id: str):
    """Background task: run CineProAgent staging."""
    admin_dal = DAL(get_admin_client())
    storage = _get_storage()

    logger.info(f"Staging started: project={project_id}, format={format}, run={run_id}")

    try:
        await asyncio.wait_for(
            stage_project(
                project_id=project_id,
                format=format,
                run_id=run_id,
                dal=admin_dal,
                storage=storage,
            ),
            timeout=600,
        )
        logger.info(f"Staging complete: project={project_id}, run={run_id}")
    except asyncio.TimeoutError:
        logger.error(f"Staging timed out: project={project_id}, run={run_id}")
        admin_dal.add_production_log(run_id, "ERROR: Staging timed out after 10 minutes")
        admin_dal.complete_production_run(run_id, error="Staging timed out after 10 minutes")
    except Exception:
        logger.error(
            f"Staging failed: project={project_id}, run={run_id}\n{traceback.format_exc()}"
        )
        admin_dal.add_production_log(run_id, f"ERROR: Unhandled exception in staging")
        admin_dal.complete_production_run(run_id, error="Staging failed unexpectedly")


# =============================================================================
# ORCHESTRATION ENDPOINTS
# =============================================================================

@router.post("/{project_id}/produce")
async def produce(
    project_id: str,
    request: ProduceRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Start production for a project.

    1. Validates project has required data (world_config)
    2. Updates project phase to 'producing'
    3. Creates a production_run
    4. Launches CineProAgent staging as background task
    5. Returns run_id for status polling
    """
    dal = AsyncDAL(get_user_client(user.access_token))
    storage = _get_storage()

    # Validate project exists
    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Fetch world_config and ref_files in parallel
    world_config, ref_files = await asyncio.gather(
        dal.get_world_config(project_id),
        asyncio.to_thread(storage.list_files, "references", project_id),
    )

    if not world_config.get("characters") and not world_config.get("locations"):
        raise HTTPException(
            status_code=400,
            detail="World config required. Run World Builder first."
        )
    entity_count = (
        len(world_config.get("characters", []))
        + len(world_config.get("locations", []))
        + len(world_config.get("props", []))
    )

    # Update project phase and format
    admin_dal = AsyncDAL(get_admin_client())
    await asyncio.to_thread(
        lambda: admin_dal.client.table("projects").update({
            "current_phase": "producing",
            "output_format": request.format,
        }).eq("id", project_id).execute()
    )

    # Create production run
    run_id = await admin_dal.create_production_run(project_id, config={
        "format": request.format,
        "entity_count": entity_count,
        "reference_count": len(ref_files),
    })

    await admin_dal.add_production_log(run_id, f"Production initiated: format={request.format}")

    # Launch CineProAgent as background task
    background_tasks.add_task(_run_staging, project_id, request.format, run_id)

    logger.info(f"Production started: project={project_id}, format={request.format}, run={run_id}")

    return {
        "success": True,
        "run_id": run_id,
        "status": "staging",
        "message": f"CineProAgent staging started for {request.format} format",
        "package_summary": {
            "project_id": project_id,
            "format": request.format,
            "entity_count": entity_count,
            "reference_count": len(ref_files),
        },
    }


@router.get("/{project_id}/produce/{run_id}/status")
async def get_staging_status(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the status of a production/staging run."""
    dal = AsyncDAL(get_user_client(user.access_token))

    # Verify project access
    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    status = await dal.get_production_status(run_id)
    if not status:
        raise HTTPException(status_code=404, detail="Production run not found")

    # Auto-detect stuck runs: if in-progress for > 15 min, mark as error
    if status.get("status") in ("staging", "initializing"):
        ts_str = status.get("started_at") or status.get("created_at")
        if ts_str:
            try:
                ts = datetime.fromisoformat(ts_str)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) - ts > timedelta(minutes=15):
                    timeout_msg = "Run timed out — no progress for 15 minutes"
                    admin_dal = AsyncDAL(get_admin_client())
                    await admin_dal.cancel_production_run(run_id, timeout_msg)
                    status["status"] = "error"
                    status["error"] = timeout_msg
                    logger.warning(f"Auto-cancelled stuck run: project={project_id}, run={run_id}")
            except (ValueError, TypeError):
                pass

    return {
        "run_id": run_id,
        "status": status.get("status", "unknown"),
        "progress": status.get("progress", 0.0),
        "cinepro_status": status.get("cinepro_status", "pending"),
        "lucidboard_status": status.get("lucidboard_status", "pending"),
        "image_prompts_count": status.get("image_prompts_count", 0),
        "video_prompts_count": status.get("video_prompts_count", 0),
        "dialogue_prompts_count": status.get("dialogue_prompts_count", 0),
        "sound_prompts_count": status.get("sound_prompts_count", 0),
        "error": status.get("error"),
        "logs": status.get("logs", []),
    }


@router.post("/{project_id}/produce/{run_id}/cancel")
async def cancel_production_run(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Cancel a production run, marking it as errored. Lets users unstick locked runs."""
    dal = AsyncDAL(get_user_client(user.access_token))

    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())
    await admin_dal.cancel_production_run(run_id, "Cancelled by user")

    logger.info(f"Production run cancelled by user: project={project_id}, run={run_id}")
    return {"success": True, "run_id": run_id}


def _refresh_signed_urls(package: dict, project_id: str, run_id: str, storage: StorageService) -> dict:
    """Walk a staged prompt package and regenerate fresh signed URLs.

    Uses Supabase batch create_signed_urls for a single API call instead of
    one per frame. Only refreshes items that already have a generated URL.
    """
    fmt = package.get("format", "storyboard")

    # Collect items that need URL refresh: list of (item_dict, field, storage_path)
    refresh_list: list[tuple[dict, str, str]] = []

    def _collect(item: dict, item_path: str) -> None:
        slug = item_path.replace(".", "_")
        if item.get("image_url"):
            url = item["image_url"]
            if url.startswith("http"):
                # Legacy: value is an expired signed URL — derive path from convention
                refresh_list.append((item, "image_url", f"{project_id}/{run_id}/{slug}.png"))
            else:
                # New: value IS the storage path
                refresh_list.append((item, "image_url", url))
        if item.get("video_url"):
            url = item["video_url"]
            if url.startswith("http"):
                refresh_list.append((item, "video_url", f"{project_id}/{run_id}/{slug}.mp4"))
            else:
                refresh_list.append((item, "video_url", url))

    if fmt == "storyboard":
        for i, frame in enumerate(package.get("frames", [])):
            _collect(frame, f"frames.{i}")
    elif fmt == "comic":
        for pi, page in enumerate(package.get("pages", [])):
            for ni, panel in enumerate(page.get("panels", [])):
                _collect(panel, f"pages.{pi}.panels.{ni}")
    elif fmt == "video":
        for si, scene in enumerate(package.get("scenes", [])):
            for fi, frame in enumerate(scene.get("frames", [])):
                _collect(frame, f"scenes.{si}.frames.{fi}")

    if not refresh_list:
        return package

    # Batch request: one API call for all paths
    paths = [entry[2] for entry in refresh_list]
    bucket_name = storage._bucket("storyboard")
    try:
        results = storage.client.storage.from_(bucket_name).create_signed_urls(paths, 7200)
    except Exception:
        logger.warning("Batch signed URL refresh failed, serving existing URLs")
        return package

    # Map path → fresh URL
    url_map: dict[str, str] = {}
    for r in results:
        if isinstance(r, dict) and r.get("signedURL") and not r.get("error"):
            url_map[r["path"]] = r["signedURL"]

    # Apply fresh URLs
    for item, field, path in refresh_list:
        if path in url_map:
            item[field] = url_map[path]

    return package


@router.get("/{project_id}/produce/{run_id}/prompts")
async def get_staged_prompts(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the StagedPromptPackage for a completed staging run."""
    dal = AsyncDAL(get_user_client(user.access_token))

    # Verify project access
    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    row = await dal.get_staged_prompts(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No staged prompts found for this run")

    package = row.get("package", {})

    # Refresh expired signed URLs before serving
    storage = StorageService(get_admin_client())
    package = await asyncio.to_thread(
        _refresh_signed_urls, package, project_id, run_id, storage,
    )

    return {
        "run_id": run_id,
        "format": row.get("format"),
        "package": package,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


@router.put("/{project_id}/produce/{run_id}/prompts/{item_path:path}")
async def update_prompt_item(
    project_id: str,
    run_id: str,
    item_path: str,
    body: PromptUpdateRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Update a single prompt item within the StagedPromptPackage.

    item_path examples:
    - "frames.0" (storyboard frame 0)
    - "pages.0.panels.1" (comic page 0, panel 1)
    - "scenes.0.frames.1" (video scene 0, frame 1)
    """
    # Use admin DAL for the update (RLS on staged_prompts is service_role write)
    user_dal = AsyncDAL(get_user_client(user.access_token))

    # Verify project access
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())
    success = await admin_dal.update_staged_prompt_item(run_id, item_path, body.updates)

    if not success:
        raise HTTPException(status_code=404, detail="Prompt item not found")

    return {"success": True, "updated_path": item_path}


class FrameInsertRequest(BaseModel):
    after_item_path: str  # e.g. "frames.2", "pages.0.panels.1", "scenes.0.frames.3"
    new_item: dict = {}   # Optional pre-populated fields for the new item


class FrameRegenerateRequest(BaseModel):
    updates: dict = {}  # Fields to update before regenerating (e.g. new prompt text)


@router.post("/{project_id}/produce/{run_id}/frames/insert")
async def insert_frame(
    project_id: str,
    run_id: str,
    body: FrameInsertRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Insert a new frame/panel after the specified item_path.

    The new item is inserted immediately after after_item_path in the array,
    and subsequent items are renumbered.
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Get format to build appropriate default item
    admin_dal = AsyncDAL(get_admin_client())
    row = await admin_dal.get_staged_prompts(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No staged prompts found")

    fmt = row.get("format", "storyboard")

    # Build default item based on format
    default_item = _build_default_item(fmt)
    default_item.update(body.new_item)

    new_path = await admin_dal.insert_staged_prompt_item(
        run_id, body.after_item_path, default_item
    )

    if not new_path:
        raise HTTPException(status_code=400, detail="Failed to insert frame")

    return {"success": True, "inserted_path": new_path}


@router.delete("/{project_id}/produce/{run_id}/frames/{item_path:path}")
async def delete_frame(
    project_id: str,
    run_id: str,
    item_path: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Delete a frame/panel at the specified item_path.

    Remaining items in the array are renumbered.
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())
    success = await admin_dal.delete_staged_prompt_item(run_id, item_path)

    if not success:
        raise HTTPException(status_code=404, detail="Frame not found at path")

    return {"success": True, "deleted_path": item_path}


@router.post("/{project_id}/produce/{run_id}/frames/{item_path:path}/regenerate")
async def regenerate_frame(
    project_id: str,
    run_id: str,
    item_path: str,
    body: FrameRegenerateRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Update a frame's prompt fields and mark it for regeneration.

    Applies body.updates to the item, then clears any generated assets
    (image_url, generated_at, model_used) so the UI knows to re-generate.
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())

    # Merge user updates + clear generated fields
    merged = {
        **body.updates,
        "image_url": None,
        "generated_at": None,
        "model_used": None,
    }

    success = await admin_dal.update_staged_prompt_item(run_id, item_path, merged)
    if not success:
        raise HTTPException(status_code=404, detail="Frame not found at path")

    return {"success": True, "regenerated_path": item_path}


@router.post("/{project_id}/produce/{run_id}/frames/{item_path:path}/upload")
async def upload_frame_media(
    project_id: str,
    run_id: str,
    item_path: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Upload user media to a frame slot.

    Accepts multipart file upload, stores in Supabase Storage,
    and updates the frame's image_url in the staged prompts package.
    """
    from fastapi import UploadFile, File

    # This endpoint needs to be re-declared with File param — for now,
    # return a pre-signed upload URL using get_signed_url pattern
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    storage = _get_storage()

    # Build storage path
    safe_path = item_path.replace(".", "_")
    filename = f"{run_id}/{safe_path}.png"

    # Return a signed download URL placeholder — actual upload handled by
    # the frontend calling upload_image directly or via a separate upload route
    storage_path = f"{project_id}/{filename}"

    return {
        "success": True,
        "storage_path": storage_path,
        "item_path": item_path,
        "bucket": "produce-frames",
    }


def _build_default_item(format: str) -> dict:
    """Build a default empty item for a given format."""
    if format == "storyboard":
        return {
            "frame_number": 0,
            "scene": 1,
            "image_prompt": "",
            "caption": "New Frame",
            "camera": "MS",
            "characters": [],
            "location": "",
        }
    elif format == "comic":
        return {
            "panel_number": 0,
            "beat": "",
            "image_prompt": "",
            "dialogue": "",
            "camera": "MS",
            "characters": [],
            "location": "",
        }
    elif format == "video":
        return {
            "frame_number": 0,
            "image_prompt": "",
            "video_prompt": "",
            "dialogue_prompt": None,
            "sound_prompt": "",
            "camera": "MS",
            "duration": "4s",
            "characters": [],
            "location": "",
        }
    return {}


@router.get("/{project_id}/package")
async def get_confirmed_package(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Get the ConfirmedPackage for a project.

    Assembles the data contract shape defined in DATA_CONTRACTS.md.
    """
    dal = AsyncDAL(get_user_client(user.access_token))
    storage = _get_storage()

    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Fetch world_config, ingestion, and ref_files in parallel
    world_config, ingestion, ref_files_list = await asyncio.gather(
        dal.get_world_config(project_id),
        dal.get_ingestion_data(project_id),
        asyncio.to_thread(storage.list_files, "references", project_id),
    )

    if not world_config:
        raise HTTPException(status_code=400, detail="No world config found")

    ref_files = set(ref_files_list)
    script_content = ingestion.get("source_text", "")

    # Build references map with signed URLs (get_signed_url is sync — wrap each)
    # Match files by exact {tag}.png or prefix {tag}_ to handle {tag}_{uuid}.png
    entity_tags_with_refs = []
    for key in ["characters", "locations", "props"]:
        for entity in world_config.get(key, []):
            tag = entity.get("tag", "")
            if not tag:
                continue
            tag_lower = tag.lower()
            for f in ref_files:
                fl = f.lower()
                if fl == f"{tag_lower}.png" or fl.startswith(f"{tag_lower}_"):
                    entity_tags_with_refs.append((tag, f))
                    break

    async def _get_ref_url(tag, filename):
        url = await asyncio.to_thread(storage.get_signed_url, "references", f"{project_id}/{filename}")
        return tag, url

    url_results = await asyncio.gather(*[_get_ref_url(t, f) for t, f in entity_tags_with_refs])

    references = {
        tag: {"image_url": url, "source": "generated"}
        for tag, url in url_results
    }

    return {
        "project_id": project_id,
        "format": project.get("output_format", "storyboard"),
        "script": {
            "title": project.get("name", "Untitled"),
            "content": script_content,
        },
        "world_config": {
            "world_context": world_config.get("world_context", {}),
            "characters": {
                c.get("tag"): c for c in world_config.get("characters", [])
            },
            "locations": {
                l.get("tag"): l for l in world_config.get("locations", [])
            },
            "props": {
                p.get("tag"): p for p in world_config.get("props", [])
            },
        },
        "references": references,
        "contract_version": "2.0",
    }


@router.get("/{project_id}/produce/runs")
async def list_production_runs(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List all production runs for a project."""
    dal = AsyncDAL(get_user_client(user.access_token))

    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    runs = await dal.get_production_runs(project_id)
    return {"runs": runs}
