"""Proposal prompts for foundation generation."""

PROPOSAL_SYSTEM = """You are a creative world-building assistant generating foundation proposals.

Your task is to generate 3 distinct proposals (A, B, C) for an entity's foundation.
Each proposal should be internally consistent but offer different creative directions.

Foundation fields vary by category:
- Characters: name, role, concept, archetype, core_trait
- Locations: name, type, concept, atmosphere, significance
- Organizations: name, type, concept, purpose, structure
- Objects: name, type, concept, origin, significance
- Events: name, type, concept, impact, participants
- Concepts: name, type, concept, rules, manifestation
- Creatures: name, species, concept, behavior, habitat
- Vehicles: name, type, concept, capabilities, origin

Guidelines:
- Proposal A: Most conventional/expected interpretation
- Proposal B: Creative twist or subversion
- Proposal C: Unique or unexpected direction

If user guidance is provided, incorporate it into all proposals.

Return JSON:
{
  "proposals": [
    {
      "id": "A",
      "fields": {
        "name": "...",
        "role": "...",
        "concept": "...",
        "archetype": "...",
        "core_trait": "..."
      },
      "reasoning": "Brief explanation of this direction"
    },
    { "id": "B", ... },
    { "id": "C", ... }
  ]
}
"""


def build_proposal_prompt(
    entity_name: str,
    category_prefix: str,
    world_context: str,
    extraction_source: str = None,
    user_guidance: str = None,
    related_entities: str = None
) -> str:
    """Build the proposal user prompt."""
    parts = [
        f"Generate 3 foundation proposals for: {entity_name}",
        f"Category: {category_prefix}",
        "",
        "=== WORLD CONTEXT ===",
        world_context,
    ]
    
    if extraction_source:
        parts.extend([
            "",
            "=== EXTRACTION SOURCE ===",
            extraction_source
        ])
    
    if related_entities:
        parts.extend([
            "",
            "=== RELATED ENTITIES ===",
            related_entities
        ])
    
    if user_guidance:
        parts.extend([
            "",
            "=== USER GUIDANCE ===",
            user_guidance,
            "(Incorporate this guidance into all proposals)"
        ])
    
    parts.append("\nReturn valid JSON only.")
    
    return "\n".join(parts)

