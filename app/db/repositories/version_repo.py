"""Version repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository


class VersionRepository(BaseRepository):
    """Repository for field version history operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_field_versions")
    
    async def get_for_entity(self, entity_id: UUID, limit: int = 50) -> List[Dict[str, Any]]:
        """Get version history for an entity."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).order("version_number", desc=True).limit(limit).execute()
        return response.data or []
    
    async def get_for_field(self, entity_id: UUID, tab_number: int, field_path: str) -> List[Dict[str, Any]]:
        """Get version history for a specific field."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).eq("tab_number", tab_number).eq("field_path", field_path).order("version_number", desc=True).execute()
        return response.data or []
    
    async def get_next_version_number(self, entity_id: UUID) -> int:
        """Get the next version number for an entity."""
        response = self.client.table(self.table_name).select("version_number").eq("entity_id", str(entity_id)).order("version_number", desc=True).limit(1).execute()
        if response.data and len(response.data) > 0:
            return response.data[0].get("version_number", 0) + 1
        return 1
    
    async def create_version(
        self,
        entity_id: UUID,
        tab_number: int,
        field_path: str,
        old_value: Optional[str],
        new_value: Optional[str],
        change_type: str,
        field_id: Optional[UUID] = None,
        changed_by: str = "user"
    ) -> Dict[str, Any]:
        """Create a new version entry."""
        version_number = await self.get_next_version_number(entity_id)
        
        version_data = {
            "entity_id": str(entity_id),
            "tab_number": tab_number,
            "field_path": field_path,
            "old_value": old_value,
            "new_value": new_value,
            "change_type": change_type,
            "changed_by": changed_by,
            "version_number": version_number
        }
        if field_id:
            version_data["field_id"] = str(field_id)
        
        return await super().create(version_data)
    
    async def restore(self, entity_id: UUID, version_number: int) -> Dict[str, Any]:
        """Restore entity to a previous version."""
        # Get all versions up to the target version
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).lte("version_number", version_number).order("version_number").execute()
        
        # Build the state at that version
        field_states: Dict[str, str] = {}
        for version in response.data or []:
            key = f"{version['tab_number']}.{version['field_path']}"
            field_states[key] = version.get("new_value")
        
        # Apply the restored state
        from app.db.repositories.field_repo import FieldRepository
        field_repo = FieldRepository(self.client)
        
        for key, value in field_states.items():
            parts = key.split(".", 1)
            if len(parts) == 2:
                tab_number = int(parts[0])
                field_path = parts[1]
                from app.models.field import FieldUpdate
                await field_repo.update_field(
                    entity_id, tab_number, field_path,
                    FieldUpdate(field_value=value),
                    source="user_edited"
                )
        
        # Create restore version entry
        await self.create_version(
            entity_id=entity_id,
            tab_number=0,
            field_path="*",
            old_value=None,
            new_value=f"Restored to version {version_number}",
            change_type="restored"
        )
        
        # Return updated entity
        entity_response = self.client.table("gaia_bible_entities").select("*").eq("id", str(entity_id)).execute()
        return entity_response.data[0] if entity_response.data else {}

