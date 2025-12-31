"""Parser for extraction LLM responses."""

from typing import Dict, Any, List
from uuid import uuid4
import json
import re

from app.models.extraction import ExtractedEntity, ExtractionTier, ExtractionResult


def normalize_canonical_tag(tag: str) -> str:
    """
    Normalize a tag to canonical format: [PREFIX_NAME]
    - Wrapped in square brackets
    - ALL UPPERCASE
    - Underscores separate words (no spaces, hyphens, special chars)

    Examples:
        "CHAR_Mei" -> "[CHAR_MEI]"
        "[CHAR_Lord Zhang]" -> "[CHAR_LORD_ZHANG]"
        "LOC_jade-pavilion" -> "[LOC_JADE_PAVILION]"
    """
    if not tag:
        return ""

    # Remove existing brackets
    tag = tag.strip()
    if tag.startswith("["):
        tag = tag[1:]
    if tag.endswith("]"):
        tag = tag[:-1]

    # Split into prefix and name
    parts = tag.split("_", 1)
    if len(parts) < 2:
        return f"[{tag.upper()}]"

    prefix = parts[0].upper() + "_"
    name = parts[1]

    # Normalize name: replace non-alphanumeric with underscore, uppercase
    name = re.sub(r'[^a-zA-Z0-9]+', '_', name)
    name = name.upper().strip('_')
    name = re.sub(r'_+', '_', name)  # Collapse multiple underscores

    return f"[{prefix}{name}]"


def normalize_relationship(rel: str) -> str:
    """
    Normalize a relationship string to use canonical tags.
    Format: [TAG_A] -> relation -> [TAG_B]

    Examples:
        "CHAR_Mei -> loves -> CHAR_Lin" -> "[CHAR_MEI] -> loves -> [CHAR_LIN]"
        "[CHAR_Mei] -> serves -> [POLITICAL_Iron Lotus]" -> "[CHAR_MEI] -> serves -> [POLITICAL_IRON_LOTUS]"
    """
    if not rel or not isinstance(rel, str):
        return rel if rel else ""

    # Pattern: TAG -> relation -> TAG
    pattern = r'(\[?[A-Za-z]+_[A-Za-z0-9_\s]+\]?)\s*->\s*([^->]+)\s*->\s*(\[?[A-Za-z]+_[A-Za-z0-9_\s]+\]?)'
    match = re.match(pattern, rel.strip())

    if match:
        tag_a = normalize_canonical_tag(match.group(1))
        relation = match.group(2).strip()
        tag_b = normalize_canonical_tag(match.group(3))
        return f"{tag_a} -> {relation} -> {tag_b}"

    return rel


def repair_truncated_json(response: str) -> str:
    """Attempt to repair truncated JSON by closing open structures."""
    # Find the last complete entity by looking for the pattern of a closing brace
    # followed by either a comma and opening brace, or end of array

    # Find all positions where an entity ends (} followed by , or ])
    last_complete_pos = -1
    brace_depth = 0
    bracket_depth = 0
    in_string = False
    escaped = False

    for i, char in enumerate(response):
        if escaped:
            escaped = False
            continue
        if char == '\\':
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue

        if char == '{':
            brace_depth += 1
        elif char == '}':
            brace_depth -= 1
            # If we just closed an entity (depth goes from 2 to 1 inside entities array)
            if brace_depth == 1:
                last_complete_pos = i + 1
        elif char == '[':
            bracket_depth += 1
        elif char == ']':
            bracket_depth -= 1

    # If we found a complete entity, truncate there
    if last_complete_pos > 0:
        response = response[:last_complete_pos]

    # Remove trailing comma
    response = re.sub(r',\s*$', '', response.strip())

    # Add richness data if missing
    if '"richness_score"' not in response:
        response += '], "richness_score": 0.75, "richness_breakdown": {"CHR": 1.0, "LOC": 0.9, "OBJ": 0.8}}'
    else:
        # Just close the structure
        open_braces = response.count('{') - response.count('}')
        open_brackets = response.count('[') - response.count(']')
        response += ']' * max(0, open_brackets)
        response += '}' * max(0, open_braces)

    return response


def parse_extraction_response(response: str, project_id: str) -> ExtractionResult:
    """Parse extraction response into structured result with deduplication."""
    import logging
    logger = logging.getLogger(__name__)

    # Try to extract JSON from response
    data = None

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
        # Try to repair truncated JSON
        try:
            repaired = repair_truncated_json(response)
            data = json.loads(repaired)
        except json.JSONDecodeError:
            logger.error("[parse_extraction] Failed to parse JSON response")
            # Return empty result on parse failure
            return ExtractionResult(
                project_id=project_id,
                extraction_run_id=uuid4(),
                entities=[],
                richness_score=0.0,
                richness_breakdown={}
            )

    entities = []
    seen_tags = set()  # Track seen tags for deduplication

    logger.info(f"[parse_extraction] Processing {len(data.get('entities', []))} raw entities")

    for entity_data in data.get("entities", []):
        try:
            tier = ExtractionTier.EXPLICIT if entity_data.get("confidence_tier") == "explicit" else ExtractionTier.IMPLIED

            # Parse verbose fields
            inferred_details = entity_data.get("inferred_details")
            relationships = entity_data.get("relationships")

            # Normalize relationships to use canonical tags
            if isinstance(relationships, list):
                relationships = [normalize_relationship(r) for r in relationships]

            # Normalize tag to canonical format: [PREFIX_NAME] ALL CAPS
            raw_tag = entity_data.get("suggested_tag", "")
            raw_tag = normalize_canonical_tag(raw_tag)

            # DEDUPLICATION: Skip if we've already seen this tag
            if raw_tag in seen_tags:
                logger.warning(f"[parse_extraction] Skipping duplicate tag: {raw_tag}")
                continue
            seen_tags.add(raw_tag)

            # Normalize category_prefix - ensure trailing underscore and uppercase
            category_prefix = entity_data.get("category_prefix", "").upper()
            if category_prefix and not category_prefix.endswith("_"):
                category_prefix = f"{category_prefix}_"

            entity = ExtractedEntity(
                id=uuid4(),
                suggested_tag=raw_tag,
                category_prefix=category_prefix,
                suggested_name=entity_data.get("suggested_name", ""),
                confidence_tier=tier,
                confidence_score=entity_data.get("confidence_score"),
                source_quote=entity_data.get("source_quote"),
                # Verbose fields
                description=entity_data.get("description"),
                inferred_details=inferred_details if isinstance(inferred_details, dict) else None,
                relationships=relationships if isinstance(relationships, list) else None,
                narrative_role=entity_data.get("narrative_role"),
                visual_details=entity_data.get("visual_details"),
                emotional_tone=entity_data.get("emotional_tone")
            )
            entities.append(entity)
            logger.info(f"[parse_extraction] Added entity: {raw_tag} ({category_prefix})")
        except Exception as e:
            logger.error(f"[parse_extraction] Failed to parse entity: {e}")
            continue

    logger.info(f"[parse_extraction] Final count: {len(entities)} unique entities (removed {len(data.get('entities', [])) - len(entities)} duplicates)")

    return ExtractionResult(
        project_id=project_id,
        extraction_run_id=uuid4(),
        entities=entities,
        richness_score=data.get("richness_score", 0.0),
        richness_breakdown=data.get("richness_breakdown", {})
    )

