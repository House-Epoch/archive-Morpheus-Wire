"""Cascade repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.cascade import CascadeSummary


class CascadeRepository(BaseRepository):
    """Repository for cascade notification operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_cascade_notifications")
    
    async def get_pending(self, project_id: UUID) -> List[Dict[str, Any]]:
        """Get pending cascade notifications for a project."""
        response = self.client.table(self.table_name).select("*").eq("project_id", str(project_id)).eq("status", "pending").order("weight", desc=True).execute()
        return response.data or []
    
    async def get_pending_full(self, project_id: UUID) -> List[Dict[str, Any]]:
        """Get pending cascades with entity details."""
        # Get cascades
        cascades = await self.get_pending(project_id)
        
        # Enrich with entity tags
        for cascade in cascades:
            trigger_entity = self.client.table("gaia_bible_entities").select("tag").eq("id", cascade.get("trigger_entity_id")).execute()
            affected_entity = self.client.table("gaia_bible_entities").select("tag").eq("id", cascade.get("affected_entity_id")).execute()
            
            cascade["trigger_entity_tag"] = trigger_entity.data[0]["tag"] if trigger_entity.data else ""
            cascade["affected_entity_tag"] = affected_entity.data[0]["tag"] if affected_entity.data else ""
        
        return cascades
    
    async def count_pending(self, project_id: UUID) -> int:
        """Count pending cascades for a project."""
        response = self.client.table(self.table_name).select("*", count="exact").eq("project_id", str(project_id)).eq("status", "pending").execute()
        return response.count or 0
    
    async def get_summary(self, project_id: UUID) -> CascadeSummary:
        """Get summary of cascade notifications."""
        pending = await self.get_pending(project_id)
        
        by_entity: Dict[str, int] = {}
        high_priority = 0
        
        for cascade in pending:
            tag = cascade.get("affected_entity_tag", "unknown")
            by_entity[tag] = by_entity.get(tag, 0) + 1
            if cascade.get("weight", 0) >= 0.8:
                high_priority += 1
        
        return CascadeSummary(
            total_pending=len(pending),
            by_entity=by_entity,
            high_priority=high_priority
        )
    
    async def create_notification(
        self,
        project_id: UUID,
        trigger_entity_id: UUID,
        trigger_field_path: str,
        trigger_old_value: Optional[str],
        trigger_new_value: Optional[str],
        affected_entity_id: UUID,
        affected_field_path: str,
        affected_current_value: Optional[str],
        suggested_action: str,
        weight: float
    ) -> Dict[str, Any]:
        """Create a new cascade notification."""
        notification_data = {
            "project_id": str(project_id),
            "trigger_entity_id": str(trigger_entity_id),
            "trigger_field_path": trigger_field_path,
            "trigger_old_value": trigger_old_value,
            "trigger_new_value": trigger_new_value,
            "affected_entity_id": str(affected_entity_id),
            "affected_field_path": affected_field_path,
            "affected_current_value": affected_current_value,
            "suggested_action": suggested_action,
            "weight": weight,
            "status": "pending"
        }
        return await super().create(notification_data)
    
    async def update_status(self, notification_id: UUID, status: str) -> Dict[str, Any]:
        """Update notification status."""
        update_data = {"status": status}
        if status in ["applied", "dismissed"]:
            update_data["resolved_at"] = "now()"
        return await super().update(notification_id, update_data)
    
    async def bulk_update_status(self, notification_ids: List[UUID], status: str) -> int:
        """Bulk update notification statuses."""
        for nid in notification_ids:
            await self.update_status(nid, status)
        return len(notification_ids)

