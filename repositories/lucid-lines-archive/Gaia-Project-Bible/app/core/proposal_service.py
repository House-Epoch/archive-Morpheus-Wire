"""Proposal service for foundation generation."""

import logging
from typing import Optional, Dict, Any
from uuid import UUID

from app.db.supabase import get_supabase_admin

logger = logging.getLogger(__name__)
from app.db.repositories import EntityRepository, ProposalRepository
from app.llm import GrokClient, get_grok_client, ContextBuilder
from app.llm.prompts import PROPOSAL_SYSTEM, build_proposal_prompt
from app.llm.parsers import parse_proposal_response
from app.models.proposal import ProposalRequest, ProposalSet, ProposalSelection
from app.config import settings


class ProposalService:
    """Service for generating foundation proposals."""
    
    def __init__(self):
        client = get_supabase_admin()
        self.entity_repo = EntityRepository(client)
        self.proposal_repo = ProposalRepository(client)
        self.grok = get_grok_client()
        self.context_builder = ContextBuilder()
    
    async def generate_proposals(self, request: ProposalRequest) -> ProposalSet:
        """Generate 3 foundation proposals for an entity."""
        # Get entity
        entity = await self.entity_repo.get(request.entity_id)
        if not entity:
            raise ValueError("Entity not found")
        
        # Check for existing proposals if not refreshing
        if not request.refresh:
            existing = await self.proposal_repo.get_latest(request.entity_id)
            if existing:
                from datetime import datetime
                return ProposalSet(
                    id=existing["id"],
                    entity_id=request.entity_id,
                    proposals=existing.get("proposals", []),
                    user_guidance=existing.get("user_guidance"),
                    generation_context=existing.get("generation_context"),
                    created_at=datetime.fromisoformat(existing["created_at"]) if existing.get("created_at") else datetime.utcnow()
                )
        
        # Build context
        world_context = await self.context_builder.build_world_context(entity["project_id"])
        related_context = await self.context_builder.build_related_context(
            request.entity_id, 
            entity["project_id"]
        )
        
        # Build prompt
        user_prompt = build_proposal_prompt(
            entity_name=entity["name"],
            category_prefix=entity["category_prefix"],
            world_context=world_context,
            extraction_source=entity.get("extraction_source"),
            user_guidance=request.user_guidance,
            related_entities=related_context
        )
        
        # Call LLM (fast layer)
        response = await self.grok.fast_complete(
            messages=[
                {"role": "system", "content": PROPOSAL_SYSTEM},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=settings.PROPOSAL_MAX_TOKENS
        )
        
        # Parse response
        proposal_set = parse_proposal_response(
            response,
            str(request.entity_id),
            request.user_guidance
        )
        
        # Save proposals
        try:
            proposals_data = [p.model_dump() for p in proposal_set.proposals]
            logger.info(f"[generate] Saving {len(proposals_data)} proposals for entity {request.entity_id}")
            saved = await self.proposal_repo.create(
                entity_id=request.entity_id,
                proposals=proposals_data,
                user_guidance=request.user_guidance,
                generation_context={"world_context": world_context[:500]}
            )
            logger.debug(f"[generate] Save result: {saved}")

            if saved and saved.get("id"):
                proposal_set.id = saved["id"]
            else:
                logger.warning(f"[generate] Failed to save proposals for entity {request.entity_id}")
        except Exception as e:
            logger.error(f"[generate] Error saving proposals: {e}", exc_info=True)

        return proposal_set
    
    async def get_proposals(self, entity_id: UUID) -> Optional[ProposalSet]:
        """Get latest proposals for an entity."""
        existing = await self.proposal_repo.get_latest(entity_id)
        if not existing:
            return None
        
        from datetime import datetime
        return ProposalSet(
            id=existing["id"],
            entity_id=entity_id,
            proposals=existing.get("proposals", []),
            user_guidance=existing.get("user_guidance"),
            generation_context=existing.get("generation_context"),
            created_at=datetime.fromisoformat(existing["created_at"]) if existing.get("created_at") else datetime.utcnow()
        )
    
    async def record_selection(self, selection: ProposalSelection) -> Dict[str, Any]:
        """Record user's selection from proposals."""
        return await self.proposal_repo.record_selection(selection)

