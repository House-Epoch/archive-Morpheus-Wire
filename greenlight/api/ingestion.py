"""
Ingestion API Router for Project Greenlight.

Handles:
- File uploads (documents, images, archives) to Supabase Storage
- Ingestion pipeline execution via PipelineContext
- Entity confirmation via DAL
- World builder triggering

TRACE: INGEST-001
"""

import asyncio
import logging
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Hold strong references to background tasks to prevent GC
_background_tasks: set[asyncio.Task] = set()

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Body
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.config import settings
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.ingestion import IngestionPipeline
from greenlight.core.models import (
    ConfirmEntitiesRequest,
    ConfirmEntitiesResponse,
    EntityConfirmation,
    EntityType,
    PipelineStage,
)
from greenlight.core.pipeline_context import PipelineContext
from greenlight.core.storage_service import StorageService
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.request_limits import (
    validate_image_file,
    validate_document_file,
    sanitize_filename,
    MAX_FILE_SIZE,
    MAX_TEXT_CONTENT_SIZE,
)

router = APIRouter()


# =============================================================================
# REQUEST MODELS
# =============================================================================

class StartIngestionRequest(BaseModel):
    project_id: str
    pitch: Optional[str] = None


class AddEntityRequest(BaseModel):
    project_id: str
    name: str
    entity_type: str
    tag: str


class RemoveEntityRequest(BaseModel):
    project_id: str
    tag: str


# =============================================================================
# HELPERS
# =============================================================================

def _get_dal(user: UserContext) -> AsyncDAL:
    """Create an AsyncDAL instance using the authenticated user's client."""
    client = get_user_client(user.access_token)
    return AsyncDAL(client)



# =============================================================================
# FILE UPLOAD ENDPOINTS
# =============================================================================

@router.post("/upload")
async def upload_files(
    project_id: str = Body(..., embed=True),
    files: list[UploadFile] = File(...),
    user: UserContext = Depends(get_current_user),
):
    """
    Upload files to Supabase Storage for ingestion.

    Supported formats:
    - Documents: .txt, .md, .pdf, .docx
    - Images: .png, .jpg, .jpeg, .gif, .webp
    - Archives: .zip (will be extracted)
    """
    dal = _get_dal(user)

    # Verify project exists and belongs to user
    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    storage = StorageService(get_admin_client())

    uploaded_files = []
    errors = []

    for file in files:
        try:
            # Sanitize filename
            safe_filename = sanitize_filename(file.filename)
            
            # Read file content
            content = await file.read()
            
            # Determine content type from extension
            suffix = Path(safe_filename).suffix.lower()
            content_type_map = {
                ".txt": "text/plain",
                ".md": "text/markdown",
                ".pdf": "application/pdf",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".gif": "image/gif",
                ".webp": "image/webp",
                ".zip": "application/zip",
            }
            content_type = content_type_map.get(suffix, "application/octet-stream")
            
            # Validate based on file type
            if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
                try:
                    validate_image_file(safe_filename, content_type, content)
                except HTTPException as e:
                    errors.append({"filename": file.filename, "error": e.detail})
                    continue
            elif suffix in (".txt", ".md", ".pdf", ".docx"):
                try:
                    validate_document_file(safe_filename, content_type, content)
                except HTTPException as e:
                    errors.append({"filename": file.filename, "error": e.detail})
                    continue
            elif suffix == ".zip":
                # Zip validation - check size only
                if len(content) > MAX_FILE_SIZE:
                    errors.append({
                        "filename": file.filename,
                        "error": f"Archive too large ({len(content) // (1024*1024)}MB). Maximum is {MAX_FILE_SIZE // (1024*1024)}MB."
                    })
                    continue
            else:
                errors.append({
                    "filename": file.filename,
                    "error": f"Unsupported file type: {suffix}"
                })
                continue

            # Upload to Supabase Storage 'uploads' bucket
            storage_path = storage.upload_image(
                "uploads", project_id, safe_filename, content,
                content_type=content_type,
            )

            uploaded_files.append({
                "filename": safe_filename,
                "storage_path": storage_path,
                "size": len(content),
                "type": suffix[1:],  # Remove the dot
            })

        except Exception as e:
            errors.append({
                "filename": file.filename,
                "error": str(e)
            })

    return {
        "success": len(uploaded_files) > 0,
        "uploaded": uploaded_files,
        "errors": errors,
        "message": f"Uploaded {len(uploaded_files)} files" + (
            f", {len(errors)} errors" if errors else ""
        )
    }


