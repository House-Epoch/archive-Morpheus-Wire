"""Proposal endpoints."""

from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from supabase import Client

from app.api.v1.deps import verify_entity_access, get_current_user, get_db
from app.core.proposal_service import ProposalService
from app.models.proposal import ProposalRequest, ProposalSet, ProposalSelection
from app.models.project import User

router = APIRouter()


async def verify_entity_access_from_body(
    request: ProposalRequest,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> ProposalRequest:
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


@router.post("/generate", response_model=ProposalSet)
async def generate_proposals(
    request: ProposalRequest = Depends(verify_entity_access_from_body)
):
    """Generate 3 foundation proposals for an entity."""
    service = ProposalService()
    proposals = await service.generate_proposals(request)
    return proposals


@router.get("/{entity_id}", response_model=Optional[ProposalSet])
async def get_proposals(
    entity_id: UUID = Depends(verify_entity_access)
):
    """Get latest proposals for an entity."""
    service = ProposalService()
    proposals = await service.get_proposals(entity_id)
    return proposals


@router.post("/select")
async def select_proposal(
    selection: ProposalSelection,
    entity_id: UUID = Depends(verify_entity_access)
):
    """Record user's selection from proposals."""
    service = ProposalService()
    result = await service.record_selection(selection)
    return result

