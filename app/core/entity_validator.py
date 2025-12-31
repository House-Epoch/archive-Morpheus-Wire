"""Entity validation and self-correction for extraction results."""

import re
import logging
from typing import List, Tuple, Set
from app.models.extraction import ExtractedEntity

logger = logging.getLogger(__name__)

# Technical terms that indicate code/development content was extracted
TECH_INDICATORS: Set[str] = {
    # File extensions
    ".tsx", ".ts", ".js", ".jsx", ".py", ".css", ".html", ".json", ".md",
    # Development terms
    "localhost", "api", "endpoint", "cors", "hmr", "webpack", "vite",
    "react", "next.js", "nextjs", "typescript", "javascript", "python",
    "npm", "node", "package", "module", "import", "export", "async",
    "await", "function", "const", "let", "var", "class", "interface",
    # Framework/library terms
    "component", "hook", "useState", "useEffect", "router", "middleware",
    "supabase", "prisma", "postgres", "mongodb", "redis", "docker",
    # HTTP/API terms
    "http", "https", "get", "post", "put", "patch", "delete", "fetch",
    "request", "response", "header", "body", "json", "xml",
    # Dev tools
    "devtools", "console", "debug", "error", "warning", "log",
    # Common code patterns
    "apiclient", "apikey", "env", "config", "settings", "utils",
}

# Patterns that strongly indicate technical content
TECH_PATTERNS = [
    r"^[a-z]+\.[a-z]{2,4}$",  # file.ext pattern
    r"localhost:\d+",  # localhost:port
    r"/api/v\d+/",  # API versioning
    r"^\[?[A-Z]+_[A-Z_]+\]?$",  # CODE_CONSTANT pattern (but not entity tags)
    r"^[a-z]+[A-Z][a-z]+",  # camelCase
    r"^use[A-Z]",  # React hooks
]

# Valid world-building categories
VALID_CATEGORIES = {
    "CHAR_", "LOC_", "PROP_", "POLITICAL_", "SPECIES_",
    "BIOME_", "CELESTIAL_", "TECH_", "STYLE_", "CULTURE_"
}


def is_technical_entity(entity: ExtractedEntity) -> Tuple[bool, str]:
    """
    Check if an extracted entity appears to be technical/code content.
    
    Returns:
        Tuple of (is_technical, reason)
    """
    name_lower = entity.suggested_name.lower()
    tag_lower = entity.suggested_tag.lower()
    
    # Check for file extension patterns in name
    if re.search(r"\.[a-z]{2,4}$", name_lower):
        return True, f"Name contains file extension: {entity.suggested_name}"
    
    # Check for technical indicators in name
    for indicator in TECH_INDICATORS:
        if indicator in name_lower:
            return True, f"Name contains technical term: {indicator}"
    
    # Check for technical patterns
    for pattern in TECH_PATTERNS:
        if re.search(pattern, entity.suggested_name, re.IGNORECASE):
            return True, f"Name matches technical pattern: {pattern}"
    
    # Check source quote for code patterns
    if entity.source_quote:
        quote_lower = entity.source_quote.lower()
        code_indicators = ["import ", "export ", "const ", "function ", "async ", "await ", "=>", "();"]
        for indicator in code_indicators:
            if indicator in quote_lower:
                return True, f"Source quote contains code: {indicator}"
    
    # Check description for technical content
    if entity.description:
        desc_lower = entity.description.lower()
        tech_desc_terms = ["api", "endpoint", "server", "client", "http", "request", "response", "component"]
        tech_count = sum(1 for term in tech_desc_terms if term in desc_lower)
        if tech_count >= 3:
            return True, f"Description contains multiple technical terms ({tech_count})"
    
    return False, ""


def filter_technical_entities(entities: List[ExtractedEntity]) -> Tuple[List[ExtractedEntity], List[Tuple[ExtractedEntity, str]]]:
    """
    Filter out technical entities from extraction results.
    
    Returns:
        Tuple of (valid_entities, filtered_entities_with_reasons)
    """
    valid = []
    filtered = []
    
    for entity in entities:
        is_tech, reason = is_technical_entity(entity)
        if is_tech:
            logger.warning(f"Filtering technical entity: {entity.suggested_tag} - {reason}")
            filtered.append((entity, reason))
        else:
            valid.append(entity)
    
    if filtered:
        logger.info(f"Filtered {len(filtered)} technical entities from {len(entities)} total")
    
    return valid, filtered


def validate_entity_category(entity: ExtractedEntity) -> bool:
    """Validate that entity has a valid category prefix."""
    return entity.category_prefix in VALID_CATEGORIES


def sanitize_entity_name(name: str) -> str:
    """Sanitize entity name to remove technical artifacts."""
    # Remove file extensions
    name = re.sub(r"\.[a-z]{2,4}$", "", name, flags=re.IGNORECASE)
    # Remove common prefixes
    name = re.sub(r"^(use|get|set|fetch|handle)", "", name, flags=re.IGNORECASE)
    return name.strip()

