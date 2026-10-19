"""
Data Access Layer for Storyboard v2.

Handles all database operations for hierarchical scenes, frames with composition,
prompt versioning, undo/redo, and timeline management.
"""

import json
import uuid
from datetime import datetime
from typing import Optional

from greenlight.core.dal import DAL, _safe_single
from greenlight.core.storyboard_models import (
    Scene, FrameV2, PromptVersion, UndoStack, EditAction,
    Timeline, CompositionSettings, ReferenceUsage,
)


class StoryboardDAL:
    """
    DAL extension for Storyboard v2 features.
    
    Works alongside the main DAL to provide storyboard-specific operations.
    """
    
    def __init__(self, dal: DAL):
        self.dal = dal
        self.client = dal.client
    
    # =========================================================================
    # SCENES
    # =========================================================================
    
    def create_scene(self, project_id: str, run_id: str, scene_number: int,
                     title: str = "", summary: str = "", location: str = "",
                     time_of_day: str = "day") -> dict:
        """Create a new scene."""
        result = self.client.table("storyboard_scenes").insert({
            "project_id": project_id,
            "run_id": run_id,
            "scene_number": scene_number,
            "title": title,
            "summary": summary,
            "location": location,
            "time_of_day": time_of_day,
        }).execute()
        return result.data[0] if result.data else {}
    
    def get_scene(self, scene_id: str) -> Optional[dict]:
        """Get a scene by ID."""
        return _safe_single(
            self.client.table("storyboard_scenes").select("*").eq("id", scene_id)
        )
    
    def get_scenes_for_run(self, project_id: str, run_id: str) -> list[dict]:
        """Get all scenes for a production run, ordered by scene_number."""
        result = self.client.table("storyboard_scenes").select("*") \
            .eq("project_id", project_id).eq("run_id", run_id) \
            .order("scene_number").execute()
        return result.data or []
    
    def update_scene(self, scene_id: str, updates: dict) -> dict:
        """Update a scene."""
        updates["updated_at"] = datetime.now().isoformat()
        result = self.client.table("storyboard_scenes").update(updates).eq("id", scene_id).execute()
        return result.data[0] if result.data else {}
    
    def delete_scene(self, scene_id: str) -> bool:
        """Delete a scene and all its frames."""
        # Frames will cascade delete due to FK constraint
        self.client.table("storyboard_scenes").delete().eq("id", scene_id).execute()
        return True
    
    def reorder_scenes(self, project_id: str, run_id: str, scene_order: list[str]) -> bool:
        """Reorder scenes by updating scene_number."""
        for i, scene_id in enumerate(scene_order, 1):
            self.client.table("storyboard_scenes").update({
                "scene_number": i,
                "updated_at": datetime.now().isoformat(),
            }).eq("id", scene_id).execute()
        return True
    
    # =========================================================================
    # FRAMES V2
    # =========================================================================
    
    def create_frame(self, project_id: str, run_id: str, scene_id: str,
                     frame_id: str, frame_number: int, scene_frame_number: int,
                     **kwargs) -> dict:
        """Create a new frame with composition settings."""
        data = {
            "project_id": project_id,
            "run_id": run_id,
            "scene_id": scene_id,
            "frame_id": frame_id,
            "frame_number": frame_number,
            "scene_frame_number": scene_frame_number,
        }
        
        # Add optional fields
        optional_fields = [
            "caption", "action", "dialogue", "notes", "emotional_beat",
            "characters", "location", "props", "image_prompt", "style_suffix",
            "negative_prompt", "composition", "duration_seconds", "transition_in",
            "transition_out", "status", "timeline_start", "timeline_end",
        ]
        for field in optional_fields:
            if field in kwargs:
                value = kwargs[field]
                if isinstance(value, (dict, list)):
                    value = json.dumps(value)
                data[field] = value
        
        result = self.client.table("storyboard_frames_v2").insert(data).execute()
        return result.data[0] if result.data else {}
    
    def get_frame(self, frame_id: str) -> Optional[dict]:
        """Get a frame by ID (UUID)."""
        return _safe_single(
            self.client.table("storyboard_frames_v2").select("*").eq("id", frame_id)
        )
    
    def get_frame_by_number(self, project_id: str, run_id: str, 
                            frame_number: int) -> Optional[dict]:
        """Get a frame by its sequence number."""
        return _safe_single(
            self.client.table("storyboard_frames_v2").select("*")
            .eq("project_id", project_id).eq("run_id", run_id)
            .eq("frame_number", frame_number)
        )
    
    def get_frames_for_scene(self, scene_id: str) -> list[dict]:
        """Get all frames for a scene."""
        result = self.client.table("storyboard_frames_v2").select("*") \
            .eq("scene_id", scene_id) \
            .order("scene_frame_number").execute()
        return result.data or []
    
    def get_frames_for_run(self, project_id: str, run_id: str,
                           status: Optional[str] = None) -> list[dict]:
        """Get all frames for a run, optionally filtered by status."""
        query = self.client.table("storyboard_frames_v2").select("*") \
            .eq("project_id", project_id).eq("run_id", run_id) \
            .order("frame_number")
        
        if status:
            query = query.eq("status", status)
        
        result = query.execute()
        return result.data or []
    
    def update_frame(self, frame_uuid: str, updates: dict) -> dict:
        """Update a frame."""
        # Convert complex types to JSON
        for key, value in updates.items():
            if isinstance(value, (dict, list)):
                updates[key] = json.dumps(value)
        
        updates["updated_at"] = datetime.now().isoformat()
        
        result = self.client.table("storyboard_frames_v2").update(updates) \
            .eq("id", frame_uuid).execute()
        return result.data[0] if result.data else {}
    
    def update_frame_composition(self, frame_uuid: str, 
                                  composition: CompositionSettings) -> dict:
        """Update just the composition settings for a frame."""
        return self.update_frame(frame_uuid, {
            "composition": composition.model_dump(),
        })
    
    def delete_frame(self, frame_uuid: str) -> bool:
        """Delete a frame."""
        self.client.table("storyboard_frames_v2").delete().eq("id", frame_uuid).execute()
        return True
    
    def move_frame(self, frame_uuid: str, new_scene_id: str,
                   new_scene_frame_number: int) -> dict:
        """Move a frame to a different scene."""
        return self.update_frame(frame_uuid, {
            "scene_id": new_scene_id,
            "scene_frame_number": new_scene_frame_number,
        })
    
    def update_frame_status(self, frame_uuid: str, status: str,
                            error_message: Optional[str] = None) -> dict:
        """Update frame generation status."""
        updates = {"status": status}
        if error_message:
            updates["notes"] = error_message
        return self.update_frame(frame_uuid, updates)
    
    def set_frame_image(self, frame_uuid: str, storage_path: str,
                        model_used: str = "", generation_time_ms: int = 0,
                        is_preview: bool = False) -> dict:
        """Set the generated image for a frame."""
        now = datetime.now().isoformat()
        
        if is_preview:
            updates = {
                "preview_image_url": storage_path,
                "preview_generated_at": now,
                "status": "preview-ready",
            }
        else:
            updates = {
                "final_image_storage_path": storage_path,
                "generated_at": now,
                "model_used": model_used,
                "generation_time_ms": generation_time_ms,
                "status": "complete",
            }
        
        return self.update_frame(frame_uuid, updates)
    
    def recalculate_frame_numbers(self, project_id: str, run_id: str) -> None:
        """Recalculate sequential frame numbers after insert/delete."""
        # Get all frames ordered by scene then scene_frame_number
        result = self.client.table("storyboard_frames_v2").select("id, scene_id") \
            .eq("project_id", project_id).eq("run_id", run_id) \
            .order("scene_id").order("scene_frame_number").execute()
        
        frames = result.data or []
        
        # Assign new global frame numbers
        for i, frame in enumerate(frames, 1):
            self.client.table("storyboard_frames_v2").update({
                "frame_number": i,
            }).eq("id", frame["id"]).execute()
    
    # =========================================================================
    # PROMPT VERSIONING
    # =========================================================================
    
    def create_prompt_version(self, frame_uuid: str, project_id: str,
                              version: PromptVersion) -> dict:
        """Create a new prompt version for a frame."""
        data = {
            "version_id": version.version_id,
            "frame_id": frame_uuid,
            "project_id": project_id,
            "version_number": version.version_number,
            "parent_version_id": version.parent_version_id,
            "is_branch": version.is_branch,
            "branch_name": version.branch_name,
            "image_prompt": version.image_prompt,
            "caption": version.caption,
            "dialogue": version.dialogue,
            "composition": json.dumps(version.composition.model_dump()),
            "characters": json.dumps(version.characters),
            "location": version.location,
            "props": json.dumps(version.props),
            "model": version.model,
            "visual_style": version.visual_style,
            "created_by": version.created_by,
            "change_summary": version.change_summary,
        }
        
        result = self.client.table("prompt_versions").insert(data).execute()
        return result.data[0] if result.data else {}
    
    def get_prompt_versions(self, frame_uuid: str) -> list[dict]:
        """Get all versions for a frame."""
        result = self.client.table("prompt_versions").select("*") \
            .eq("frame_id", frame_uuid) \
            .order("version_number").execute()
        return result.data or []
    
    def get_prompt_version(self, frame_uuid: str, version_number: int) -> Optional[dict]:
        """Get a specific version."""
        return _safe_single(
            self.client.table("prompt_versions").select("*")
            .eq("frame_id", frame_uuid).eq("version_number", version_number)
        )
    
    def get_latest_version_number(self, frame_uuid: str) -> int:
        """Get the highest version number for a frame."""
        result = self.client.table("prompt_versions").select("version_number") \
            .eq("frame_id", frame_uuid) \
            .order("version_number", desc=True) \
            .limit(1).execute()
        
        if result.data:
            return result.data[0]["version_number"]
        return 0
    
    def restore_version(self, frame_uuid: str, version_number: int) -> dict:
        """Restore a frame to a specific version."""
        version = self.get_prompt_version(frame_uuid, version_number)
        if not version:
            raise ValueError(f"Version {version_number} not found")
        
        # Update frame with version content
        updates = {
            "image_prompt": version.get("image_prompt", ""),
            "caption": version.get("caption", ""),
            "dialogue": version.get("dialogue", ""),
            "composition": version.get("composition", "{}"),
            "characters": version.get("characters", "[]"),
            "location": version.get("location", ""),
            "props": version.get("props", "[]"),
            "current_version": version_number,
            "status": "outdated",  # Needs regeneration
        }
        
        return self.update_frame(frame_uuid, updates)
    
    # =========================================================================
    # UNDO/REDO STACK
    # =========================================================================
    
    def get_undo_stack(self, project_id: str, run_id: str, 
                       user_id: str) -> Optional[dict]:
        """Get or create undo stack for user."""
        stack = _safe_single(
            self.client.table("undo_stacks").select("*")
            .eq("project_id", project_id).eq("run_id", run_id)
            .eq("user_id", user_id)
        )
        
        if not stack:
            # Create new stack
            stack_id = str(uuid.uuid4())
            result = self.client.table("undo_stacks").insert({
                "stack_id": stack_id,
                "project_id": project_id,
                "run_id": run_id,
                "user_id": user_id,
                "actions": "[]",
                "current_position": -1,
            }).execute()
            return result.data[0] if result.data else None
        
        return stack
    
    def push_undo_action(self, project_id: str, run_id: str, user_id: str,
                         action: EditAction) -> dict:
        """Push a new action to the undo stack."""
        stack = self.get_undo_stack(project_id, run_id, user_id)
        if not stack:
            raise ValueError("Could not create undo stack")
        
        # Get current actions
        actions = json.loads(stack.get("actions", "[]"))
        position = stack.get("current_position", -1)
        max_size = stack.get("max_stack_size", 50)
        
        # Remove any actions after current position (we're branching)
        if position < len(actions) - 1:
            actions = actions[:position + 1]
        
        # Add new action
        actions.append(action.model_dump())
        position += 1
        
        # Trim if exceeds max size
        if len(actions) > max_size:
            actions = actions[-max_size:]
            position = len(actions) - 1
        
        # Update stack
        result = self.client.table("undo_stacks").update({
            "actions": json.dumps(actions),
            "current_position": position,
            "last_action_at": datetime.now().isoformat(),
        }).eq("id", stack["id"]).execute()
        
        return result.data[0] if result.data else {}
    
    def get_undo_action(self, project_id: str, run_id: str, 
                        user_id: str) -> Optional[dict]:
        """Get the action to undo."""
        stack = self.get_undo_stack(project_id, run_id, user_id)
        if not stack:
            return None
        
        position = stack.get("current_position", -1)
        if position < 0:
            return None
        
        actions = json.loads(stack.get("actions", "[]"))
        action = actions[position]
        
        # Decrement position
        self.client.table("undo_stacks").update({
            "current_position": position - 1,
        }).eq("id", stack["id"]).execute()
        
        return action
    
    def get_redo_action(self, project_id: str, run_id: str,
                        user_id: str) -> Optional[dict]:
        """Get the action to redo."""
        stack = self.get_undo_stack(project_id, run_id, user_id)
        if not stack:
            return None
        
        position = stack.get("current_position", -1)
        actions = json.loads(stack.get("actions", "[]"))
        
        if position >= len(actions) - 1:
            return None
        
        # Increment position
        new_position = position + 1
        self.client.table("undo_stacks").update({
            "current_position": new_position,
        }).eq("id", stack["id"]).execute()
        
        return actions[new_position]
    
    def clear_undo_stack(self, project_id: str, run_id: str, user_id: str) -> bool:
        """Clear the undo stack."""
        stack = self.get_undo_stack(project_id, run_id, user_id)
        if not stack:
            return False
        
        self.client.table("undo_stacks").update({
            "actions": "[]",
            "current_position": -1,
        }).eq("id", stack["id"]).execute()
        
        return True
    
    # =========================================================================
    # REFERENCE CACHE
    # =========================================================================
    
    def update_reference_cache(self, frame_uuid: str, project_id: str, run_id: str,
                               resolved_refs: dict, ref_checksum: str) -> dict:
        """Update the reference cache for a frame."""
        # Check if entry exists
        existing = _safe_single(
            self.client.table("reference_usage_cache").select("id")
            .eq("frame_id", frame_uuid)
        )
        
        data = {
            "frame_id": frame_uuid,
            "project_id": project_id,
            "run_id": run_id,
            "resolved_refs": json.dumps(resolved_refs),
            "ref_checksum": ref_checksum,
            "last_used": datetime.now().isoformat(),
        }
        
        if existing:
            result = self.client.table("reference_usage_cache").update(data) \
                .eq("id", existing["id"]).execute()
        else:
            result = self.client.table("reference_usage_cache").insert(data).execute()
        
        return result.data[0] if result.data else {}
    
    def get_reference_cache(self, frame_uuid: str) -> Optional[dict]:
        """Get reference cache for a frame."""
        return _safe_single(
            self.client.table("reference_usage_cache").select("*")
            .eq("frame_id", frame_uuid)
        )
    
    def get_frames_using_reference(self, project_id: str, run_id: str,
                                    entity_tag: str) -> list[dict]:
        """Get all frames that use a specific entity reference."""
        # This requires checking the resolved_refs JSONB field
        result = self.client.table("reference_usage_cache").select("frame_id") \
            .eq("project_id", project_id).eq("run_id", run_id) \
            .execute()
        
        frames = []
        for row in result.data or []:
            refs = json.loads(row.get("resolved_refs", "{}"))
            if entity_tag.lower() in [k.lower() for k in refs.keys()]:
                frame = self.get_frame(row["frame_id"])
                if frame:
                    frames.append(frame)
        
        return frames
    
    def get_stale_frames(self, project_id: str, run_id: str,
                         current_checksums: dict[str, str]) -> list[dict]:
        """Get frames with outdated references."""
        result = self.client.table("reference_usage_cache").select("frame_id, ref_checksum") \
            .eq("project_id", project_id).eq("run_id", run_id) \
            .execute()
        
        stale_frames = []
        for row in result.data or []:
            frame_id = row["frame_id"]
            old_checksum = row.get("ref_checksum", "")
            current_checksum = current_checksums.get(frame_id, "")
            
            if old_checksum != current_checksum:
                frame = self.get_frame(frame_id)
                if frame:
                    stale_frames.append(frame)
        
        return stale_frames
    
    # =========================================================================
    # TIMELINE
    # =========================================================================
    
    def get_timeline(self, project_id: str, run_id: str) -> Optional[dict]:
        """Get timeline data for a run."""
        return _safe_single(
            self.client.table("timeline_data").select("*")
            .eq("project_id", project_id).eq("run_id", run_id)
        )
    
    def create_or_update_timeline(self, project_id: str, run_id: str,
                                  timeline: Timeline) -> dict:
        """Save timeline data."""
        data = {
            "project_id": project_id,
            "run_id": run_id,
            "total_duration": timeline.total_duration,
            "time_scale": timeline.time_scale,
            "tracks": json.dumps([t.model_dump() for t in timeline.tracks]),
            "scene_boundaries": json.dumps(timeline.scene_boundaries),
            "markers": json.dumps([m.model_dump() for m in timeline.markers]),
            "playhead_position": timeline.playhead_position,
            "zoom_level": timeline.zoom_level,
            "selected_clip_ids": json.dumps(timeline.selected_clip_ids),
            "updated_at": datetime.now().isoformat(),
        }
        
        existing = self.get_timeline(project_id, run_id)
        if existing:
            result = self.client.table("timeline_data").update(data) \
                .eq("id", existing["id"]).execute()
        else:
            result = self.client.table("timeline_data").insert(data).execute()
        
        return result.data[0] if result.data else {}
    
    def update_timeline_position(self, project_id: str, run_id: str,
                                  playhead_position: float) -> dict:
        """Update just the playhead position."""
        timeline = self.get_timeline(project_id, run_id)
        if not timeline:
            raise ValueError("Timeline not found")
        
        result = self.client.table("timeline_data").update({
            "playhead_position": playhead_position,
            "updated_at": datetime.now().isoformat(),
        }).eq("id", timeline["id"]).execute()
        
        return result.data[0] if result.data else {}
    
    def update_frame_timings(self, project_id: str, run_id: str,
                             frame_timings: dict[str, tuple[float, float]]) -> bool:
        """Update timeline positions for multiple frames."""
        for frame_uuid, (start, end) in frame_timings.items():
            self.update_frame(frame_uuid, {
                "timeline_start": start,
                "timeline_end": end,
                "duration_seconds": end - start,
            })
        return True
    
    # =========================================================================
    # COMPOSITION TEMPLATES
    # =========================================================================
    
    def get_composition_templates(self, project_id: Optional[str] = None,
                                   shot_type: Optional[str] = None) -> list[dict]:
        """Get composition templates."""
        query = self.client.table("composition_templates").select("*")
        
        if project_id:
            # Get global templates + project-specific
            query = query.or_(f"project_id.eq.{project_id},project_id.is.null")
        else:
            # Only global templates
            query = query.is_("project_id", "null")
        
        if shot_type:
            query = query.eq("shot_type", shot_type)
        
        result = query.order("usage_count", desc=True).execute()
        return result.data or []
    
    def create_composition_template(self, template_id: str, name: str,
                                    composition: CompositionSettings,
                                    description: str = "",
                                    tags: list[str] = None,
                                    created_by: str = None,
                                    project_id: str = None) -> dict:
        """Create a new composition template."""
        data = {
            "template_id": template_id,
            "name": name,
            "description": description,
            "composition": json.dumps(composition.model_dump()),
            "tags": json.dumps(tags or []),
            "shot_type": composition.shot_type.value,
            "created_by": created_by,
            "project_id": project_id,
        }
        
        result = self.client.table("composition_templates").insert(data).execute()
        return result.data[0] if result.data else {}
    
    def increment_template_usage(self, template_id: str) -> None:
        """Increment usage count for a template."""
        self.client.rpc("increment_template_usage", {
            "template_id": template_id,
        }).execute()
    
    # =========================================================================
    # BATCH OPERATIONS
    # =========================================================================
    
    def batch_update_frames(self, frame_uuids: list[str], 
                            updates: dict) -> int:
        """Update multiple frames at once."""
        # Convert complex types
        for key, value in updates.items():
            if isinstance(value, (dict, list)):
                updates[key] = json.dumps(value)
        
        updates["updated_at"] = datetime.now().isoformat()
        
        # Update in batches to avoid huge requests
        batch_size = 50
        updated = 0
        
        for i in range(0, len(frame_uuids), batch_size):
            batch = frame_uuids[i:i + batch_size]
            result = self.client.table("storyboard_frames_v2").update(updates) \
                .in_("id", batch).execute()
            updated += len(result.data or [])
        
        return updated
    
    def batch_update_frame_status(self, frame_uuids: list[str],
                                   status: str) -> int:
        """Update status for multiple frames."""
        return self.batch_update_frames(frame_uuids, {"status": status})
    
    def get_frames_by_filter(self, project_id: str, run_id: str,
                             filters: dict) -> list[dict]:
        """Get frames matching filter criteria."""
        query = self.client.table("storyboard_frames_v2").select("*") \
            .eq("project_id", project_id).eq("run_id", run_id)
        
        # Apply filters
        if "status" in filters:
            query = query.eq("status", filters["status"])
        if "shot_type" in filters:
            # This requires JSONB filtering on composition
            query = query.filter("composition->>shot_type", "eq", filters["shot_type"])
        if "has_image" in filters:
            if filters["has_image"]:
                query = query.not_.is_("final_image_storage_path", "null")
            else:
                query = query.is_("final_image_storage_path", "null")
        
        result = query.execute()
        return result.data or []
