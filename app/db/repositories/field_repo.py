"""Field repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.field import FieldUpdate


class FieldRepository(BaseRepository):
    """Repository for entity field operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_entity_fields")
    
    async def get_all_for_entity(self, entity_id: UUID) -> Dict[str, Any]:
        """Get all fields for an entity organized by tab."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).order("tab_number").execute()
        
        fields_by_tab: Dict[str, Any] = {}
        for field in response.data or []:
            tab = str(field.get("tab_number", 0))
            if tab not in fields_by_tab:
                fields_by_tab[tab] = {}
            fields_by_tab[tab][field.get("field_path", "")] = field
        
        return fields_by_tab
    
    async def get_for_tab(self, entity_id: UUID, tab_number: int) -> List[Dict[str, Any]]:
        """Get all fields for a specific tab."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).eq("tab_number", tab_number).execute()
        return response.data or []
    
    async def get_field(self, entity_id: UUID, tab_number: int, field_path: str) -> Optional[Dict[str, Any]]:
        """Get a specific field."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).eq("tab_number", tab_number).eq("field_path", field_path).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    
    async def get_field_value(self, entity_id: UUID, tab_number: int, field_path: str) -> Optional[str]:
        """Get just the value of a specific field."""
        field = await self.get_field(entity_id, tab_number, field_path)
        if field:
            return field.get("field_value") or field.get("field_value_json")
        return None
    
    async def get_tab_values(self, entity_id: UUID, tab_number: int) -> Dict[str, Any]:
        """Get all field values for a tab as a dict."""
        fields = await self.get_for_tab(entity_id, tab_number)
        return {f.get("field_path", ""): f.get("field_value") or f.get("field_value_json") for f in fields}
    
    async def update_field(
        self, 
        entity_id: UUID, 
        tab_number: int, 
        field_path: str, 
        update: FieldUpdate,
        source: str = "user_edited"
    ) -> Dict[str, Any]:
        """Update or create a field."""
        existing = await self.get_field(entity_id, tab_number, field_path)
        
        field_data = {
            "entity_id": str(entity_id),
            "tab_number": tab_number,
            "field_path": field_path,
            "source": source,
            "stale": False
        }
        
        if update.field_value is not None:
            field_data["field_value"] = update.field_value
        if update.field_value_json is not None:
            field_data["field_value_json"] = update.field_value_json
        
        if existing:
            response = self.client.table(self.table_name).update(field_data).eq("id", existing["id"]).execute()
        else:
            response = self.client.table(self.table_name).insert(field_data).execute()
        
        return response.data[0] if response.data else {}
    
    async def bulk_update(self, entity_id: UUID, updates: List[Dict[str, Any]], source: str = "ai_generated") -> List[Dict[str, Any]]:
        """Bulk update multiple fields."""
        results = []
        for update in updates:
            result = await self.update_field(
                entity_id,
                update.get("tab_number", 1),
                update.get("field_path", ""),
                FieldUpdate(field_value=update.get("value")),
                source=source
            )
            results.append(result)
        return results
    
    async def mark_stale(self, entity_id: UUID, field_paths: List[str]) -> int:
        """Mark fields as stale."""
        count = 0
        for path in field_paths:
            parts = path.split(".", 1)
            if len(parts) == 2:
                tab_number = int(parts[0])
                field_path = parts[1]
                self.client.table(self.table_name).update({"stale": True}).eq("entity_id", str(entity_id)).eq("tab_number", tab_number).eq("field_path", field_path).execute()
                count += 1
        return count

