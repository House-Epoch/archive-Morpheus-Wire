"""Synthesis endpoints."""

from typing import Dict, Any
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from supabase import Client

from app.api.v1.deps import verify_entity_access, get_current_user, get_db
from app.core.synthesis_service import SynthesisService
from app.models.synthesis import SynthesisRequest, SynthesisResult
from app.models.project import User

router = APIRouter()


async def verify_entity_access_from_body(
    request: SynthesisRequest,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> SynthesisRequest:
    """Verify user has access to the entity in the request body."""
    response = db.table("gaia_bible_entities").select("project_id").eq("id", str(request.entity_id)).execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Entity not found")

    project_id = response.data[0]["project_id"]

    # Verify project access
    project_response = db.table("gaia_bible_projects").select("user_id").eq("id", project_id).execute()

    if not project_response.data or project_response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")

    return request


@router.post("/lock-in", response_model=SynthesisResult)
async def synthesize_foundation(
    request: SynthesisRequest = Depends(verify_entity_access_from_body)
):
    """Synthesize and lock in foundation data."""
    service = SynthesisService()
    result = await service.synthesize(request)
    return result


@router.post("/quick/{entity_id}", response_model=SynthesisResult)
async def quick_synthesize(
    selection_data: Dict[str, Any],
    entity_id: UUID = Depends(verify_entity_access)
):
    """Quick synthesis without full LLM pass."""
    service = SynthesisService()
    result = await service.quick_synthesize(entity_id, selection_data)
    return result

