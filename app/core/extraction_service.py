"""Extraction service for entity discovery from story input."""

import logging
from typing import List, Dict, Any
from uuid import UUID

from app.db.supabase import get_supabase_admin

logger = logging.getLogger(__name__)
from app.db.repositories import ProjectRepository, EntityRepository, ExtractionRepository
from app.llm import GrokClient, get_grok_client
from app.llm.prompts import EXTRACTION_SYSTEM, build_extraction_prompt
from app.llm.parsers import parse_extraction_response
from app.models.extraction import ExtractionRequest, ExtractionResult, RichnessAnalysis
from app.config import settings


class ExtractionService:
    """Service for extracting entities from story input."""
    
    def __init__(self):
        client = get_supabase_admin()
        self.project_repo = ProjectRepository(client)
        self.entity_repo = EntityRepository(client)
        self.extraction_repo = ExtractionRepository(client)
        self.grok = get_grok_client()
    
    async def extract(self, request: ExtractionRequest) -> ExtractionResult:
        """Extract entities from input text."""
        import json
        import logging

        logger = logging.getLogger(__name__)

        # Update project with input
        await self.project_repo.update_input(
            request.project_id,
            request.input_text,
            request.input_type
        )
        await self.project_repo.update_status(request.project_id, "extracting")

        # Build prompt
        user_prompt = build_extraction_prompt(request.input_text, request.input_type)

        # Call LLM - use complete() instead of complete_json() for better error handling
        raw_response = await self.grok.complete(
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=settings.EXTRACTION_MAX_TOKENS,
            response_format={"type": "json_object"}
        )

        # Log raw response for debugging
        logger.info(f"Raw extraction response length: {len(raw_response)}")

        # Parse response using the parser which handles malformed JSON
        result = parse_extraction_response(raw_response, str(request.project_id))

        # Save extraction results and get database IDs
        saved_entities = await self.extraction_repo.save_results(request.project_id, result)

        # Update entity IDs in result to match database IDs
        for i, saved in enumerate(saved_entities):
            if i < len(result.entities):
                result.entities[i].id = saved["id"]

        # Update project richness
        await self.project_repo.update_richness(request.project_id, result.richness_score)
        await self.project_repo.update_status(request.project_id, "discovery")

        return result
    
    async def analyze_richness(self, project_id: UUID, input_text: str) -> RichnessAnalysis:
        """Analyze input richness without full extraction."""
        # Quick analysis prompt
        prompt = f"""Analyze this text for world-building richness. Score 0-1 for each category.
        
Text: {input_text[:2000]}...

Return JSON: {{"overall": 0.X, "by_category": {{"CHR": 0.X, "LOC": 0.X, ...}}}}"""
        
        response = await self.grok.complete_json(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200
        )
        
        overall = response.get("overall", 0.5)
        by_category = response.get("by_category", {})
        
        # Determine mode based on richness
        if overall >= 0.7:
            mode = "verification"
        elif overall >= 0.5:
            mode = "assisted"
        elif overall >= 0.3:
            mode = "guided"
        else:
            mode = "building"
        
        return RichnessAnalysis(
            overall_score=overall,
            by_category=by_category,
            mode=mode
        )
    
    async def get_pending(self, project_id: UUID) -> List[Dict[str, Any]]:
        """Get pending extraction results for review."""
        return await self.extraction_repo.get_pending(project_id)
    
    async def accept_entity(self, extraction_id: UUID, project_id: UUID) -> Dict[str, Any]:
        """Accept an extracted entity and create it."""
        from app.models.extraction import ExtractionStatus

        extraction = await self.extraction_repo.get(extraction_id)
        if not extraction:
            raise ValueError("Extraction not found")

        # Create entity from extraction
        from app.models.entity import EntityCreate, ExtractionConfidence

        entity_data = EntityCreate(
            tag=extraction["suggested_tag"],
            category_prefix=extraction["category_prefix"],
            name=extraction["suggested_name"],
            extraction_confidence=ExtractionConfidence.EXPLICIT if extraction["confidence_tier"] == "explicit" else ExtractionConfidence.IMPLIED,
            extraction_source=extraction.get("source_quote")
        )

        entity = await self.entity_repo.create(project_id, entity_data)

        # Update extraction status
        await self.extraction_repo.update_status(extraction_id, ExtractionStatus.ACCEPTED)

        # Update project entity count
        await self._update_project_stats(project_id)

        # Trigger background proposal generation
        from app.core.background_tasks import schedule_proposal_generation
        from uuid import UUID as UUIDType
        entity_id = UUIDType(entity["id"]) if isinstance(entity["id"], str) else entity["id"]
        schedule_proposal_generation(entity_id, project_id)

        return entity

    async def _update_project_stats(self, project_id: UUID) -> None:
        """Update project entity count and completion stats."""
        from app.db.repositories import ProjectRepository

        # Count entities
        entities = await self.entity_repo.list_by_project(project_id)
        entity_count = len(entities)

        # Calculate overall completion
        if entity_count > 0:
            total_completion = sum(e.get("completion_percent", 0) for e in entities)
            overall_completion = total_completion / entity_count
        else:
            overall_completion = 0.0

        # Update project
        project_repo = ProjectRepository(self.entity_repo.client)
        await project_repo.update_completion(project_id, overall_completion, entity_count)
    
    async def reject_entity(self, extraction_id: UUID) -> None:
        """Reject an extracted entity."""
        from app.models.extraction import ExtractionStatus
        await self.extraction_repo.update_status(extraction_id, ExtractionStatus.REJECTED)
    
    async def merge_entity(self, extraction_id: UUID, target_tag: str) -> None:
        """Merge extraction into existing entity."""
        await self.extraction_repo.merge_into(extraction_id, target_tag)

    async def accept_all(self, project_id: UUID) -> int:
        """Accept all pending extractions for a project."""
        from app.models.extraction import ExtractionStatus

        pending = await self.extraction_repo.get_pending(project_id)
        count = 0

        for extraction in pending:
            try:
                await self.accept_entity(UUID(extraction["id"]), project_id)
                count += 1
            except Exception as e:
                logger.warning(f"Failed to accept {extraction['id']}: {e}")

        return count

    async def self_correct_entities(self, project_id: UUID) -> Dict[str, Any]:
        """
        Self-correct entities by detecting and archiving technical/code content.

        Returns:
            Dict with archived_count and archived_entities list
        """
        from app.core.entity_validator import is_technical_entity
        from app.models.extraction import ExtractedEntity, ConfidenceTier

        # Get all entities for project (including to check for tech content)
        entities = await self.entity_repo.list_by_project(project_id)

        archived_entities = []
        for entity in entities:
            # Create a minimal ExtractedEntity for validation
            extracted = ExtractedEntity(
                id=UUID(entity["id"]),
                suggested_tag=entity["tag"],
                category_prefix=entity["category_prefix"],
                suggested_name=entity["name"],
                confidence_tier=ConfidenceTier.EXPLICIT,
                source_quote=entity.get("extraction_source"),
                description=entity.get("foundation_data", {}).get("description")
            )

            is_tech, reason = is_technical_entity(extracted)
            if is_tech:
                await self.entity_repo.archive(UUID(entity["id"]), f"Self-correction: {reason}")
                archived_entities.append({
                    "id": entity["id"],
                    "tag": entity["tag"],
                    "name": entity["name"],
                    "reason": reason
                })
                logger.info(f"Archived technical entity: {entity['tag']} - {reason}")

        # Update project stats after archiving
        if archived_entities:
            await self._update_project_stats(project_id)

        return {
            "archived_count": len(archived_entities),
            "archived_entities": archived_entities
        }

