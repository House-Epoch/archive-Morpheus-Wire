"""Extraction repository for database operations."""

import logging
from typing import Optional, List, Dict, Any, Set
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.extraction import ExtractionResult, ExtractionStatus

logger = logging.getLogger(__name__)


class ExtractionRepository(BaseRepository):
    """Repository for extraction result operations."""

    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_extraction_results")

    async def get_pending(self, project_id: UUID) -> List[Dict[str, Any]]:
        """Get pending extraction results for a project."""
        response = self.client.table(self.table_name).select("*").eq("project_id", str(project_id)).eq("status", "pending").order("confidence_score", desc=True).execute()
        return response.data or []

    async def get_by_run(self, extraction_run_id: UUID) -> List[Dict[str, Any]]:
        """Get all results from a specific extraction run."""
        response = self.client.table(self.table_name).select("*").eq("extraction_run_id", str(extraction_run_id)).execute()
        return response.data or []

    async def get_existing_tags(self, project_id: UUID) -> Set[str]:
        """Get all existing tags for a project (from both extraction results and entities)."""
        existing_tags = set()

        # Get tags from extraction results
        extraction_response = self.client.table(self.table_name).select("suggested_tag").eq("project_id", str(project_id)).execute()
        for row in extraction_response.data or []:
            if row.get("suggested_tag"):
                existing_tags.add(row["suggested_tag"])

        # Get tags from entities
        entity_response = self.client.table("gaia_bible_entities").select("tag").eq("project_id", str(project_id)).execute()
        for row in entity_response.data or []:
            if row.get("tag"):
                existing_tags.add(row["tag"])

        logger.info(f"[get_existing_tags] Found {len(existing_tags)} existing tags for project {project_id}")
        return existing_tags

    async def save_results(self, project_id: UUID, result: ExtractionResult) -> List[Dict[str, Any]]:
        """Save extraction results with all verbose fields, skipping duplicates."""
        # Get existing tags to avoid duplicates
        existing_tags = await self.get_existing_tags(project_id)

        saved = []
        skipped = 0

        for entity in result.entities:
            # Skip if tag already exists
            if entity.suggested_tag in existing_tags:
                logger.warning(f"[save_results] Skipping duplicate tag: {entity.suggested_tag}")
                skipped += 1
                continue

            # Add to existing tags to prevent duplicates within this batch
            existing_tags.add(entity.suggested_tag)

            data = {
                "project_id": str(project_id),
                "extraction_run_id": str(result.extraction_run_id),
                "suggested_tag": entity.suggested_tag,
                "category_prefix": entity.category_prefix,
                "suggested_name": entity.suggested_name,
                "confidence_tier": entity.confidence_tier.value,
                "confidence_score": entity.confidence_score,
                "source_quote": entity.source_quote,
                "status": "pending",
                # Verbose fields - use direct attribute access
                "description": entity.description,
                "inferred_details": entity.inferred_details if entity.inferred_details else {},
                "relationships": entity.relationships if entity.relationships else [],
                "narrative_role": entity.narrative_role,
                "visual_details": entity.visual_details,
                "emotional_tone": entity.emotional_tone,
            }

            try:
                response = self.client.table(self.table_name).insert(data).execute()
                if response.data:
                    saved.append(response.data[0])
                    logger.info(f"[save_results] Saved: {entity.suggested_tag}")
            except Exception as e:
                logger.error(f"[save_results] Failed to save {entity.suggested_tag}: {e}")

        logger.info(f"[save_results] Saved {len(saved)} entities, skipped {skipped} duplicates")
        return saved
    
    async def update_status(self, extraction_id: UUID, status: ExtractionStatus) -> Dict[str, Any]:
        """Update extraction result status."""
        return await super().update(extraction_id, {"status": status.value})
    
    async def merge_into(self, extraction_id: UUID, target_tag: str) -> Dict[str, Any]:
        """Mark extraction as merged into another entity."""
        return await super().update(extraction_id, {
            "status": "merged",
            "merged_into_tag": target_tag
        })

