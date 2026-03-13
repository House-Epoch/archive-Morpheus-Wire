"""
Image Generation API for Lucidboard.

Sprint 3: Generates images from staged prompts.
Uses ImageGenerator from core/image_gen.py and stores results in Supabase storage.
"""

import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import AsyncDAL
from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel, get_media_style_prompt
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# MODELS
# =============================================================================

class GenerateFrameRequest(BaseModel):
    """Request to generate an image for a single frame/panel."""
    item_path: str          # JSONB path: "frames.0", "pages.1.panels.0", "scenes.0.frames.2"
    model: str = "flux_2_pro"  # ImageModel enum value string
    comic_prefix: bool = False  # Prepend comic layout instruction to prompt
    low_res: bool = False  # Generate at 0.5 MP for fast prestaging
    source_frame_url: Optional[str] = None  # Prestage frame URL for refinement pass


# =============================================================================
# HELPERS
# =============================================================================

def _navigate_package_path(package: dict, item_path: str) -> Optional[dict]:
    """Navigate a dot-separated path within a JSONB package.

    Examples:
        "frames.0" -> package["frames"][0]
        "pages.1.panels.0" -> package["pages"][1]["panels"][0]
        "scenes.0.frames.2" -> package["scenes"][0]["frames"][2]
    """
    parts = item_path.split(".")
    target = package
    try:
        for part in parts:
            if part.isdigit():
                target = target[int(part)]
            else:
                target = target[part]
        return target if isinstance(target, dict) else None
    except (KeyError, IndexError, TypeError):
        return None


async def _download_references_to_temp(reference_urls: dict) -> list[Path]:
    """Download reference images from signed URLs to temp files."""
    temp_paths = []
    if not reference_urls:
        return temp_paths

    async with httpx.AsyncClient(timeout=30.0) as client:
        for tag, url in reference_urls.items():
            if not url:
                continue
            try:
                response = await client.get(url)
                response.raise_for_status()
                tmp = tempfile.NamedTemporaryFile(
                    suffix=".png", prefix=f"ref_{tag}_", delete=False
                )
                tmp.write(response.content)
                tmp.close()
                temp_paths.append(Path(tmp.name))
            except Exception as e:
                logger.warning(f"Failed to download reference {tag}: {e}")
    return temp_paths


def _get_aspect_ratio(format: str) -> str:
    """Get the correct aspect ratio for a format."""
    if format == "comic":
        return "3:4"
    return "16:9"


def _build_storage_filename(run_id: str, item_path: str) -> str:
    """Build a storage filename from run_id and item_path.

    Example: run_id="abc", item_path="frames.0" -> "abc/frames_0.png"
    """
    slug = item_path.replace(".", "_")
    return f"{run_id}/{slug}.png"


# =============================================================================
# ENDPOINT
# =============================================================================

