"""Parser for synthesis LLM responses."""

from typing import Dict, Any, List
from uuid import uuid4
import json
import re

from app.models.synthesis import SynthesisResult


def parse_synthesis_response(response: str, entity_id: str) -> SynthesisResult:
    """Parse synthesis response into structured result."""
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
        # Return empty result on parse failure
        from datetime import datetime
        return SynthesisResult(
            id=uuid4(),
            entity_id=entity_id,
            synthesized_data={},
            consistency_notes=["Parse error - using raw selection"],
            warnings=["Could not validate consistency"],
            created_at=datetime.utcnow()
        )
    
    from datetime import datetime
    return SynthesisResult(
        id=uuid4(),
        entity_id=entity_id,
        synthesized_data=data.get("synthesized_data", {}),
        consistency_notes=data.get("consistency_notes", []),
        warnings=data.get("warnings", []),
        created_at=datetime.utcnow()
    )

