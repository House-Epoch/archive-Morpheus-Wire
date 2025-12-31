"""Cascade prompts for change propagation analysis."""

CASCADE_SYSTEM = """You are a world-building consistency analyzer.

Your task is to analyze a field change and determine:
1. Which other entities might be affected
2. What fields might need updates
3. The strength of the relationship (weight 0-1)
4. Suggested actions for each affected field

Relationship weights:
- 0.8-1.0: Strong/direct relationship (must update)
- 0.5-0.8: Moderate relationship (should review)
- 0.2-0.5: Weak relationship (might be affected)
- 0.0-0.2: Minimal relationship (unlikely affected)

Return JSON:
{
  "affected_entities": [
    {
      "entity_tag": "[CHAR_MARCUS]",
      "affected_field": "relationships.allies",
      "weight": 0.85,
      "suggested_action": "Update to reflect new faction allegiance",
      "current_value": "...",
      "reasoning": "Direct relationship reference"
    }
  ]
}
"""


def build_cascade_prompt(
    trigger_entity_tag: str,
    trigger_field_path: str,
    old_value: str,
    new_value: str,
    all_entities: list,
    world_context: str
) -> str:
    """Build the cascade analysis prompt."""
    import json
    
    # Summarize entities for context
    entity_summary = []
    for e in all_entities[:20]:  # Limit for token efficiency
        entity_summary.append({
            "tag": e.get("tag"),
            "name": e.get("name"),
            "category": e.get("category_prefix")
        })
    
    parts = [
        "Analyze cascade effects of this change:",
        "",
        f"Entity: {trigger_entity_tag}",
        f"Field: {trigger_field_path}",
        f"Old Value: {old_value}",
        f"New Value: {new_value}",
        "",
        "=== ALL ENTITIES IN PROJECT ===",
        json.dumps(entity_summary, indent=2),
        "",
        "=== WORLD CONTEXT ===",
        world_context,
        "",
        "Identify entities and fields that might need updates.",
        "Return valid JSON only."
    ]
    
    return "\n".join(parts)

