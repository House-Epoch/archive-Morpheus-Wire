"""
Lucid Lines AI - Storyboard Service
Coordinates visual script generation and image creation.
"""

import logging
from typing import Dict, List, Any, Optional
from pathlib import Path

from .visual_script_generator import VisualScriptGenerator
from .frame_manager import FrameManager
from ...handlers.llm_handler import LLMHandler
from ...handlers.image_handler import ImageHandler

logger = logging.getLogger(__name__)


class StoryboardService:
    """
    High-level service for storyboard creation.
    Coordinates visual script generation and image creation.
    """
    
    def __init__(
        self,
        project_dir: Path,
        llm_handler: LLMHandler,
        image_handler: Optional[ImageHandler] = None
    ):
        self.project_dir = project_dir
        self.llm = llm_handler
        self.image_handler = image_handler
        
        self.visual_generator = VisualScriptGenerator(llm_handler)
        self.frame_manager = FrameManager(project_dir)
    
    async def generate_storyboard_for_scene(
        self,
        scene_id: str,
        scene_content: str,
        characters: List[Dict[str, Any]] = None,
        style_guide: str = ""
    ) -> List[Dict[str, Any]]:
        """
        Generate a complete storyboard for a scene.
        
        Args:
            scene_id: Scene identifier
            scene_content: Screenplay scene text
            characters: Character data
            style_guide: Visual style guidance
            
        Returns:
            List of generated frames
        """
        logger.info(f"Generating storyboard for scene {scene_id}")
        
        # Generate visual breakdown
        frames = await self.visual_generator.generate_visual_breakdown(
            scene_content=scene_content,
            scene_id=scene_id,
            characters=characters,
            style_guide=style_guide
        )
        
        # Generate image prompts for each frame
        for frame in frames:
            prompt = await self.visual_generator.generate_image_prompt(
                frame=frame,
                characters=characters,
                style=style_guide or "cinematic"
            )
            frame["image_prompt"] = prompt
        
        # Save frames
        saved_frames = self.frame_manager.add_frames(frames)
        
        logger.info(f"Generated {len(saved_frames)} frames for scene {scene_id}")
        return saved_frames
    
    async def generate_frame_image(
        self,
        frame_id: str,
        characters: List[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Generate an image for a specific frame.
        
        Args:
            frame_id: Frame identifier
            characters: Character data for consistency
            
        Returns:
            Updated frame with image URL
        """
        if not self.image_handler:
            logger.warning("No image handler configured")
            return None
        
        frame = self.frame_manager.get_frame(frame_id)
        if not frame:
            return None
        
        # Get or generate image prompt
        prompt = frame.get("image_prompt")
        if not prompt:
            prompt = await self.visual_generator.generate_image_prompt(
                frame=frame,
                characters=characters
            )
            self.frame_manager.update_frame(frame_id, {"image_prompt": prompt})
        
        # Generate image
        try:
            result = await self.image_handler.generate_image(
                prompt=prompt,
                style="cinematic",
                aspect_ratio="16:9"
            )
            
            if result and result.get("url"):
                updated = self.frame_manager.set_frame_image(
                    frame_id=frame_id,
                    image_url=result["url"],
                    image_path=result.get("path")
                )
                return updated
        except Exception as e:
            logger.error(f"Failed to generate image for frame {frame_id}: {e}")
        
        return None
    
    async def generate_all_images(
        self,
        scene_id: Optional[str] = None,
        characters: List[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Generate images for all frames (or frames in a scene).
        
        Args:
            scene_id: Optional scene to limit generation
            characters: Character data
            
        Returns:
            Generation results summary
        """
        if scene_id:
            frames = self.frame_manager.get_frames_by_scene(scene_id)
        else:
            frames = self.frame_manager.get_frames_without_images()
        
        results = {
            "total": len(frames),
            "success": 0,
            "failed": 0,
            "frames": []
        }
        
        for frame in frames:
            result = await self.generate_frame_image(
                frame_id=frame["id"],
                characters=characters
            )
            
            if result:
                results["success"] += 1
                results["frames"].append(result)
            else:
                results["failed"] += 1
        
        return results
    
    def get_storyboard(self, scene_id: Optional[str] = None) -> Dict[str, Any]:
        """Get storyboard data."""
        if scene_id:
            frames = self.frame_manager.get_frames_by_scene(scene_id)
        else:
            frames = self.frame_manager.get_all_frames()
        
        return {
            "frames": frames,
            "stats": self.frame_manager.get_stats(),
        }