# =============================================================================
# INGESTION PIPELINE ENDPOINTS
# =============================================================================

@router.post("/start")
async def start_ingestion(
    request: StartIngestionRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Start the ingestion pipeline for uploaded files and/or pitch.

    This will:
    1. Download uploaded files from Supabase Storage to a temp directory
    2. Extract text from documents
    3. Analyze images with Isaac 0.1
    4. Extract entities from full text (and pitch if provided)
    5. Sync extracted_entities.json back to Supabase via DAL
    """
    dal = _get_dal(user)

    # Verify project exists
    project = await dal.get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    project_id = request.project_id
    pitch = request.pitch
    has_pitch = pitch and pitch.strip()

    # Check for uploaded files in Supabase Storage
    storage = StorageService(get_admin_client())
    uploaded_filenames = storage.list_files("uploads", project_id)

    if not uploaded_filenames and not has_pitch:
        raise HTTPException(
            status_code=400,
            detail="No files to process and no pitch provided",
        )

    # Create pipeline run in DAL (async for the HTTP handler)
    _async_admin_dal = AsyncDAL(get_admin_client())
    pipeline_id = await _async_admin_dal.create_pipeline_run(
        project_id=project_id,
        pipeline_type="ingestion",
    )

    if not pipeline_id:
        raise HTTPException(status_code=500, detail="Failed to create pipeline run")

    # Run pipeline in background
    async def run_pipeline():
        ctx = None
        # Sync DAL for use in sync callbacks (log_callback, progress_callback)
        admin_dal = DAL(get_admin_client())
        try:
            def log_callback(msg: str):
                admin_dal.add_pipeline_log(pipeline_id, msg)

            def progress_callback(progress: float):
                admin_dal.update_pipeline_run(pipeline_id, {"progress": progress})

            admin_dal.update_pipeline_run(pipeline_id, {"status": "running"})

            # Set up PipelineContext with temp directory
            ctx = PipelineContext(project_id, get_admin_client())
            await ctx.setup()

            # Download uploaded files from Supabase Storage into temp dir
            file_paths = []
            uploads_dir = ctx.project_path / "uploads"
            uploads_dir.mkdir(parents=True, exist_ok=True)

            for filename in uploaded_filenames:
                try:
                    file_data = storage.download_image(
                        "uploads", f"{project_id}/{filename}"
                    )
                    local_path = uploads_dir / filename
                    local_path.write_bytes(file_data)
                    file_paths.append(local_path)
                except Exception as e:
                    log_callback(f"Failed to download {filename}: {e}")

            # Create and run the IngestionPipeline against temp dir
            pipeline = IngestionPipeline(
                project_path=ctx.project_path,
                log_callback=log_callback,
                progress_callback=progress_callback,
            )

            result = await pipeline.ingest_files(
                file_paths, pitch=pitch if has_pitch else None
            )

            if result.get("success"):
                # Sync extracted_entities.json and source_text.json back via PipelineContext
                await ctx.sync_back(outputs=[
                    "ingestion/extracted_entities.json",
                    "ingestion/source_text.json",
                ])

                # Also sync chunks if they were produced
                chunks_path = ctx.project_path / "ingestion" / "chunks.json"
                if chunks_path.exists():
                    await ctx.sync_back(outputs=["ingestion/chunks.json"])

                admin_dal.complete_pipeline_run(pipeline_id)
            else:
                admin_dal.complete_pipeline_run(
                    pipeline_id, error=result.get("error", "Unknown error")
                )

        except Exception as e:
            admin_dal.complete_pipeline_run(pipeline_id, error=str(e))
        finally:
            if ctx:
                await ctx.cleanup()

    # Start background task (retain reference to prevent GC)
    task = asyncio.create_task(run_pipeline())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    # Build message
    if uploaded_filenames and has_pitch:
        msg = f"Ingestion started for {len(uploaded_filenames)} files with pitch"
    elif uploaded_filenames:
        msg = f"Ingestion started for {len(uploaded_filenames)} files"
    else:
        msg = "Ingestion started with pitch only"

    return {
        "success": True,
        "pipeline_id": pipeline_id,
        "message": msg,
        "files": uploaded_filenames,
        "has_pitch": bool(has_pitch),
    }


@router.get("/status/{pipeline_id}")
async def get_ingestion_status(
    pipeline_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the status of a running ingestion pipeline."""
    dal = _get_dal(user)
    status = await dal.get_pipeline_status(pipeline_id)

    if not status:
        raise HTTPException(status_code=404, detail="Pipeline not found")

    return status


@router.get("/entities/{project_id}")
async def get_extracted_entities(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Get extracted entities for user confirmation.

    Returns the pre-confirmation entity list from the ingestion_data table.
    """
    dal = _get_dal(user)
    data = await dal.get_ingestion_data(project_id)

    extracted = data.get("extracted_entities")
    if not extracted:
        raise HTTPException(
            status_code=404,
            detail="No extracted entities found. Run ingestion first."
        )

    return extracted


@router.get("/pending-confirmation/{project_id}")
async def check_pending_confirmation(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """
    Check if there are entities pending confirmation.

    Returns true if extracted entities exist and status is not 'confirmed'.
    This allows the UI to show a recovery option for interrupted entity confirmation.
    """
    dal = _get_dal(user)
    data = await dal.get_ingestion_data(project_id)

    status = data.get("status", "pending")
    extracted = data.get("extracted_entities")
    confirmed = data.get("confirmed_entities")

    # No extracted entities = nothing pending
    if not extracted:
        return {
            "pending": False,
            "reason": "no_extracted_entities",
        }

    # If already confirmed and confirmed entities exist
    if status == "confirmed" and confirmed:
        return {
            "pending": False,
            "reason": "already_confirmed",
        }

    # Count entities to confirm
    entities = extracted.get("entities", {})
    total_entities = (
        len(entities.get("characters", []))
        + len(entities.get("locations", []))
        + len(entities.get("props", []))
    )

    if total_entities == 0:
        return {
            "pending": False,
            "reason": "no_entities_found",
        }

    return {
        "pending": True,
        "status": status,
        "entity_counts": {
            "characters": len(entities.get("characters", [])),
            "locations": len(entities.get("locations", [])),
            "props": len(entities.get("props", [])),
            "total": total_entities,
        },
        "created_at": extracted.get("created_at"),
    }


# =============================================================================
# ENTITY CONFIRMATION ENDPOINTS
# =============================================================================

@router.post("/confirm-entities")
async def confirm_entities(
    request: ConfirmEntitiesRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Confirm extracted entities and assign canonical tags.

    This is called after the user reviews the entity confirmation modal.
    Confirmed entities will be used to trigger the world builder pipeline.

    NOTE: ConfirmEntitiesRequest.project_path will be renamed to project_id
    in models.py. For now, we read whichever field is present.
    """
    dal = _get_dal(user)

    # Support both project_path (current) and project_id (future) field names
    project_id = getattr(request, "project_id", None) or getattr(request, "project_path", None)
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id is required")

    # Verify project exists
    project = await dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Get existing ingestion data to extract world_hints
    ingestion_data = await dal.get_ingestion_data(project_id)
    extracted = ingestion_data.get("extracted_entities", {})

    # Process confirmations
    confirmed_entities = {
        "characters": [],
        "locations": [],
        "props": [],
    }

    for entity in request.entities:
        if not entity.confirmed:
            continue

        entity_data = {
            "name": entity.name,
            "tag": entity.tag,
            "confirmed": True,
        }

        if entity.type == EntityType.CHARACTER:
            if entity.role_hint:
                entity_data["role_hint"] = entity.role_hint
            confirmed_entities["characters"].append(entity_data)
        elif entity.type == EntityType.LOCATION:
            confirmed_entities["locations"].append(entity_data)
        elif entity.type == EntityType.PROP:
            confirmed_entities["props"].append(entity_data)

    # Build confirmed data payload
    confirmed_data = {
        "created_at": datetime.now().isoformat(),
        "status": "confirmed",
        "world_hints": extracted.get("world_hints", {}),
        "entities": confirmed_entities,
    }

    # Save confirmed entities via DAL
    await dal.save_confirmed_entities(project_id, confirmed_data)

    # Auto-start world builder if requested (ingest-first flow)
    pipeline_id = None
    if request.auto_start_world_builder:
        try:
            from greenlight.api.pipelines import _init_status, _execute_world_builder_pipeline, PipelineRequest as PipeReq
            pipeline_id = await _init_status(project_id, "world_builder", [
                "Load Confirmed Entities",
                "Generate World Context",
                "Generate Character Descriptions",
                "Generate Location Descriptions",
                "Generate Prop Descriptions",
                "Save World Config",
            ])
            pipe_req = PipeReq(project_id=project_id)
            task = asyncio.create_task(_execute_world_builder_pipeline(pipeline_id, pipe_req))
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
            logger.info("Auto-started world builder for project %s, pipeline %s", project_id, pipeline_id)
        except Exception as e:
            logger.error("Failed to auto-start world builder: %s", e)

    return ConfirmEntitiesResponse(
        success=True,
        message="Entities confirmed successfully" + (
            ". World builder started." if pipeline_id else ""
        ),
        characters_confirmed=len(confirmed_entities["characters"]),
        locations_confirmed=len(confirmed_entities["locations"]),
        props_confirmed=len(confirmed_entities["props"]),
        pipeline_id=pipeline_id,
    )


@router.post("/add-entity")
async def add_entity(
    request: AddEntityRequest,
    user: UserContext = Depends(get_current_user),
):
    """
    Manually add an entity that wasn't extracted.

    Users can add entities they know exist but weren't found by extraction.
    """
    dal = _get_dal(user)

    # Verify project exists
    project = await dal.get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Validate entity type
    entity_type_lower = request.entity_type.lower()
    if entity_type_lower not in ("character", "location", "prop"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid entity type: {request.entity_type}",
        )

    entity_data = {
        "name": request.name,
        "tag": request.tag.upper(),
        "confirmed": True,
        "manually_added": True,
    }

    await dal.add_entity(request.project_id, entity_type_lower, entity_data)

    return {
        "success": True,
        "message": f"Added {request.entity_type} '{request.name}' with tag {request.tag}",
    }


@router.delete("/remove-entity")
async def remove_entity(
    request: RemoveEntityRequest,
    user: UserContext = Depends(get_current_user),
):
    """Remove an entity from the confirmed list."""
    dal = _get_dal(user)

    # Verify project exists
    project = await dal.get_project(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    removed = await dal.remove_entity(request.project_id, request.tag.upper())

    if not removed:
        raise HTTPException(
            status_code=404,
            detail=f"Entity with tag '{request.tag}' not found",
        )

    return {
        "success": True,
        "message": f"Removed entity with tag {request.tag}",
    }


# =============================================================================
# UTILITY ENDPOINTS
# =============================================================================

@router.get("/chunks/{project_id}")
async def get_chunks(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the processed text chunks."""
    dal = _get_dal(user)
    data = await dal.get_ingestion_data(project_id)

    chunks = data.get("chunks")
    if not chunks:
        raise HTTPException(status_code=404, detail="No chunks found")

    return chunks


@router.delete("/clear-uploads/{project_id}")
async def clear_uploads(
    project_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Clear all uploaded files for a project from Supabase Storage."""
    storage = StorageService(get_admin_client())

    try:
        files = storage.list_files("uploads", project_id)
        if files:
            for filename in files:
                storage.delete_image("uploads", f"{project_id}/{filename}")
    except Exception:
        pass  # Best effort cleanup

    return {
        "success": True,
        "message": "Uploads cleared",
    }
