"""
Data Access Layer (DAL) for Project Greenlight.

Replaces all filesystem JSON read/write operations with Supabase database calls.
Each method maps 1:1 to a previous filesystem operation in the API layer.
"""

import asyncio
import json
from datetime import datetime
from typing import Optional
from supabase import Client

from greenlight.core.supabase_client import get_admin_client
from greenlight.core.storage_service import StorageService


def _safe_single(query):
    """Execute a Supabase query expecting 0 or 1 rows, safely handling None.

    Replaces .maybe_single().execute() which can return None when no rows match,
    causing AttributeError on .data access. Uses .limit(1).execute() instead
    and returns the first row or None.
    """
    result = query.limit(1).execute()
    if result and result.data:
        return result.data[0]
    return None


class DAL:
    """Data Access Layer - all database operations for the application."""

    def __init__(self, client: Client):
        self.client = client
        self.storage = StorageService(client)
        # Admin storage for bucket operations (RLS blocks user-level storage reads)
        self._admin_storage = StorageService()

    # =========================================================================
    # PROJECTS
    # =========================================================================

    def list_projects(self, user_id: str) -> list[dict]:
        """List all projects for a user, sorted by last_modified desc.

        Uses 5 queries total (one per table) instead of 5N queries to avoid
        the N+1 problem. Status flags are resolved by batching all project IDs
        into IN queries and mapping results back in Python.

        Note: has_storyboard uses storyboard_prompts existence as a proxy
        instead of checking storage for generated image files.
        """
        result = (
            self.client.table("projects")
            .select("*")
            .eq("user_id", user_id)
            .order("last_modified", desc=True)
            .execute()
        )
        projects = result.data or []
        if not projects:
            return projects

        project_ids = [p["id"] for p in projects]

        # Batch fetch status for all projects — 4 queries instead of 4N
        pitches_res = (
            self.client.table("pitches")
            .select("project_id")
            .in_("project_id", project_ids)
            .execute()
        )
        world_configs_res = (
            self.client.table("world_configs")
            .select("project_id")
            .in_("project_id", project_ids)
            .execute()
        )
        visual_scripts_res = (
            self.client.table("visual_scripts")
            .select("project_id")
            .in_("project_id", project_ids)
            .execute()
        )
        storyboard_prompts_res = (
            self.client.table("storyboard_prompts")
            .select("project_id")
            .in_("project_id", project_ids)
            .execute()
        )

        has_pitch_ids = {r["project_id"] for r in (pitches_res.data or [])}
        has_world_config_ids = {r["project_id"] for r in (world_configs_res.data or [])}
        has_visual_script_ids = {r["project_id"] for r in (visual_scripts_res.data or [])}
        has_storyboard_ids = {r["project_id"] for r in (storyboard_prompts_res.data or [])}

        for project in projects:
            pid = project["id"]
            project["has_pitch"] = pid in has_pitch_ids
            project["has_world_config"] = pid in has_world_config_ids
            project["has_script"] = pid in has_world_config_ids  # Script is part of world builder output
            project["has_visual_script"] = pid in has_visual_script_ids
            project["has_storyboard"] = pid in has_storyboard_ids

        return projects

    def get_project(self, project_id: str) -> Optional[dict]:
        """Get a single project by ID."""
        return _safe_single(
            self.client.table("projects")
            .select("*")
            .eq("id", project_id)
        )

    def create_project(
        self, user_id: str, name: str, visual_style: str = "live_action",
        media_type: str = "standard", template: str = "feature_film",
        logline: str = "", genre: str = "Drama", pitch: str = "",
    ) -> dict:
        """Create a new project and optionally its pitch."""
        now = datetime.now().isoformat()

        # Insert project — status starts as 'initializing' until world builder completes
        row = {
            "user_id": user_id,
            "name": name,
            "visual_style": visual_style,
            "media_type": media_type,
            "template": template,
            "logline": logline,
            "genre": genre,
            "created_at": now,
            "last_modified": now,
            "status": "initializing",
        }
        try:
            result = self.client.table("projects").insert(row).execute()
        except Exception:
            # Fallback if status column doesn't exist yet (migration not run)
            row.pop("status", None)
            result = self.client.table("projects").insert(row).execute()
        project = result.data[0]

        # Create pitch if provided
        if pitch:
            self.save_pitch(project["id"], pitch)

        project.update(self.get_project_status(project["id"]))
        return project

    def update_project_status(self, project_id: str, status: str) -> dict:
        """Update the lifecycle status of a project (initializing → ready | error)."""
        try:
            result = (
                self.client.table("projects")
                .update({"status": status, "last_modified": datetime.now().isoformat()})
                .eq("id", project_id)
                .execute()
            )
            return result.data[0] if result.data else {}
        except Exception:
            # Graceful if status column doesn't exist yet
            return {}

    def update_project(self, project_id: str, updates: dict) -> dict:
        """Update project fields."""
        updates["last_modified"] = datetime.now().isoformat()
        result = (
            self.client.table("projects")
            .update(updates)
            .eq("id", project_id)
            .execute()
        )
        return result.data[0] if result.data else {}

    def delete_project(self, project_id: str) -> bool:
        """Delete a project and all related data (cascade handles DB rows)."""
        # Clean up storage files
        self.storage.delete_project_files(project_id)

        # Delete project row (cascades to all child tables)
        self.client.table("projects").delete().eq("id", project_id).execute()
        return True

    def get_project_status(self, project_id: str) -> dict:
        """Check what data exists for a project (replaces file existence checks)."""
        has_pitch = bool(_safe_single(
            self.client.table("pitches").select("id").eq("project_id", project_id)
        ))

        has_world_config = bool(_safe_single(
            self.client.table("world_configs").select("id").eq("project_id", project_id)
        ))

        has_visual_script = bool(_safe_single(
            self.client.table("visual_scripts").select("id").eq("project_id", project_id)
        ))

        prompts_row = _safe_single(
            self.client.table("storyboard_prompts").select("id").eq("project_id", project_id)
        )

        # Check for generated storyboard frames in storage
        has_storyboard = False
        if prompts_row:
            frames = self.storage.list_files("storyboard", project_id)
            has_storyboard = len(frames) > 0

        return {
            "has_pitch": has_pitch,
            "has_world_config": has_world_config,
            "has_script": has_world_config,  # Script is part of world builder output
            "has_visual_script": has_visual_script,
            "has_storyboard": has_storyboard,
        }

    # =========================================================================
    # PITCH
    # =========================================================================

    def get_pitch(self, project_id: str) -> str:
        """Get pitch content for a project."""
        row = _safe_single(
            self.client.table("pitches").select("content").eq("project_id", project_id)
        )
        if row:
            return row["content"] or ""
        return ""

    def save_pitch(self, project_id: str, content: str) -> bool:
        """Save or update pitch content (upsert)."""
        self.client.table("pitches").upsert(
            {"project_id": project_id, "content": content, "updated_at": datetime.now().isoformat()},
            on_conflict="project_id",
        ).execute()
        return True

    # =========================================================================
    # WORLD CONFIG
    # =========================================================================

    def get_world_config(self, project_id: str) -> dict:
        """Get world config for a project."""
        row = _safe_single(
            self.client.table("world_configs").select("config").eq("project_id", project_id)
        )
        if row:
            config = row["config"]
            # Add image URLs for entities with references
            self._add_reference_urls(project_id, config)
            return config
        return {"characters": [], "locations": [], "props": [], "world_context": {}}

    def save_world_config(self, project_id: str, config: dict) -> bool:
        """Save or update world config (upsert)."""
        self.client.table("world_configs").upsert(
            {"project_id": project_id, "config": json.dumps(config) if isinstance(config, str) else config, "updated_at": datetime.now().isoformat()},
            on_conflict="project_id",
        ).execute()
        return True

    def update_entity(self, project_id: str, entity_tag: str, updates: dict) -> bool:
        """Update a single entity within the world config."""
        config = self.get_world_config(project_id)

        found = False
        for entity_type in ["characters", "locations", "props"]:
            entities = config.get(entity_type, [])
            for entity in entities:
                if entity.get("tag") == entity_tag:
                    for field, value in updates.items():
                        entity[field] = value
                    found = True
                    break
            if found:
                break

        if not found:
            return False

        # Remove imagePath before saving (it's computed on read)
        for entity_type in ["characters", "locations", "props"]:
            for entity in config.get(entity_type, []):
                entity.pop("imagePath", None)

        self.save_world_config(project_id, config)
        return True

    def update_world_context_field(self, project_id: str, field_key: str, value: str) -> bool:
        """Update a single world context field."""
        config = self.get_world_config(project_id)
        if "world_context" not in config:
            config["world_context"] = {}

        # Remove imagePaths before saving
        for entity_type in ["characters", "locations", "props"]:
            for entity in config.get(entity_type, []):
                entity.pop("imagePath", None)

        config["world_context"][field_key] = value
        self.save_world_config(project_id, config)
        return True

    def _add_reference_urls(self, project_id: str, config: dict):
        """Add signed image URLs to entities that have reference images.

        If an entity already has an imagePath stored in the config (set via
        set-key or upload), preserve it. Otherwise, find the first matching
        reference file (exact match {tag}.png or prefix match {tag}_*).
        """
        ref_files = self._admin_storage.list_files("references", project_id)

        for entity_type in ["characters", "locations", "props"]:
            for entity in config.get(entity_type, []):
                # If entity already has an imagePath stored in the DB, keep it
                if entity.get("imagePath"):
                    continue

                tag = entity.get("tag", "")
                tag_lower = tag.lower()

                # Find matching files: exact {tag}.png or prefix {tag}_*
                match = None
                for f in ref_files:
                    fl = f.lower()
                    if fl == f"{tag_lower}.png" or fl.startswith(f"{tag_lower}_"):
                        match = f
                        break

                if match:
                    entity["imagePath"] = self._admin_storage.get_signed_url(
                        "references", f"{project_id}/{match}"
                    )
                else:
                    entity["imagePath"] = None

    # =========================================================================
    # OUTLINES
    # =========================================================================

    def get_outlines(self, project_id: str) -> dict:
        """Get outline data for a project."""
        row = _safe_single(
            self.client.table("outlines").select("*").eq("project_id", project_id)
        )
        if row:
            return row
        return {"variants": {}, "selected_variant": None, "confirmed_beats": [], "status": "pending"}

    def save_outlines(self, project_id: str, data: dict) -> bool:
        """Save outline data (upsert)."""
        row = {
            "project_id": project_id,
            "variants": data.get("variants", {}),
            "selected_variant": data.get("selected_variant"),
            "confirmed_beats": data.get("confirmed_beats", []),
            "status": data.get("status", "pending"),
            "confirmed_at": data.get("confirmed_at"),
            "updated_at": datetime.now().isoformat(),
        }
        self.client.table("outlines").upsert(row, on_conflict="project_id").execute()
        return True

    def get_confirmed_outline(self, project_id: str) -> Optional[dict]:
        """Get the confirmed outline for a project."""
        row = _safe_single(
            self.client.table("outlines").select("confirmed_outline").eq("project_id", project_id)
        )
        if row and row.get("confirmed_outline"):
            return row["confirmed_outline"]
        return None

    def save_confirmed_outline(self, project_id: str, outline: dict) -> bool:
        """Save the confirmed outline."""
        self.client.table("outlines").upsert(
            {
                "project_id": project_id,
                "confirmed_outline": outline,
                "status": "confirmed",
                "confirmed_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
            },
            on_conflict="project_id",
        ).execute()
        return True

    # =========================================================================
    # VISUAL SCRIPT
    # =========================================================================

    def get_visual_script(self, project_id: str) -> dict:
        """Get visual script for a project."""
        row = _safe_single(
            self.client.table("visual_scripts").select("script").eq("project_id", project_id)
        )
        if row:
            return row["script"]
        return {"scenes": []}

    def save_visual_script(self, project_id: str, script: dict) -> bool:
        """Save visual script (upsert)."""
        self.client.table("visual_scripts").upsert(
            {"project_id": project_id, "script": script, "updated_at": datetime.now().isoformat()},
            on_conflict="project_id",
        ).execute()
        return True

    # =========================================================================
    # STORYBOARD PROMPTS
    # =========================================================================

    def get_prompts(self, project_id: str) -> list:
        """Get storyboard prompts for a project."""
        row = _safe_single(
            self.client.table("storyboard_prompts").select("prompts").eq("project_id", project_id)
        )
        if row:
            return row["prompts"]
        return []

    def save_prompts(self, project_id: str, prompts: list) -> bool:
        """Save storyboard prompts (upsert)."""
        self.client.table("storyboard_prompts").upsert(
            {"project_id": project_id, "prompts": prompts, "updated_at": datetime.now().isoformat()},
            on_conflict="project_id",
        ).execute()
        return True

    def update_prompt(self, project_id: str, frame_id: str, new_prompt: str) -> bool:
        """Update a single frame's prompt."""
        prompts = self.get_prompts(project_id)
        updated = False
        for prompt in prompts:
            if prompt.get("frame_id") == frame_id:
                prompt["prompt"] = new_prompt
                prompt["word_count"] = len(new_prompt.split())
                prompt["generated"] = False
                updated = True
                break

        if updated:
            self.save_prompts(project_id, prompts)
        return updated

    # =========================================================================
    # INGESTION
    # =========================================================================

    def get_ingestion_data(self, project_id: str) -> dict:
        """Get ingestion data for a project."""
        row = _safe_single(
            self.client.table("ingestion_data").select("*").eq("project_id", project_id)
        )
        if row:
            return row
        return {"chunks": [], "extracted_entities": {}, "confirmed_entities": {}, "status": "pending"}

    def save_extracted_entities(self, project_id: str, data: dict) -> bool:
        """Save extracted entities from ingestion."""
        self.client.table("ingestion_data").upsert(
            {
                "project_id": project_id,
                "extracted_entities": data,
                "status": "pending_confirmation",
                "updated_at": datetime.now().isoformat(),
            },
            on_conflict="project_id",
        ).execute()
        return True

    def save_confirmed_entities(self, project_id: str, data: dict) -> bool:
        """Save confirmed entities after user review."""
        self.client.table("ingestion_data").upsert(
            {
                "project_id": project_id,
                "confirmed_entities": data,
                "status": "confirmed",
                "updated_at": datetime.now().isoformat(),
            },
            on_conflict="project_id",
        ).execute()
        return True

    def get_confirmed_entities(self, project_id: str) -> dict:
        """Get confirmed entities for a project."""
        row = _safe_single(
            self.client.table("ingestion_data").select("confirmed_entities").eq("project_id", project_id)
        )
        if row and row.get("confirmed_entities"):
            return row["confirmed_entities"]
        return {}

    def save_source_text(self, project_id: str, text: str) -> bool:
        """Save full source text from ingestion."""
        self.client.table("ingestion_data").upsert(
            {
                "project_id": project_id,
                "source_text": text,
                "updated_at": datetime.now().isoformat(),
            },
            on_conflict="project_id",
        ).execute()
        return True

    def save_chunks(self, project_id: str, chunks: list) -> bool:
        """Save ingestion text chunks."""
        self.client.table("ingestion_data").upsert(
            {"project_id": project_id, "chunks": chunks, "updated_at": datetime.now().isoformat()},
            on_conflict="project_id",
        ).execute()
        return True

    def add_entity(self, project_id: str, entity_type: str, entity_data: dict) -> bool:
        """Add a new entity to confirmed entities."""
        confirmed = self.get_confirmed_entities(project_id)
        if not confirmed:
            confirmed = {"characters": [], "locations": [], "props": []}

        type_key = f"{entity_type}s" if not entity_type.endswith("s") else entity_type
        if type_key not in confirmed:
            confirmed[type_key] = []
        confirmed[type_key].append(entity_data)

        self.save_confirmed_entities(project_id, confirmed)
        return True

    def remove_entity(self, project_id: str, tag: str) -> bool:
        """Remove an entity from confirmed entities by tag."""
        confirmed = self.get_confirmed_entities(project_id)
        if not confirmed:
            return False

        for type_key in ["characters", "locations", "props"]:
            entities = confirmed.get(type_key, [])
            confirmed[type_key] = [e for e in entities if e.get("tag") != tag]

        self.save_confirmed_entities(project_id, confirmed)
        return True

    # =========================================================================
    # CHECKPOINTS
    # =========================================================================

    def create_checkpoint(
        self, project_id: str, name: str, description: str = "",
        checkpoint_type: str = "manual", data_snapshot: dict = None,
    ) -> dict:
        """Create a new checkpoint."""
        # Gather current state as snapshot
        if data_snapshot is None:
            data_snapshot = {
                "world_config": self.get_world_config(project_id),
                "outlines": self.get_outlines(project_id),
                "visual_script": self.get_visual_script(project_id),
                "prompts": self.get_prompts(project_id),
            }
            # Remove computed fields
            for entity_type in ["characters", "locations", "props"]:
                for entity in data_snapshot["world_config"].get(entity_type, []):
                    entity.pop("imagePath", None)

        result = (
            self.client.table("checkpoints")
            .insert({
                "project_id": project_id,
                "name": name,
                "description": description,
                "checkpoint_type": checkpoint_type,
                "data_snapshot": data_snapshot,
            })
            .execute()
        )
        return result.data[0] if result.data else {}

    def get_checkpoints(self, project_id: str) -> list[dict]:
        """Get all checkpoints for a project."""
        result = (
            self.client.table("checkpoints")
            .select("*")
            .eq("project_id", project_id)
            .order("created_at", desc=True)
            .execute()
        )
        return result.data or []

    def restore_checkpoint(self, project_id: str, checkpoint_id: str) -> dict:
        """Restore project to a checkpoint state."""
        # Get the checkpoint
        row = _safe_single(
            self.client.table("checkpoints")
            .select("*")
            .eq("id", checkpoint_id)
            .eq("project_id", project_id)
        )
        if not row:
            return {"success": False, "error": "Checkpoint not found"}

        snapshot = row.get("data_snapshot", {})

        # Restore each piece of data
        if "world_config" in snapshot:
            self.save_world_config(project_id, snapshot["world_config"])
        if "outlines" in snapshot:
            self.save_outlines(project_id, snapshot["outlines"])
        if "visual_script" in snapshot:
            self.save_visual_script(project_id, snapshot["visual_script"])
        if "prompts" in snapshot:
            self.save_prompts(project_id, snapshot["prompts"])

        return {"success": True, "message": f"Restored to checkpoint: {row['name']}"}

    def delete_checkpoint(self, project_id: str, checkpoint_id: str) -> dict:
        """Delete a checkpoint."""
        self.client.table("checkpoints").delete().eq("id", checkpoint_id).eq("project_id", project_id).execute()
        return {"success": True}

    # =========================================================================
    # FRAME VERSIONS
    # =========================================================================

    def save_frame_version(
        self, project_id: str, frame_id: str, image_data: bytes,
        prompt: str = "", healing_notes: str = "",
    ) -> dict:
        """Save a new version of a frame."""
        # Get current version count
        result = (
            self.client.table("frame_versions")
            .select("version_number")
            .eq("project_id", project_id)
            .eq("frame_id", frame_id)
            .order("version_number", desc=True)
            .limit(1)
            .execute()
        )
        next_version = (result.data[0]["version_number"] + 1) if result.data else 1

        # Upload image to storage
        filename = f"versions/{frame_id}_v{next_version}.png"
        storage_path = self.storage.upload_image("checkpoints", project_id, filename, image_data)

        # Insert version record
        version_result = (
            self.client.table("frame_versions")
            .insert({
                "project_id": project_id,
                "frame_id": frame_id,
                "version_number": next_version,
                "image_storage_path": storage_path,
                "prompt_snapshot": prompt,
                "healing_notes": healing_notes,
                "file_size_bytes": len(image_data),
            })
            .execute()
        )
        return version_result.data[0] if version_result.data else {}

    def get_frame_versions(self, project_id: str, frame_id: str = None) -> list[dict]:
        """Get frame versions, optionally filtered by frame_id."""
        query = (
            self.client.table("frame_versions")
            .select("*")
            .eq("project_id", project_id)
        )
        if frame_id:
            query = query.eq("frame_id", frame_id)

        result = query.order("created_at", desc=True).execute()
        versions = result.data or []

        # Add signed URLs
        for v in versions:
            if v.get("image_storage_path"):
                v["image_url"] = self.storage.get_signed_url("checkpoints", v["image_storage_path"])

        return versions

    # =========================================================================
    # PIPELINE RUNS
    # =========================================================================

    def create_pipeline_run(
        self, project_id: str, pipeline_type: str, stages: list[dict] = None,
    ) -> str:
        """Create a new pipeline run record. Returns the run ID."""
        result = (
            self.client.table("pipeline_runs")
            .insert({
                "project_id": project_id,
                "pipeline_type": pipeline_type,
                "status": "initializing",
                "progress": 0.0,
                "stages": stages or [],
                "logs": [],
            })
            .execute()
        )
        return result.data[0]["id"] if result.data else ""

    def update_pipeline_run(self, run_id: str, updates: dict) -> bool:
        """Update pipeline run status/progress."""
        self.client.table("pipeline_runs").update(updates).eq("id", run_id).execute()
        return True

    def add_pipeline_log(self, run_id: str, message: str) -> bool:
        """Append a log message to a pipeline run using atomic array_append."""
        timestamp = datetime.now().strftime('%H:%M:%S')
        log_entry = f"[{timestamp}] {message}"
        try:
            self.client.rpc("append_pipeline_log", {
                "run_id": run_id,
                "log_entry": log_entry,
            }).execute()
        except Exception:
            # Fallback: read-modify-write (less safe but works without RPC)
            row = _safe_single(
                self.client.table("pipeline_runs").select("logs").eq("id", run_id)
            )
            if row:
                logs = row.get("logs", [])
                logs.append(log_entry)
                self.client.table("pipeline_runs").update({"logs": logs}).eq("id", run_id).execute()
        return True

    def get_pipeline_status(self, run_id: str) -> Optional[dict]:
        """Get pipeline run status."""
        return _safe_single(
            self.client.table("pipeline_runs").select("*").eq("id", run_id)
        )

    def get_active_pipelines(self, project_id: str = None) -> list[dict]:
        """Get active (non-completed) pipeline runs."""
        query = (
            self.client.table("pipeline_runs")
            .select("*")
            .in_("status", ["initializing", "running"])
        )
        if project_id:
            query = query.eq("project_id", project_id)

        result = query.order("started_at", desc=True).execute()
        return result.data or []

    def complete_pipeline_run(self, run_id: str, error: str = None) -> bool:
        """Mark a pipeline run as complete or errored."""
        updates = {
            "completed_at": datetime.now().isoformat(),
        }
        if error:
            updates["status"] = "error"
            updates["error"] = error
        else:
            updates["status"] = "complete"
            updates["progress"] = 1.0

        self.client.table("pipeline_runs").update(updates).eq("id", run_id).execute()
        return True

    # =========================================================================
    # STORYBOARD HELPERS (for building frame responses with image URLs)
    # =========================================================================

    def get_storyboard_frames(self, project_id: str) -> dict:
        """Get storyboard frames with image URLs for the frontend."""
        prompts = self.get_prompts(project_id)
        visual_script = self.get_visual_script(project_id)

        # Get list of generated frame images
        generated_files = set(self.storage.list_files("storyboard", project_id))

        frames = []
        for prompt in prompts:
            frame_id = prompt.get("frame_id", "")
            clean_id = frame_id.strip("[]")
            parts = clean_id.split(".")
            scene_num = int(parts[0]) if parts else 1
            frame_num = int(parts[1]) if len(parts) > 1 else 1
            camera = parts[2] if len(parts) > 2 else "cA"

            # Check if image exists in storage
            filename = f"{clean_id}.png"
            has_image = filename in generated_files

            image_url = None
            if has_image:
                image_url = self.storage.get_signed_url(
                    "storyboard", f"{project_id}/{filename}"
                )

            frames.append({
                "id": frame_id,
                "scene": scene_num,
                "frame": frame_num,
                "camera": camera,
                "prompt": prompt.get("prompt", ""),
                "imagePath": image_url,
                "tags": self._extract_tags(prompt),
                "camera_notation": prompt.get("shot_type", "MS"),
                "characters": prompt.get("characters", []),
                "generated": prompt.get("generated", has_image),
                "word_count": prompt.get("word_count", len(prompt.get("prompt", "").split())),
            })

        return {
            "frames": frames,
            "visual_script": visual_script if visual_script.get("scenes") else None,
        }

    @staticmethod
    def _extract_tags(prompt: dict) -> list[str]:
        """Extract all tags from a prompt."""
        tags = []
        characters = prompt.get("characters", [])
        if isinstance(characters, list):
            tags.extend(characters)
        if prompt.get("location"):
            tags.append(prompt.get("location"))
        return tags

    # =========================================================================
    # PRODUCTION RUNS (CineProAgent + Lucidboard)
    # =========================================================================

    def create_production_run(self, project_id: str, config: dict = None) -> str:
        """Create a new production run. Returns the run ID."""
        result = (
            self.client.table("production_runs")
            .insert({
                "project_id": project_id,
                "status": "initializing",
                "progress": 0.0,
                "generation_config": config or {},
                "logs": [],
            })
            .execute()
        )
        return result.data[0]["id"] if result.data else ""

    def update_production_run(self, run_id: str, updates: dict) -> bool:
        """Update production run status/progress."""
        self.client.table("production_runs").update(updates).eq("id", run_id).execute()
        return True

    def add_production_log(self, run_id: str, message: str) -> bool:
        """Append a log message to a production run."""
        timestamp = datetime.now().strftime('%H:%M:%S')
        log_entry = f"[{timestamp}] {message}"
        try:
            self.client.rpc("append_production_log", {
                "run_id": run_id,
                "log_entry": log_entry,
            }).execute()
        except Exception:
            row = _safe_single(
                self.client.table("production_runs").select("logs").eq("id", run_id)
            )
            if row:
                logs = row.get("logs", [])
                logs.append(log_entry)
                self.client.table("production_runs").update({"logs": logs}).eq("id", run_id).execute()
        return True

    def get_production_status(self, run_id: str) -> Optional[dict]:
        """Get production run status."""
        return _safe_single(
            self.client.table("production_runs").select("*").eq("id", run_id)
        )

    def complete_production_run(self, run_id: str, error: str = None) -> bool:
        """Mark a production run as complete or errored."""
        updates = {
            "completed_at": datetime.now().isoformat(),
        }
        if error:
            updates["status"] = "error"
            updates["error"] = error
        else:
            updates["status"] = "complete"
            updates["progress"] = 1.0
        self.client.table("production_runs").update(updates).eq("id", run_id).execute()
        return True

    def cancel_production_run(self, run_id: str, reason: str) -> bool:
        """Mark a production run as cancelled (error status with reason)."""
        self.client.table("production_runs").update({
            "status": "error",
            "error": reason,
            "completed_at": datetime.now().isoformat(),
        }).eq("id", run_id).execute()
        return True

    def get_production_runs(self, project_id: str) -> list[dict]:
        """Get all production runs for a project."""
        result = (
            self.client.table("production_runs")
            .select("*")
            .eq("project_id", project_id)
            .order("started_at", desc=True)
            .execute()
        )
        return result.data or []

    # =========================================================================
    # PRODUCTION MAPPINGS
    # =========================================================================

    def get_production_mapping(self, project_id: str) -> Optional[dict]:
        """Get the CineProAgent/Lucidboard mapping for a project."""
        return _safe_single(
            self.client.table("production_mappings").select("*").eq("project_id", project_id)
        )

    def save_production_mapping(
        self, project_id: str, cinepro_session_id: str = None, lucidboard_storyboard_id: str = None
    ) -> bool:
        """Upsert the production mapping for a project."""
        data: dict = {"project_id": project_id, "updated_at": datetime.now().isoformat()}
        if cinepro_session_id:
            data["cinepro_session_id"] = cinepro_session_id
        if lucidboard_storyboard_id:
            data["lucidboard_storyboard_id"] = lucidboard_storyboard_id

        self.client.table("production_mappings").upsert(
            data, on_conflict="project_id"
        ).execute()
        return True

    # =========================================================================
    # STAGED PROMPTS (CineProAgent output)
    # =========================================================================

    def save_staged_prompts(
        self, run_id: str, project_id: str, format: str, package: dict
    ) -> bool:
        """Save a StagedPromptPackage from CineProAgent."""
        self.client.table("staged_prompts").upsert(
            {
                "production_run_id": run_id,
                "project_id": project_id,
                "format": format,
                "package": package,
                "updated_at": datetime.now().isoformat(),
            },
            on_conflict="production_run_id",
        ).execute()
        return True

    def get_staged_prompts(self, run_id: str) -> Optional[dict]:
        """Get staged prompts for a production run."""
        return _safe_single(
            self.client.table("staged_prompts")
            .select("*")
            .eq("production_run_id", run_id)
        )

    def get_staged_prompts_by_project(self, project_id: str) -> Optional[dict]:
        """Get the most recent staged prompts for a project."""
        result = (
            self.client.table("staged_prompts")
            .select("*")
            .eq("project_id", project_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None

    def update_staged_prompt_item(
        self, run_id: str, item_path: str, updates: dict
    ) -> bool:
        """Update a single prompt item within the package JSONB.

        item_path format: "frames.0" or "pages.0.panels.1" etc.
        Updates are merged into the item at that path.
        """
        row = self.get_staged_prompts(run_id)
        if not row:
            return False

        package = row.get("package", {})

        # Navigate the path to find and update the item
        parts = item_path.split(".")
        target = package
        for part in parts[:-1]:
            if part.isdigit():
                target = target[int(part)]
            else:
                target = target[part]

        last = parts[-1]
        if last.isdigit():
            item = target[int(last)]
        else:
            item = target[last]

        if isinstance(item, dict):
            item.update(updates)
        else:
            # Direct value replacement
            if last.isdigit():
                target[int(last)] = updates
            else:
                target[last] = updates

        # Save back
        self.client.table("staged_prompts").update({
            "package": package,
            "updated_at": datetime.now().isoformat(),
        }).eq("production_run_id", run_id).execute()
        return True

    def insert_staged_prompt_item(
        self, run_id: str, after_item_path: str, new_item: dict
    ) -> Optional[str]:
        """Insert a new prompt item after the specified path in the package JSONB.

        after_item_path format: "frames.2", "pages.0.panels.1", "scenes.0.frames.3"
        Returns the item_path of the newly inserted item, or None on failure.
        """
        row = self.get_staged_prompts(run_id)
        if not row:
            return None

        package = row.get("package", {})
        parts = after_item_path.split(".")

        # Navigate to the parent array
        target = package
        for part in parts[:-1]:
            if part.isdigit():
                target = target[int(part)]
            else:
                target = target[part]

        last = parts[-1]
        if not last.isdigit():
            return None

        insert_after = int(last)
        if not isinstance(target, list):
            return None

        # Clamp insert position
        insert_at = min(insert_after + 1, len(target))
        target.insert(insert_at, new_item)

        # Renumber items in the array
        self._renumber_items(target, parts)

        # Update totals in package
        self._update_package_totals(package, row.get("format", ""))

        self.client.table("staged_prompts").update({
            "package": package,
            "updated_at": datetime.now().isoformat(),
        }).eq("production_run_id", run_id).execute()

        # Build path of inserted item
        new_path = ".".join(parts[:-1] + [str(insert_at)])
        return new_path

    def delete_staged_prompt_item(
        self, run_id: str, item_path: str
    ) -> bool:
        """Delete a prompt item at the specified path in the package JSONB.

        item_path format: "frames.2", "pages.0.panels.1", "scenes.0.frames.3"
        Renumbers remaining items after deletion.
        """
        row = self.get_staged_prompts(run_id)
        if not row:
            return False

        package = row.get("package", {})
        parts = item_path.split(".")

        # Navigate to the parent array
        target = package
        for part in parts[:-1]:
            if part.isdigit():
                target = target[int(part)]
            else:
                target = target[part]

        last = parts[-1]
        if not last.isdigit():
            return False

        idx = int(last)
        if not isinstance(target, list) or idx >= len(target):
            return False

        target.pop(idx)

        # Renumber items in the array
        self._renumber_items(target, parts)

        # Update totals in package
        self._update_package_totals(package, row.get("format", ""))

        self.client.table("staged_prompts").update({
            "package": package,
            "updated_at": datetime.now().isoformat(),
        }).eq("production_run_id", run_id).execute()
        return True

    def _renumber_items(self, items: list, path_parts: list[str]) -> None:
        """Renumber items in an array after insert/delete.

        Detects the number field from the array context:
        - frames → frame_number
        - panels → panel_number
        - pages → page_number
        """
        # Determine which number field to update based on parent key
        parent_key = ""
        for part in path_parts:
            if not part.isdigit():
                parent_key = part

        number_field = {
            "frames": "frame_number",
            "panels": "panel_number",
            "pages": "page_number",
        }.get(parent_key)

        if number_field:
            for i, item in enumerate(items):
                if isinstance(item, dict):
                    item[number_field] = i + 1

    def _update_package_totals(self, package: dict, format: str) -> None:
        """Recalculate total counts in the package after insert/delete."""
        if format == "storyboard":
            package["total_frames"] = len(package.get("frames", []))
        elif format == "comic":
            pages = package.get("pages", [])
            package["total_pages"] = len(pages)
        elif format == "video":
            scenes = package.get("scenes", [])
            package["total_scenes"] = len(scenes)
            package["total_frames"] = sum(
                len(s.get("frames", [])) for s in scenes
            )


class AsyncDAL:
    """Async wrapper around DAL.

    Every public DAL method becomes a coroutine that runs the underlying
    synchronous Supabase call in a thread pool via asyncio.to_thread().
    This prevents blocking the FastAPI event loop.

    Usage:
        dal = AsyncDAL(client)
        project = await dal.get_project(project_id)

    The sync DAL is still available for callbacks and scripts:
        dal = DAL(client)
    """

    def __init__(self, client: Client):
        self._dal = DAL(client)
        # Expose client and storage for code that accesses them directly
        self.client = self._dal.client
        self.storage = self._dal.storage

    def __getattr__(self, name: str):
        attr = getattr(self._dal, name)
        if callable(attr):
            async def _async_wrapper(*args, **kwargs):
                return await asyncio.to_thread(attr, *args, **kwargs)
            return _async_wrapper
        return attr
