"""Cascade endpoints."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from supabase import Client

from app.api.v1.deps import verify_project_access, get_current_user, get_db
from app.core.cascade_service import CascadeService
from app.models.cascade import CascadeSummary, CascadeAction, CascadeBulkAction
from app.models.project import User

router = APIRouter()


async def verify_cascade_access(
    action: CascadeAction,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> CascadeAction:
    """Verify user has access to the cascade notification's project."""
    response = db.table("gaia_bible_cascade_notifications").select("project_id").eq("id", str(action.notification_id)).execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Cascade notification not found")

    project_id = response.data[0]["project_id"]

    # Verify project access
    project_response = db.table("gaia_bible_projects").select("user_id").eq("id", project_id).execute()

    if not project_response.data or project_response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")

    return action


async def verify_bulk_cascade_access(
    action: CascadeBulkAction,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> CascadeBulkAction:
    """Verify user has access to all cascade notifications' projects."""
    if not action.notification_ids:
        return action

    # Get project_id from first notification
    response = db.table("gaia_bible_cascade_notifications").select("project_id").eq("id", str(action.notification_ids[0])).execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Cascade notification not found")

    project_id = response.data[0]["project_id"]

    # Verify project access
    project_response = db.table("gaia_bible_projects").select("user_id").eq("id", project_id).execute()

    if not project_response.data or project_response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")

    return action


@router.get("/pending/{project_id}")
async def get_pending_cascades(
    project_id: UUID = Depends(verify_project_access)
):
    """Get pending cascade notifications."""
    service = CascadeService()
    pending = await service.get_pending(project_id)
    return pending


@router.get("/summary/{project_id}", response_model=CascadeSummary)
async def get_cascade_summary(
    project_id: UUID = Depends(verify_project_access)
):
    """Get cascade summary for project."""
    service = CascadeService()
    summary = await service.get_summary(project_id)
    return summary


@router.post("/action")
async def apply_cascade_action(
    action: CascadeAction = Depends(verify_cascade_access)
):
    """Apply action to a cascade notification."""
    service = CascadeService()
    result = await service.apply_cascade(action)
    return result


@router.post("/bulk-action")
async def apply_bulk_cascade_action(
    action: CascadeBulkAction = Depends(verify_bulk_cascade_access)
):
    """Apply bulk action to multiple cascades."""
    service = CascadeService()
    count = await service.bulk_action(action)
    return {"updated": count}

