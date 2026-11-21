"""
Image Generation API for Lucidboard.

Sprint 3: Generates images from staged prompts.
Uses ImageGenerator from core/image_gen.py and stores results in Supabase storage.
"""

import asyncio
import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import AsyncDAL
from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel, get_media_style_prompt
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService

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

class GenerateFrameRequest(BaseModel):
    """Request to generate an image for a single frame/panel."""
    item_path: str          # JSONB path: "frames.0", "pages.1.panels.0", "scenes.0.frames.2"
    model: str = "flux_2_pro"  # ImageModel enum value string
    comic_prefix: bool = False  # Prepend comic layout instruction to prompt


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


def _build_key_reference_map(world_config: dict) -> dict[str, str]:
    """Build a mapping from entity tag (and display name) to keyReference filename.

    Returns a dict where keys are lowercased tags AND lowercased display names,
    and values are the keyReference filenames. This allows lookup by either the
    full tag ("CHAR_DR_WATANABE") or the display name ("Dr. Watanabe").
    """
    key_map: dict[str, str] = {}
    for entity_type in ["characters", "locations", "props"]:
        for entity in world_config.get(entity_type, []):
            key_ref = entity.get("keyReference", "")
            if not key_ref:
                continue
            tag = entity.get("tag", "")
            name = entity.get("name", "")
            if tag:
                key_map[tag.lower()] = key_ref
            if name:
                key_map[name.lower()] = key_ref
    return key_map


def _download_references_for_tags(
    storage: StorageService,
    project_id: str,
    entity_tags: list[str],
    key_references: dict[str, str] | None = None,
) -> list[Path]:
    """Download reference images for specific entity tags from storage.

    Priority for each tag:
    1. key_references[tag] — exact filename from world config's keyReference
    2. Fallback: prefix matching (first file matching tag pattern)

    Handles both tag formats found in frames:
    - Full tags: "CHAR_MOLLY" matches "CHAR_MOLLY.png" or "CHAR_MOLLY_uuid.png"
    - Display names: "Molly" matches "CHAR_MOLLY.png" via CHAR_/LOC_/PROP_ prefix
    """
    if not entity_tags:
        return []

    if key_references is None:
        key_references = {}

    ref_files = storage.list_files("references", project_id)
    if not ref_files:
        return []

    ref_files_set = set(ref_files)

    # Match files to requested tags
    temp_paths = []
    matched_files = set()
    for tag in entity_tags:
        tag_lower = tag.lower()
        match = None

        # Priority 1: keyReference from world config (exact filename match)
        key_ref = key_references.get(tag_lower, "")
        if key_ref and key_ref in ref_files_set and key_ref not in matched_files:
            match = key_ref
        else:
            # Priority 2: prefix matching fallback
            # Build candidate prefixes: direct tag + common entity prefixes
            # e.g. "Molly" -> check "molly", "char_molly", "loc_molly", "prop_molly"
            candidates = [tag_lower]
            if not tag_lower.startswith(("char_", "loc_", "prop_")):
                # Display name — also try with entity prefixes
                import re as _re
                name_slug = _re.sub(r"[^a-z0-9_]", "_", tag_lower).strip("_")
                name_slug = _re.sub(r"_+", "_", name_slug)  # collapse multi-underscores
                candidates.extend([f"char_{name_slug}", f"loc_{name_slug}", f"prop_{name_slug}"])

            for f in ref_files:
                if f in matched_files:
                    continue
                fl = f.lower()
                for candidate in candidates:
                    if fl == f"{candidate}.png" or fl.startswith(f"{candidate}_"):
                        match = f
                        break
                if match:
                    break

        if not match:
            logger.debug(f"No reference image found for tag '{tag}'")
            continue

        matched_files.add(match)
        logger.info(f"Reference for '{tag}': using '{match}'"
                     f"{' (keyReference)' if key_ref and match == key_ref else ' (prefix fallback)'}")
        try:
            data = storage.download_image("references", f"{project_id}/{match}")
            if data:
                tmp = tempfile.NamedTemporaryFile(
                    suffix=".png", prefix=f"ref_{tag}_", delete=False
                )
                tmp.write(data)
                tmp.close()
                temp_paths.append(Path(tmp.name))
        except Exception as e:
            logger.warning(f"Failed to download reference for {tag}: {e}")

    logger.info(f"Downloaded {len(temp_paths)}/{len(entity_tags)} reference images for frame")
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
    storage = _get_storage()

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

    # Collect entity tags from this frame (characters + location + props)
    frame_tags = list(item.get("characters", []))
    location_tag = item.get("location", "")
    if location_tag:
        frame_tags.append(location_tag)
    frame_tags.extend(item.get("props", []))

    # Load world config and build tag→keyReference map so we send the
    # correct reference image for each entity (not just the first prefix match)
    world_config = await admin_dal.get_world_config(project_id)
    key_references = _build_key_reference_map(world_config)

    # Download only the reference images for entities in this frame
    temp_ref_paths = await asyncio.to_thread(
        _download_references_for_tags, storage, project_id, frame_tags, key_references
    )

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

        # Build reference image list
        ref_images = list(temp_ref_paths)

        # Build request and generate
        gen_request = ImageRequest(
            prompt=final_prompt,
            model=model_enum,
            aspect_ratio=aspect_ratio,
            reference_images=ref_images,
            style_suffix=style_suffix,
            prefix_type="generate",
            add_clean_suffix=True,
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

        # Update the JSONB item — store the storage path (not the signed URL,
        # which expires).  The /prompts endpoint refreshes signed URLs on read.
        await admin_dal.update_staged_prompt_item(run_id, request.item_path, {
            "image_url": storage_path,           # e.g. "proj-uuid/run-uuid/slug.png"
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
