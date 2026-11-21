"""Partner API routes for integration with external programs.

This module provides endpoints that mirror the test_images input format,
allowing partner programs to submit frames and references in the same
manner as the test materials.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from typing import Optional
from pydantic import BaseModel
import uuid
import re

from ...models.entities import Frame, ReferenceSheet, EntityType
from ...models.analysis import AnalysisRequest
from ...services.database_service import DatabaseService
from ...services.reference_service import ReferenceService
from .frames import parse_frame_filename

router = APIRouter(prefix="/partner", tags=["partner"])

db_service = DatabaseService()
reference_service = ReferenceService()


class PartnerSubmission(BaseModel):
    """Partner program submission format."""
    production_id: str
    scene_number: int
    frame_number: float
    entities: list[str] = []  # Expected entities in frame


class PartnerBatchSubmission(BaseModel):
    """Batch submission from partner program."""
    production_id: str
    frames: list[dict]  # List of {scene_number, frame_number, entities}


@router.post("/submit-frame")
async def partner_submit_frame(
    production_id: str = Form(...),
    scene_number: int = Form(...),
    frame_number: float = Form(...),
    entities: str = Form(""),  # Comma-separated entity IDs
    file: UploadFile = File(...)
):
    """
    Submit a single frame from partner program.

    This endpoint accepts frames in the same format as test_images:
    - Filename: scene.frame.suffix.png (e.g., 4.1.cA.png)
    - Entities: comma-separated list of expected entity IDs
    """
    project = await db_service.get_project(production_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Read file content
    content = await file.read()

    # Upload to Supabase Storage
    storage_path = f"projects/{production_id}/frames/{file.filename}"
    file_url = await db_service.upload_file("frames", storage_path, content)

    # Parse entities
    entity_list = [e.strip() for e in entities.split(",") if e.strip()]

    # Calculate frame_in_scene from frame_number
    frame_in_scene = int((frame_number - int(frame_number)) * 10) if frame_number != int(frame_number) else 0

    frame = Frame(
        production_id=production_id,
        scene_number=scene_number,
        frame_number=int(scene_number * 1000 + frame_in_scene),
        frame_in_scene=frame_in_scene,
        file_path=storage_path,
        file_url=file_url,
        original_filename=file.filename,
        status="pending",
        entities_detected=entity_list
    )

    frame = await db_service.create_frame(frame)
    await db_service.increment_frame_count(production_id)

    return {
        "status": "accepted",
        "frame_id": frame.id,
        "message": f"Frame {frame_number} submitted for scene {scene_number}"
    }


@router.post("/submit-reference")
async def partner_submit_reference(
    project_id: str = Form(...),
    entity_id: str = Form(...),
    entity_type: str = Form(...),  # character, location, prop
    display_name: str = Form(...),
    file: UploadFile = File(...),
    extract_attributes: bool = Form(True)
):
    """
    Submit a reference sheet from partner program.

    Reference sheets should follow naming convention:
    - CHAR_NAME_sheet_timestamp_labeled.png
    - LOC_NAME_sheet_timestamp_labeled.png
    """
    # Read file content
    content = await file.read()

    # Upload to Supabase Storage
    storage_path = f"projects/{project_id}/references/{file.filename}"
    file_url = await db_service.upload_file("references", storage_path, content)

    attributes = {}
    if extract_attributes:
        try:
            attributes = await reference_service.extract_attributes_from_url(file_url)
        except Exception:
            pass

    reference = ReferenceSheet(
        production_id=project_id,
        entity_id=entity_id,
        entity_type=entity_type,
        display_name=display_name,
        file_path=storage_path,
        file_url=file_url,
        original_filename=file.filename,
        attributes=attributes
    )

    reference = await db_service.create_reference(reference)
    await db_service.increment_reference_count(project_id)

    return {
        "status": "accepted",
        "reference_id": reference.id,
        "entity_id": entity_id,
        "message": f"Reference for {display_name} submitted"
    }


@router.post("/submit-script")
async def partner_submit_script(
    production_id: str = Form(...),
    file: UploadFile = File(...)
):
    """Submit a script file from partner program."""
    project = await db_service.get_project(production_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Read script content
    content = await file.read()
    script_content = content.decode('utf-8')

    await db_service.update_project(production_id, script_content=script_content)

    return {
        "status": "accepted",
        "message": "Script submitted successfully"
    }


@router.get("/status/{production_id}")
async def partner_get_status(production_id: str):
    """Get processing status for a production."""
    project = await db_service.get_project(production_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    frames = await db_service.get_frames_by_project(production_id)

    status_counts = {}
    for frame in frames:
        status_counts[frame.status] = status_counts.get(frame.status, 0) + 1

    return {
        "production_id": production_id,
        "total_frames": len(frames),
        "status_breakdown": status_counts,
        "ready_for_export": all(f.status in ["verified", "approved"] for f in frames)
    }


@router.get("/results/{production_id}")
async def partner_get_results(production_id: str):
    """Get processing results for partner program."""
    project = await db_service.get_project(production_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    frames = await db_service.get_frames_by_project(production_id)

    return {
        "production_id": production_id,
        "frames": [
            {
                "frame_id": f.id,
                "frame_number": f.frame_number,
                "scene_number": f.scene_number,
                "status": f.status,
                "file_path": f.file_path,
                "file_url": f.file_url
            }
            for f in sorted(frames, key=lambda x: x.frame_number)
        ]
    }

