"""
Images API router.

Serves images via Supabase Storage signed URL redirects.
"""

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.supabase_client import get_user_client
from greenlight.core.storage_service import StorageService

router = APIRouter()


@router.get("/references/{project_id}/{filename}")
async def get_reference_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a reference image."""
    storage = StorageService(get_user_client(user.access_token))
    signed_url = storage.get_signed_url("references", f"{project_id}/{filename}")
    return RedirectResponse(url=signed_url)


@router.get("/storyboard/{project_id}/{filename}")
async def get_storyboard_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a storyboard frame."""
    storage = StorageService(get_user_client(user.access_token))
    signed_url = storage.get_signed_url("storyboard", f"{project_id}/{filename}")
    return RedirectResponse(url=signed_url)


@router.get("/checkpoints/{project_id}/{filename:path}")
async def get_checkpoint_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a checkpoint/version image."""
    storage = StorageService(get_user_client(user.access_token))
    signed_url = storage.get_signed_url("checkpoints", f"{project_id}/{filename}")
    return RedirectResponse(url=signed_url)
