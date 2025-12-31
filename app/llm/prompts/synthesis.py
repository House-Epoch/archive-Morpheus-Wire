"""Synthesis prompts for foundation lock-in."""

SYNTHESIS_SYSTEM = """You are a world-building consistency checker and synthesizer.

Your task is to take a user's foundation selection and:
1. Validate internal consistency
2. Check for conflicts with existing world data
3. Synthesize the final foundation data
4. Note any warnings or suggestions

You ensure all foundation data is coherent and fits the established world.

Return JSON:
{
  "synthesized_data": {
    "name": "...",
    "role": "...",
    "concept": "...",
    "archetype": "...",
    "core_trait": "..."
  },
  "consistency_notes": [
    "This aligns well with the established tech level",
    "The role complements existing character dynamics"
  ],
  "warnings": [
    "Consider how this interacts with [related entity]"
  ]
}
"""


def build_synthesis_prompt(
    entity_name: str,
    category_prefix: str,
    selection_data: dict,
    selection_type: str,
    world_context: str,
    related_entities: str = None
) -> str:
    """Build the synthesis user prompt."""
    import json
    
    parts = [
        f"Synthesize foundation for: {entity_name}",
        f"Category: {category_prefix}",
        f"Selection type: {selection_type}",
        "",
        "=== SELECTED DATA ===",
        json.dumps(selection_data, indent=2),
        "",
        "=== WORLD CONTEXT ===",
        world_context,
    ]
    
    if related_entities:
        parts.extend([
            "",
            "=== RELATED ENTITIES ===",
            related_entities
        ])
    
    parts.extend([
        "",
        "Validate consistency and synthesize the final foundation.",
        "Return valid JSON only."
    ])
    
    return "\n".join(parts)

