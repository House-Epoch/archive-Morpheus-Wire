"""
Video Generation API for Lucidboard.

Generates videos from staged prompt frames using a source image + motion/audio prompts.
Mirrors the image generation endpoint pattern from generation.py.
"""

import asyncio
import logging
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import AsyncDAL
from greenlight.core.video_gen import VideoGenerator, VideoRequest, VideoModel
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.api.generation import _download_references_for_tags, _get_storage, _build_storage_filename

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# MODELS
# =============================================================================

class GenerateVideoRequest(BaseModel):
    """Request to generate a video for a single frame."""
    item_path: str              # JSONB path to the frame: "frames.0", "scenes.0.frames.2"
    image_context: str          # Scene context / image prompt
    motion_direction: str       # Camera/subject motion prompt
    audio_direction: str        # Sound design prompt
    dialogue_direction: str = ""  # Dialogue context: who speaks, voice descriptions
    source_frame: str           # URL of the generated source frame image
    duration_seconds: float = 15.0  # 1–15 seconds (Grok Imagine Video range)


# =============================================================================
# HELPERS
# =============================================================================

def _build_video_storage_filename(run_id: str, item_path: str) -> str:
    """Build a storage filename for the video.

    Example: run_id="abc", item_path="frames.0" -> "abc/frames_0.mp4"
    """
    slug = item_path.replace(".", "_")
    return f"{run_id}/{slug}.mp4"


def _build_combined_prompt(request: GenerateVideoRequest) -> str:
    """Combine the multi-layer prompt into a single video generation prompt."""
    parts = []
    if request.image_context:
        parts.append(request.image_context)
    if request.motion_direction:
        parts.append(f"Motion: {request.motion_direction}")
    if request.dialogue_direction:
        parts.append(f"Dialogue: {request.dialogue_direction}")
    if request.audio_direction:
        parts.append(f"Audio: {request.audio_direction}")
    return " | ".join(parts)


# =============================================================================
# ENDPOINT
# =============================================================================

@router.post("/{project_id}/produce/{run_id}/generate-video")
async def generate_video(
    project_id: str,
    run_id: str,
    request: GenerateVideoRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Generate a video for a single frame within a StagedPromptPackage.

    1. Validates project exists
    2. Fetches staged prompts package
    3. Navigates the JSONB path to find the frame item
    4. Calls VideoGenerator.generate() with combined three-layer prompt
    5. Uploads result to Supabase storage (storyboard bucket, .mp4)
    6. Updates the JSONB item with video_url + video_generated_at
    7. Returns { success, video_url, generation_time_ms, model_used }
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())
    storage = _get_storage()

    row = await admin_dal.get_staged_prompts(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No staged prompts found for this run")

    package = row.get("package", {})

    # Navigate to the target frame item (reuse same logic as generation.py)
    from greenlight.api.generation import _navigate_package_path
    item = _navigate_package_path(package, request.item_path)
    if not item:
        raise HTTPException(
            status_code=404,
            detail=f"Item not found at path: {request.item_path}",
        )

    # Collect entity tags from this frame (characters + location)
    frame_tags = list(item.get("characters", []))
    location_tag = item.get("location", "")
    if location_tag:
        frame_tags.append(location_tag)

    # Download only the reference images for entities in this frame
    temp_ref_paths = await asyncio.to_thread(
        _download_references_for_tags, storage, project_id, frame_tags
    )

    try:
        # Build combined prompt from three layers
        combined_prompt = _build_combined_prompt(request)

        # Clamp duration to Grok Imagine Video's allowed range (1–15s)
        duration = max(1.0, min(15.0, request.duration_seconds))

        # Get fresh signed URL for the source frame image (avoids expired URLs)
        frame_filename = _build_storage_filename(run_id, request.item_path)
        frame_storage_path = f"{project_id}/{frame_filename}"
        source_image_url = await asyncio.to_thread(
            storage.get_signed_url, "storyboard", frame_storage_path
        )
        if not source_image_url:
            # Fall back to client-provided URL if storage lookup fails
            source_image_url = request.source_frame

        gen_request = VideoRequest(
            prompt=combined_prompt,
            model=VideoModel.GROK_IMAGINE_VIDEO,
            source_image_url=source_image_url,
            duration_seconds=duration,
            aspect_ratio="16:9",
            image_context=request.image_context,
            motion_direction=request.motion_direction,
            audio_direction=request.audio_direction,
            dialogue_direction=request.dialogue_direction,
            reference_images=list(temp_ref_paths),
        )

        generator = VideoGenerator()
        result = await generator.generate(gen_request)

        if not result.success:
            return {
                "success": False,
                "error": result.error or "Video generation failed",
                "model_used": result.model_used,
            }

        if not result.video_data:
            return {
                "success": False,
                "error": "No video data returned from generator",
                "model_used": result.model_used,
            }

        # Upload to Supabase storage (storyboard bucket, .mp4)
        filename = _build_video_storage_filename(run_id, request.item_path)
        storage.upload_image(
            "storyboard",
            project_id,
            filename,
            result.video_data,
        )

        # Store the storage path (not a signed URL) so it never expires
        storage_path = f"{project_id}/{filename}"

        await admin_dal.update_staged_prompt_item(run_id, request.item_path, {
            "video_url": storage_path,
            "video_generated_at": datetime.now().isoformat(),
            "video_model_used": result.model_used,
        })

        # Generate a signed URL for the immediate response only
        signed_url = storage.get_signed_url("storyboard", storage_path)

        logger.info(
            f"Generated video: project={project_id}, path={request.item_path}, "
            f"model={result.model_used}, time={result.generation_time_ms}ms"
        )

        return {
            "success": True,
            "video_url": signed_url,
            "generation_time_ms": result.generation_time_ms,
            "model_used": result.model_used,
        }

    finally:
        # Cleanup temp reference image files
        for tmp_path in temp_ref_paths:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
