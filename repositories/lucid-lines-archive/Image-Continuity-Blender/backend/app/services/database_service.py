"""
Database Service

Handles all Supabase database operations for projects, frames, references, and analyses.
"""

from typing import Optional
from uuid import uuid4
from datetime import datetime

from ..core.supabase import get_supabase_client
from ..models.entities import Project, Frame, ReferenceSheet


class DatabaseService:
    """Service for Supabase database operations."""

    _client = None

    def __init__(self):
        pass

    @property
    def client(self):
        """Lazy initialization of Supabase client."""
        if DatabaseService._client is None:
            DatabaseService._client = get_supabase_client()
        return DatabaseService._client

    # ==================== PROJECTS ====================

    async def create_project(self, name: str, description: Optional[str] = None, script_content: Optional[str] = None) -> Project:
        """Create a new project."""
        data = {
            "name": name,
            "description": description,
            "script_content": script_content,
            "status": "active",
            "frame_count": 0,
            "reference_count": 0
        }

        result = self.client.table("icb_projects").insert(data).execute()
        row = result.data[0]

        return Project(
            id=row["id"],
            name=row["name"],
            description=row.get("description"),
            script_content=row.get("script_content"),
            folder_path=f"projects/{row['id']}",  # Virtual path in storage
            status=row.get("status", "active"),
            frame_count=row.get("frame_count", 0),
            reference_count=row.get("reference_count", 0),
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")),
            updated_at=datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
        )

    async def get_project(self, project_id: str) -> Optional[Project]:
        """Get a project by ID."""
        result = self.client.table("icb_projects").select("*").eq("id", project_id).execute()

        if not result.data:
            return None

        row = result.data[0]
        return self._row_to_project(row)

    async def list_projects(self) -> list[Project]:
        """List all projects."""
        result = self.client.table("icb_projects").select("*").order("created_at", desc=True).execute()
        return [self._row_to_project(row) for row in result.data]

    async def update_project(self, project_id: str, **updates) -> Optional[Project]:
        """Update a project."""
        updates["updated_at"] = datetime.utcnow().isoformat()
        result = self.client.table("icb_projects").update(updates).eq("id", project_id).execute()

        if not result.data:
            return None

        return self._row_to_project(result.data[0])

    def _row_to_project(self, row: dict) -> Project:
        """Convert database row to Project model."""
        return Project(
            id=row["id"],
            name=row["name"],
            description=row.get("description"),
            script_content=row.get("script_content"),
            folder_path=f"projects/{row['id']}",
            status=row.get("status", "active"),
            frame_count=row.get("frame_count", 0),
            reference_count=row.get("reference_count", 0),
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")),
            updated_at=datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
        )

    # ==================== FRAMES ====================

    async def create_frame(self, frame: Frame) -> Frame:
        """Create a new frame record."""
        data = {
            "project_id": frame.production_id,
            "scene_number": frame.scene_number,
            "frame_number": frame.frame_number,
            "frame_in_scene": frame.frame_in_scene,
            "suffix": frame.suffix,
            "file_path": frame.file_path,
            "storage_path": frame.file_path,  # Will be updated after upload
            "original_filename": frame.original_filename,
            "status": frame.status,
            "entities_detected": frame.entities_detected
        }

        result = self.client.table("icb_frames").insert(data).execute()
        row = result.data[0]

        return self._row_to_frame(row)

    async def get_frames_by_project(self, project_id: str) -> list[Frame]:
        """Get all frames for a project."""
        result = self.client.table("icb_frames").select("*").eq("project_id", project_id).order("frame_number").execute()
        return [self._row_to_frame(row) for row in result.data]

    async def update_frame(self, frame_id: str, **updates) -> Optional[Frame]:
        """Update a frame."""
        result = self.client.table("icb_frames").update(updates).eq("id", frame_id).execute()

        if not result.data:
            return None

        return self._row_to_frame(result.data[0])

    def _row_to_frame(self, row: dict) -> Frame:
        """Convert database row to Frame model."""
        return Frame(
            id=row["id"],
            production_id=row["project_id"],
            scene_number=row["scene_number"],
            frame_number=row["frame_number"],
            frame_in_scene=row.get("frame_in_scene", 0),
            suffix=row.get("suffix"),
            file_path=row["file_path"],
            file_url=row.get("storage_path"),
            original_filename=row.get("original_filename"),
            status=row.get("status", "pending"),
            entities_detected=row.get("entities_detected") or [],
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
        )

    # ==================== REFERENCES ====================

    async def create_reference(self, ref: ReferenceSheet) -> ReferenceSheet:
        """Create a new reference sheet record."""
        data = {
            "project_id": ref.production_id,
            "entity_id": ref.entity_id,
            "entity_type": ref.entity_type,
            "display_name": ref.display_name,
            "file_path": ref.file_path,
            "storage_path": ref.file_path,
            "original_filename": ref.original_filename,
            "attributes": ref.attributes.model_dump() if hasattr(ref.attributes, 'model_dump') else ref.attributes
        }

        result = self.client.table("icb_reference_sheets").insert(data).execute()
        return self._row_to_reference(result.data[0])

    async def get_references_by_project(self, project_id: str) -> list[ReferenceSheet]:
        """Get all references for a project."""
        result = self.client.table("icb_reference_sheets").select("*").eq("project_id", project_id).execute()
        return [self._row_to_reference(row) for row in result.data]

    def _row_to_reference(self, row: dict) -> ReferenceSheet:
        """Convert database row to ReferenceSheet model."""
        return ReferenceSheet(
            id=row["id"],
            production_id=row["project_id"],
            entity_id=row["entity_id"],
            entity_type=row["entity_type"],
            display_name=row.get("display_name"),
            file_path=row["file_path"],
            file_url=row.get("storage_path"),
            original_filename=row.get("original_filename"),
            attributes=row.get("attributes"),
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
        )

    # ==================== STORAGE ====================

    async def upload_file(self, bucket: str, path: str, file_data: bytes, content_type: str = "image/png") -> str:
        """Upload a file to Supabase Storage."""
        result = self.client.storage.from_(bucket).upload(
            path,
            file_data,
            {"content-type": content_type}
        )

        # Get public URL
        url = self.client.storage.from_(bucket).get_public_url(path)
        return url

    async def get_file_url(self, bucket: str, path: str) -> str:
        """Get signed URL for a file."""
        result = self.client.storage.from_(bucket).create_signed_url(path, 3600)
        return result.get("signedURL", "")

    async def increment_frame_count(self, project_id: str, count: int = 1) -> None:
        """Increment the frame count for a project."""
        project = await self.get_project(project_id)
        if project:
            new_count = (project.frame_count or 0) + count
            await self.update_project(project_id, frame_count=new_count)

    async def increment_reference_count(self, project_id: str, count: int = 1) -> None:
        """Increment the reference count for a project."""
        project = await self.get_project(project_id)
        if project:
            new_count = (project.reference_count or 0) + count
            await self.update_project(project_id, reference_count=new_count)

