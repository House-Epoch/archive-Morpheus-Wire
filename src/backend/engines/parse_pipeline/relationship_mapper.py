"""
Lucid Lines AI - Relationship Mapper
Maps relationships between entities and builds the context graph.
"""

import logging
from typing import Dict, List, Any, Tuple

from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper
from ..context_engine import ContextEngine
from ..context_engine.symbol_registry import RELATIONSHIPS

logger = logging.getLogger(__name__)


class RelationshipMapper:
    """
    Maps relationships between story entities.
    Analyzes text to identify connections and builds the context graph.
    """
    
    # Relationship type mappings
    RELATION_TYPES = {
        "ally": "rel_mutual",
        "friend": "rel_mutual",
        "partner": "rel_mutual",
        "enemy": "rel_conflict",
        "rival": "rel_conflict",
        "antagonist": "rel_conflict",
        "family": "rel_mutual",
        "mentor": "rel_acts",
        "student": "rel_acts",
        "lover": "rel_mutual",
        "colleague": "rel_mutual",
        "subordinate": "rel_acts",
        "leader": "rel_acts",
        "member": "rel_belongs",
        "owner": "rel_owns",
        "located_in": "rel_located",
        "contains": "rel_contains",
        "causes": "rel_causes",
        "references": "rel_refs",
    }
    
    def __init__(self, llm_handler: LLMHandler):
        self.llm = llm_handler
        self.json_wrapper = JSONWrapper()
    
    async def map_relationships(
        self,
        world_bible: Dict[str, Any],
        context_engine: ContextEngine
    ) -> List[Dict[str, Any]]:
        """
        Analyze world bible and map relationships between entities.
        Creates nodes and edges in the context graph.
        """
        relationships = []
        
        # First, create nodes for all entities
        node_map = await self._create_entity_nodes(world_bible, context_engine)
        
        # Analyze explicit relationships from world bible
        explicit_rels = self._extract_explicit_relationships(world_bible, node_map)
        relationships.extend(explicit_rels)
        
        # Use LLM to infer additional relationships
        inferred_rels = await self._infer_relationships(world_bible, node_map)
        relationships.extend(inferred_rels)
        
        # Create edges in context graph
        for rel in relationships:
            context_engine.create_edge(
                source_id=rel["source_id"],
                target_id=rel["target_id"],
                relation=rel["relation"],
                label=rel.get("label", ""),
                bidirectional=rel.get("bidirectional", False)
            )
        
        # Save the graph
        context_engine.save_graph()
        
        logger.info(f"Mapped {len(relationships)} relationships")
        return relationships
    
    async def _create_entity_nodes(
        self,
        world_bible: Dict[str, Any],
        context_engine: ContextEngine
    ) -> Dict[str, str]:
        """Create nodes for all entities, return name->id mapping."""
        node_map = {}
        
        # Create character nodes
        for char in world_bible.get("characters", []):
            char_type = self._get_character_type(char.get("type", "minor"))
            node_id = context_engine.create_node(
                element_type=char_type,
                name=char.get("name", "Unknown"),
                display_name=char.get("name"),
                metadata={
                    "role": char.get("role", ""),
                    "description": char.get("description", ""),
                    "traits": char.get("personality_traits", []),
                }
            )
            node_map[char.get("name", "")] = node_id
        
        # Create location nodes
        for loc in world_bible.get("locations", []):
            loc_type = "loc_major" if loc.get("type") == "major" else "loc_minor"
            node_id = context_engine.create_node(
                element_type=loc_type,
                name=loc.get("name", "Unknown"),
                display_name=loc.get("name"),
                metadata={
                    "description": loc.get("description", ""),
                    "atmosphere": loc.get("atmosphere", ""),
                }
            )
            node_map[loc.get("name", "")] = node_id
        
        # Create faction nodes
        for faction in world_bible.get("factions", []):
            node_id = context_engine.create_node(
                element_type="faction",
                name=faction.get("name", "Unknown"),
                display_name=faction.get("name"),
                metadata={
                    "description": faction.get("description", ""),
                    "goals": faction.get("goals", []),
                }
            )
            node_map[faction.get("name", "")] = node_id
        
        # Create prop nodes
        for prop in world_bible.get("props", []):
            prop_type = "prop_major" if prop.get("type") == "major" else "prop_minor"
            node_id = context_engine.create_node(
                element_type=prop_type,
                name=prop.get("name", "Unknown"),
                display_name=prop.get("name"),
                metadata={
                    "description": prop.get("description", ""),
                    "significance": prop.get("significance", ""),
                }
            )
            node_map[prop.get("name", "")] = node_id
        
        return node_map
    
    def _get_character_type(self, type_str: str) -> str:
        """Map character type string to element type."""
        type_map = {
            "major": "char_major",
            "supporting": "char_support",
            "minor": "char_minor",
        }
        return type_map.get(type_str.lower(), "char_minor")
    
    def _extract_explicit_relationships(
        self,
        world_bible: Dict[str, Any],
        node_map: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        """Extract relationships explicitly defined in world bible."""
        relationships = []
        
        for char in world_bible.get("characters", []):
            char_name = char.get("name", "")
            char_id = node_map.get(char_name)
            
            if not char_id:
                continue
            
            # Check for explicit relationships field
            for rel in char.get("relationships", []):
                target_name = rel.get("targetName", rel.get("target", ""))
                target_id = node_map.get(target_name)
                
                if target_id:
                    rel_type = self._map_relationship_type(rel.get("type", ""))
                    relationships.append({
                        "source_id": char_id,
                        "target_id": target_id,
                        "relation": rel_type,
                        "label": rel.get("description", ""),
                        "bidirectional": rel_type == "rel_mutual",
                    })
        
        return relationships
    
    def _map_relationship_type(self, type_str: str) -> str:
        """Map relationship type string to internal type."""
        return self.RELATION_TYPES.get(type_str.lower(), "rel_acts")
    
    async def _infer_relationships(
        self,
        world_bible: Dict[str, Any],
        node_map: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        """Use LLM to infer relationships from descriptions."""
        # Build context for LLM
        entities = []
        for char in world_bible.get("characters", []):
            entities.append(f"Character: {char.get('name')} - {char.get('description', '')}")
        for loc in world_bible.get("locations", []):
            entities.append(f"Location: {loc.get('name')} - {loc.get('description', '')}")
        
        if len(entities) < 2:
            return []
        
        prompt = f"""Analyze these story elements and identify relationships between them.

ELEMENTS:
{chr(10).join(entities)}

Return a JSON array of relationships:
[
  {{
    "source": "Entity Name",
    "target": "Other Entity Name", 
    "type": "ally|enemy|mentor|located_in|member|owner|etc",
    "description": "Brief description of relationship"
  }}
]

Only include clear, meaningful relationships. Return ONLY valid JSON."""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="gemini_flash",
            max_tokens=2000
        )
        
        inferred = self.json_wrapper.extract_json(response)
        
        if not inferred or not isinstance(inferred, list):
            return []
        
        relationships = []
        for rel in inferred:
            source_id = node_map.get(rel.get("source", ""))
            target_id = node_map.get(rel.get("target", ""))
            
            if source_id and target_id:
                rel_type = self._map_relationship_type(rel.get("type", ""))
                relationships.append({
                    "source_id": source_id,
                    "target_id": target_id,
                    "relation": rel_type,
                    "label": rel.get("description", ""),
                    "bidirectional": rel_type == "rel_mutual",
                })
        
        return relationships

