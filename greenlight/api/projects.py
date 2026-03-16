"""
Projects API router.

CRUD operations for projects, backed by Supabase via the DAL.
All endpoints require authentication and use UUID-based project IDs.
"""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

import logging
import traceback

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, File, UploadFile
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import AsyncDAL
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.core.pipeline_context import PipelineContext
from greenlight.core.vision import analyze_reference_image, merge_analysis_into_entity

router = APIRouter()
logger = logging.getLogger(__name__)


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
# Request / Response models
# =============================================================================

class ProjectCreate(BaseModel):
    """Request to create a new project."""
    name: str
    visual_style: str = "live_action"
    media_type: str = "standard"
    template: str = "feature_film"
    logline: str = ""
    genre: str = "Drama"
    pitch: str = ""


class ProjectResponse(BaseModel):
    """Project information response."""
    id: str
    name: str
    created_at: str
    last_modified: str
    status: str = "ready"
    has_pitch: bool = False
    has_world_config: bool = False
    has_script: bool = False
    has_visual_script: bool = False
    has_storyboard: bool = False


class UpdatePitchRequest(BaseModel):
    """Request to update a pitch."""
    content: str = ""


class UpdatePromptRequest(BaseModel):
    """Request to update a single frame prompt."""
    frame_id: str
    prompt: str = ""


class RegenerateFrameRequest(BaseModel):
    """Request to regenerate a single frame."""
    frame_id: str


class GenerateReferenceRequest(BaseModel):
    """Request to generate a reference image."""
    tag: str
    overwrite: bool = False


class CreateCheckpointRequest(BaseModel):
    """Request to create a checkpoint."""
    name: Optional[str] = None
    description: str = ""


class RestoreCheckpointRequest(BaseModel):
    """Request to restore a checkpoint."""
    checkpoint_id: str


class VisualStyleRequest(BaseModel):
    """Request to update visual style."""
    visual_style: str = "live_action"


class WorldContextFieldRequest(BaseModel):
    """Request to update a single world context field."""
    value: str = ""


class RestoreFrameVersionRequest(BaseModel):
    """Request to restore a frame version."""
    frame_id: str
    version_id: str


# =============================================================================
# Helpers
# =============================================================================

def _get_dal(user: UserContext) -> AsyncDAL:
    """Create an AsyncDAL instance scoped to the authenticated user's RLS context."""
    return AsyncDAL(get_user_client(user.access_token))


def _project_to_response(project: dict) -> ProjectResponse:
    """Convert a DAL project dict to a ProjectResponse."""
    return ProjectResponse(
        id=project["id"],
        name=project.get("name", ""),
        created_at=project.get("created_at", ""),
        last_modified=project.get("last_modified", ""),
        status=project.get("status", "ready"),
        has_pitch=project.get("has_pitch", False),
        has_world_config=project.get("has_world_config", False),
        has_script=project.get("has_script", False),
        has_visual_script=project.get("has_visual_script", False),
        has_storyboard=project.get("has_storyboard", False),
    )


async def _require_project(dal: AsyncDAL, project_id: str, user_id: str) -> dict:
    """Fetch a project or raise 404. Returns 404 (not 403) if project exists but belongs to another user."""
    project = await dal.get_project(project_id)
    if not project or project.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


