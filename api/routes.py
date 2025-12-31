"""
CineProAgent - API Routes
All endpoint definitions for the CineProAgent API.
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from typing import Optional

from cinepro.models import (
    GenerateRequest,
    StageRequest,
    EstimateRequest,
    GenerateResponse,
    StageResponse,
    GeneratorType
)
from cinepro.engine import CineProEngine
from cinepro.db import SupabaseClient

from .deps import get_engine, get_db, get_current_user_id

router = APIRouter()


@router.post("/generate", response_model=GenerateResponse)
async def generate(
    request: GenerateRequest,
    engine: CineProEngine = Depends(get_engine),
    user_id: str = Depends(get_current_user_id)
):
    """
    Run the full generation pipeline.
    
    - Stages input (if text)
    - Runs selected generators in parallel
    - Returns all outputs with cost breakdown
    """
    try:
        result = await engine.generate(request, user_id)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/stage", response_model=StageResponse)
async def stage(
    request: StageRequest,
    engine: CineProEngine = Depends(get_engine),
    user_id: str = Depends(get_current_user_id)
):
    """
    Run staging only to preview scene breakdown.
    
    Returns the staged scene graph and cost estimates for generators.
    """
    try:
        result = await engine.stage_only(request.content, user_id)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/estimate")
async def estimate(
    request: EstimateRequest,
    engine: CineProEngine = Depends(get_engine)
):
    """
    Get cost estimate without running anything.
    """
    try:
        if isinstance(request.content, dict):
            import json
            content_str = json.dumps(request.content)
        else:
            content_str = request.content
        
        estimates = engine.estimate_full_pipeline(
            content_str,
            [g.value for g in request.generators]
        )
        
        return {
            "estimated_costs": estimates,
            "estimated_tokens": {
                "input": int(estimates.get("total", 0) / 0.0000005),  # Rough estimate
                "output": int(estimates.get("total", 0) / 0.0000005 * 1.5)
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/session/{session_id}")
async def get_session(
    session_id: str,
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """
    Get session status and results.
    """
    try:
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        
        # Get outputs
        outputs = await db.get_session_outputs(session_id)
        
        return {
            "session_id": session_id,
            "status": session.get("status"),
            "staged": session.get("staged_json"),
            "outputs": {
                o["generator_type"]: {
                    "content_json": o["content_json"],
                    "content_markdown": o.get("content_markdown", "")
                } for o in outputs
            },
            "costs": {
                "total_input_tokens": session.get("total_input_tokens", 0),
                "total_output_tokens": session.get("total_output_tokens", 0),
                "total_cost": float(session.get("total_cost", 0) or 0)
            },
            "created_at": session.get("created_at"),
            "completed_at": session.get("completed_at"),
            "error": session.get("error_message")
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/costs")
async def get_costs(
    period: str = Query(default="month", regex="^(day|week|month|all)$"),
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """
    Get cost summary for the authenticated user.
    """
    try:
        from cinepro.cost_tracker import CostTracker
        tracker = CostTracker(db)
        summary = await tracker.get_user_costs(user_id, period)
        
        return {
            "period": period,
            "summary": summary
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history")
async def get_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """
    Get past generation sessions.
    """
    try:
        sessions = await db.get_user_sessions(user_id, limit, offset)
        
        return {
            "sessions": [
                {
                    "id": s["id"],
                    "created_at": s["created_at"],
                    "input_type": s["input_type"],
                    "input_preview": s["input_content"][:100] + "..." if len(s.get("input_content", "")) > 100 else s.get("input_content", ""),
                    "generators_run": s.get("generators_requested", []),
                    "status": s["status"],
                    "total_cost": float(s.get("total_cost", 0) or 0)
                }
                for s in sessions
            ],
            "pagination": {
                "limit": limit,
                "offset": offset
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== Project Routes ====================

from pydantic import BaseModel

class CreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    settings: dict = {}

class UpdateProjectRequest(BaseModel):
    name: str = None
    description: str = None
    settings: dict = None
    status: str = None


@router.post("/projects")
async def create_project(
    request: CreateProjectRequest,
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """Create a new CinePro project."""
    try:
        project = await db.create_project(
            user_id=user_id,
            name=request.name,
            description=request.description,
            settings=request.settings
        )
        return {"project": project}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects")
async def list_projects(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """List all projects for the current user."""
    try:
        projects = await db.get_user_projects(user_id, limit, offset)
        # Filter out deleted projects
        active_projects = [p for p in projects if p.get("status") != "deleted"]
        return {
            "projects": active_projects,
            "pagination": {"limit": limit, "offset": offset}
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects/{project_id}")
async def get_project(
    project_id: str,
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """Get a specific project."""
    try:
        project = await db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        if project.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied")
        return {"project": project}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: str,
    request: UpdateProjectRequest,
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """Update a project."""
    try:
        # Verify ownership
        project = await db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        if project.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied")

        # Build updates dict
        updates = {}
        if request.name is not None:
            updates["name"] = request.name
        if request.description is not None:
            updates["description"] = request.description
        if request.settings is not None:
            updates["settings"] = request.settings
        if request.status is not None:
            updates["status"] = request.status

        if updates:
            project = await db.update_project(project_id, updates)

        return {"project": project}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects/{project_id}/sessions")
async def get_project_sessions(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: SupabaseClient = Depends(get_db),
    user_id: str = Depends(get_current_user_id)
):
    """Get all sessions for a project."""
    try:
        # Verify ownership
        project = await db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        if project.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied")

        sessions = await db.get_project_sessions(project_id, limit, offset)
        return {
            "sessions": [
                {
                    "id": s["id"],
                    "created_at": s["created_at"],
                    "input_type": s["input_type"],
                    "input_preview": s["input_content"][:100] + "..." if len(s.get("input_content", "")) > 100 else s.get("input_content", ""),
                    "generators_run": s.get("generators_requested", []),
                    "status": s["status"],
                    "total_cost": float(s.get("total_cost", 0) or 0)
                }
                for s in sessions
            ],
            "pagination": {"limit": limit, "offset": offset}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
