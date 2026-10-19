"""
Lucid Lines AI - Project Routes
API endpoints for project management.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

from ...services.project_manager import project_manager

router = APIRouter()


class CreateProjectRequest(BaseModel):
    name: str
    description: Optional[str] = ""


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    settings: Optional[Dict[str, Any]] = None


@router.get("/projects")
async def list_projects() -> Dict[str, Any]:
    """List all projects."""
    projects = project_manager.list_projects()
    return {
        "success": True,
        "data": projects
    }


@router.post("/projects")
async def create_project(request: CreateProjectRequest) -> Dict[str, Any]:
    """Create a new project."""
    if not request.name or not request.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required")
    
    project = project_manager.create_project(
        name=request.name.strip(),
        description=request.description or ""
    )
    
    return {
        "success": True,
        "data": project,
        "message": f"Project '{request.name}' created successfully"
    }


@router.get("/projects/{project_id}")
async def get_project(project_id: str) -> Dict[str, Any]:
    """Get project details."""
    project = project_manager.get_project(project_id)
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    return {
        "success": True,
        "data": project
    }


@router.put("/projects/{project_id}")
async def update_project(project_id: str, request: UpdateProjectRequest) -> Dict[str, Any]:
    """Update project details."""
    updates = {}
    if request.name is not None:
        updates["name"] = request.name
    if request.description is not None:
        updates["description"] = request.description
    if request.settings is not None:
        updates["settings"] = request.settings
    
    project = project_manager.update_project(project_id, updates)
    
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    return {
        "success": True,
        "data": project,
        "message": "Project updated successfully"
    }


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str) -> Dict[str, Any]:
    """Delete a project."""
    success = project_manager.delete_project(project_id)
    
    if not success:
        raise HTTPException(status_code=404, detail="Project not found")
    
    return {
        "success": True,
        "message": "Project deleted successfully"
    }


# === File Endpoints ===

@router.get("/projects/{project_id}/world-bible")
async def get_world_bible(project_id: str) -> Dict[str, Any]:
    """Get the world bible for a project."""
    data = project_manager.get_world_bible(project_id)
    
    if data is None:
        raise HTTPException(status_code=404, detail="World bible not found")
    
    return {
        "success": True,
        "data": data
    }


@router.put("/projects/{project_id}/world-bible")
async def save_world_bible(project_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Save the world bible for a project."""
    success = project_manager.save_world_bible(project_id, data)
    
    if not success:
        raise HTTPException(status_code=500, detail="Failed to save world bible")
    
    return {
        "success": True,
        "message": "World bible saved successfully"
    }


@router.get("/projects/{project_id}/script")
async def get_script(project_id: str) -> Dict[str, Any]:
    """Get the script for a project."""
    data = project_manager.get_script(project_id)
    
    if data is None:
        raise HTTPException(status_code=404, detail="Script not found")
    
    return {
        "success": True,
        "data": data
    }


@router.put("/projects/{project_id}/script")
async def save_script(project_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Save the script for a project."""
    success = project_manager.save_script(project_id, data)
    
    if not success:
        raise HTTPException(status_code=500, detail="Failed to save script")
    
    return {
        "success": True,
        "message": "Script saved successfully"
    }

