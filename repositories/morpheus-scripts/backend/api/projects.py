"""Morpheus Scripts Projects API - Standalone project management with debug tracking."""
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from datetime import datetime
import logging

from core.supabase import get_supabase_client
from core.auth import get_user_id

logger = logging.getLogger("morpheus.projects")

router = APIRouter()

# ═══════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════

class ProjectCreate(BaseModel):
    """Create a new Morpheus Scripts project."""
    name: str
    description: Optional[str] = None
    world_config: Optional[dict] = None
    settings: Optional[dict] = None

class ProjectUpdate(BaseModel):
    """Update an existing project."""
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    world_config: Optional[dict] = None
    settings: Optional[dict] = None
    metadata: Optional[dict] = None

class ProjectResponse(BaseModel):
    """Project response model."""
    id: UUID
    user_id: UUID
    name: str
    description: Optional[str] = None
    status: str
    world_config: dict
    settings: dict
    metadata: dict
    created_at: datetime
    updated_at: datetime

# ═══════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════

@router.get("", response_model=List[ProjectResponse])
async def list_projects(user_id: str = Depends(get_user_id)):
    """List all projects for the current user."""
    logger.debug(f"[LIST] Fetching projects for user: {user_id}")

    supabase = get_supabase_client()
    logger.debug("[LIST] Supabase client obtained")

    try:
        result = supabase.table("morpheus_scripts_projects").select("*").eq(
            "user_id", user_id
        ).order("created_at", desc=True).execute()

        logger.debug(f"[LIST] Query executed, found {len(result.data)} projects")

        return result.data
    except Exception as e:
        logger.error(f"[LIST] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

@router.post("", response_model=ProjectResponse)
async def create_project(project: ProjectCreate, user_id: str = Depends(get_user_id)):
    """Create a new project."""
    logger.debug(f"[CREATE] Creating project for user: {user_id}")

    supabase = get_supabase_client()

    data = {
        "user_id": user_id,
        "name": project.name,
        "description": project.description,
        "world_config": project.world_config or {},
        "settings": project.settings or {},
        "status": "draft"
    }

    try:
        result = supabase.table("morpheus_scripts_projects").insert(data).execute()

        if not result.data:
            logger.error("[CREATE] No data returned from insert")
            raise HTTPException(status_code=400, detail="Failed to create project")

        logger.debug(f"[CREATE] SUCCESS: Created project {result.data[0]['id']}")
        return result.data[0]
    except Exception as e:
        logger.error(f"[CREATE] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: UUID, user_id: str = Depends(get_user_id)):
    """Get a specific project."""
    logger.debug(f"[GET] Fetching project {project_id} for user {user_id}")

    supabase = get_supabase_client()

    try:
        result = supabase.table("morpheus_scripts_projects").select("*").eq(
            "id", str(project_id)
        ).eq("user_id", user_id).execute()

        if not result.data:
            logger.warning("[GET] Project not found")
            raise HTTPException(status_code=404, detail="Project not found")

        return result.data[0]
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[GET] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.put("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID,
    project: ProjectUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a project."""
    logger.debug(f"[UPDATE] Updating project {project_id} for user {user_id}")

    supabase = get_supabase_client()

    # Verify ownership
    existing = supabase.table("morpheus_scripts_projects").select("id").eq(
        "id", str(project_id)
    ).eq("user_id", user_id).execute()

    if not existing.data:
        logger.warning("[UPDATE] Project not found or not owned by user")
        raise HTTPException(status_code=404, detail="Project not found")

    update_data = project.model_dump(exclude_unset=True)
    update_data["updated_at"] = "now()"

    try:
        result = supabase.table("morpheus_scripts_projects").update(
            update_data
        ).eq("id", str(project_id)).execute()

        logger.debug(f"[UPDATE] SUCCESS: Updated project {project_id}")
        return result.data[0]
    except Exception as e:
        logger.error(f"[UPDATE] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.delete("/{project_id}")
async def delete_project(project_id: UUID, user_id: str = Depends(get_user_id)):
    """Delete a project."""
    logger.debug(f"[DELETE] Deleting project {project_id} for user {user_id}")

    supabase = get_supabase_client()

    # Verify ownership
    existing = supabase.table("morpheus_scripts_projects").select("id").eq(
        "id", str(project_id)
    ).eq("user_id", user_id).execute()

    if not existing.data:
        logger.warning("[DELETE] Project not found or not owned by user")
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        supabase.table("morpheus_scripts_projects").delete().eq(
            "id", str(project_id)
        ).execute()

        logger.debug(f"[DELETE] SUCCESS: Deleted project {project_id}")
        return {"message": "Project deleted", "id": str(project_id)}
    except Exception as e:
        logger.error(f"[DELETE] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


# ═══════════════════════════════════════════════════════════════════
# HEALTH CHECK ENDPOINT
# ═══════════════════════════════════════════════════════════════════

@router.get("/health/check")
async def health_check():
    """Check database connectivity and table access."""
    logger.debug("[HEALTH] Running health check...")

    supabase = get_supabase_client()

    checks = {
        "supabase_connected": False,
        "table_accessible": False,
        "table_name": "morpheus_scripts_projects"
    }

    try:
        # Test basic connectivity
        result = supabase.table("morpheus_scripts_projects").select("id").limit(1).execute()
        checks["supabase_connected"] = True
        checks["table_accessible"] = True
        checks["sample_count"] = len(result.data)
        logger.debug(f"[HEALTH] Health check passed: {checks}")
    except Exception as e:
        logger.error(f"[HEALTH] Health check failed: {str(e)}")
        checks["error"] = str(e)

    return checks