async def _run_image_analysis_background(
    project_id: str,
    tag: str,
    image_bytes: bytes,
    access_token: str,
) -> None:
    """Background task: analyze uploaded reference image and merge into entity dossier.

    Runs vision analysis, then merges results into the entity's world config
    fields — only populating empty/missing fields, never overwriting user data.
    """
    try:
        dal = AsyncDAL(get_user_client(access_token))
        config = await dal.get_world_config(project_id)

        # Find the entity and determine its type
        entity = None
        entity_type = None
        entity_category = None
        for etype, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
            for ent in config.get(key, []):
                if ent.get("tag") == tag:
                    entity = ent
                    entity_type = etype
                    entity_category = key
                    break
            if entity:
                break

        if not entity or not entity_type:
            logger.warning("Image analysis skipped: entity %s not found in world config", tag)
            return

        # Run vision analysis
        suggestions = await analyze_reference_image(
            image_bytes=image_bytes,
            entity_tag=tag,
            entity_type=entity_type,
            existing_entity=entity,
        )

        if not suggestions:
            logger.info("Vision analysis returned no suggestions for %s", tag)
            return

        # Re-fetch config to get the latest state (avoid stale writes)
        config = await dal.get_world_config(project_id)
        for ent in config.get(entity_category, []):
            if ent.get("tag") == tag:
                entity = ent
                break

        # Merge suggestions into entity, only filling empty fields
        updated_fields = merge_analysis_into_entity(entity, suggestions)

        if updated_fields:
            # Strip computed imagePaths before saving
            for cat in ["characters", "locations", "props"]:
                for ent in config.get(cat, []):
                    ent.pop("imagePath", None)
            await dal.save_world_config(project_id, config)
            logger.info(
                "Vision analysis updated %d fields for %s: %s",
                len(updated_fields), tag, list(updated_fields.keys()),
            )
        else:
            logger.info("Vision analysis: all suggested fields already populated for %s", tag)

    except Exception:
        # Never let background task crash propagate — the upload already succeeded
        logger.error("Background image analysis failed for %s/%s: %s", project_id, tag, traceback.format_exc())


# =============================================================================
# PROJECT CRUD
# =============================================================================

@router.get("")
async def list_projects(user: UserContext = Depends(get_current_user)) -> list[ProjectResponse]:
    """List all projects for the authenticated user."""
    dal = _get_dal(user)
    projects = await dal.list_projects(user.user_id)
    return [_project_to_response(p) for p in projects]


@router.post("")
async def create_project(
    request: ProjectCreate,
    user: UserContext = Depends(get_current_user),
) -> ProjectResponse:
    """Create a new project."""
    dal = _get_dal(user)
    try:
        project = await dal.create_project(
            user_id=user.user_id,
            name=request.name,
            visual_style=request.visual_style,
            media_type=request.media_type,
            template=request.template,
            logline=request.logline,
            genre=request.genre,
            pitch=request.pitch,
        )
        return _project_to_response(project)
    except Exception as e:
        err = str(e)
        if "duplicate key" in err or "23505" in err:
            raise HTTPException(
                status_code=409,
                detail=f"A project named '{request.name}' already exists",
            )
        logger.error("Failed to create project for user %s: %s", user.user_id, e)
        raise HTTPException(status_code=500, detail="Failed to create project")


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> ProjectResponse:
    """Get a single project by ID."""
    dal = _get_dal(user)
    project = await _require_project(dal, project_id, user.user_id)
    return _project_to_response(project)


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete a project and all related data."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    await dal.delete_project(project_id)
    return {"success": True, "message": "Project deleted"}


# =============================================================================
# PITCH
# =============================================================================

