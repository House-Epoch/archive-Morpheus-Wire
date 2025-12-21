"""
Lucid Lines AI - World Bible Service
Handles world bible generation and management.
"""

import logging
from typing import Dict, Any, Optional
from pathlib import Path

from ..handlers.llm_handler import LLMHandler
from ..engines.parse_pipeline import ScriptParser, EntityExtractor, RelationshipMapper
from ..engines.context_engine import ContextEngine
from .project_manager import ProjectManager

logger = logging.getLogger(__name__)


class WorldBibleService:
    """
    Service for generating and managing world bibles.
    Coordinates between parsing, extraction, and context engine.
    """
    
    def __init__(
        self,
        llm_handler: LLMHandler,
        project_manager: ProjectManager
    ):
        self.llm = llm_handler
        self.project_manager = project_manager
        self.script_parser = ScriptParser()
        self.entity_extractor = EntityExtractor(llm_handler)
        self.relationship_mapper = RelationshipMapper(llm_handler)
    
    async def generate_from_pitch(
        self,
        project_id: str,
        pitch_text: str
    ) -> Dict[str, Any]:
        """
        Generate a world bible from a story pitch.
        
        Args:
            project_id: The project ID
            pitch_text: The story pitch text
            
        Returns:
            Generated world bible data
        """
        logger.info(f"Generating world bible from pitch for project {project_id}")
        
        # Extract entities from pitch
        world_bible = await self.entity_extractor.extract_from_pitch(pitch_text)
        
        # Get or create context engine for project
        context_engine = self._get_context_engine(project_id)
        
        # Map relationships and build graph
        await self.relationship_mapper.map_relationships(
            world_bible, context_engine
        )
        
        # Save world bible to project
        self.project_manager.save_world_bible(project_id, world_bible)
        
        # Update project with pitch
        project = self.project_manager.get_project(project_id)
        if project:
            project["pitch"] = pitch_text
            self.project_manager.save_project(project_id, project)
        
        logger.info(
            f"Generated world bible: {len(world_bible.get('characters', []))} characters, "
            f"{len(world_bible.get('locations', []))} locations"
        )
        
        return world_bible
    
    async def generate_from_script(
        self,
        project_id: str,
        script_text: str
    ) -> Dict[str, Any]:
        """
        Generate a world bible from an existing script.
        
        Args:
            project_id: The project ID
            script_text: The screenplay text
            
        Returns:
            Generated world bible data
        """
        logger.info(f"Generating world bible from script for project {project_id}")
        
        # Parse the script
        parsed_script = self.script_parser.parse(script_text)
        parsed_dict = self.script_parser.to_dict(parsed_script)
        
        # Extract entities from parsed script
        world_bible = await self.entity_extractor.extract_from_script(parsed_dict)
        
        # Get or create context engine for project
        context_engine = self._get_context_engine(project_id)
        
        # Map relationships and build graph
        await self.relationship_mapper.map_relationships(
            world_bible, context_engine
        )
        
        # Save world bible and script to project
        self.project_manager.save_world_bible(project_id, world_bible)
        
        project = self.project_manager.get_project(project_id)
        if project:
            project["script"] = {
                "raw_text": script_text,
                "parsed": parsed_dict,
            }
            self.project_manager.save_project(project_id, project)
        
        logger.info(
            f"Generated world bible from script: "
            f"{len(world_bible.get('characters', []))} characters, "
            f"{len(world_bible.get('locations', []))} locations"
        )
        
        return world_bible
    
    async def add_character(
        self,
        project_id: str,
        character_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Add a character to the world bible."""
        world_bible = self.project_manager.get_world_bible(project_id)
        
        if "characters" not in world_bible:
            world_bible["characters"] = []
        
        # Generate ID if not provided
        if "id" not in character_data:
            import uuid
            character_data["id"] = str(uuid.uuid4())[:8]
        
        world_bible["characters"].append(character_data)
        self.project_manager.save_world_bible(project_id, world_bible)
        
        # Add to context graph
        context_engine = self._get_context_engine(project_id)
        char_type = "char_major" if character_data.get("type") == "major" else "char_support"
        context_engine.create_node(
            element_type=char_type,
            name=character_data.get("name", "Unknown"),
            display_name=character_data.get("name"),
            metadata=character_data
        )
        context_engine.save_graph()
        
        return character_data
    
    async def add_location(
        self,
        project_id: str,
        location_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Add a location to the world bible."""
        world_bible = self.project_manager.get_world_bible(project_id)
        
        if "locations" not in world_bible:
            world_bible["locations"] = []
        
        if "id" not in location_data:
            import uuid
            location_data["id"] = str(uuid.uuid4())[:8]
        
        world_bible["locations"].append(location_data)
        self.project_manager.save_world_bible(project_id, world_bible)
        
        # Add to context graph
        context_engine = self._get_context_engine(project_id)
        loc_type = "loc_major" if location_data.get("type") == "major" else "loc_minor"
        context_engine.create_node(
            element_type=loc_type,
            name=location_data.get("name", "Unknown"),
            display_name=location_data.get("name"),
            metadata=location_data
        )
        context_engine.save_graph()
        
        return location_data
    
    def get_world_bible(self, project_id: str) -> Dict[str, Any]:
        """Get the world bible for a project."""
        return self.project_manager.get_world_bible(project_id)
    
    def _get_context_engine(self, project_id: str) -> ContextEngine:
        """Get or create context engine for project."""
        project_dir = self.project_manager.get_project_dir(project_id)
        return ContextEngine(project_dir)

