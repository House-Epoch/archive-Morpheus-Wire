"""
Lucid Lines AI - Entity Extractor
Extracts characters, locations, props, and other entities from text using LLM.
"""

import logging
from typing import Dict, List, Any, Optional

from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper
from ...handlers.prompt_loader import PromptLoader

logger = logging.getLogger(__name__)


class EntityExtractor:
    """
    Extracts story entities from text using LLM analysis.
    Identifies characters, locations, factions, props, and their attributes.
    """
    
    def __init__(self, llm_handler: LLMHandler):
        self.llm = llm_handler
        self.json_wrapper = JSONWrapper()
        self.prompt_loader = PromptLoader()
    
    async def extract_from_pitch(self, pitch_text: str) -> Dict[str, Any]:
        """
        Extract entities from a story pitch.
        Returns structured world bible data.
        """
        prompt = self._build_pitch_extraction_prompt(pitch_text)
        
        response = await self.llm.generate(
            prompt=prompt,
            model="gemini_flash",  # Use Gemini for structure analysis
            max_tokens=4000
        )
        
        # Parse JSON from response
        result = self.json_wrapper.extract_json(response)
        
        if not result:
            logger.error("Failed to extract entities from pitch")
            return self._empty_world_bible()
        
        return self._normalize_world_bible(result)
    
    async def extract_from_script(
        self,
        parsed_script: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Extract entities from a parsed script.
        Uses the script structure to identify entities.
        """
        # Start with characters and locations from parsing
        characters = []
        locations = []
        
        # Create basic character entries from parsed names
        for char_name in parsed_script.get("all_characters", []):
            characters.append({
                "name": char_name,
                "type": "unknown",  # Will be determined by analysis
                "role": "",
                "description": "",
            })
        
        # Create basic location entries
        for loc_name in parsed_script.get("all_locations", []):
            locations.append({
                "name": loc_name,
                "type": "unknown",
                "description": "",
            })
        
        # Use LLM to enrich the entities
        if characters or locations:
            enriched = await self._enrich_entities(
                characters=characters,
                locations=locations,
                script_context=self._get_script_context(parsed_script)
            )
            return enriched
        
        return self._empty_world_bible()
    
    async def _enrich_entities(
        self,
        characters: List[Dict],
        locations: List[Dict],
        script_context: str
    ) -> Dict[str, Any]:
        """Use LLM to enrich entity data with details."""
        prompt = self._build_enrichment_prompt(
            characters, locations, script_context
        )
        
        response = await self.llm.generate(
            prompt=prompt,
            model="gemini_flash",
            max_tokens=4000
        )
        
        result = self.json_wrapper.extract_json(response)
        
        if not result:
            # Return basic structure if enrichment fails
            return {
                "characters": characters,
                "locations": locations,
                "factions": [],
                "props": [],
            }
        
        return self._normalize_world_bible(result)
    
    def _build_pitch_extraction_prompt(self, pitch: str) -> str:
        """Build prompt for extracting entities from a pitch."""
        return f"""Analyze this story pitch and extract all story elements.

STORY PITCH:
{pitch}

Extract and return a JSON object with this structure:
{{
  "characters": [
    {{
      "name": "Character Name",
      "type": "major|supporting|minor",
      "role": "Their role in the story",
      "description": "Brief description",
      "personality_traits": ["trait1", "trait2"],
      "goals": ["goal1"],
      "conflicts": ["conflict1"]
    }}
  ],
  "locations": [
    {{
      "name": "Location Name",
      "type": "major|minor",
      "description": "Description of the place",
      "atmosphere": "The mood/feeling of this place"
    }}
  ],
  "factions": [
    {{
      "name": "Faction Name",
      "description": "What this group is about",
      "goals": ["goal1"]
    }}
  ],
  "props": [
    {{
      "name": "Important Object",
      "type": "major|minor",
      "description": "Why it matters",
      "significance": "Its role in the story"
    }}
  ],
  "themes": ["theme1", "theme2"],
  "world_rules": ["rule1", "rule2"]
}}

Return ONLY valid JSON, no other text."""
    
    def _build_enrichment_prompt(
        self,
        characters: List[Dict],
        locations: List[Dict],
        context: str
    ) -> str:
        """Build prompt for enriching entity data."""
        char_names = [c["name"] for c in characters]
        loc_names = [l["name"] for l in locations]
        
        return f"""Based on this script context, provide detailed information about these story elements.

CHARACTERS FOUND: {', '.join(char_names)}
LOCATIONS FOUND: {', '.join(loc_names)}

SCRIPT CONTEXT:
{context[:3000]}

Return a JSON object with enriched details for each character and location.
Include personality, relationships, and significance based on the script context.

Return ONLY valid JSON."""
    
    def _get_script_context(self, parsed_script: Dict) -> str:
        """Extract relevant context from parsed script."""
        context_parts = []
        
        for scene in parsed_script.get("scenes", [])[:10]:  # First 10 scenes
            heading = scene.get("heading", {})
            context_parts.append(
                f"SCENE: {heading.get('location', '')} - {heading.get('time_of_day', '')}"
            )
            
            for element in scene.get("elements", [])[:5]:
                if element.get("type") == "dialogue":
                    context_parts.append(
                        f"{element.get('character', '')}: {element.get('text', '')}"
                    )
                elif element.get("type") == "action":
                    context_parts.append(element.get("text", ""))
        
        return "\n".join(context_parts)
    
    def _normalize_world_bible(self, data: Dict) -> Dict[str, Any]:
        """Normalize world bible data structure."""
        return {
            "characters": data.get("characters", []),
            "locations": data.get("locations", []),
            "factions": data.get("factions", []),
            "props": data.get("props", []),
            "themes": data.get("themes", []),
            "world_rules": data.get("world_rules", []),
        }
    
    def _empty_world_bible(self) -> Dict[str, Any]:
        """Return empty world bible structure."""
        return {
            "characters": [],
            "locations": [],
            "factions": [],
            "props": [],
            "themes": [],
            "world_rules": [],
        }

