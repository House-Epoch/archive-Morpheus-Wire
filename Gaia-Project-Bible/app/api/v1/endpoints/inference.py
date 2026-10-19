"""Inference endpoints."""

import logging
from uuid import UUID
from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse

from app.api.v1.deps import verify_entity_access
from app.core.inference_service import InferenceService
from app.models.inference import InferenceRequest, InferenceResult

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/infer", response_model=InferenceResult)
async def infer_fields(
    request: InferenceRequest,
    entity_id: UUID = Depends(verify_entity_access)
):
    """Infer field values for an entity."""
    logger.info(f"[infer_fields] Request for entity: {request.entity_id}")
    service = InferenceService()
    result = await service.infer(request)
    return result


@router.post("/infer-field/{entity_id}")
async def infer_single_field(
    entity_id: UUID = Path(...),
    tab_number: int = 2,
    field_path: str = ""
):
    """Infer a single field value."""
    from app.models.inference import InferenceType

    logger.info(f"[infer_single_field] entity={entity_id}, tab={tab_number}, field={field_path}")

    service = InferenceService()
    result = await service.infer(InferenceRequest(
        entity_id=entity_id,
        inference_type=InferenceType.FIELD,
        tab_number=tab_number,
        field_path=field_path
    ))

    logger.info(f"[infer_single_field] Result: {len(result.inferred_fields)} fields")
    return result


@router.post("/infer-section/{entity_id}")
async def infer_section(
    entity_id: UUID = Path(...),
    tab_number: int = 2
):
    """Infer all fields in a section/tab."""
    from app.models.inference import InferenceType

    logger.info(f"[infer_section] entity={entity_id}, tab={tab_number}")

    service = InferenceService()
    result = await service.infer(InferenceRequest(
        entity_id=entity_id,
        inference_type=InferenceType.SECTION,
        tab_number=tab_number
    ))

    logger.info(f"[infer_section] Result: {len(result.inferred_fields)} fields")
    return result


@router.post("/infer-all/{entity_id}", response_model=InferenceResult)
async def infer_all_fields(
    entity_id: UUID = Path(...)
):
    """Infer all empty fields for an entity."""
    from app.models.inference import InferenceType

    logger.info(f"[infer_all_fields] entity={entity_id}")

    service = InferenceService()
    result = await service.infer(InferenceRequest(
        entity_id=entity_id,
        inference_type=InferenceType.ALL
    ))

    logger.info(f"[infer_all_fields] Result: {len(result.inferred_fields)} fields inferred")
    return result

