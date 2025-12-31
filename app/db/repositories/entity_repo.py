"""Entity repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.entity import EntityCreate, EntityUpdate, EntityStatus
from app.models.extraction import ExtractedEntity


class EntityRepository(BaseRepository):
    """Repository for entity operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_entities")
    
    async def list_by_project(
        self,
        project_id: UUID,
        category_prefix: Optional[str] = None,
        status: Optional[str] = None,
        include_archived: bool = False
    ) -> List[Dict[str, Any]]:
        """List entities in a project with optional filters."""
        query = self.client.table(self.table_name).select("*").eq("project_id", str(project_id))
        if category_prefix:
            query = query.eq("category_prefix", category_prefix)
        if status:
            query = query.eq("status", status)
        if not include_archived:
            query = query.is_("archived_at", "null")
        response = query.order("name").execute()
        return response.data or []

    async def archive(self, entity_id: UUID, reason: str) -> Dict[str, Any]:
        """Archive an entity (soft delete)."""
        from datetime import datetime, timezone
        return await super().update(entity_id, {
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "archive_reason": reason
        })

    async def archive_many(self, entity_ids: List[UUID], reason: str) -> int:
        """Archive multiple entities."""
        from datetime import datetime, timezone
        archived_at = datetime.now(timezone.utc).isoformat()
        count = 0
        for entity_id in entity_ids:
            await super().update(entity_id, {
                "archived_at": archived_at,
                "archive_reason": reason
            })
            count += 1
        return count

    async def unarchive(self, entity_id: UUID) -> Dict[str, Any]:
        """Restore an archived entity."""
        return await super().update(entity_id, {
            "archived_at": None,
            "archive_reason": None
        })
    
    async def get_by_tag(self, project_id: UUID, tag: str) -> Optional[Dict[str, Any]]:
        """Get entity by tag within a project."""
        response = self.client.table(self.table_name).select("*").eq("project_id", str(project_id)).eq("tag", tag).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    
    async def create(self, project_id: UUID, data: EntityCreate) -> Dict[str, Any]:
        """Create a new entity."""
        entity_data = {
            "project_id": str(project_id),
            "tag": data.tag,
            "category_prefix": data.category_prefix,
            "name": data.name,
            "extraction_confidence": data.extraction_confidence.value if data.extraction_confidence else "manual",
            "extraction_source": data.extraction_source,
            "status": "pending"
        }
        return await super().create(entity_data)
    
    async def create_from_extraction(self, project_id: UUID, extracted: ExtractedEntity) -> Dict[str, Any]:
        """Create entity from extraction result."""
        entity_data = {
            "project_id": str(project_id),
            "tag": extracted.suggested_tag,
            "category_prefix": extracted.category_prefix,
            "name": extracted.suggested_name,
            "extraction_confidence": extracted.confidence_tier.value,
            "extraction_source": extracted.source_quote,
            "status": "pending"
        }
        return await super().create(entity_data)
    
    async def update(self, entity_id: UUID, data: EntityUpdate) -> Dict[str, Any]:
        """Update entity."""
        update_data = {}
        if data.name is not None:
            update_data["name"] = data.name
        if data.tag is not None:
            update_data["tag"] = data.tag
        if data.status is not None:
            update_data["status"] = data.status.value
        return await super().update(entity_id, update_data)
    
    async def update_status(self, entity_id: UUID, status: str) -> Dict[str, Any]:
        """Update entity status."""
        return await super().update(entity_id, {"status": status})

    async def update_raw(self, entity_id: UUID, data: Dict[str, Any]) -> Dict[str, Any]:
        """Update entity with raw data dict (for internal use)."""
        return await super().update(entity_id, data)
    
    async def complete_foundation(self, entity_id: UUID, foundation_data: Dict[str, Any]) -> Dict[str, Any]:
        """Mark foundation complete with data."""
        return await super().update(entity_id, {
            "foundation_complete": True,
            "foundation_data": foundation_data,
            "status": "building"
        })
    
    async def recalculate_completion(self, entity_id: UUID) -> Dict[str, Any]:
        """Recalculate entity completion percentage based on schema-defined fields."""
        import logging
        logger = logging.getLogger(__name__)

        # Get entity to know its category
        entity = await self.get(entity_id)
        if not entity:
            logger.error(f"[recalculate_completion] Entity not found: {entity_id}")
            return {}

        category_prefix = entity.get("category_prefix", "")
        logger.info(f"[recalculate_completion] Entity: {entity.get('name')} ({category_prefix})")

        # Get schema for this category to know expected fields
        from app.schemas.category_schemas import get_schema_for_category
        schema = get_schema_for_category(category_prefix)

        if not schema:
            logger.warning(f"[recalculate_completion] No schema for category: {category_prefix}")
            return await super().update(entity_id, {"completion_percent": 0.0})

        # Count total expected fields from schema (excluding tab 1 foundation)
        total_expected = 0
        for tab_num, tab_info in schema.get("tabs", {}).items():
            if tab_num == 1:  # Skip foundation tab
                continue
            total_expected += len(tab_info.get("fields", []))

        logger.info(f"[recalculate_completion] Total expected fields (tabs 2+): {total_expected}")

        if total_expected == 0:
            return await super().update(entity_id, {"completion_percent": 0.0})

        # Get all fields for entity
        fields_response = self.client.table("gaia_bible_entity_fields").select("*").eq("entity_id", str(entity_id)).execute()
        fields = fields_response.data or []

        # Count filled fields (excluding tab 1)
        filled = 0
        for f in fields:
            tab_num = f.get("tab_number", 0)
            if tab_num == 1:  # Skip foundation tab
                continue
            value = f.get("field_value") or f.get("field_value_json")
            if value and str(value).strip():
                filled += 1

        completion = filled / total_expected
        logger.info(f"[recalculate_completion] Filled: {filled}/{total_expected} = {completion:.1%}")

        # Update status based on completion
        new_status = entity.get("status", "pending")
        if completion >= 1.0:
            new_status = "complete"
        elif completion > 0 and entity.get("foundation_complete"):
            new_status = "building"

        return await super().update(entity_id, {
            "completion_percent": completion,
            "status": new_status
        })
    
    async def count_by_category(self, project_id: UUID) -> Dict[str, int]:
        """Count entities by category in a project."""
        response = self.client.table(self.table_name).select("category_prefix").eq("project_id", str(project_id)).execute()
        counts: Dict[str, int] = {}
        for row in response.data or []:
            cat = row.get("category_prefix", "")
            counts[cat] = counts.get(cat, 0) + 1
        return counts
    
    async def count_incomplete(self, project_id: UUID) -> int:
        """Count incomplete entities in a project."""
        response = self.client.table(self.table_name).select("*", count="exact").eq("project_id", str(project_id)).neq("status", "complete").execute()
        return response.count or 0
    
    async def merge(self, source_id: UUID, target_id: UUID) -> Dict[str, Any]:
        """Merge source entity into target."""
        # Get both entities
        source = await self.get(source_id)
        target = await self.get(target_id)
        
        if not source or not target:
            raise ValueError("Entity not found")
        
        # Merge foundation data
        merged_foundation = {**source.get("foundation_data", {}), **target.get("foundation_data", {})}
        
        # Update target with merged data
        await super().update(target_id, {"foundation_data": merged_foundation})
        
        # Delete source
        await self.delete(source_id)
        
        return await self.get(target_id)

