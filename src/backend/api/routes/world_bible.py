"""
Lucid Lines AI - World Bible API Routes
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Dict, Any, Optional, List

from ...services.world_bible_service import WorldBibleService
from ...services.project_manager import ProjectManager
from ...handlers.llm_handler import LLMHandler

router = APIRouter(prefix="/world-bible", tags=["world-bible"])


# Request/Response models
class GenerateFromPitchRequest(BaseModel):
    pitch: str


class GenerateFromScriptRequest(BaseModel):
    script: str


class CharacterRequest(BaseModel):
    name: str
    type: str = "supporting"
    role: Optional[str] = None
    description: Optional[str] = None
    personality_traits: Optional[List[str]] = None
    goals: Optional[List[str]] = None
    conflicts: Optional[List[str]] = None


class LocationRequest(BaseModel):
    name: str
    type: str = "minor"
    description: Optional[str] = None
    atmosphere: Optional[str] = None


class FactionRequest(BaseModel):
    name: str
    description: Optional[str] = None
    goals: Optional[List[str]] = None


class PropRequest(BaseModel):
    name: str
    type: str = "minor"
    description: Optional[str] = None
    significance: Optional[str] = None


# Dependency injection
def get_world_bible_service() -> WorldBibleService:
    """Get world bible service instance."""
    llm_handler = LLMHandler()
    project_manager = ProjectManager()
    return WorldBibleService(llm_handler, project_manager)


# Routes
@router.get("/{project_id}")
async def get_world_bible(project_id: str):
    """Get the world bible for a project."""
    service = get_world_bible_service()
    world_bible = service.get_world_bible(project_id)
    return {"success": True, "data": world_bible}


@router.post("/{project_id}/generate/pitch")
async def generate_from_pitch(
    project_id: str,
    request: GenerateFromPitchRequest
):
    """Generate world bible from a story pitch."""
    service = get_world_bible_service()
    
    try:
        world_bible = await service.generate_from_pitch(
            project_id, request.pitch
        )
        return {"success": True, "data": world_bible}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/generate/script")
async def generate_from_script(
    project_id: str,
    request: GenerateFromScriptRequest
):
    """Generate world bible from an existing script."""
    service = get_world_bible_service()
    
    try:
        world_bible = await service.generate_from_script(
            project_id, request.script
        )
        return {"success": True, "data": world_bible}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/characters")
async def add_character(
    project_id: str,
    request: CharacterRequest
):
    """Add a character to the world bible."""
    service = get_world_bible_service()
    
    try:
        character = await service.add_character(
            project_id, request.model_dump()
        )
        return {"success": True, "data": character}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/locations")
async def add_location(
    project_id: str,
    request: LocationRequest
):
    """Add a location to the world bible."""
    service = get_world_bible_service()
    
    try:
        location = await service.add_location(
            project_id, request.model_dump()
        )
        return {"success": True, "data": location}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/characters")
async def get_characters(project_id: str):
    """Get all characters for a project."""
    service = get_world_bible_service()
    world_bible = service.get_world_bible(project_id)
    return {"success": True, "data": world_bible.get("characters", [])}


@router.get("/{project_id}/locations")
async def get_locations(project_id: str):
    """Get all locations for a project."""
    service = get_world_bible_service()
    world_bible = service.get_world_bible(project_id)
    return {"success": True, "data": world_bible.get("locations", [])}


@router.get("/{project_id}/factions")
async def get_factions(project_id: str):
    """Get all factions for a project."""
    service = get_world_bible_service()
    world_bible = service.get_world_bible(project_id)
    return {"success": True, "data": world_bible.get("factions", [])}


@router.get("/{project_id}/props")
async def get_props(project_id: str):
    """Get all props for a project."""
    service = get_world_bible_service()
    world_bible = service.get_world_bible(project_id)
    return {"success": True, "data": world_bible.get("props", [])}

