"""
Lucid Lines AI - Storyboard API Routes
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, Any, Optional, List
from pathlib import Path

from ...config import PROJECTS_DIR
from ...engines.visual import StoryboardService
from ...handlers.llm_handler import LLMHandler
from ...handlers.image_handler import ImageHandler
from ...services.project_manager import ProjectManager

router = APIRouter(prefix="/storyboard", tags=["storyboard"])


# Request models
class GenerateFramesRequest(BaseModel):
    scene_id: str
    scene_content: str
    style_guide: str = ""


class GenerateImageRequest(BaseModel):
    frame_id: str


# Helper function
def get_storyboard_service(project_id: str) -> StoryboardService:
    """Get storyboard service for a project."""
    project_dir = PROJECTS_DIR / project_id
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    
    llm_handler = LLMHandler()
    image_handler = ImageHandler()
    
    return StoryboardService(project_dir, llm_handler, image_handler)


# Routes
@router.get("/{project_id}")
async def get_storyboard(project_id: str, scene_id: Optional[str] = None):
    """Get storyboard data for a project."""
    service = get_storyboard_service(project_id)
    data = service.get_storyboard(scene_id)
    return {"success": True, "data": data}


@router.get("/{project_id}/stats")
async def get_storyboard_stats(project_id: str):
    """Get storyboard statistics."""
    service = get_storyboard_service(project_id)
    stats = service.frame_manager.get_stats()
    return {"success": True, "data": stats}


@router.post("/{project_id}/generate-frames")
async def generate_frames(project_id: str, request: GenerateFramesRequest):
    """Generate storyboard frames for a scene."""
    service = get_storyboard_service(project_id)
    project_manager = ProjectManager()
    
    try:
        # Get characters for consistency
        world_bible = project_manager.get_world_bible(project_id)
        characters = world_bible.get("characters", [])
        
        frames = await service.generate_storyboard_for_scene(
            scene_id=request.scene_id,
            scene_content=request.scene_content,
            characters=characters,
            style_guide=request.style_guide
        )
        
        return {"success": True, "data": {"frames": frames}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/generate-image")
async def generate_frame_image(project_id: str, request: GenerateImageRequest):
    """Generate an image for a specific frame."""
    service = get_storyboard_service(project_id)
    project_manager = ProjectManager()
    
    try:
        world_bible = project_manager.get_world_bible(project_id)
        characters = world_bible.get("characters", [])
        
        result = await service.generate_frame_image(
            frame_id=request.frame_id,
            characters=characters
        )
        
        if result:
            return {"success": True, "data": result}
        else:
            raise HTTPException(status_code=500, detail="Image generation failed")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/generate-all-images")
async def generate_all_images(project_id: str, scene_id: Optional[str] = None):
    """Generate images for all frames (or frames in a scene)."""
    service = get_storyboard_service(project_id)
    project_manager = ProjectManager()
    
    try:
        world_bible = project_manager.get_world_bible(project_id)
        characters = world_bible.get("characters", [])
        
        results = await service.generate_all_images(
            scene_id=scene_id,
            characters=characters
        )
        
        return {"success": True, "data": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/frames/{frame_id}")
async def get_frame(project_id: str, frame_id: str):
    """Get a specific frame."""
    service = get_storyboard_service(project_id)
    frame = service.frame_manager.get_frame(frame_id)
    
    if not frame:
        raise HTTPException(status_code=404, detail="Frame not found")
    
    return {"success": True, "data": frame}


@router.delete("/{project_id}/frames/{frame_id}")
async def delete_frame(project_id: str, frame_id: str):
    """Delete a frame."""
    service = get_storyboard_service(project_id)
    
    if service.frame_manager.delete_frame(frame_id):
        return {"success": True, "message": "Frame deleted"}
    else:
        raise HTTPException(status_code=404, detail="Frame not found")

