"""Field endpoints."""

from typing import List, Dict, Any
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException

from app.api.v1.deps import get_db, verify_entity_access
from app.db.repositories import FieldRepository, VersionRepository
from app.models.field import EntityField, FieldUpdate, FieldBulkUpdate, FieldVersion
from app.core.cascade_service import CascadeService

router = APIRouter()


@router.get("/{entity_id}", response_model=Dict[str, Any])
async def get_all_fields(
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Get all fields for an entity organized by tab."""
    repo = FieldRepository(db)
    fields = await repo.get_all_for_entity(entity_id)
    return fields


@router.get("/{entity_id}/tab/{tab_number}", response_model=List[EntityField])
async def get_tab_fields(
    tab_number: int,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Get all fields for a specific tab."""
    repo = FieldRepository(db)
    fields = await repo.get_for_tab(entity_id, tab_number)
    return fields


@router.get("/{entity_id}/tab/{tab_number}/{field_path:path}")
async def get_field_value(
    tab_number: int,
    field_path: str,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Get a specific field value."""
    repo = FieldRepository(db)
    value = await repo.get_field_value(entity_id, tab_number, field_path)
    return {"value": value}


@router.put("/{entity_id}/tab/{tab_number}/{field_path:path}")
async def update_field(
    tab_number: int,
    field_path: str,
    update: FieldUpdate,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Update a specific field value."""
    field_repo = FieldRepository(db)
    version_repo = VersionRepository(db)
    
    # Get old value for versioning
    old_value = await field_repo.get_field_value(entity_id, tab_number, field_path)
    
    # Update field
    result = await field_repo.update_field(
        entity_id, tab_number, field_path, update, source="user_edited"
    )
    
    # Create version entry
    await version_repo.create_version(
        entity_id=entity_id,
        tab_number=tab_number,
        field_path=field_path,
        old_value=old_value,
        new_value=update.field_value,
        change_type="user_edit",
        field_id=result.get("id")
    )
    
    # Analyze cascade effects
    cascade_service = CascadeService()
    entity = db.table("gaia_bible_entities").select("project_id").eq("id", str(entity_id)).execute()
    if entity.data:
        await cascade_service.analyze_change(
            project_id=entity.data[0]["project_id"],
            entity_id=entity_id,
            field_path=f"{tab_number}.{field_path}",
            old_value=old_value,
            new_value=update.field_value
        )
    
    return result


@router.post("/{entity_id}/bulk")
async def bulk_update_fields(
    data: FieldBulkUpdate,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Bulk update multiple fields."""
    repo = FieldRepository(db)
    results = await repo.bulk_update(entity_id, data.updates, source="user_edited")
    return {"updated": len(results)}


@router.get("/{entity_id}/tab/{tab_number}/{field_path:path}/history", response_model=List[FieldVersion])
async def get_field_history(
    tab_number: int,
    field_path: str,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Get version history for a specific field."""
    repo = VersionRepository(db)
    history = await repo.get_for_field(entity_id, tab_number, field_path)
    return history

