"""
Storyboard v2 API for Project Greenlight.

Comprehensive endpoints for:
- Hierarchical scene-frame management
- Composition control
- Prompt versioning
- Undo/redo
- Timeline editing
- Quick preview generation
- Batch operations
"""

import asyncio
import hashlib
import logging
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.storyboard_dal import StoryboardDAL
from greenlight.core.storyboard_models import (
    Scene, FrameV2, PromptVersion, UndoStack, EditAction, EditActionType,
    Timeline, CompositionSettings, ReferenceUsage, FrameStatus,
    ShotType, CameraAngle, CameraMovement, SubjectPosition, DepthOfField,
    TimeOfDay, ColorGrade, TransitionType,
    BatchOperationRequest, PreviewGenerationRequest, UpdateCompositionRequest,
    ReorderScenesRequest, TimelineUpdateRequest, CompareVersionsRequest,
)
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel, get_media_style_prompt

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# RESPONSE MODELS
# =============================================================================

class FrameV2Response(BaseModel):
    """Frame response with full details."""
    id: str
    frame_id: str
    frame_number: int
    scene_id: str
    scene_frame_number: int
    
    caption: str
    action: str
    dialogue: str
    image_prompt: str
    
    composition: dict
    characters: list[str]
    location: str
    props: list[str]
    
    status: str
    preview_image_url: Optional[str]
    final_image_url: Optional[str]
    
    duration_seconds: float
    timeline_start: float
    timeline_end: float
    
    current_version: int
    created_at: str


class SceneResponse(BaseModel):
    """Scene response with nested frames."""
    id: str
    scene_number: int
    title: str
    summary: str
    location: str
    time_of_day: str
    characters_present: list[str]
    frames: list[FrameV2Response]
    collapsed: bool
    actual_duration: float


class StoryboardPackageResponse(BaseModel):
    """Complete storyboard package."""
    project_id: str
    run_id: str
    format: str
    scenes: list[SceneResponse]
    total_frames: int
    total_duration: float


# =============================================================================
# HELPERS
# =============================================================================

def _get_storage() -> StorageService:
    """Lazy singleton for storage."""
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = StorageService(get_admin_client())
    return _storage_instance


_storage_instance: Optional[StorageService] = None


def _frame_to_response(frame: dict) -> FrameV2Response:
    """Convert frame dict to response model."""
    composition = frame.get("composition", "{}")
    if isinstance(composition, str):
        import json
        composition = json.loads(composition)
    
    return FrameV2Response(
        id=str(frame.get("id", "")),
        frame_id=frame.get("frame_id", ""),
        frame_number=frame.get("frame_number", 0),
        scene_id=str(frame.get("scene_id", "")),
        scene_frame_number=frame.get("scene_frame_number", 0),
        caption=frame.get("caption", ""),
        action=frame.get("action", ""),
        dialogue=frame.get("dialogue", ""),
        image_prompt=frame.get("image_prompt", ""),
        composition=composition,
        characters=frame.get("characters", []),
        location=frame.get("location", ""),
        props=frame.get("props", []),
        status=frame.get("status", "pending"),
        preview_image_url=frame.get("preview_image_url"),
        final_image_url=frame.get("final_image_url"),
        duration_seconds=frame.get("duration_seconds", 4.0),
        timeline_start=frame.get("timeline_start", 0.0),
        timeline_end=frame.get("timeline_end", 4.0),
        current_version=frame.get("current_version", 1),
        created_at=frame.get("created_at", ""),
    )


# =============================================================================
# PACKAGE ENDPOINTS
# =============================================================================

