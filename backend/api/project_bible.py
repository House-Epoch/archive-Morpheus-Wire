"""Project Bible API endpoints - Load world_config from gaia_bible_projects."""
import logging
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from datetime import datetime

from core.supabase import get_supabase_client
from core.auth import get_user_id

logger = logging.getLogger("morpheus.project_bible")

router = APIRouter()


# ═══════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════

class ProjectBibleSummary(BaseModel):
    """Summary of a project bible for listing."""
    id: UUID
    name: str
    description: Optional[str] = None
    status: Optional[str] = None
    entity_count: Optional[int] = None
    has_world_config: bool = False
    created_at: Optional[datetime] = None


class ProjectBibleWorldConfig(BaseModel):
    """Full world_config from a project bible."""
    id: UUID
    name: str
    description: Optional[str] = None
    world_config: dict
    entity_count: Optional[int] = None


# ═══════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════

@router.get("", response_model=List[ProjectBibleSummary])
async def list_project_bibles(user_id: str = Depends(get_user_id)):
    """List available project bibles with world_config from Gaia."""
    logger.debug(f"[LIST] Fetching project bibles for user: {user_id}")

    supabase = get_supabase_client()

    try:
        result = supabase.table("gaia_bible_projects").select(
            "id, name, description, status, entity_count, world_config, created_at"
        ).eq("user_id", user_id).order("created_at", desc=True).execute()

        logger.debug(f"[LIST] Found {len(result.data)} project bibles in gaia_bible_projects")

        # Transform to summary with has_world_config flag
        summaries = []
        for project in result.data:
            world_config = project.get("world_config", {})
            has_config = bool(world_config and world_config != {})

            logger.debug(f"[LIST] Project '{project['name']}' has_world_config: {has_config}")

            summaries.append(ProjectBibleSummary(
                id=project["id"],
                name=project["name"],
                description=project.get("description"),
                status=project.get("status"),
                entity_count=project.get("entity_count"),
                has_world_config=has_config,
                created_at=project.get("created_at")
            ))

        return summaries
    except Exception as e:
        logger.error(f"[LIST] ERROR querying gaia_bible_projects: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/{project_id}/world-config", response_model=ProjectBibleWorldConfig)
async def get_project_bible_world_config(
    project_id: UUID,
    user_id: str = Depends(get_user_id)
):
    """Get world_config from a specific project bible in Gaia."""
    logger.debug(f"[GET_CONFIG] Fetching world_config for project: {project_id}")

    supabase = get_supabase_client()

    try:
        result = supabase.table("gaia_bible_projects").select(
            "id, name, description, world_config, entity_count"
        ).eq("id", str(project_id)).eq("user_id", user_id).execute()

        if not result.data:
            logger.warning(f"[GET_CONFIG] Project bible not found: {project_id}")
            raise HTTPException(status_code=404, detail="Project bible not found")

        project = result.data[0]
        world_config = project.get("world_config", {})

        logger.debug(f"[GET_CONFIG] Loaded world_config with {len(world_config)} keys")
        logger.debug(f"[GET_CONFIG] World config keys: {list(world_config.keys()) if world_config else 'empty'}")

        return ProjectBibleWorldConfig(
            id=project["id"],
            name=project["name"],
            description=project.get("description"),
            world_config=world_config,
            entity_count=project.get("entity_count")
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[GET_CONFIG] ERROR: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

