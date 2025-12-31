"""Project endpoints."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException

from app.api.v1.deps import get_current_user, get_db, verify_project_access
from app.db.repositories import ProjectRepository, EntityRepository, CascadeRepository
from app.models.project import (
    User, Project, ProjectCreate, ProjectUpdate, 
    ProjectWithEntities, WorldConfig
)

router = APIRouter()


@router.get("", response_model=List[Project])
async def list_projects(
    user: User = Depends(get_current_user),
    db = Depends(get_db)
):
    """List all projects for the current user."""
    repo = ProjectRepository(db)
    projects = await repo.list_by_user(user.id)
    return projects


@router.post("", response_model=Project)
async def create_project(
    data: ProjectCreate,
    user: User = Depends(get_current_user),
    db = Depends(get_db)
):
    """Create a new project."""
    repo = ProjectRepository(db)
    project = await repo.create(user.id, data)
    return project


@router.get("/{project_id}", response_model=ProjectWithEntities)
async def get_project(
    project_id: UUID = Depends(verify_project_access),
    db = Depends(get_db)
):
    """Get project details with entity summary."""
    project_repo = ProjectRepository(db)
    entity_repo = EntityRepository(db)
    cascade_repo = CascadeRepository(db)
    
    project = await project_repo.get(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get entity counts by category
    entities_by_category = await entity_repo.count_by_category(project_id)
    incomplete_count = await entity_repo.count_incomplete(project_id)
    cascade_pending = await cascade_repo.count_pending(project_id)
    
    return {
        **project,
        "entities_by_category": entities_by_category,
        "incomplete_count": incomplete_count,
        "cascade_pending_count": cascade_pending
    }


@router.patch("/{project_id}", response_model=Project)
async def update_project(
    data: ProjectUpdate,
    project_id: UUID = Depends(verify_project_access),
    db = Depends(get_db)
):
    """Update project settings."""
    repo = ProjectRepository(db)
    project = await repo.update(project_id, data)
    return project


@router.put("/{project_id}/world-config", response_model=Project)
async def update_world_config(
    config: WorldConfig,
    project_id: UUID = Depends(verify_project_access),
    db = Depends(get_db)
):
    """Update world configuration."""
    repo = ProjectRepository(db)
    project = await repo.update_world_config(project_id, config)
    return project


@router.delete("/{project_id}")
async def delete_project(
    project_id: UUID = Depends(verify_project_access),
    db = Depends(get_db)
):
    """Delete a project and all its entities."""
    repo = ProjectRepository(db)
    await repo.delete(project_id)
    return {"status": "deleted"}

