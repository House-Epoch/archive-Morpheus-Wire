"""
Orchestration API — v2/beta.

Handles the "Produce" action: user selects a format, Greenlight assembles
a ConfirmedPackage and routes it to CineProAgent → Lucidboard.

This is a stub for Sprint 1. The actual service calls will be implemented
in Sprint 2 (CineProAgent) and Sprint 3 (Lucidboard).
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.storage_service import StorageService

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# MODELS
# =============================================================================

class ProduceRequest(BaseModel):
    """Request to start production for a project."""
    format: str  # "comic" | "video" | "storyboard"

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        allowed = {"comic", "video", "storyboard"}
        if v not in allowed:
            raise ValueError(f"format must be one of {allowed}, got '{v}'")
        return v


class ConfirmedPackageResponse(BaseModel):
    """The ConfirmedPackage assembled by Greenlight."""
    project_id: str
    format: str
    has_script: bool
    has_world_config: bool
    has_references: bool
    entity_count: int
    reference_count: int


# =============================================================================
# ORCHESTRATION ENDPOINTS
# =============================================================================

@router.post("/{project_id}/produce")
async def produce(
    project_id: str,
    request: ProduceRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Start production for a project.

    1. Validates project has required data (world_config, references)
    2. Updates project phase to 'producing'
    3. Assembles ConfirmedPackage
    4. (Sprint 2+) Routes to CineProAgent → Lucidboard

    Returns the assembled package info for now (stub).
    """
    dal = DAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    # Validate project exists
    project = dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Validate required data
    world_config = dal.get_world_config(project_id)
    if not world_config.get("characters") and not world_config.get("locations"):
        raise HTTPException(
            status_code=400,
            detail="World config required. Run World Builder first."
        )

    # Count references
    ref_files = storage.list_files("references", project_id)

    # Count entities
    entity_count = (
        len(world_config.get("characters", []))
        + len(world_config.get("locations", []))
        + len(world_config.get("props", []))
    )

    # Update project phase and format
    admin_dal = DAL(get_admin_client())
    admin_dal.client.table("projects").update({
        "current_phase": "producing",
        "output_format": request.format,
    }).eq("id", project_id).execute()

    logger.info(f"Production started: project={project_id}, format={request.format}")

    return {
        "success": True,
        "message": f"Production initiated for {request.format} format",
        "package": {
            "project_id": project_id,
            "format": request.format,
            "has_world_config": True,
            "has_references": len(ref_files) > 0,
            "entity_count": entity_count,
            "reference_count": len(ref_files),
        },
        "next_step": "CineProAgent staging (Sprint 2)",
    }


@router.get("/{project_id}/package")
async def get_confirmed_package(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Get the ConfirmedPackage for a project.

    Assembles the data contract shape defined in DATA_CONTRACTS.md.
    Used by CineProAgent to receive the world data for prompt engineering.
    """
    dal = DAL(get_user_client(user.access_token))
    storage = StorageService(get_admin_client())

    project = dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    world_config = dal.get_world_config(project_id)
    if not world_config:
        raise HTTPException(status_code=400, detail="No world config found")

    # Build references map with signed URLs
    ref_files = set(storage.list_files("references", project_id))
    references = {}
    for key in ["characters", "locations", "props"]:
        for entity in world_config.get(key, []):
            tag = entity.get("tag", "")
            filename = f"{tag}.png"
            if filename in ref_files:
                references[tag] = {
                    "image_url": storage.get_signed_url("references", f"{project_id}/{filename}"),
                    "source": "generated",
                }

    # Get script/pitch content
    ingestion = dal.get_ingestion_data(project_id)
    script_content = ingestion.get("source_text", "")

    return {
        "project_id": project_id,
        "format": project.get("output_format", "storyboard"),
        "script": {
            "title": project.get("name", "Untitled"),
            "content": script_content,
        },
        "world_config": {
            "world_context": world_config.get("world_context", {}),
            "characters": {
                c.get("tag"): c for c in world_config.get("characters", [])
            },
            "locations": {
                l.get("tag"): l for l in world_config.get("locations", [])
            },
            "props": {
                p.get("tag"): p for p in world_config.get("props", [])
            },
        },
        "references": references,
        "contract_version": "2.0",
    }
