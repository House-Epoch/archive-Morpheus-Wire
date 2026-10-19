"""
Storyboard v2 Integration Layer.

Connects the new storyboard v2 system with existing components:
- DAL integration
- Image generation with composition
- CinePro engine adapter
- Migration utilities
"""

import json
import logging
from datetime import datetime
from typing import Optional, List

from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.storyboard_dal import StoryboardDAL
from greenlight.core.storyboard_models import (
    FrameV2, Scene, CompositionSettings, ShotType, CameraAngle, 
    CameraMovement, FrameStatus, PromptVersion
)
from greenlight.core.image_gen import ImageRequest, ImageModel

logger = logging.getLogger(__name__)


class StoryboardIntegration:
    """
    Integration layer between storyboard v2 and existing systems.
    
    Provides:
    - Conversion between old and new frame formats
    - Composition-aware image generation
    - Migration utilities
    - Adapter for CinePro output
    """
    
    def __init__(self, dal: DAL):
        self.dal = dal
        self.sb_dal = StoryboardDAL(dal)
    
    # =========================================================================
    # CONVERSION: Old Format → New Format
    # =========================================================================
    
    @staticmethod
    def convert_staged_prompt_to_frame_v2(
        item: dict,
        item_path: str,
        scene_id: str,
        project_id: str,
        run_id: str,
        frame_number: int,
        scene_frame_number: int,
    ) -> FrameV2:
        """
        Convert a staged prompt item (from CinePro) to FrameV2.
        
        Args:
            item: The staged prompt item (frame/panel)
            item_path: JSONB path like "frames.0" or "pages.0.panels.1"
            scene_id: The scene UUID
            project_id: Project UUID
            run_id: Production run UUID
            frame_number: Global frame sequence number
            scene_frame_number: Frame number within scene
        """
        # Parse frame_id from item_path if not provided
        frame_id = item.get("frame_id", "")
        if not frame_id:
            # Generate from path
            parts = item_path.replace("pages", "P").replace("panels", "L").replace("scenes", "S").replace("frames", "F").replace(".", "")
            frame_id = parts
        
        # Extract composition from item or build defaults
        composition_data = item.get("composition", {})
        composition = CompositionSettings(
            shot_type=ShotType(composition_data.get("shot_type", "MS")),
            angle=CameraAngle(composition_data.get("camera_angle", "EL")),
            movement=CameraMovement(item.get("camera_movement", "static")),
        )
        
        # Build frame
        frame = FrameV2(
            frame_id=frame_id or f"F{frame_number:03d}",
            frame_number=frame_number,
            scene_frame_number=scene_frame_number,
            scene_id=scene_id,
            project_id=project_id,
            run_id=run_id,
            
            # Content
            caption=item.get("caption", item.get("beat", "")),
            action=item.get("action", ""),
            dialogue=item.get("dialogue", ""),
            emotional_beat=item.get("emotional_beat", ""),
            
            # Prompt
            image_prompt=item.get("image_prompt", item.get("prompt", "")),
            
            # Composition
            composition=composition,
            
            # Entities
            characters=item.get("characters", item.get("subjects", [])),
            location=item.get("location", ""),
            props=item.get("props", []),
            
            # Status
            status=FrameStatus.COMPLETE if item.get("image_url") else FrameStatus.PENDING,
            
            # Images
            final_image_storage_path=item.get("image_url", ""),
            generated_at=item.get("generated_at"),
            model_used=item.get("model_used", ""),
            
            # Video-specific
            duration_seconds=item.get("duration", 4.0) if isinstance(item.get("duration"), (int, float)) else 4.0,
            video_url=item.get("video_url"),
        )
        
        return frame
    
    @staticmethod
    def convert_frame_v2_to_staged_prompt(frame: FrameV2) -> dict:
        """Convert FrameV2 back to staged prompt format for compatibility."""
        return {
            "frame_id": frame.frame_id,
            "caption": frame.caption,
            "beat": frame.action,
            "dialogue": frame.dialogue,
            "image_prompt": frame.image_prompt,
            "prompt": frame.image_prompt,
            "composition": frame.composition.model_dump(),
            "characters": frame.characters,
            "location": frame.location,
            "props": frame.props,
            "camera": frame.composition.shot_type.value,
            "shot_type": frame.composition.shot_type.value,
            "image_url": frame.final_image_storage_path,
            "generated_at": frame.generated_at.isoformat() if frame.generated_at else None,
            "model_used": frame.model_used,
            "duration": frame.duration_seconds,
            "video_url": frame.video_url,
        }
    
    # =========================================================================
    # IMAGE GENERATION WITH COMPOSITION
    # =========================================================================
    
    def build_image_request_from_frame(
        self,
        frame: FrameV2,
        visual_style: str = "live_action",
        model: ImageModel = ImageModel.FLUX_2_PRO,
        reference_images: Optional[List] = None,
    ) -> ImageRequest:
        """
        Build an ImageRequest from a FrameV2 with composition settings.
        
        This creates an enhanced prompt that includes structured composition
        instructions derived from the frame's composition settings.
        """
        # Start with base prompt
        prompt_parts = [frame.image_prompt]
        
        # Add composition fragment
        comp_fragment = frame.composition.to_prompt_fragment()
        if comp_fragment:
            prompt_parts.append(comp_fragment)
        
        # Add style suffix
        if frame.style_suffix:
            prompt_parts.append(frame.style_suffix)
        
        # Determine aspect ratio from composition or frame format
        aspect_ratio = frame.composition.aspect_ratio
        
        # Build final request
        request = ImageRequest(
            prompt=". ".join(prompt_parts),
            model=model,
            aspect_ratio=aspect_ratio,
            reference_images=reference_images or [],
            style_suffix=frame.style_suffix,
            negative_prompt=frame.negative_prompt,
            prefix_type="generate",
            add_clean_suffix=True,
        )
        
        return request
    
    def extract_composition_from_prompt(self, prompt: str) -> CompositionSettings:
        """
        Attempt to extract composition settings from a text prompt.
        
        Used for backward compatibility with existing prompts that don't
        have structured composition data.
        """
        composition = CompositionSettings()
        
        # Detect shot type
        shot_patterns = {
            "ECU": ["extreme close up", "extreme close-up", "ecu"],
            "CU": ["close up", "close-up", "cu "],
            "MCU": ["medium close up", "medium close-up", "mcu"],
            "MS": ["medium shot", "ms "],
            "WS": ["wide shot", "ws ", "wide angle"],
            "EWS": ["extreme wide", "ews", "establishing shot"],
            "OTS": ["over the shoulder", "ots", "over-the-shoulder"],
        }
        
        prompt_lower = prompt.lower()
        for shot_type, patterns in shot_patterns.items():
            for pattern in patterns:
                if pattern in prompt_lower:
                    try:
                        composition.shot_type = ShotType(shot_type)
                        break
                    except ValueError:
                        pass
        
        # Detect angle
        angle_patterns = {
            "LA": ["low angle", "from below", "looking up"],
            "HA": ["high angle", "from above", "looking down", "overhead"],
            "DA": ["dutch angle", "tilted", "canted angle"],
            "BEL": ["bird's eye", "birdseye", "top down"],
        }
        
        for angle, patterns in angle_patterns.items():
            for pattern in patterns:
                if pattern in prompt_lower:
                    try:
                        composition.angle = CameraAngle(angle)
                        break
                    except ValueError:
                        pass
        
        return composition
    
    # =========================================================================
    # CINEPRO INTEGRATION
    # =========================================================================
    
    def import_cinepro_package(
        self,
        project_id: str,
        run_id: str,
        package: dict,
        format_type: str = "storyboard",
    ) -> dict:
        """
        Import a CinePro staged prompt package into storyboard v2 structure.
        
        Creates scenes and frames from the CinePro output.
        """
        created_scenes = []
        created_frames = []
        
        frame_counter = 1
        
        if format_type == "storyboard":
            # Single scene for storyboard format
            scene = self.sb_dal.create_scene(
                project_id=project_id,
                run_id=run_id,
                scene_number=1,
                title="Storyboard",
                summary="Generated storyboard",
            )
            created_scenes.append(scene)
            
            # Convert frames
            for i, frame_item in enumerate(package.get("frames", [])):
                frame_v2 = self.convert_staged_prompt_to_frame_v2(
                    item=frame_item,
                    item_path=f"frames.{i}",
                    scene_id=scene["id"],
                    project_id=project_id,
                    run_id=run_id,
                    frame_number=frame_counter,
                    scene_frame_number=i + 1,
                )
                
                # Save to database
                frame_dict = self._save_frame_v2(frame_v2)
                created_frames.append(frame_dict)
                frame_counter += 1
        
        elif format_type in ("comic", "video"):
            # Multi-scene formats
            scenes_key = "pages" if format_type == "comic" else "scenes"
            
            for scene_idx, scene_item in enumerate(package.get(scenes_key, [])):
                # Create scene
                scene = self.sb_dal.create_scene(
                    project_id=project_id,
                    run_id=run_id,
                    scene_number=scene_idx + 1,
                    title=scene_item.get("title", f"Scene {scene_idx + 1}"),
                    summary=scene_item.get("summary", ""),
                    location=scene_item.get("location", ""),
                    time_of_day=scene_item.get("time_of_day", "day"),
                )
                created_scenes.append(scene)
                
                # Convert frames/panels
                frames_key = "panels" if format_type == "comic" else "frames"
                for frame_idx, frame_item in enumerate(scene_item.get(frames_key, [])):
                    frame_v2 = self.convert_staged_prompt_to_frame_v2(
                        item=frame_item,
                        item_path=f"{scenes_key}.{scene_idx}.{frames_key}.{frame_idx}",
                        scene_id=scene["id"],
                        project_id=project_id,
                        run_id=run_id,
                        frame_number=frame_counter,
                        scene_frame_number=frame_idx + 1,
                    )
                    
                    frame_dict = self._save_frame_v2(frame_v2)
                    created_frames.append(frame_dict)
                    frame_counter += 1
        
        return {
            "scenes_created": len(created_scenes),
            "frames_created": len(created_frames),
            "scenes": created_scenes,
        }
    
    def _save_frame_v2(self, frame: FrameV2) -> dict:
        """Save a FrameV2 to the database."""
        import json
        
        data = {
            "frame_id": frame.frame_id,
            "project_id": frame.project_id,
            "run_id": frame.run_id,
            "scene_id": frame.scene_id,
            "frame_number": frame.frame_number,
            "scene_frame_number": frame.scene_frame_number,
            "caption": frame.caption,
            "action": frame.action,
            "dialogue": frame.dialogue,
            "image_prompt": frame.image_prompt,
            "composition": json.dumps(frame.composition.model_dump()),
            "characters": json.dumps(frame.characters),
            "location": frame.location,
            "props": json.dumps(frame.props),
            "status": frame.status.value,
            "duration_seconds": frame.duration_seconds,
            "timeline_start": frame.timeline_start,
            "timeline_end": frame.timeline_end,
            "current_version": frame.current_version,
        }
        
        result = self.dal.client.table("storyboard_frames_v2").insert(data).execute()
        return result.data[0] if result.data else {}
    
    def export_to_cinepro_package(
        self,
        project_id: str,
        run_id: str,
        format_type: str = "storyboard",
    ) -> dict:
        """
        Export storyboard v2 structure back to CinePro package format.
        
        For compatibility with existing consumers.
        """
        # Get scenes
        scenes = self.sb_dal.get_scenes_for_run(project_id, run_id)
        
        package = {
            "project_id": project_id,
            "run_id": run_id,
            "format": format_type,
            "contract_version": "2.0",
        }
        
        if format_type == "storyboard":
            frames = []
            for scene in sorted(scenes, key=lambda s: s.get("scene_number", 0)):
                scene_frames = self.sb_dal.get_frames_for_scene(scene["id"])
                for frame_data in sorted(scene_frames, key=lambda f: f.get("scene_frame_number", 0)):
                    # Convert to FrameV2 then to staged prompt
                    frame_v2 = self._dict_to_frame_v2(frame_data)
                    frames.append(self.convert_frame_v2_to_staged_prompt(frame_v2))
            
            package["frames"] = frames
            package["total_frames"] = len(frames)
        
        elif format_type == "comic":
            pages = []
            for scene in sorted(scenes, key=lambda s: s.get("scene_number", 0)):
                scene_frames = self.sb_dal.get_frames_for_scene(scene["id"])
                panels = []
                for frame_data in sorted(scene_frames, key=lambda f: f.get("scene_frame_number", 0)):
                    frame_v2 = self._dict_to_frame_v2(frame_data)
                    panels.append(self.convert_frame_v2_to_staged_prompt(frame_v2))
                
                pages.append({
                    "page_number": scene.get("scene_number", 1),
                    "panels": panels,
                })
            
            package["pages"] = pages
        
        elif format_type == "video":
            video_scenes = []
            for scene in sorted(scenes, key=lambda s: s.get("scene_number", 0)):
                scene_frames = self.sb_dal.get_frames_for_scene(scene["id"])
                frames = []
                for frame_data in sorted(scene_frames, key=lambda f: f.get("scene_frame_number", 0)):
                    frame_v2 = self._dict_to_frame_v2(frame_data)
                    frames.append(self.convert_frame_v2_to_staged_prompt(frame_v2))
                
                video_scenes.append({
                    "scene_number": scene.get("scene_number", 1),
                    "title": scene.get("title", ""),
                    "frames": frames,
                })
            
            package["scenes"] = video_scenes
        
        return package
    
    def _dict_to_frame_v2(self, data: dict) -> FrameV2:
        """Convert database dict to FrameV2 object."""
        import json
        
        composition_data = data.get("composition", "{}")
        if isinstance(composition_data, str):
            composition_data = json.loads(composition_data)
        
        return FrameV2(
            frame_id=data.get("frame_id", ""),
            frame_number=data.get("frame_number", 0),
            scene_frame_number=data.get("scene_frame_number", 0),
            scene_id=data.get("scene_id", ""),
            project_id=data.get("project_id", ""),
            run_id=data.get("run_id", ""),
            caption=data.get("caption", ""),
            action=data.get("action", ""),
            dialogue=data.get("dialogue", ""),
            image_prompt=data.get("image_prompt", ""),
            composition=CompositionSettings(**composition_data) if composition_data else CompositionSettings(),
            characters=json.loads(data.get("characters", "[]")),
            location=data.get("location", ""),
            props=json.loads(data.get("props", "[]")),
            status=FrameStatus(data.get("status", "pending")),
            final_image_storage_path=data.get("final_image_storage_path"),
            generated_at=datetime.fromisoformat(data.get("generated_at")) if data.get("generated_at") else None,
            model_used=data.get("model_used", ""),
            duration_seconds=data.get("duration_seconds", 4.0),
            timeline_start=data.get("timeline_start", 0.0),
            timeline_end=data.get("timeline_end", 4.0),
            current_version=data.get("current_version", 1),
        )
    
    # =========================================================================
    # MIGRATION UTILITIES
    # =========================================================================
    
    def migrate_staged_prompts_to_v2(
        self,
        project_id: str,
        run_id: str,
    ) -> dict:
        """
        Migrate existing staged prompts to storyboard v2 structure.
        
        This is a one-time migration for existing data.
        """
        # Get existing staged prompts
        row = self.dal.get_staged_prompts(run_id)
        if not row:
            return {"success": False, "error": "No staged prompts found"}
        
        package = row.get("package", {})
        format_type = row.get("format", "storyboard")
        
        # Import into v2
        result = self.import_cinepro_package(project_id, run_id, package, format_type)
        
        return {
            "success": True,
            "migrated": result,
        }
    
    def check_migration_status(self, project_id: str, run_id: str) -> dict:
        """Check if a run has been migrated to v2."""
        # Check for v2 frames
        v2_frames = self.sb_dal.get_frames_for_run(project_id, run_id)
        
        # Check for legacy staged prompts
        legacy = self.dal.get_staged_prompts(run_id)
        
        return {
            "has_v2_data": len(v2_frames) > 0,
            "v2_frame_count": len(v2_frames),
            "has_legacy_data": legacy is not None,
            "needs_migration": legacy is not None and len(v2_frames) == 0,
        }


