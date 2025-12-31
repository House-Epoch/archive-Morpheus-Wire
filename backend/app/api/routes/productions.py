"""Project management routes."""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from typing import Optional
from datetime import datetime

from ...models.entities import Project
from ...services.database_service import DatabaseService
from ...services.script_parser import ScriptParser

router = APIRouter(prefix="/productions", tags=["projects"])

# Initialize services
db_service = DatabaseService()
script_parser = ScriptParser()


@router.post("/", response_model=Project)
async def create_project(
    name: str = Form(...),
    description: Optional[str] = Form(None),
    script_content: Optional[str] = Form(None),
    script: Optional[UploadFile] = File(None)
):
    """Create a new project. System manages storage automatically."""
    # If script file uploaded, read its content
    if script and not script_content:
        content = await script.read()
        script_content = content.decode('utf-8')

    # Create project in database
    project = await db_service.create_project(
        name=name,
        description=description,
        script_content=script_content
    )

    return project


@router.get("/", response_model=list[Project])
async def list_projects():
    """List all projects."""
    return await db_service.list_projects()


@router.get("/{project_id}", response_model=Project)
async def get_project(project_id: str):
    """Get a specific project."""
    project = await db_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=Project)
async def update_project(
    project_id: str,
    name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    script_content: Optional[str] = Form(None)
):
    """Update a project."""
    project = await db_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    updates = {}
    if name:
        updates["name"] = name
    if description:
        updates["description"] = description
    if script_content:
        updates["script_content"] = script_content

    if updates:
        project = await db_service.update_project(project_id, **updates)

    return project


@router.post("/{project_id}/script")
async def upload_script(
    project_id: str,
    script: Optional[UploadFile] = File(None),
    script_content: Optional[str] = Form(None)
):
    """Upload or update script for a project."""
    project = await db_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # If script file uploaded, read its content
    if script:
        content = await script.read()
        script_content = content.decode('utf-8')

    if not script_content:
        raise HTTPException(status_code=400, detail="No script content provided")

    await db_service.update_project(project_id, script_content=script_content)

    return {"message": "Script updated", "project_id": project_id}


@router.get("/{project_id}/parse-script")
async def parse_script(project_id: str):
    """Parse the project's script and extract entities."""
    project = await db_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if not project.script_content:
        raise HTTPException(status_code=400, detail="No script content")

    result = script_parser.parse_script(project.script_content, project_id)
    return result

