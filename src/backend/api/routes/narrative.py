"""
Lucid Lines AI - Narrative API Routes
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, Any, Optional, List
from pathlib import Path

from ...config import PROJECTS_DIR
from ...engines.narrative import NarrativeEngine
from ...handlers.llm_handler import LLMHandler

router = APIRouter(prefix="/narrative", tags=["narrative"])


# Request/Response models
class PlotPointRequest(BaseModel):
    title: str
    description: str
    point_type: str = "beat"
    temporal_marker: str = ""
    tension_level: float = 0.5
    characters: Optional[List[str]] = None
    locations: Optional[List[str]] = None
    arc_id: Optional[str] = None


class ArcRequest(BaseModel):
    name: str
    description: str
    arc_type: str = "subplot"
    primary_character: Optional[str] = None
    related_characters: Optional[List[str]] = None
    theme: Optional[str] = None


class GenerateStructureRequest(BaseModel):
    template: str = "three_act"


# Helper function
def get_narrative_engine(project_id: str) -> NarrativeEngine:
    """Get narrative engine for a project."""
    project_dir = PROJECTS_DIR / project_id
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    
    llm_handler = LLMHandler()
    return NarrativeEngine(project_dir, llm_handler=llm_handler)


# Routes
@router.get("/{project_id}")
async def get_narrative(project_id: str):
    """Get the narrative structure for a project."""
    engine = get_narrative_engine(project_id)
    return {"success": True, "data": engine.to_dict()}


@router.post("/{project_id}/plot-points")
async def create_plot_point(project_id: str, request: PlotPointRequest):
    """Create a new plot point."""
    engine = get_narrative_engine(project_id)
    
    try:
        point = engine.create_plot_point(
            title=request.title,
            description=request.description,
            point_type=request.point_type,
            temporal_marker=request.temporal_marker,
            tension_level=request.tension_level,
            characters=request.characters,
            locations=request.locations,
            arc_id=request.arc_id,
        )
        return {"success": True, "data": {
            "id": point.id,
            "title": point.title,
            "type": point.type.value,
        }}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/arcs")
async def create_arc(project_id: str, request: ArcRequest):
    """Create a new story arc."""
    engine = get_narrative_engine(project_id)
    
    try:
        arc = engine.create_arc(
            name=request.name,
            description=request.description,
            arc_type=request.arc_type,
            primary_character=request.primary_character,
            related_characters=request.related_characters,
            theme=request.theme,
        )
        return {"success": True, "data": {
            "id": arc.id,
            "name": arc.name,
            "arc_type": arc.arc_type.value,
        }}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/generate")
async def generate_narrative_structure(
    project_id: str,
    request: GenerateStructureRequest
):
    """Generate narrative structure from world bible."""
    from ...services.project_manager import ProjectManager
    
    engine = get_narrative_engine(project_id)
    project_manager = ProjectManager()
    
    try:
        world_bible = project_manager.get_world_bible(project_id)
        result = await engine.generate_narrative_structure(
            world_bible=world_bible,
            template=request.template
        )
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/tension-curve")
async def get_tension_curve(project_id: str):
    """Get the tension curve data."""
    engine = get_narrative_engine(project_id)
    curve_data = engine.tension_curve.get_curve_data()
    analysis = engine.tension_curve.analyze_pacing()
    
    return {
        "success": True,
        "data": {
            "curve": curve_data,
            "analysis": analysis,
        }
    }