# =========================================================================
# ASYNC VERSION
# =========================================================================

class AsyncStoryboardIntegration:
    """Async version of StoryboardIntegration."""
    
    def __init__(self, async_dal: AsyncDAL):
        self.async_dal = async_dal
        # Sync DAL for StoryboardDAL
        from greenlight.core.supabase_client import get_admin_client
        sync_dal = DAL(get_admin_client())
        self.integration = StoryboardIntegration(sync_dal)
    
    async def import_cinepro_package(
        self,
        project_id: str,
        run_id: str,
        package: dict,
        format_type: str = "storyboard",
    ) -> dict:
        """Async wrapper for import."""
        import asyncio
        return await asyncio.to_thread(
            self.integration.import_cinepro_package,
            project_id, run_id, package, format_type
        )
    
    async def export_to_cinepro_package(
        self,
        project_id: str,
        run_id: str,
        format_type: str = "storyboard",
    ) -> dict:
        """Async wrapper for export."""
        import asyncio
        return await asyncio.to_thread(
            self.integration.export_to_cinepro_package,
            project_id, run_id, format_type
        )
    
    async def build_image_request_from_frame(
        self,
        frame: FrameV2,
        visual_style: str = "live_action",
        model: ImageModel = ImageModel.FLUX_2_PRO,
        reference_images: Optional[List] = None,
    ) -> ImageRequest:
        """Build image request with composition."""
        return self.integration.build_image_request_from_frame(
            frame, visual_style, model, reference_images
        )
