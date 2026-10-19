"""Synthesis service for foundation lock-in."""

from typing import Dict, Any
from uuid import UUID

from app.db.supabase import get_supabase_admin
from app.db.repositories import EntityRepository, FieldRepository, ProposalRepository
from app.llm import GrokClient, get_grok_client, ContextBuilder
from app.llm.prompts import SYNTHESIS_SYSTEM, build_synthesis_prompt
from app.llm.parsers import parse_synthesis_response
from app.models.synthesis import SynthesisRequest, SynthesisResult
from app.models.proposal import SelectionType
from app.config import settings


class SynthesisService:
    """Service for synthesizing and locking in foundation data."""
    
    def __init__(self):
        client = get_supabase_admin()
        self.entity_repo = EntityRepository(client)
        self.field_repo = FieldRepository(client)
        self.proposal_repo = ProposalRepository(client)
        self.grok = get_grok_client()
        self.context_builder = ContextBuilder()
    
    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        """Synthesize and lock in foundation data."""
        # Get entity
        entity = await self.entity_repo.get(request.entity_id)
        if not entity:
            raise ValueError("Entity not found")
        
        # Build context
        world_context = await self.context_builder.build_world_context(entity["project_id"])
        related_context = await self.context_builder.build_related_context(
            request.entity_id,
            entity["project_id"]
        )
        
        # Build prompt
        user_prompt = build_synthesis_prompt(
            entity_name=entity["name"],
            category_prefix=entity["category_prefix"],
            selection_data=request.selection,
            selection_type=request.selection_type,
            world_context=world_context,
            related_entities=related_context
        )
        
        # Call LLM (deep layer for consistency)
        response = await self.grok.deep_complete(
            messages=[
                {"role": "system", "content": SYNTHESIS_SYSTEM},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=settings.SYNTHESIS_MAX_TOKENS
        )
        
        # Parse response
        result = parse_synthesis_response(response, str(request.entity_id))
        
        # Lock in foundation data
        await self.entity_repo.complete_foundation(
            request.entity_id,
            result.synthesized_data
        )
        
        # Create foundation fields (Tab 1)
        for field_path, value in result.synthesized_data.items():
            from app.models.field import FieldUpdate
            await self.field_repo.update_field(
                entity_id=request.entity_id,
                tab_number=1,
                field_path=field_path,
                update=FieldUpdate(field_value=str(value) if value else None),
                source="ai_generated"
            )
        
        return result
    
    async def quick_synthesize(self, entity_id: UUID, selection_data: Dict[str, Any]) -> SynthesisResult:
        """Quick synthesis without full LLM pass (for simple selections)."""
        # Get entity
        entity = await self.entity_repo.get(entity_id)
        if not entity:
            raise ValueError("Entity not found")
        
        # Lock in foundation data directly
        await self.entity_repo.complete_foundation(entity_id, selection_data)
        
        # Create foundation fields
        for field_path, value in selection_data.items():
            from app.models.field import FieldUpdate
            await self.field_repo.update_field(
                entity_id=entity_id,
                tab_number=1,
                field_path=field_path,
                update=FieldUpdate(field_value=str(value) if value else None),
                source="ai_generated"
            )
        
        from datetime import datetime
        return SynthesisResult(
            id=entity_id,
            entity_id=entity_id,
            synthesized_data=selection_data,
            consistency_notes=["Quick synthesis - no consistency check"],
            warnings=[],
            created_at=datetime.utcnow()
        )

