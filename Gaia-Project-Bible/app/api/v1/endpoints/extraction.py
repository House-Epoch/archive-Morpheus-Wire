"""Extraction endpoints."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException

from app.api.v1.deps import get_db, get_current_user, verify_project_access
from app.core.extraction_service import ExtractionService
from app.models.extraction import ExtractionRequest, ExtractionResult, RichnessAnalysis
from app.models.project import User
from supabase import Client

router = APIRouter()


async def verify_project_access_from_body(
    request: ExtractionRequest,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> ExtractionRequest:
    """Verify user has access to the project in the request body."""
    response = db.table("gaia_bible_projects").select("user_id").eq("id", str(request.project_id)).execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Project not found")

    if response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")

    return request


@router.post("/extract", response_model=ExtractionResult)
async def extract_entities(
    request: ExtractionRequest = Depends(verify_project_access_from_body)
):
    """Extract entities from story input."""
    service = ExtractionService()
    result = await service.extract(request)
    return result


@router.post("/analyze-richness", response_model=RichnessAnalysis)
async def analyze_richness(
    project_id: UUID,
    input_text: str,
    _: UUID = Depends(verify_project_access)
):
    """Analyze input richness without full extraction."""
    service = ExtractionService()
    result = await service.analyze_richness(project_id, input_text)
    return result


@router.get("/pending/{project_id}")
async def get_pending_extractions(
    project_id: UUID = Depends(verify_project_access)
):
    """Get pending extraction results for review."""
    service = ExtractionService()
    pending = await service.get_pending(project_id)
    return pending


@router.post("/accept/{extraction_id}")
async def accept_extraction(
    extraction_id: UUID,
    project_id: UUID = Depends(verify_project_access)
):
    """Accept an extracted entity."""
    service = ExtractionService()
    entity = await service.accept_entity(extraction_id, project_id)
    return entity


@router.post("/reject/{extraction_id}")
async def reject_extraction(
    extraction_id: UUID,
    _: UUID = Depends(verify_project_access)
):
    """Reject an extracted entity."""
    service = ExtractionService()
    await service.reject_entity(extraction_id)
    return {"status": "rejected"}


@router.post("/merge/{extraction_id}")
async def merge_extraction(
    extraction_id: UUID,
    target_tag: str,
    _: UUID = Depends(verify_project_access)
):
    """Merge extraction into existing entity."""
    service = ExtractionService()
    await service.merge_entity(extraction_id, target_tag)
    return {"status": "merged", "target": target_tag}


@router.post("/accept-all/{project_id}")
async def accept_all_extractions(
    project_id: UUID = Depends(verify_project_access)
):
    """Accept all pending extractions for a project."""
    service = ExtractionService()
    accepted = await service.accept_all(project_id)
    return {"status": "accepted", "count": accepted}


@router.post("/self-correct/{project_id}")
async def self_correct_entities(
    project_id: UUID = Depends(verify_project_access)
):
    """
    Self-correct entities by detecting and archiving technical/code content.

    This endpoint scans all entities in a project and archives any that appear
    to be technical/development content (e.g., file names, API endpoints, etc.)
    rather than legitimate world-building entities.
    """
    service = ExtractionService()
    result = await service.self_correct_entities(project_id)
    return result

