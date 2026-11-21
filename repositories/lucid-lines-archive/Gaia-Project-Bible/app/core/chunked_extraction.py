"""Chunked extraction with rolling window for efficient LLM output management.

CANONICAL PREFIXES (from morpheus-notation-bible.md):
CHAR_, LOC_, PROP_, POLITICAL_, SPECIES_, BIOME_, CELESTIAL_, TECH_, STYLE_, CULTURE_
"""

import json
import logging
from typing import List, Dict, Any
from uuid import UUID, uuid4

from app.llm import GrokClient
from app.models.extraction import ExtractedEntity, ExtractionTier, ExtractionResult

logger = logging.getLogger(__name__)

# Lightweight prompt for entity discovery (names only)
DISCOVERY_SYSTEM = """You are a world-building analyst. Identify ALL entities from the narrative.

## Categories and Prefixes (use EXACTLY these prefixes):
- CHAR_: Characters (people, beings with agency)
- LOC_: Locations (places, regions, buildings, geographical features)
- PROP_: Props (items, artifacts, technology, objects)
- POLITICAL_: Political entities (organizations, factions, governments, institutions)
- SPECIES_: Species (creatures, monsters, animals, races)
- BIOME_: Biomes (ecosystems, climate zones, natural environments)
- CELESTIAL_: Celestial bodies (stars, moons, planets, cosmic entities)
- TECH_: Tech/Magic (technology, magic systems, supernatural abilities)
- STYLE_: Styles (architectural, fashion, artistic styles)
- CULTURE_: Cultures (cultural groups, traditions, practices)

Return JSON with entity list:
{
  "entities": [
    {"tag": "[CHAR_MEI]", "name": "Mei", "category": "CHAR_", "quote": "brief source quote"},
    {"tag": "[LOC_JADE_PAVILION]", "name": "The Jade Pavilion", "category": "LOC_", "quote": "brief source quote"},
    ...
  ],
  "richness_score": 0.8
}
Be thorough. List ALL entities found."""

# Verbose prompt for entity enrichment (batch of entities)
ENRICH_SYSTEM = """You are a world-building analyst. Provide VERBOSE details for the specified entities.

For EACH entity, provide:
- description: 2-4 sentence narrative description
- inferred_details: Object with logically deduced attributes
- relationships: Array of connections (e.g., "[CHAR_MEI] -> loves -> [CHAR_LIN]")
- narrative_role: Story function (protagonist, setting, symbol, etc.)
- visual_details: Physical description for production
- emotional_tone: Mood/atmosphere evoked

Return JSON:
{
  "entities": [
    {
      "tag": "[CHAR_MEI]",
      "description": "...",
      "inferred_details": {...},
      "relationships": [...],
      "narrative_role": "...",
      "visual_details": "...",
      "emotional_tone": "..."
    }
  ]
}
Be VERBOSE and THOROUGH with inferences."""


class ChunkedExtractor:
    """Extracts entities in chunks to manage output size."""
    
    def __init__(self, grok: GrokClient, chunk_size: int = 5):
        self.grok = grok
        self.chunk_size = chunk_size
    
    async def extract(self, input_text: str, input_type: str, project_id: str) -> ExtractionResult:
        """Extract entities using chunked approach."""
        
        # Phase 1: Discover all entities (lightweight)
        logger.info("Phase 1: Entity discovery...")
        entities_basic = await self._discover_entities(input_text, input_type)
        logger.info(f"Discovered {len(entities_basic)} entities")
        
        if not entities_basic:
            return ExtractionResult(
                project_id=project_id,
                extraction_run_id=uuid4(),
                entities=[],
                richness_score=0.0,
                richness_breakdown={}
            )
        
        # Phase 2: Enrich entities in chunks
        logger.info(f"Phase 2: Enriching in chunks of {self.chunk_size}...")
        enriched_entities = []
        
        for i in range(0, len(entities_basic), self.chunk_size):
            chunk = entities_basic[i:i + self.chunk_size]
            logger.info(f"  Enriching chunk {i//self.chunk_size + 1}: {[e['tag'] for e in chunk]}")
            
            enriched = await self._enrich_chunk(input_text, chunk)
            enriched_entities.extend(enriched)
        
        # Build final result
        richness = self._calculate_richness(enriched_entities)
        
        return ExtractionResult(
            project_id=project_id,
            extraction_run_id=uuid4(),
            entities=enriched_entities,
            richness_score=richness["overall"],
            richness_breakdown=richness["by_category"]
        )
    
    async def _discover_entities(self, input_text: str, input_type: str) -> List[Dict[str, Any]]:
        """Phase 1: Quick discovery of all entity names."""
        prompt = f"""Analyze this {input_type} and list ALL world-building entities:

{input_text}

List every character, location, object, concept mentioned. Be thorough."""
        
        try:
            response = await self.grok.complete(
                messages=[
                    {"role": "system", "content": DISCOVERY_SYSTEM},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=2000,
                response_format={"type": "json_object"}
            )
            data = json.loads(response)
            return data.get("entities", [])
        except Exception as e:
            logger.error(f"Discovery failed: {e}")
            return []

