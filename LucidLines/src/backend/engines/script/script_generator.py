"""
Lucid Lines AI - Script Generator
Generates screenplay content from narrative structure.
"""

import logging
from typing import Dict, List, Any, Optional
from pathlib import Path

from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper
from ..context_engine import ContextEngine

logger = logging.getLogger(__name__)


class ScriptGenerator:
    """
    Generates screenplay content from narrative structure.
    Uses context engine for character consistency.
    """
    
    def __init__(
        self,
        llm_handler: LLMHandler,
        context_engine: Optional[ContextEngine] = None
    ):
        self.llm = llm_handler
        self.context_engine = context_engine
        self.json_wrapper = JSONWrapper()
    
    async def generate_scene(
        self,
        scene_description: str,
        characters: List[Dict[str, Any]],
        location: Dict[str, Any],
        plot_context: str = "",
        previous_scene_summary: str = "",
        style_notes: str = ""
    ) -> Dict[str, Any]:
        """
        Generate a complete scene in screenplay format.
        
        Args:
            scene_description: What happens in this scene
            characters: Characters present in the scene
            location: Location details
            plot_context: Where this fits in the story
            previous_scene_summary: Summary of what happened before
            style_notes: Tone/style guidance
            
        Returns:
            Generated scene with heading, action, and dialogue
        """
        # Build character context
        char_context = self._build_character_context(characters)
        
        prompt = f"""Write a screenplay scene based on this information:

SCENE DESCRIPTION:
{scene_description}

LOCATION:
{location.get('name', 'Unknown')} - {location.get('description', '')}

CHARACTERS PRESENT:
{char_context}

PLOT CONTEXT:
{plot_context}

PREVIOUS SCENE:
{previous_scene_summary or 'This is the opening scene.'}

STYLE NOTES:
{style_notes or 'Standard dramatic screenplay format.'}

Write the scene in proper screenplay format with:
1. Scene heading (INT./EXT. LOCATION - TIME)
2. Action descriptions
3. Character dialogue with parentheticals where needed

Return JSON:
{{
  "scene_heading": "INT./EXT. LOCATION - TIME",
  "elements": [
    {{"type": "action", "text": "Description of action"}},
    {{"type": "dialogue", "character": "CHARACTER NAME", "parenthetical": "(optional)", "text": "Dialogue line"}},
    ...
  ],
  "scene_summary": "Brief summary of what happens"
}}"""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="claude",  # Use Claude for creative writing
            max_tokens=2000
        )
        
        result = self.json_wrapper.extract_json(response)
        
        if not result:
            return {
                "scene_heading": f"INT. {location.get('name', 'LOCATION').upper()} - DAY",
                "elements": [],
                "scene_summary": scene_description,
                "error": "Failed to generate scene"
            }
        
        return result
    
    async def generate_from_outline(
        self,
        plot_points: List[Dict[str, Any]],
        world_bible: Dict[str, Any],
        target_length: str = "feature"  # short, feature, series
    ) -> Dict[str, Any]:
        """
        Generate a full script outline from plot points.
        
        Args:
            plot_points: List of plot points to expand
            world_bible: World bible with characters and locations
            target_length: Target format
            
        Returns:
            Script structure with scenes
        """
        characters = world_bible.get("characters", [])
        locations = world_bible.get("locations", [])
        
        # Build scene breakdown
        scenes = []
        
        for i, plot_point in enumerate(plot_points):
            # Determine which characters are involved
            involved_chars = [
                c for c in characters
                if c.get("name") in plot_point.get("characters_involved", [])
            ]
            
            if not involved_chars and characters:
                # Default to major characters
                involved_chars = [c for c in characters if c.get("type") == "major"][:2]
            
            # Pick a location
            location = locations[i % len(locations)] if locations else {"name": "Unknown"}
            
            scene = {
                "scene_number": i + 1,
                "plot_point_id": plot_point.get("id"),
                "plot_point_title": plot_point.get("title"),
                "description": plot_point.get("description"),
                "characters": [c.get("name") for c in involved_chars],
                "location": location.get("name"),
                "tension_level": plot_point.get("tension_level", 0.5),
                "status": "outlined"
            }
            scenes.append(scene)
        
        return {
            "title": "Untitled Script",
            "format": target_length,
            "scenes": scenes,
            "total_scenes": len(scenes),
            "estimated_pages": len(scenes) * 2,  # Rough estimate
        }
    
    def _build_character_context(self, characters: List[Dict[str, Any]]) -> str:
        """Build character context string for prompts."""
        if not characters:
            return "No specific characters defined."
        
        lines = []
        for char in characters:
            name = char.get("name", "Unknown")
            role = char.get("role", "")
            traits = char.get("personality_traits", [])
            desc = char.get("description", "")
            
            line = f"- {name}"
            if role:
                line += f" ({role})"
            if traits:
                line += f": {', '.join(traits[:3])}"
            if desc:
                line += f". {desc[:100]}"
            
            lines.append(line)
        
        return "\n".join(lines)
    
    async def continue_scene(
        self,
        current_content: str,
        direction: str = "",
        characters: List[Dict[str, Any]] = None
    ) -> str:
        """Continue writing a scene from current content."""
        char_context = self._build_character_context(characters or [])
        
        prompt = f"""Continue this screenplay scene:

CURRENT CONTENT:
{current_content}

CHARACTERS:
{char_context}

DIRECTION:
{direction or 'Continue naturally with the scene.'}

Write the next 5-10 lines of the scene in proper screenplay format.
Include action and dialogue as appropriate."""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="claude",
            max_tokens=1000
        )
        
        return response

