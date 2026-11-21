"""Parser for proposal LLM responses."""

from typing import Dict, Any, List
from uuid import uuid4
import json
import re

from app.models.proposal import Proposal, ProposalSet


def parse_proposal_response(response: str, entity_id: str, user_guidance: str = None) -> ProposalSet:
    """Parse proposal response into structured result."""
    # Try to extract JSON from response
    try:
        # Handle markdown code blocks
        if "```json" in response:
            match = re.search(r"```json\s*(.*?)\s*```", response, re.DOTALL)
            if match:
                response = match.group(1)
        elif "```" in response:
            match = re.search(r"```\s*(.*?)\s*```", response, re.DOTALL)
            if match:
                response = match.group(1)
        
        data = json.loads(response)
    except json.JSONDecodeError:
        # Return empty proposals on parse failure
        return ProposalSet(
            id=uuid4(),
            entity_id=entity_id,
            proposals=[
                Proposal(id="A", fields={}, reasoning="Parse error"),
                Proposal(id="B", fields={}, reasoning="Parse error"),
                Proposal(id="C", fields={}, reasoning="Parse error")
            ],
            user_guidance=user_guidance,
            created_at=None
        )
    
    proposals = []
    for proposal_data in data.get("proposals", []):
        try:
            proposal = Proposal(
                id=proposal_data.get("id", ""),
                fields=proposal_data.get("fields", {}),
                reasoning=proposal_data.get("reasoning")
            )
            proposals.append(proposal)
        except Exception:
            continue
    
    # Ensure we have exactly 3 proposals
    while len(proposals) < 3:
        proposals.append(Proposal(
            id=chr(ord("A") + len(proposals)),
            fields={},
            reasoning="Fallback proposal"
        ))
    
    from datetime import datetime
    return ProposalSet(
        id=uuid4(),
        entity_id=entity_id,
        proposals=proposals[:3],
        user_guidance=user_guidance,
        generation_context=data.get("generation_context"),
        created_at=datetime.utcnow()
    )

