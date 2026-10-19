"""Reference sheet management routes."""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from typing import Optional

from ...models.entities import ReferenceSheet, EntityType
from ...services.reference_service import ReferenceService
from ...services.database_service import DatabaseService

router = APIRouter(prefix="/references", tags=["references"])

# Initialize services
reference_service = ReferenceService()
db_service = DatabaseService()


@router.post("/", response_model=ReferenceSheet)
async def upload_reference(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    extract_attributes: bool = Form(True)
):
    """Upload a reference sheet to a project."""
    # Validate filename format
    parsed = reference_service.parse_filename(file.filename)
    if not parsed:
        raise HTTPException(
            status_code=400,
            detail="Invalid reference filename. Expected format: CHAR_NAME_sheet_timestamp_labeled.png"
        )

    # Read file content
    content = await file.read()

    # Upload to Supabase Storage
    storage_path = f"projects/{project_id}/references/{file.filename}"
    file_url = await db_service.upload_file("references", storage_path, content)

    # Create reference record
    entity_type = parsed["entity_type"]
    display_name = parsed["entity_id"].replace("CHAR_", "").replace("LOC_", "").replace("PROP_", "")
    display_name = display_name.replace("_", " ").title()

    reference = ReferenceSheet(
        production_id=project_id,
        entity_id=parsed["entity_id"],
        entity_type=entity_type,
        display_name=display_name,
        file_path=storage_path,
        file_url=file_url,
        original_filename=file.filename,
        attributes={}
    )

    if extract_attributes:
        # Extract attributes using Isaac (async)
        try:
            extracted = await reference_service.extract_attributes_from_url(file_url)
            reference.attributes = extracted
        except Exception:
            pass  # Keep empty attributes if extraction fails

    reference = await db_service.create_reference(reference)
    await db_service.increment_reference_count(project_id)

    return reference


@router.post("/batch", response_model=list[ReferenceSheet])
async def upload_references_batch(
    project_id: str = Form(...),
    files: list[UploadFile] = File(...),
    extract_attributes: bool = Form(True)
):
    """Upload multiple reference sheets."""
    references = []

    for file in files:
        parsed = reference_service.parse_filename(file.filename)
        if not parsed:
            continue

        # Read file content
        content = await file.read()

        # Upload to Supabase Storage
        storage_path = f"projects/{project_id}/references/{file.filename}"
        file_url = await db_service.upload_file("references", storage_path, content)

        entity_type = parsed["entity_type"]
        display_name = parsed["entity_id"].replace("CHAR_", "").replace("LOC_", "").replace("PROP_", "")

        reference = ReferenceSheet(
            production_id=project_id,
            entity_id=parsed["entity_id"],
            entity_type=entity_type,
            display_name=display_name.replace("_", " ").title(),
            file_path=storage_path,
            file_url=file_url,
            original_filename=file.filename,
            attributes={}
        )

        if extract_attributes:
            try:
                extracted = await reference_service.extract_attributes_from_url(file_url)
                reference.attributes = extracted
            except Exception:
                pass

        reference = await db_service.create_reference(reference)
        references.append(reference)

    if references:
        await db_service.increment_reference_count(project_id, len(references))

    return references


@router.get("/", response_model=list[ReferenceSheet])
async def list_references(
    project_id: Optional[str] = None,
    entity_type: Optional[str] = None
):
    """List reference sheets with optional filters."""
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id is required")

    refs = await db_service.get_references_by_project(project_id)

    if entity_type:
        refs = [r for r in refs if r.entity_type == entity_type]

    return refs


@router.get("/{reference_id}", response_model=ReferenceSheet)
async def get_reference(reference_id: str):
    """Get a specific reference sheet."""
    result = db_service.client.table("reference_sheets").select("*").eq("id", reference_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Reference not found")
    return db_service._row_to_reference(result.data[0])


@router.get("/entity/{entity_id}", response_model=ReferenceSheet)
async def get_reference_by_entity(entity_id: str, project_id: str):
    """Get reference sheet by entity ID."""
    result = db_service.client.table("reference_sheets").select("*").eq("entity_id", entity_id).eq("project_id", project_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail=f"Reference for {entity_id} not found")
    return db_service._row_to_reference(result.data[0])


@router.get("/{reference_id}/image")
async def get_reference_image(reference_id: str):
    """Get the reference sheet image URL."""
    result = db_service.client.table("reference_sheets").select("*").eq("id", reference_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Reference not found")

    ref = result.data[0]
    storage_path = ref.get("storage_path") or ref.get("file_path")

    url = await db_service.get_file_url("references", storage_path)
    return {"url": url}


@router.post("/{reference_id}/reextract")
async def reextract_attributes(reference_id: str):
    """Re-extract attributes from a reference sheet."""
    result = db_service.client.table("reference_sheets").select("*").eq("id", reference_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Reference not found")

    ref = result.data[0]
    storage_path = ref.get("storage_path") or ref.get("file_path")
    url = await db_service.get_file_url("references", storage_path)

    try:
        attributes = await reference_service.extract_attributes_from_url(url)
        await db_service.client.table("reference_sheets").update({"attributes": attributes}).eq("id", reference_id).execute()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Extraction failed: {str(e)}")

    return await get_reference(reference_id)

