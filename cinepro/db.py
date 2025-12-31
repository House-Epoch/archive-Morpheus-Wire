"""
CineProAgent - Supabase Database Client
Handles all database operations for sessions, API calls, and outputs.
"""

from typing import Optional
from datetime import datetime
from supabase import create_client, Client
from .config import settings
from .models import SessionStatus


class SupabaseClient:
    """Async-compatible Supabase client for CineProAgent."""
    
    def __init__(self):
        self.client: Optional[Client] = None
        self._initialized = False
    
    def _ensure_client(self) -> Client:
        """Lazily initialize the Supabase client."""
        if not self._initialized:
            if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_KEY:
                raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
            self.client = create_client(
                settings.SUPABASE_URL,
                settings.SUPABASE_SERVICE_KEY
            )
            self._initialized = True
        return self.client
    
    async def create_session(
        self,
        user_id: str,
        input_type: str,
        input_content: str,
        generators_requested: list[str],
        project_id: Optional[str] = None
    ) -> dict:
        """Create a new generation session."""
        import hashlib

        client = self._ensure_client()
        input_hash = hashlib.sha256(input_content.encode()).hexdigest()

        data = {
            "user_id": user_id,
            "input_type": input_type,
            "input_content": input_content,
            "input_hash": input_hash,
            "generators_requested": generators_requested,
            "status": SessionStatus.PENDING.value
        }

        if project_id:
            data["project_id"] = project_id

        result = client.table("cinepro_sessions").insert(data).execute()

        return result.data[0] if result.data else {}
    
    async def update_session_status(
        self,
        session_id: str,
        status: SessionStatus
    ) -> None:
        """Update session status."""
        client = self._ensure_client()
        client.table("cinepro_sessions").update({
            "status": status.value
        }).eq("id", session_id).execute()
    
    async def update_session_staged(
        self,
        session_id: str,
        staged_json: dict
    ) -> None:
        """Update session with staged output."""
        client = self._ensure_client()
        client.table("cinepro_sessions").update({
            "staged_json": staged_json
        }).eq("id", session_id).execute()
    
    async def complete_session(
        self,
        session_id: str,
        total_cost: float
    ) -> None:
        """Mark session as completed."""
        client = self._ensure_client()
        client.table("cinepro_sessions").update({
            "status": SessionStatus.COMPLETED.value,
            "total_cost": total_cost,
            "completed_at": datetime.utcnow().isoformat()
        }).eq("id", session_id).execute()
    
    async def fail_session(
        self,
        session_id: str,
        error_message: str
    ) -> None:
        """Mark session as failed."""
        client = self._ensure_client()
        client.table("cinepro_sessions").update({
            "status": SessionStatus.FAILED.value,
            "error_message": error_message
        }).eq("id", session_id).execute()
    
    async def get_session(self, session_id: str) -> Optional[dict]:
        """Get session by ID."""
        client = self._ensure_client()
        result = client.table("cinepro_sessions").select("*").eq("id", session_id).execute()
        return result.data[0] if result.data else None
    
    async def get_user_sessions(
        self,
        user_id: str,
        limit: int = 20,
        offset: int = 0
    ) -> list[dict]:
        """Get sessions for a user."""
        client = self._ensure_client()
        result = client.table("cinepro_sessions")\
            .select("*")\
            .eq("user_id", user_id)\
            .order("created_at", desc=True)\
            .range(offset, offset + limit - 1)\
            .execute()
        return result.data or []
    
    async def save_output(
        self,
        session_id: str,
        generator_type: str,
        content_json: dict,
        content_markdown: str
    ) -> dict:
        """Save generator output."""
        client = self._ensure_client()
        result = client.table("cinepro_outputs").insert({
            "session_id": session_id,
            "generator_type": generator_type,
            "content_json": content_json,
            "content_markdown": content_markdown,
            "char_count": len(content_markdown)
        }).execute()
        return result.data[0] if result.data else {}
    
    async def get_session_outputs(self, session_id: str) -> list[dict]:
        """Get all outputs for a session."""
        client = self._ensure_client()
        result = client.table("cinepro_outputs")\
            .select("*")\
            .eq("session_id", session_id)\
            .execute()
        return result.data or []

    # ==================== Project Methods ====================

    async def create_project(
        self,
        user_id: str,
        name: str,
        description: str = "",
        settings: dict = None
    ) -> dict:
        """Create a new CinePro project for a user."""
        client = self._ensure_client()
        result = client.table("cinepro_projects").insert({
            "user_id": user_id,
            "name": name,
            "description": description,
            "settings": settings or {},
            "status": "active"
        }).execute()
        return result.data[0] if result.data else {}

    async def get_project(self, project_id: str) -> Optional[dict]:
        """Get project by ID."""
        client = self._ensure_client()
        result = client.table("cinepro_projects")\
            .select("*")\
            .eq("id", project_id)\
            .execute()
        return result.data[0] if result.data else None

    async def get_user_projects(
        self,
        user_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> list[dict]:
        """Get all projects for a user."""
        client = self._ensure_client()
        result = client.table("cinepro_projects")\
            .select("*")\
            .eq("user_id", user_id)\
            .order("updated_at", desc=True)\
            .range(offset, offset + limit - 1)\
            .execute()
        return result.data or []

    async def update_project(
        self,
        project_id: str,
        updates: dict
    ) -> dict:
        """Update a project."""
        client = self._ensure_client()
        updates["updated_at"] = datetime.utcnow().isoformat()
        result = client.table("cinepro_projects")\
            .update(updates)\
            .eq("id", project_id)\
            .execute()
        return result.data[0] if result.data else {}

    async def delete_project(self, project_id: str) -> bool:
        """Delete a project (soft delete by setting status to 'deleted')."""
        client = self._ensure_client()
        result = client.table("cinepro_projects")\
            .update({"status": "deleted", "updated_at": datetime.utcnow().isoformat()})\
            .eq("id", project_id)\
            .execute()
        return bool(result.data)

    async def get_project_sessions(
        self,
        project_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> list[dict]:
        """Get all sessions for a project."""
        client = self._ensure_client()
        result = client.table("cinepro_sessions")\
            .select("*")\
            .eq("project_id", project_id)\
            .order("created_at", desc=True)\
            .range(offset, offset + limit - 1)\
            .execute()
        return result.data or []

    async def increment_project_stats(
        self,
        project_id: str,
        cost: float
    ) -> None:
        """Increment project session count and total cost."""
        client = self._ensure_client()
        # Get current values
        project = await self.get_project(project_id)
        if project:
            client.table("cinepro_projects").update({
                "session_count": (project.get("session_count") or 0) + 1,
                "total_cost": float(project.get("total_cost") or 0) + cost,
                "updated_at": datetime.utcnow().isoformat()
            }).eq("id", project_id).execute()