@router.get("/{project_id}/pitch")
async def get_pitch(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Get the pitch content for a project."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    content = await dal.get_pitch(project_id)
    return {"content": content}


@router.put("/{project_id}/pitch")
async def update_pitch(
    project_id: str,
    body: UpdatePitchRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Update the pitch content for a project."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    await dal.save_pitch(project_id, body.content)
    await dal.update_project(project_id, {})  # Bumps last_modified
    return {"success": True}


# =============================================================================
# WORLD CONFIG
# =============================================================================

@router.get("/{project_id}/world")
async def get_world_config(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Get the world config for a project.

    Dynamically adds imagePath (signed URL) for each entity that has
    a reference image stored in Supabase Storage.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    return await dal.get_world_config(project_id)


@router.patch("/{project_id}/world/entity/{tag}")
async def update_entity(
    project_id: str,
    tag: str,
    body: dict,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Update entity fields within the world config.

    Searches characters, locations, and props arrays for the entity tag
    and applies all fields from the request body.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    success = await dal.update_entity(project_id, tag, body)
    if not success:
        raise HTTPException(status_code=404, detail=f"Entity '{tag}' not found")

    return {"success": True, "updated_fields": list(body.keys())}


@router.delete("/{project_id}/entities/{tag}")
async def delete_entity(
    project_id: str,
    tag: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete an entity from the world config and clean up its reference images.

    Removes the entity from whichever category it belongs to (characters,
    locations, or props) and deletes all associated reference images from
    the reference-images storage bucket.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    # Remove entity from world config
    success = await dal.delete_entity(project_id, tag)
    if not success:
        raise HTTPException(status_code=404, detail=f"Entity '{tag}' not found")

    # Clean up reference images in storage
    deleted_count = 0
    try:
        storage = _get_storage()
        all_files = await asyncio.to_thread(storage.list_files, "references", project_id)
        tag_lower = tag.lower()
        matching = [
            f for f in all_files
            if f.lower() == f"{tag_lower}.png" or f.lower().startswith(f"{tag_lower}_")
        ]
        for filename in matching:
            await asyncio.to_thread(
                storage.delete_image, "references", f"{project_id}/{filename}"
            )
            deleted_count += 1
    except Exception as e:
        logger.warning("Failed to clean up reference images for %s: %s", tag, e)

    return {"success": True, "deleted": tag, "references_removed": deleted_count}


@router.patch("/{project_id}/world/context/{field}")
async def update_world_context_field(
    project_id: str,
    field: str,
    body: WorldContextFieldRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Update a single world_context field."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    valid_fields = {
        # New v2 fields
        "principles", "era", "advancements", "lore", "cultures",
        # Kept fields
        "social_structure", "clothing_norms", "architecture_style",
        "color_palette", "lighting_style", "mood",
        # Old names (transition period)
        "setting", "time_period", "cultural_context", "technology_level",
    }
    if field not in valid_fields:
        raise HTTPException(status_code=400, detail=f"Invalid field key: {field}")

    await dal.update_world_context_field(project_id, field, body.value)
    return {"success": True, "field": field, "value": body.value}


@router.put("/{project_id}/visual-style")
async def update_visual_style(
    project_id: str,
    body: VisualStyleRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Update the visual style of a project."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    valid_styles = {
        "live_action", "anime", "animation_2d", "animation_3d",
        "cartoon", "claymation", "mixed",
    }
    if body.visual_style not in valid_styles:
        raise HTTPException(status_code=400, detail=f"Invalid visual style: {body.visual_style}")

    # Update world config if it exists
    config = await dal.get_world_config(project_id)
    if config and config.get("characters") is not None:
        # Strip computed fields before saving
        for entity_type in ["characters", "locations", "props"]:
            for entity in config.get(entity_type, []):
                entity.pop("imagePath", None)
        config["visual_style"] = body.visual_style
        await dal.save_world_config(project_id, config)

    # Also update the project row
    await dal.update_project(project_id, {"visual_style": body.visual_style})

    return {"success": True, "visual_style": body.visual_style}


# =============================================================================
# STORYBOARD
# =============================================================================

@router.get("/{project_id}/storyboard")
async def get_storyboard(
    project_id: str,
    page: int = 1,
    per_page: int = 50,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Get storyboard frames and visual script.

    Returns frames from prompts table (card UI format) with signed
    image URLs from Supabase Storage. Supports pagination.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    result = await dal.get_storyboard_frames(project_id)

    # Paginate frames
    frames = result.get("frames", [])
    total = len(frames)
    start = (page - 1) * per_page
    end = start + per_page
    result["frames"] = frames[start:end]
    result["pagination"] = {
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": (total + per_page - 1) // per_page if total > 0 else 1,
    }
    return result


@router.post("/{project_id}/storyboard/frame/update-prompt")
async def update_frame_prompt(
    project_id: str,
    body: UpdatePromptRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Update a single frame's prompt text."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not body.frame_id:
        raise HTTPException(status_code=400, detail="frame_id is required")

    success = await dal.update_prompt(project_id, body.frame_id, body.prompt)
    if not success:
        raise HTTPException(status_code=404, detail=f"Frame '{body.frame_id}' not found")

    return {"success": True, "message": f"Updated prompt for {body.frame_id}"}


@router.post("/{project_id}/storyboard/frame/regenerate")
async def regenerate_frame(
    project_id: str,
    body: RegenerateFrameRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Regenerate a single storyboard frame image.

    Uses PipelineContext to create a temporary filesystem, runs the
    storyboard pipeline for one frame, then syncs the result back
    to Supabase Storage.
    """
    from greenlight.pipelines.storyboard import StoryboardPipeline

    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not body.frame_id:
        raise HTTPException(status_code=400, detail="frame_id is required")

    ctx = PipelineContext(project_id, get_user_client(user.access_token))

    try:
        await ctx.setup(needed=[
            "world_bible/world_config.json",
            "storyboard/prompts.json",
            "storyboard/visual_script.json",
        ])
        await ctx.download_all_references()

        pipeline = StoryboardPipeline(
            project_path=ctx.project_path,
            image_model="flux_2_pro",
        )
        result = await pipeline.generate_single_frame(body.frame_id, force=True)

        # Sync generated image back to Supabase Storage
        await ctx.sync_generated_images()

        return result

    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


# =============================================================================
# REFERENCES
# =============================================================================

@router.post("/{project_id}/references/upload")
async def upload_reference(
    project_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    tag: str = "",
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Upload a reference image for an entity.

    Accepts PNG, JPEG, and WebP images.
    Converts to PNG and stores in Supabase Storage under the
    reference-images bucket as {project_id}/{tag}.png.
    """
    from PIL import Image
    import io

    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not tag:
        raise HTTPException(status_code=400, detail="tag query parameter is required")

    valid_types = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
    if file.content_type not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type: {file.content_type}. Accepts PNG, JPEG, WebP.",
        )

    import tempfile
    from greenlight.pipelines.references import add_label_to_image, get_display_name_from_tag

    tmp_path: Path | None = None
    try:
        content = await file.read()

        # Limit image upload to 20MB
        max_size = 20 * 1024 * 1024  # 20MB
        if len(content) > max_size:
            raise HTTPException(
                status_code=400,
                detail=f"File too large ({len(content) // (1024*1024)}MB). Maximum is 20MB.",
            )

        # Open image and convert to PNG bytes
        image = Image.open(io.BytesIO(content))
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")

        # Save to a temp file so we can burn the label onto it
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            image.save(tmp_path, "PNG")

        # Determine display name from world config entity, fall back to tag
        display_name = None
        try:
            config = await dal.get_world_config(project_id)
            for category in ["characters", "locations", "props"]:
                for entity in config.get(category, []):
                    if entity.get("tag") == tag:
                        display_name = entity.get("name", "")
                        break
                if display_name is not None:
                    break
        except Exception:
            pass
        if not display_name:
            display_name = get_display_name_from_tag(tag)
        display_name = display_name.upper()

        # Burn label into the image before uploading
        add_label_to_image(tmp_path, display_name)

        png_bytes = tmp_path.read_bytes()

        # Upload to Supabase Storage
        storage = _get_storage()
        filename = f"{tag}_{uuid4().hex[:8]}.png"
        storage_path = await asyncio.to_thread(
            storage.upload_image, "references", project_id, filename, png_bytes,
        )

        # Return a signed URL so the frontend can display immediately
        signed_url = await asyncio.to_thread(storage.get_signed_url, "references", storage_path)

        # Mark entity as user-uploaded and set this as the key reference
        try:
            config = await dal.get_world_config(project_id)
            for category in ["characters", "locations", "props"]:
                for entity in config.get(category, []):
                    if entity.get("tag") == tag:
                        entity["userUploaded"] = True
                        entity["keyReference"] = filename
                        break
            # Strip computed imagePaths before persisting (re-added on read)
            for category in ["characters", "locations", "props"]:
                for entity in config.get(category, []):
                    entity.pop("imagePath", None)
            await dal.save_world_config(project_id, config)
        except Exception as cfg_err:
            logger.warning("Failed to update world config after upload: %s", cfg_err)

        # Fire off background vision analysis to auto-populate empty dossier fields
        background_tasks.add_task(
            _run_image_analysis_background,
            project_id=project_id,
            tag=tag,
            image_bytes=png_bytes,
            access_token=user.access_token,
        )

        return {
            "success": True,
            "message": f"Reference uploaded for {tag}",
            "imagePath": signed_url,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Upload failed for project %s tag %s: %s", project_id, tag, traceback.format_exc())
        raise HTTPException(status_code=500, detail="Upload failed. Please try again.")
    finally:
        # Always clean up temp file
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@router.get("/{project_id}/references/{tag}")
async def list_references(
    project_id: str,
    tag: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """List reference images stored for a given entity tag.

    Returns all files whose name is exactly ``{tag}.png`` or starts with
    ``{tag}_`` (e.g. directional variants like ``LOC_PALACE_north.png``).
    The ``path`` field is formatted as ``references/{project_id}/{filename}``
    so the frontend can construct the image URL via the /api/images proxy.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    storage = _get_storage()
    all_files = await asyncio.to_thread(storage.list_files, "references", project_id)

    tag_lower = tag.lower()
    matching = [
        f for f in all_files
        if f.lower() == f"{tag_lower}.png" or f.lower().startswith(f"{tag_lower}_")
    ]

    # Get keyReference filename from world config
    config = await dal.get_world_config(project_id)
    key_reference_name = None
    for category in ["characters", "locations", "props"]:
        for entity in config.get(category, []):
            if entity.get("tag") == tag:
                key_reference_name = entity.get("keyReference", "")
                break
        if key_reference_name is not None:
            break

    # Generate all signed URLs in parallel to avoid sequential 100-200ms latency per file
    async def _get_url(fname):
        path = f"{project_id}/{fname}"
        return fname, await asyncio.to_thread(storage.get_signed_url, "references", path)

    url_results = await asyncio.gather(*[_get_url(f) for f in matching])

    images = []
    for filename, signed_url in url_results:
        # Mark as key if it matches keyReference, or if it's the first file when no key is set
        is_key = bool(key_reference_name and filename == key_reference_name)
        images.append({
            "path": signed_url or f"references/{project_id}/{filename}",
            "name": filename,
            "isKey": is_key,
        })

    # If no explicit key is set, mark the first image as key (visual hint only)
    if images and not any(img["isKey"] for img in images):
        images[0]["isKey"] = True

    return {"images": images}


class SetKeyReferenceRequest(BaseModel):
    imageName: str  # filename (e.g. "CHAR_MEI_ab12cd34.png"), NOT a signed URL


@router.post("/{project_id}/references/{tag}/set-key")
async def set_key_reference(
    project_id: str,
    tag: str,
    body: SetKeyReferenceRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Set a reference image as the key (featured) image for an entity.

    Stores the filename in the entity's keyReference field so that
    _add_reference_urls can resolve the correct signed URL on read.
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not body.imageName:
        raise HTTPException(status_code=400, detail="imageName is required")

    # Verify the file actually exists in storage
    storage = _get_storage()
    existing = await asyncio.to_thread(storage.list_files, "references", project_id)
    if body.imageName not in existing:
        raise HTTPException(status_code=404, detail=f"Image '{body.imageName}' not found in storage")

    # Get current world config
    config = await dal.get_world_config(project_id)

    # Find and update the entity's keyReference
    updated = False
    for category in ["characters", "locations", "props"]:
        for entity in config.get(category, []):
            if entity.get("tag") == tag:
                entity["keyReference"] = body.imageName
                updated = True
                break
        if updated:
            break

    if not updated:
        raise HTTPException(status_code=404, detail=f"Entity '{tag}' not found")

    # Strip computed imagePaths before saving (they are re-added on read)
    for category in ["characters", "locations", "props"]:
        for entity in config.get(category, []):
            entity.pop("imagePath", None)

    # Save updated config
    await dal.save_world_config(project_id, config)

    return {"success": True, "message": f"Key reference set for {tag}"}


@router.post("/{project_id}/references/label-all")
async def label_all_references(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Label all existing reference images for a project.

    Downloads reference images from Supabase Storage to a temp directory,
    applies entity name labels via label_existing_references(), then
    re-uploads the labeled images.
    """
    from greenlight.pipelines.references import label_existing_references

    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    ctx = PipelineContext(project_id, get_user_client(user.access_token))

    try:
        await ctx.setup(needed=["world_bible/world_config.json"])
        await ctx.download_all_references()

        # Load world config for entity name lookups
        import json as _json
        config_path = ctx.project_path / "world_bible" / "world_config.json"
        world_config = _json.loads(config_path.read_text(encoding="utf-8"))

        refs_dir = ctx.project_path / "references"
        labeled_count = label_existing_references(refs_dir, world_config)

        # Re-upload labeled images to Supabase
        await ctx.sync_reference_images()

        return {"success": True, "labeled": labeled_count}

    except Exception as e:
        logger.error("label-all failed for project %s: %s", project_id, traceback.format_exc())
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


@router.post("/{project_id}/entities/{tag}/analyze-image")
async def analyze_entity_image(
    project_id: str,
    tag: str,
    dry_run: bool = False,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Manually trigger vision analysis of an entity's key reference image.

    Downloads the entity's current key reference image from Supabase Storage,
    runs vision analysis, and merges results into the entity's dossier fields
    (only filling empty/missing fields).
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    # Find the entity and its type
    config = await dal.get_world_config(project_id)
    entity = None
    entity_type = None
    entity_category = None
    for etype, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
        for ent in config.get(key, []):
            if ent.get("tag") == tag:
                entity = ent
                entity_type = etype
                entity_category = key
                break
        if entity:
            break

    if not entity or not entity_type:
        raise HTTPException(status_code=404, detail=f"Entity '{tag}' not found")

    # Resolve the reference image file
    storage = _get_storage()
    all_files = await asyncio.to_thread(storage.list_files, "references", project_id)

    key_ref = entity.get("keyReference", "")
    tag_lower = tag.lower()
    resolved_file = None

    if key_ref and key_ref in set(all_files):
        resolved_file = key_ref
    else:
        for f in all_files:
            fl = f.lower()
            if fl == f"{tag_lower}.png" or fl.startswith(f"{tag_lower}_"):
                resolved_file = f
                break

    if not resolved_file:
        raise HTTPException(
            status_code=404,
            detail=f"No reference image found for entity '{tag}'. Upload one first.",
        )

    # Download the image bytes
    try:
        image_bytes = await asyncio.to_thread(
            storage.download_image, "references", f"{project_id}/{resolved_file}"
        )
    except Exception as e:
        logger.error("Failed to download reference for %s: %s", tag, e)
        raise HTTPException(status_code=500, detail="Failed to download reference image")

    # Run vision analysis
    try:
        suggestions = await analyze_reference_image(
            image_bytes=image_bytes,
            entity_tag=tag,
            entity_type=entity_type,
            existing_entity=entity,
        )
    except Exception as e:
        logger.error("Vision analysis failed for %s: %s", tag, e)
        raise HTTPException(status_code=500, detail=f"Vision analysis failed: {e}")

    if not suggestions:
        return {"success": True, "message": "Analysis returned no suggestions", "updated_fields": [], "suggestions": {}}

    if dry_run:
        # Return suggestions without persisting — let the frontend populate editedFields
        return {
            "success": True,
            "message": f"Analyzed image for {tag} (dry run)",
            "suggestions": suggestions,
            "updated_fields": list(suggestions.keys()),
        }

    # Re-fetch config, merge, save
    config = await dal.get_world_config(project_id)
    for ent in config.get(entity_category, []):
        if ent.get("tag") == tag:
            entity = ent
            break

    updated_fields = merge_analysis_into_entity(entity, suggestions, overwrite=True)

    if updated_fields:
        for cat in ["characters", "locations", "props"]:
            for ent in config.get(cat, []):
                ent.pop("imagePath", None)
        await dal.save_world_config(project_id, config)

    return {
        "success": True,
        "message": f"Analyzed image for {tag}",
        "suggestions": suggestions,
        "updated_fields": list(updated_fields.keys()),
    }


@router.post("/{project_id}/references/generate")
async def generate_reference(
    project_id: str,
    body: GenerateReferenceRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Generate a single entity's reference image via the references pipeline.

    Uses PipelineContext to set up a temp directory, runs the
    ReferencesPipeline for one entity, then syncs the output image
    back to Supabase Storage.
    """
    from greenlight.pipelines.references import ReferencesPipeline

    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not body.tag:
        raise HTTPException(status_code=400, detail="tag is required")

    # Determine entity type from world config
    config = await dal.get_world_config(project_id)
    entity_type = None
    for etype, key in [("character", "characters"), ("location", "locations"), ("prop", "props")]:
        for entity in config.get(key, []):
            if entity.get("tag") == body.tag:
                entity_type = etype
                break
        if entity_type:
            break

    if not entity_type:
        raise HTTPException(status_code=404, detail=f"Entity '{body.tag}' not found")

    # Check if reference already exists (unless overwrite requested)
    if not body.overwrite:
        storage = _get_storage()
        existing = await asyncio.to_thread(storage.list_files, "references", project_id)
        tag_lower = body.tag.lower()
        existing_match = next(
            (f for f in existing if f.lower() == f"{tag_lower}.png" or f.lower().startswith(f"{tag_lower}_")),
            None,
        )
        if existing_match:
            url = await asyncio.to_thread(storage.get_signed_url, "references", f"{project_id}/{existing_match}")
            return {"success": True, "message": "Reference already exists", "imagePath": url}

    ctx = PipelineContext(project_id, get_user_client(user.access_token))

    try:
        await ctx.setup(needed=[
            "world_bible/world_config.json",
            "world_bible/pitch.md",
        ])
        # Only download the single reference we're regenerating (if it exists)
        # to avoid race conditions when multiple regenerations run concurrently.
        # download_all_references would pull stale copies of other entities that
        # sync_reference_images would then overwrite back to storage.

        pipeline = ReferencesPipeline(
            project_path=ctx.project_path,
            image_model="p_image",
        )
        result = await pipeline.generate_single(entity_type, body.tag)

        if not result.get("success"):
            return result

        # Upload ONLY the newly generated image, not all references
        refs_dir = ctx.project_path / "references"
        generated_file = refs_dir / f"{body.tag}.png"
        if generated_file.exists():
            from greenlight.core.pipeline_context import async_read_bytes
            image_data = await async_read_bytes(generated_file)
            storage = _get_storage()
            await asyncio.to_thread(
                storage.upload_image,
                "references", project_id, f"{body.tag}.png", image_data
            )

        # Return signed URL for the generated image
        storage = _get_storage()
        signed_url = await asyncio.to_thread(
            storage.get_signed_url, "references", f"{project_id}/{body.tag}.png"
        )
        return {"success": True, "imagePath": signed_url}

    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        await ctx.cleanup()


# =============================================================================
# CHECKPOINTS
# =============================================================================

@router.get("/{project_id}/storyboard/checkpoints")
async def get_checkpoints(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Get all checkpoints for a project."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    checkpoints = await dal.get_checkpoints(project_id)
    return {"checkpoints": checkpoints}


@router.post("/{project_id}/storyboard/checkpoints/create")
async def create_checkpoint(
    project_id: str,
    body: CreateCheckpointRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Create a new checkpoint of the current project state."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    name = body.name or f"Checkpoint {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    checkpoint = await dal.create_checkpoint(
        project_id=project_id,
        name=name,
        description=body.description,
    )
    return {"success": True, "checkpoint": checkpoint}


@router.post("/{project_id}/storyboard/checkpoints/restore")
async def restore_checkpoint(
    project_id: str,
    body: RestoreCheckpointRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Restore a project to a checkpoint state."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    if not body.checkpoint_id:
        raise HTTPException(status_code=400, detail="checkpoint_id is required")

    result = await dal.restore_checkpoint(project_id, body.checkpoint_id)
    return result


@router.delete("/{project_id}/storyboard/checkpoints/{cp_id}")
async def delete_checkpoint(
    project_id: str,
    cp_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete a checkpoint."""
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)
    result = await dal.delete_checkpoint(project_id, cp_id)
    return result


# =============================================================================
# REFERENCE DIAGNOSTICS
# =============================================================================

@router.get("/{project_id}/references/resolve-check")
async def resolve_check(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Diagnostic: show how each entity's reference image resolves.

    For every entity in the world config, returns:
    - tag, name, keyReference filename
    - whether the keyReference file exists in storage
    - the resolved signed URL (using same priority as generation)
    - which resolution method was used (keyReference vs prefix fallback)
    """
    dal = _get_dal(user)
    await _require_project(dal, project_id, user.user_id)

    config = await dal.get_world_config(project_id)
    storage = _get_storage()
    all_files = await asyncio.to_thread(storage.list_files, "references", project_id)
    all_files_set = set(all_files)

    results = []
    for entity_type in ["characters", "locations", "props"]:
        for entity in config.get(entity_type, []):
            tag = entity.get("tag", "")
            name = entity.get("name", "")
            key_ref = entity.get("keyReference", "")
            tag_lower = tag.lower()

            resolved_file = None
            method = None

            # Priority 1: keyReference
            if key_ref and key_ref in all_files_set:
                resolved_file = key_ref
                method = "keyReference"
            elif key_ref:
                # keyReference is set but file is missing
                method = "keyReference_MISSING"
            # Priority 2: prefix fallback
            if not resolved_file:
                for f in all_files:
                    fl = f.lower()
                    if fl == f"{tag_lower}.png" or fl.startswith(f"{tag_lower}_"):
                        resolved_file = f
                        if method != "keyReference_MISSING":
                            method = "prefix_fallback"
                        else:
                            method = "keyReference_MISSING_fell_back_to_prefix"
                        break

            signed_url = None
            if resolved_file:
                signed_url = await asyncio.to_thread(
                    storage.get_signed_url, "references", f"{project_id}/{resolved_file}"
                )

            # Count total files for this entity
            matching_files = [
                f for f in all_files
                if f.lower() == f"{tag_lower}.png" or f.lower().startswith(f"{tag_lower}_")
            ]

            results.append({
                "entity_type": entity_type.rstrip("s"),
                "tag": tag,
                "name": name,
                "keyReference": key_ref or None,
                "keyReference_exists": bool(key_ref and key_ref in all_files_set),
                "resolved_file": resolved_file,
                "resolution_method": method or "none",
                "signed_url": signed_url,
                "total_files_for_entity": len(matching_files),
                "all_files": matching_files,
            })

    return {
        "project_id": project_id,
        "total_entities": len(results),
        "total_reference_files": len(all_files),
        "entities": results,
    }


# =============================================================================
# FRAME VERSIONS
# =============================================================================

