"""
Images API router.

Serves images via Supabase Storage signed URL redirects with cache headers.
Uses admin client since bucket RLS restricts user-level reads.

Signed URLs expire after 24h. Redirect responses include Cache-Control
so browsers and CDNs cache the redirect for 1 hour.
"""

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.storage_service import StorageService

router = APIRouter()

# Signed URLs valid for 24 hours, browser caches redirect for 1 hour
_SIGNED_URL_EXPIRY = 86400  # 24h
_CACHE_HEADERS = {"Cache-Control": "public, max-age=3600, stale-while-revalidate=7200"}


@router.get("/references/{project_id}/{filename}")
async def get_reference_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a reference image."""
    storage = StorageService()
    signed_url = storage.get_signed_url("references", f"{project_id}/{filename}", _SIGNED_URL_EXPIRY)
    return RedirectResponse(url=signed_url, headers=_CACHE_HEADERS)


@router.get("/storyboard/{project_id}/{filename}")
async def get_storyboard_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a storyboard frame."""
    storage = StorageService()
    signed_url = storage.get_signed_url("storyboard", f"{project_id}/{filename}", _SIGNED_URL_EXPIRY)
    return RedirectResponse(url=signed_url, headers=_CACHE_HEADERS)


@router.get("/checkpoints/{project_id}/{filename:path}")
async def get_checkpoint_image(
    project_id: str,
    filename: str,
    user: UserContext = Depends(get_current_user),
):
    """Redirect to signed URL for a checkpoint/version image."""
    storage = StorageService()
    signed_url = storage.get_signed_url("checkpoints", f"{project_id}/{filename}", _SIGNED_URL_EXPIRY)
    return RedirectResponse(url=signed_url, headers=_CACHE_HEADERS)
