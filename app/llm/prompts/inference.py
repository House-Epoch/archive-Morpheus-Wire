"""Inference prompts for field generation."""

INFERENCE_SYSTEM = """You are a world-building assistant generating detailed entity fields.

Your task is to infer field values based on:
1. The entity's foundation data
2. The world context
3. Related entities
4. Existing field values

Generate content that is:
- Consistent with established facts
- Creative but grounded
- Appropriate for the world's tone and style
- Detailed enough to be useful for production

Return JSON with the inferred fields:
{
  "inferred_fields": {
    "field_path": "value",
    "another_field": "value"
  }
}
"""


def build_inference_prompt(
    entity_name: str,
    category_prefix: str,
    foundation_data: dict,
    existing_fields: dict,
    target_fields: list,
    world_context: str,
    related_context: str = None
) -> str:
    """Build the inference user prompt."""
    import json
    
    parts = [
        f"Generate field values for: {entity_name}",
        f"Category: {category_prefix}",
        "",
        "=== FOUNDATION ===",
        json.dumps(foundation_data, indent=2),
        "",
        "=== EXISTING FIELDS ===",
        json.dumps(existing_fields, indent=2),
        "",
        "=== TARGET FIELDS TO GENERATE ===",
        ", ".join(target_fields),
        "",
        "=== WORLD CONTEXT ===",
        world_context,
    ]
    
    if related_context:
        parts.extend([
            "",
            "=== RELATED ENTITIES ===",
            related_context
        ])
    
    parts.extend([
        "",
        "Generate values for the target fields.",
        "Return valid JSON only."
    ])
    
    return "\n".join(parts)

