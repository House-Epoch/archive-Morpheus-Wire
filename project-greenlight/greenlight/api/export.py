"""
Export API — download production assets in various formats.

Supported formats: webp, png_zip, jpeg_zip, pdf, mp4
"""

import logging
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService
from greenlight.core.export_service import create_export, EXPORT_FORMATS

logger = logging.getLogger(__name__)

router = APIRouter()


class ExportRequest(BaseModel):
    run_id: str
    format: str  # webp, png_zip, jpeg_zip, pdf, mp4
    resolution: str = "1080p"   # 480p | 720p | 1080p | 4k
    quality: str = "medium"     # low | medium | high
    aspect_ratio: str = "16:9"  # 16:9 | 9:16 | 1:1 | 4:5


@router.post("/{project_id}/export")
async def start_export(
    project_id: str,
    body: ExportRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Create an export from a production run.

    Downloads all generated images and packages them into the requested format.
    Returns a signed download URL.
    """
    if body.format not in EXPORT_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid format. Must be one of: {', '.join(sorted(EXPORT_FORMATS))}"
        )

    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Use admin DAL for reading staged prompts (RLS)
    admin_client = get_admin_client()
    dal = DAL(admin_client)
    storage = StorageService(admin_client)

    result = await create_export(
        project_id=project_id,
        run_id=body.run_id,
        format=body.format,
        dal=dal,
        storage=storage,
        resolution=body.resolution,
        quality=body.quality,
        aspect_ratio=body.aspect_ratio,
    )

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Export failed"))

    return result
