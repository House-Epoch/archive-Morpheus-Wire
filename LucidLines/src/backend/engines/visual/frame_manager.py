"""
Lucid Lines AI - Frame Manager
Manages storyboard frames and their organization.
"""

import logging
from typing import Dict, List, Any, Optional
from pathlib import Path
import json
import uuid

logger = logging.getLogger(__name__)


class FrameManager:
    """
    Manages storyboard frames for a project.
    Handles frame CRUD, ordering, and persistence.
    """
    
    def __init__(self, project_dir: Path):
        self.project_dir = project_dir
        self.frames_dir = project_dir / "frames"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        
        self.frames: Dict[str, Dict[str, Any]] = {}
        self._load_frames()
    
    def _load_frames(self) -> None:
        """Load frames from disk."""
        frames_file = self.project_dir / "storyboard.json"
        if frames_file.exists():
            try:
                with open(frames_file, 'r') as f:
                    data = json.load(f)
                self.frames = {f["id"]: f for f in data.get("frames", [])}
                logger.info(f"Loaded {len(self.frames)} frames")
            except Exception as e:
                logger.error(f"Failed to load frames: {e}")
    
    def _save_frames(self) -> None:
        """Save frames to disk."""
        frames_file = self.project_dir / "storyboard.json"
        try:
            frames_list = sorted(
                self.frames.values(),
                key=lambda f: (f.get("scene_id", ""), f.get("frame_number", 0))
            )
            with open(frames_file, 'w') as f:
                json.dump({"frames": frames_list}, f, indent=2)
            logger.info(f"Saved {len(self.frames)} frames")
        except Exception as e:
            logger.error(f"Failed to save frames: {e}")
    
    def add_frame(self, frame_data: Dict[str, Any]) -> Dict[str, Any]:
        """Add a new frame."""
        if "id" not in frame_data:
            frame_data["id"] = str(uuid.uuid4())[:8]
        
        self.frames[frame_data["id"]] = frame_data
        self._save_frames()
        return frame_data
    
    def add_frames(self, frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Add multiple frames."""
        added = []
        for frame in frames:
            added.append(self.add_frame(frame))
        return added
    
    def get_frame(self, frame_id: str) -> Optional[Dict[str, Any]]:
        """Get a frame by ID."""
        return self.frames.get(frame_id)
    
    def update_frame(
        self,
        frame_id: str,
        updates: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Update a frame."""
        if frame_id not in self.frames:
            return None
        
        self.frames[frame_id].update(updates)
        self._save_frames()
        return self.frames[frame_id]
    
    def delete_frame(self, frame_id: str) -> bool:
        """Delete a frame."""
        if frame_id in self.frames:
            del self.frames[frame_id]
            self._save_frames()
            return True
        return False
    
    def get_frames_by_scene(self, scene_id: str) -> List[Dict[str, Any]]:
        """Get all frames for a scene."""
        frames = [f for f in self.frames.values() if f.get("scene_id") == scene_id]
        return sorted(frames, key=lambda f: f.get("frame_number", 0))
    
    def get_all_frames(self) -> List[Dict[str, Any]]:
        """Get all frames ordered by scene and frame number."""
        return sorted(
            self.frames.values(),
            key=lambda f: (f.get("scene_id", ""), f.get("frame_number", 0))
        )
    
    def reorder_frames(self, scene_id: str, frame_ids: List[str]) -> None:
        """Reorder frames within a scene."""
        for i, frame_id in enumerate(frame_ids):
            if frame_id in self.frames:
                self.frames[frame_id]["frame_number"] = i + 1
        self._save_frames()
    
    def set_frame_image(
        self,
        frame_id: str,
        image_url: str,
        image_path: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Set the generated image for a frame."""
        if frame_id not in self.frames:
            return None
        
        self.frames[frame_id]["image_url"] = image_url
        if image_path:
            self.frames[frame_id]["image_path"] = image_path
        self.frames[frame_id]["has_image"] = True
        
        self._save_frames()
        return self.frames[frame_id]
    
    def get_frames_without_images(self) -> List[Dict[str, Any]]:
        """Get frames that don't have generated images."""
        return [
            f for f in self.frames.values()
            if not f.get("has_image", False)
        ]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get storyboard statistics."""
        all_frames = list(self.frames.values())
        scenes = set(f.get("scene_id") for f in all_frames)
        with_images = sum(1 for f in all_frames if f.get("has_image", False))
        
        return {
            "total_frames": len(all_frames),
            "total_scenes": len(scenes),
            "frames_with_images": with_images,
            "frames_without_images": len(all_frames) - with_images,
            "completion_percentage": (with_images / len(all_frames) * 100) if all_frames else 0,
        }

