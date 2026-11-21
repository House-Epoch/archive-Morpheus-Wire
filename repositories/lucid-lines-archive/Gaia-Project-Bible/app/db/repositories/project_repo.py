"""Project repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.project import Project, ProjectCreate, ProjectUpdate, WorldConfig


class ProjectRepository(BaseRepository):
    """Repository for project operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_projects")
    
    async def list_by_user(self, user_id: UUID) -> List[Dict[str, Any]]:
        """List all projects for a user."""
        response = self.client.table(self.table_name).select("*").eq("user_id", str(user_id)).order("created_at", desc=True).execute()
        return response.data or []
    
    async def create(self, user_id: UUID, data: ProjectCreate) -> Dict[str, Any]:
        """Create a new project."""
        project_data = {
            "user_id": str(user_id),
            "name": data.name,
            "description": data.description,
            "world_config": {},
            "status": "input"
        }
        return await super().create(project_data)
    
    async def update(self, project_id: UUID, data: ProjectUpdate) -> Dict[str, Any]:
        """Update project settings."""
        update_data = {}
        if data.name is not None:
            update_data["name"] = data.name
        if data.description is not None:
            update_data["description"] = data.description
        if data.status is not None:
            update_data["status"] = data.status.value
        if data.world_config is not None:
            update_data["world_config"] = data.world_config.model_dump()
        return await super().update(project_id, update_data)
    
    async def update_world_config(self, project_id: UUID, config: WorldConfig) -> Dict[str, Any]:
        """Update world configuration."""
        return await super().update(project_id, {"world_config": config.model_dump()})
    
    async def update_input(self, project_id: UUID, input_text: str, input_type: str) -> Dict[str, Any]:
        """Update project input text and type."""
        return await super().update(project_id, {
            "original_input": input_text,
            "input_type": input_type
        })
    
    async def update_status(self, project_id: UUID, status: str) -> Dict[str, Any]:
        """Update project status."""
        return await super().update(project_id, {"status": status})
    
    async def update_richness(self, project_id: UUID, score: float) -> Dict[str, Any]:
        """Update richness score."""
        return await super().update(project_id, {"richness_score": score})
    
    async def update_completion(self, project_id: UUID, completion: float, entity_count: int) -> Dict[str, Any]:
        """Update overall completion and entity count."""
        return await super().update(project_id, {
            "overall_completion": completion,
            "entity_count": entity_count
        })