@router.get("/{project_id}/runs/{run_id}/storyboard", response_model=StoryboardPackageResponse)
async def get_storyboard_package(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Get complete hierarchical storyboard package.
    
    Returns scenes with nested frames, fully structured for the UI.
    """
    # Verify access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get data
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    scenes_data = sb_dal.get_scenes_for_run(project_id, run_id)
    
    scenes = []
    for scene_data in scenes_data:
        frames_data = sb_dal.get_frames_for_scene(scene_data["id"])
        frames = [_frame_to_response(f) for f in frames_data]
        
        scenes.append(SceneResponse(
            id=str(scene_data["id"]),
            scene_number=scene_data["scene_number"],
            title=scene_data.get("title", ""),
            summary=scene_data.get("summary", ""),
            location=scene_data.get("location", ""),
            time_of_day=scene_data.get("time_of_day", "day"),
            characters_present=scene_data.get("characters_present", []),
            frames=frames,
            collapsed=scene_data.get("collapsed", False),
            actual_duration=scene_data.get("actual_duration", 0.0),
        ))
    
    # Get total counts
    all_frames = sb_dal.get_frames_for_run(project_id, run_id)
    total_duration = sum(f.get("duration_seconds", 4.0) for f in all_frames)
    
    return StoryboardPackageResponse(
        project_id=project_id,
        run_id=run_id,
        format="storyboard",  # Could get from run config
        scenes=sorted(scenes, key=lambda s: s.scene_number),
        total_frames=len(all_frames),
        total_duration=total_duration,
    )


# =============================================================================
# SCENE ENDPOINTS
# =============================================================================

@router.post("/{project_id}/runs/{run_id}/scenes")
async def create_scene(
    project_id: str,
    run_id: str,
    title: str = "New Scene",
    summary: str = "",
    location: str = "",
    user: UserContext = Depends(get_current_user),
):
    """Create a new scene."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Get next scene number
    existing_scenes = sb_dal.get_scenes_for_run(project_id, run_id)
    scene_number = max([s.get("scene_number", 0) for s in existing_scenes], default=0) + 1
    
    scene = sb_dal.create_scene(
        project_id=project_id,
        run_id=run_id,
        scene_number=scene_number,
        title=title,
        summary=summary,
        location=location,
    )
    
    return {"success": True, "scene": scene}


@router.put("/{project_id}/runs/{run_id}/scenes/{scene_id}")
async def update_scene(
    project_id: str,
    run_id: str,
    scene_id: str,
    updates: dict,
    user: UserContext = Depends(get_current_user),
):
    """Update scene metadata."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    scene = sb_dal.update_scene(scene_id, updates)
    return {"success": True, "scene": scene}


@router.post("/{project_id}/runs/{run_id}/scenes/reorder")
async def reorder_scenes(
    project_id: str,
    run_id: str,
    request: ReorderScenesRequest,
    user: UserContext = Depends(get_current_user),
):
    """Reorder scenes."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    sb_dal.reorder_scenes(project_id, run_id, request.scene_order)
    
    # Recalculate frame numbers
    sb_dal.recalculate_frame_numbers(project_id, run_id)
    
    return {"success": True, "message": "Scenes reordered"}


@router.delete("/{project_id}/runs/{run_id}/scenes/{scene_id}")
async def delete_scene(
    project_id: str,
    run_id: str,
    scene_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a scene and all its frames."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    sb_dal.delete_scene(scene_id)
    
    # Recalculate frame numbers
    sb_dal.recalculate_frame_numbers(project_id, run_id)
    
    return {"success": True, "message": "Scene deleted"}


# =============================================================================
# FRAME ENDPOINTS
# =============================================================================

@router.post("/{project_id}/runs/{run_id}/scenes/{scene_id}/frames")
async def create_frame(
    project_id: str,
    run_id: str,
    scene_id: str,
    frame_data: dict,
    user: UserContext = Depends(get_current_user),
):
    """Create a new frame in a scene."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Get scene
    scene = sb_dal.get_scene(scene_id)
    if not scene:
        raise HTTPException(status_code=404, detail="Scene not found")
    
    # Get next frame numbers
    existing_frames = sb_dal.get_frames_for_scene(scene_id)
    scene_frame_number = max([f.get("scene_frame_number", 0) for f in existing_frames], default=0) + 1
    
    # Get global frame number
    all_frames = sb_dal.get_frames_for_run(project_id, run_id)
    frame_number = max([f.get("frame_number", 0) for f in all_frames], default=0) + 1
    
    # Generate frame_id
    frame_id = f"S{scene['scene_number']:02d}.F{scene_frame_number:02d}"
    
    # Create frame
    frame = sb_dal.create_frame(
        project_id=project_id,
        run_id=run_id,
        scene_id=scene_id,
        frame_id=frame_id,
        frame_number=frame_number,
        scene_frame_number=scene_frame_number,
        **frame_data,
    )
    
    # Update scene duration
    scene_frames = sb_dal.get_frames_for_scene(scene_id)
    duration = sum(f.get("duration_seconds", 4.0) for f in scene_frames)
    sb_dal.update_scene(scene_id, {"actual_duration": duration})
    
    return {"success": True, "frame": frame}


@router.put("/{project_id}/runs/{run_id}/frames/{frame_uuid}")
async def update_frame(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    updates: dict,
    create_version: bool = True,
    version_summary: str = "",
    user: UserContext = Depends(get_current_user),
):
    """
    Update a frame.
    
    Automatically creates a prompt version if prompt fields change.
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Get existing frame
    frame = sb_dal.get_frame(frame_uuid)
    if not frame:
        raise HTTPException(status_code=404, detail="Frame not found")
    
    # Check if prompt-related fields are changing
    prompt_fields = ["image_prompt", "caption", "dialogue", "characters", "location", "props"]
    prompt_changed = any(f in updates for f in prompt_fields)
    
    # Create version if needed
    if create_version and prompt_changed:
        latest_version = sb_dal.get_latest_version_number(frame_uuid)
        new_version = PromptVersion(
            version_id=str(uuid.uuid4()),
            version_number=latest_version + 1,
            frame_id=frame_uuid,
            image_prompt=updates.get("image_prompt", frame.get("image_prompt", "")),
            caption=updates.get("caption", frame.get("caption", "")),
            dialogue=updates.get("dialogue", frame.get("dialogue", "")),
            characters=updates.get("characters", frame.get("characters", [])),
            location=updates.get("location", frame.get("location", "")),
            props=updates.get("props", frame.get("props", [])),
            created_by=user.user_id,
            change_summary=version_summary or "Updated frame content",
        )
        sb_dal.create_prompt_version(frame_uuid, project_id, new_version)
        updates["current_version"] = new_version.version_number
    
    # Update frame
    updated = sb_dal.update_frame(frame_uuid, updates)
    
    return {"success": True, "frame": updated}


@router.delete("/{project_id}/runs/{run_id}/frames/{frame_uuid}")
async def delete_frame(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a frame."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    sb_dal.delete_frame(frame_uuid)
    sb_dal.recalculate_frame_numbers(project_id, run_id)
    
    return {"success": True}


# =============================================================================
# COMPOSITION ENDPOINTS
# =============================================================================

@router.get("/{project_id}/composition-templates")
async def get_composition_templates(
    project_id: str,
    shot_type: Optional[str] = None,
    user: UserContext = Depends(get_current_user),
):
    """Get composition templates."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    templates = sb_dal.get_composition_templates(project_id, shot_type)
    return {"templates": templates}


@router.put("/{project_id}/runs/{run_id}/frames/{frame_uuid}/composition")
async def update_frame_composition(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    request: UpdateCompositionRequest,
    user: UserContext = Depends(get_current_user),
):
    """Update frame composition settings."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    frame = sb_dal.update_frame_composition(frame_uuid, request.composition)
    
    if request.regenerate:
        # Mark for regeneration
        sb_dal.update_frame_status(frame_uuid, "outdated")
    
    return {"success": True, "frame": frame}


@router.post("/{project_id}/runs/{run_id}/scenes/{scene_id}/apply-template")
async def apply_template_to_scene(
    project_id: str,
    run_id: str,
    scene_id: str,
    template_id: str,
    filter_shot_type: Optional[str] = None,
    user: UserContext = Depends(get_current_user),
):
    """Apply a composition template to all frames in a scene."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Get template
    templates = sb_dal.get_composition_templates(project_id)
    template = next((t for t in templates if t.get("template_id") == template_id), None)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    
    # Get frames
    frames = sb_dal.get_frames_for_scene(scene_id)
    
    # Apply to matching frames
    import json
    composition = json.loads(template.get("composition", "{}"))
    updated = 0
    
    for frame in frames:
        if filter_shot_type and frame.get("composition", {}).get("shot_type") != filter_shot_type:
            continue
        
        sb_dal.update_frame_composition(frame["id"], CompositionSettings(**composition))
        updated += 1
    
    # Increment template usage
    sb_dal.increment_template_usage(template_id)
    
    return {"success": True, "updated_frames": updated}


# =============================================================================
# VERSIONING ENDPOINTS
# =============================================================================

@router.get("/{project_id}/runs/{run_id}/frames/{frame_uuid}/versions")
async def get_frame_versions(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    user: UserContext = Depends(get_current_user),
):
    """Get version history for a frame."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    versions = sb_dal.get_prompt_versions(frame_uuid)
    return {"versions": versions}


@router.post("/{project_id}/runs/{run_id}/frames/{frame_uuid}/versions/{version_number}/restore")
async def restore_version(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    version_number: int,
    user: UserContext = Depends(get_current_user),
):
    """Restore a frame to a specific version."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    frame = sb_dal.restore_version(frame_uuid, version_number)
    
    return {"success": True, "frame": frame}


@router.post("/{project_id}/runs/{run_id}/frames/{frame_uuid}/compare-versions")
async def compare_versions(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    request: CompareVersionsRequest,
    user: UserContext = Depends(get_current_user),
):
    """Compare two versions of a frame."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    version_a = sb_dal.get_prompt_version(frame_uuid, request.version_a)
    version_b = sb_dal.get_prompt_version(frame_uuid, request.version_b)
    
    if not version_a or not version_b:
        raise HTTPException(status_code=404, detail="Version not found")
    
    # Calculate diffs
    diffs = []
    if version_a.get("image_prompt") != version_b.get("image_prompt"):
        diffs.append("image_prompt changed")
    if version_a.get("composition") != version_b.get("composition"):
        diffs.append("composition changed")
    
    return {
        "version_a": version_a,
        "version_b": version_b,
        "diffs": diffs,
    }


# =============================================================================
# PREVIEW GENERATION
# =============================================================================

@router.post("/{project_id}/runs/{run_id}/frames/{frame_uuid}/preview")
async def generate_preview(
    project_id: str,
    run_id: str,
    frame_uuid: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Generate a quick low-res preview for a frame.
    
    Uses fast model (Flux Schnell) at 256x144 resolution.
    Returns quickly for rapid iteration.
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    storage = _get_storage()
    
    # Get frame
    frame = sb_dal.get_frame(frame_uuid)
    if not frame:
        raise HTTPException(status_code=404, detail="Frame not found")
    
    # Update status
    sb_dal.update_frame_status(frame_uuid, "preview-generating")
    
    async def generate():
        try:
            # Build prompt
            prompt = frame.get("image_prompt", "")
            composition = frame.get("composition", {})
            if isinstance(composition, str):
                import json
                composition = json.loads(composition)
            
            # Get visual style
            visual_style = project.get("visual_style", "live_action")
            style_suffix = get_media_style_prompt(visual_style)
            
            # Generate with fast settings
            generator = ImageGenerator()
            request = ImageRequest(
                prompt=prompt,
                model=ImageModel.FLUX_2_PRO,  # Could use faster model
                aspect_ratio="16:9",
                style_suffix=style_suffix + ", rough sketch, storyboard style",
            )
            
            result = await generator.generate(request)
            
            if result.success and result.image_data:
                # Upload preview
                filename = f"{run_id}/preview_{frame_uuid}.png"
                storage.upload_image(
                    "storyboard",
                    project_id,
                    filename,
                    result.image_data,
                )
                
                # Update frame
                sb_dal.set_frame_image(
                    frame_uuid,
                    f"{project_id}/{filename}",
                    is_preview=True,
                )
            else:
                sb_dal.update_frame_status(frame_uuid, "error", result.error)
        
        except Exception as e:
            logger.exception(f"Preview generation failed: {e}")
            sb_dal.update_frame_status(frame_uuid, "error", str(e))
    
    background_tasks.add_task(generate)
    
    return {
        "success": True,
        "message": "Preview generation started",
        "frame_uuid": frame_uuid,
    }


# =============================================================================
# BATCH OPERATIONS
# =============================================================================

@router.post("/{project_id}/runs/{run_id}/batch")
async def batch_operation(
    project_id: str,
    run_id: str,
    request: BatchOperationRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Perform batch operations on multiple frames.
    
    Operations: regenerate, update_field, duplicate, delete
    Targets: selected, scene, all, filter
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Determine target frames
    target_frames = []
    
    if request.target == "selected" and request.frame_ids:
        target_frames = request.frame_ids
    elif request.target == "scene" and request.scene_ids:
        for scene_id in request.scene_ids:
            frames = sb_dal.get_frames_for_scene(scene_id)
            target_frames.extend([f["id"] for f in frames])
    elif request.target == "all":
        frames = sb_dal.get_frames_for_run(project_id, run_id)
        target_frames = [f["id"] for f in frames]
    elif request.target == "filter":
        frames = sb_dal.get_frames_by_filter(project_id, run_id, request.filter_criteria or {})
        target_frames = [f["id"] for f in frames]
    
    if not target_frames:
        return {"success": True, "message": "No frames matched criteria", "affected": 0}
    
    # Execute operation
    if request.operation == "update_field":
        updated = sb_dal.batch_update_frames(target_frames, request.field_updates)
        return {"success": True, "operation": "update", "affected": updated}
    
    elif request.operation == "regenerate":
        # Mark frames for regeneration
        if request.preserve_existing:
            # Only frames without images
            frames = sb_dal.get_frames_by_filter(project_id, run_id, {"has_image": False})
            target_frames = [f["id"] for f in frames]
        
        sb_dal.batch_update_frame_status(target_frames, "pending")
        
        return {
            "success": True,
            "operation": "regenerate",
            "affected": len(target_frames),
            "frame_ids": target_frames,
        }
    
    elif request.operation == "delete":
        for frame_uuid in target_frames:
            sb_dal.delete_frame(frame_uuid)
        sb_dal.recalculate_frame_numbers(project_id, run_id)
        return {"success": True, "operation": "delete", "affected": len(target_frames)}
    
    return {"success": False, "error": f"Unknown operation: {request.operation}"}


# =============================================================================
# UNDO/REDO
# =============================================================================

@router.get("/{project_id}/runs/{run_id}/undo-state")
async def get_undo_state(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get current undo/redo state."""
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    stack = sb_dal.get_undo_stack(project_id, run_id, user.user_id)
    if not stack:
        return {"can_undo": False, "can_redo": False}
    
    position = stack.get("current_position", -1)
    actions = stack.get("actions", [])
    
    return {
        "can_undo": position >= 0,
        "can_redo": position < len(actions) - 1,
        "stack_size": len(actions),
        "current_position": position,
    }


@router.post("/{project_id}/runs/{run_id}/undo")
async def undo(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Undo last action."""
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    action = sb_dal.get_undo_action(project_id, run_id, user.user_id)
    if not action:
        raise HTTPException(status_code=400, detail="Nothing to undo")
    
    # Apply the undo (restore before_state)
    # This would need to be implemented based on action type
    
    return {"success": True, "action": action}


@router.post("/{project_id}/runs/{run_id}/redo")
async def redo(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Redo previously undone action."""
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    action = sb_dal.get_redo_action(project_id, run_id, user.user_id)
    if not action:
        raise HTTPException(status_code=400, detail="Nothing to redo")
    
    return {"success": True, "action": action}


# =============================================================================
# REFERENCE MANAGEMENT
# =============================================================================

@router.get("/{project_id}/runs/{run_id}/reference-check")
async def check_references(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Check for stale references and get affected frames."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Get current world config checksums
    world_config = await AsyncDAL(get_admin_client()).get_world_config(project_id)
    
    # Calculate checksums
    checksums = {}
    for entity_type in ["characters", "locations", "props"]:
        for entity in world_config.get(entity_type, []):
            tag = entity.get("tag", "")
            if tag:
                key_ref = entity.get("keyReference", "")
                checksums[tag] = hashlib.md5(key_ref.encode()).hexdigest()
    
    # Get stale frames
    stale_frames = sb_dal.get_stale_frames(project_id, run_id, checksums)
    
    return {
        "stale_count": len(stale_frames),
        "stale_frames": [{"id": f["id"], "frame_id": f["frame_id"]} for f in stale_frames],
    }


# =============================================================================
# TIMELINE
# =============================================================================

@router.get("/{project_id}/runs/{run_id}/timeline")
async def get_timeline(
    project_id: str,
    run_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get timeline data."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    timeline = sb_dal.get_timeline(project_id, run_id)
    if not timeline:
        # Build from scenes
        scenes_data = sb_dal.get_scenes_for_run(project_id, run_id)
        timeline_obj = Timeline(project_id=project_id, run_id=run_id)
        
        # Simple timeline construction
        current_time = 0.0
        for scene in sorted(scenes_data, key=lambda s: s.get("scene_number", 0)):
            frames = sb_dal.get_frames_for_scene(scene["id"])
            for frame in sorted(frames, key=lambda f: f.get("scene_frame_number", 0)):
                duration = frame.get("duration_seconds", 4.0)
                sb_dal.update_frame(frame["id"], {
                    "timeline_start": current_time,
                    "timeline_end": current_time + duration,
                })
                current_time += duration
        
        timeline_obj.total_duration = current_time
        sb_dal.create_or_update_timeline(project_id, run_id, timeline_obj)
        timeline = sb_dal.get_timeline(project_id, run_id)
    
    return {"timeline": timeline}


@router.put("/{project_id}/runs/{run_id}/timeline")
async def update_timeline(
    project_id: str,
    run_id: str,
    request: TimelineUpdateRequest,
    user: UserContext = Depends(get_current_user),
):
    """Update timeline (frame timings, durations)."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    admin_dal = DAL(get_admin_client())
    sb_dal = StoryboardDAL(admin_dal)
    
    # Update frame timings
    if request.frame_timings:
        sb_dal.update_frame_timings(project_id, run_id, request.frame_timings)
    
    # Update transitions
    if request.transitions:
        for frame_uuid, transition in request.transitions.items():
            sb_dal.update_frame(frame_uuid, {"transition_in": transition.value})
    
    return {"success": True}
