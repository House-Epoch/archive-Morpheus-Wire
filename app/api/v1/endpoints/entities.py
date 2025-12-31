"""Entity endpoints."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.v1.deps import get_current_user, get_db, verify_project_access, verify_entity_access
from app.db.repositories import EntityRepository, FieldRepository, VersionRepository
from app.models.entity import (
    Entity, EntityCreate, EntityUpdate, EntitySummary, 
    EntityWithFields, EntityMerge
)

router = APIRouter()


@router.get("/project/{project_id}", response_model=List[EntitySummary])
async def list_entities(
    project_id: UUID = Depends(verify_project_access),
    category: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db = Depends(get_db)
):
    """List entities in a project."""
    repo = EntityRepository(db)
    entities = await repo.list_by_project(project_id, category_prefix=category, status=status)
    return entities


@router.post("/project/{project_id}", response_model=Entity)
async def create_entity(
    data: EntityCreate,
    project_id: UUID = Depends(verify_project_access),
    db = Depends(get_db)
):
    """Create a new entity manually."""
    repo = EntityRepository(db)
    entity = await repo.create(project_id, data)
    return entity


@router.get("/{entity_id}", response_model=EntityWithFields)
async def get_entity(
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Get entity with all field data."""
    entity_repo = EntityRepository(db)
    field_repo = FieldRepository(db)
    
    entity = await entity_repo.get(entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    
    fields = await field_repo.get_all_for_entity(entity_id)
    
    return {**entity, "fields": fields}


@router.patch("/{entity_id}", response_model=Entity)
async def update_entity(
    data: EntityUpdate,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Update entity metadata."""
    repo = EntityRepository(db)
    entity = await repo.update(entity_id, data)
    return entity


@router.delete("/{entity_id}")
async def delete_entity(
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Delete an entity."""
    repo = EntityRepository(db)
    await repo.delete(entity_id)
    return {"status": "deleted"}


@router.post("/merge", response_model=Entity)
async def merge_entities(
    data: EntityMerge,
    source_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Merge source entity into target."""
    repo = EntityRepository(db)
    
    # Verify target access
    target = await repo.get(data.target_entity_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target entity not found")
    
    result = await repo.merge(data.source_entity_id, data.target_entity_id)
    return result


@router.get("/{entity_id}/history")
async def get_entity_history(
    entity_id: UUID = Depends(verify_entity_access),
    limit: int = Query(50, le=100),
    db = Depends(get_db)
):
    """Get version history for an entity."""
    repo = VersionRepository(db)
    history = await repo.get_for_entity(entity_id, limit=limit)
    return history


@router.post("/{entity_id}/restore/{version_number}", response_model=Entity)
async def restore_entity_version(
    version_number: int,
    entity_id: UUID = Depends(verify_entity_access),
    db = Depends(get_db)
):
    """Restore entity to a previous version."""
    repo = VersionRepository(db)
    entity = await repo.restore(entity_id, version_number)
    return entity

