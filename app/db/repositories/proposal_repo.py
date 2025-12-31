"""Proposal repository for database operations."""

from typing import Optional, List, Dict, Any
from uuid import UUID
from supabase import Client

from app.db.repositories.base import BaseRepository
from app.models.proposal import ProposalSelection


class ProposalRepository(BaseRepository):
    """Repository for foundation proposal operations."""
    
    def __init__(self, client: Client):
        super().__init__(client, "gaia_bible_foundation_proposals")
    
    async def get_latest(self, entity_id: UUID) -> Optional[Dict[str, Any]]:
        """Get the latest proposal set for an entity."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).order("created_at", desc=True).limit(1).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    
    async def get_all(self, entity_id: UUID) -> List[Dict[str, Any]]:
        """Get all proposal sets for an entity."""
        response = self.client.table(self.table_name).select("*").eq("entity_id", str(entity_id)).order("created_at", desc=True).execute()
        return response.data or []
    
    async def create(
        self, 
        entity_id: UUID, 
        proposals: List[Dict[str, Any]], 
        user_guidance: Optional[str] = None,
        generation_context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a new proposal set."""
        proposal_data = {
            "entity_id": str(entity_id),
            "proposals": proposals,
            "user_guidance": user_guidance,
            "generation_context": generation_context
        }
        return await super().create(proposal_data)
    
    async def record_selection(self, selection: ProposalSelection) -> Dict[str, Any]:
        """Record user's selection on a proposal set."""
        update_data = {
            "selected_proposal_id": selection.selected_id,
            "selection_type": selection.selection_type.value
        }
        if selection.merged_from:
            update_data["merged_from"] = selection.merged_from
        if selection.custom_input:
            update_data["custom_input"] = selection.custom_input
        
        return await super().update(selection.proposal_set_id, update_data)