@router.post("/{project_id}/produce/{run_id}/generate")
async def generate_frame(
    project_id: str,
    run_id: str,
    request: GenerateFrameRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Generate an image for a single frame/panel within a StagedPromptPackage.

    1. Navigates the JSONB path to find the image_prompt
    2. Downloads reference images from Supabase storage to temp files
    3. Calls ImageGenerator.generate() with prompt + references + aspect ratio
    4. Uploads result to Supabase storage (storyboard-frames bucket)
    5. Updates the JSONB item with image_url + generated_at
    6. Returns the signed URL and generation metadata
    """
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_dal = AsyncDAL(get_admin_client())
    storage = StorageService(get_admin_client())

    row = await admin_dal.get_staged_prompts(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No staged prompts found for this run")

    package = row.get("package", {})
    format = row.get("format", "storyboard")

    # Navigate to the target item
    item = _navigate_package_path(package, request.item_path)
    if not item:
        raise HTTPException(
            status_code=404,
            detail=f"Item not found at path: {request.item_path}"
        )

    image_prompt = item.get("image_prompt", "")
    if not image_prompt:
        raise HTTPException(
            status_code=400,
            detail=f"No image_prompt found at path: {request.item_path}"
        )

    # Download reference images to temp files
    reference_urls = package.get("reference_urls", {})
    temp_ref_paths = await _download_references_to_temp(reference_urls)

    # Download source frame for refinement pass (prestage z_image → flux_2_pro)
    temp_source_frame = None
    if request.source_frame_url:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(request.source_frame_url)
                resp.raise_for_status()
                tmp = tempfile.NamedTemporaryFile(
                    suffix=".png", prefix="source_frame_", delete=False
                )
                tmp.write(resp.content)
                tmp.close()
                temp_source_frame = Path(tmp.name)
        except Exception as e:
            logger.warning(f"Failed to download source frame for refinement: {e}")

    try:
        aspect_ratio = _get_aspect_ratio(format)
        visual_style = project.get("visual_style", "live_action")
        style_suffix = get_media_style_prompt(visual_style)

        # Apply comic prefix if requested
        final_prompt = image_prompt
        if request.comic_prefix:
            final_prompt = f"Multi panel comic book page inspired layout. {image_prompt}"

        # Resolve model
        try:
            model_enum = ImageModel(request.model)
        except ValueError:
            model_enum = ImageModel.FLUX_2_PRO

        # For low_res prestaging, override aspect ratio to 0.5 MP dimensions
        effective_aspect = aspect_ratio
        if request.low_res and model_enum == ImageModel.Z_IMAGE_TURBO:
            # 0.5 MP heights: 16:9 → 530px (942x530), 3:4 → 816px (612x816)
            effective_aspect = aspect_ratio  # Keep ratio, height set in image_gen

        # Build reference image list
        # For refinement pass: source frame goes first, then character/location refs
        ref_images = list(temp_ref_paths)
        if temp_source_frame:
            ref_images = [temp_source_frame] + ref_images

        # Build request and generate
        gen_request = ImageRequest(
            prompt=final_prompt,
            model=model_enum,
            aspect_ratio=effective_aspect,
            reference_images=ref_images,
            style_suffix=style_suffix,
            prefix_type="generate",
            add_clean_suffix=True,
            low_res=request.low_res,
        )

        generator = ImageGenerator()
        result = await generator.generate(gen_request)

        if not result.success:
            return {
                "success": False,
                "error": result.error or "Image generation failed",
                "model_used": request.model,
            }

        if not result.image_data:
            return {
                "success": False,
                "error": "No image data returned from generator",
                "model_used": result.model_used,
            }

        # Upload to Supabase storage (storyboard-frames bucket)
        filename = _build_storage_filename(run_id, request.item_path)
        storage.upload_image(
            "storyboard",
            project_id,
            filename,
            result.image_data,
        )

        # Get signed URL
        storage_path = f"{project_id}/{filename}"
        signed_url = storage.get_signed_url("storyboard", storage_path)

        # Update the JSONB item with image_url
        await admin_dal.update_staged_prompt_item(run_id, request.item_path, {
            "image_url": signed_url,
            "generated_at": datetime.now().isoformat(),
            "model_used": result.model_used,
        })

        # Increment images_generated counter
        try:
            status = await admin_dal.get_production_status(run_id)
            if status:
                current_count = status.get("images_generated", 0) or 0
                await admin_dal.update_production_run(run_id, {
                    "images_generated": current_count + 1,
                })
        except Exception as e:
            logger.warning(f"Failed to increment images_generated: {e}")

        logger.info(
            f"Generated frame: project={project_id}, path={request.item_path}, "
            f"model={result.model_used}, time={result.generation_time_ms}ms"
        )

        return {
            "success": True,
            "image_url": signed_url,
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
        # Cleanup source frame temp file
        if temp_source_frame:
            try:
                os.unlink(temp_source_frame)
            except OSError:
                pass
