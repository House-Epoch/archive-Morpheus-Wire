"""Parser for cascade LLM responses."""

from typing import Dict, Any, List
import json
import re


def parse_cascade_response(response: str) -> List[Dict[str, Any]]:
    """Parse cascade response into list of affected entities."""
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
        return []
    
    affected = []
    for entity_data in data.get("affected_entities", []):
        try:
            affected.append({
                "entity_tag": entity_data.get("entity_tag", ""),
                "affected_field": entity_data.get("affected_field", ""),
                "weight": float(entity_data.get("weight", 0.5)),
                "suggested_action": entity_data.get("suggested_action", ""),
                "current_value": entity_data.get("current_value"),
                "reasoning": entity_data.get("reasoning", "")
            })
        except Exception:
            continue
    
    return affected

