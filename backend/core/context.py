"""
Context Engine for Morpheus Scripts.

This module provides:
- Context Vector Array (CVA) compilation
- Scene context building
- Entity and relationship tracking
"""
from typing import Dict, List, Optional, Any
import json


class ContextEngine:
    """
    Context compilation engine for story generation.

    Builds structured context for LLM prompts including:
    - Story-level context (world, themes, tone)
    - Scene-level context (location, characters, beats)
    - Entity state tracking
    - Continuity information
    """

    def __init__(self):
        """Initialize the context engine."""
        self.max_context_chars = 8000

    def compile_cva(
        self,
        scene_data: Dict[str, Any],
        story_context: Dict[str, Any],
        entities: List[Dict[str, Any]],
        previous_scenes: List[Dict[str, Any]],
        acts: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Compile a Context Vector Array for scene generation.

        Args:
            scene_data: Current scene information
            story_context: Story-level context
            entities: Active entity profiles
            previous_scenes: Recently completed scenes
            acts: Story act structure

        Returns:
            Structured CVA dictionary
        """
        cva = {
            "story_context": {
                "title": story_context.get("title", "Untitled"),
                "genre": story_context.get("genre", "General Fiction"),
                "length_tier": story_context.get("length_tier", "medium_production"),
                "world_config": story_context.get("world_config", {}),
                "themes": story_context.get("themes", []),
                "tone": story_context.get("tone", "balanced")
            },
            "scene_context": {
                "scene_number": scene_data.get("scene_number", 1),
                "act_number": scene_data.get("act_number", 1),
                "location": scene_data.get("location_tag", "Unknown"),
                "time_of_day": scene_data.get("time_of_day", ""),
                "characters": scene_data.get("characters", []),
                "purpose": scene_data.get("purpose", ""),
                "beats": scene_data.get("beats", []),
                "target_emotional_point": scene_data.get("target_emotional_point", ""),
                "target_stakes": scene_data.get("target_stakes", 0.5)
            },
            "entities": self._compile_entity_context(entities, scene_data.get("characters", [])),
            "continuity": self._compile_continuity_context(previous_scenes),
            "structure": self._compile_structure_context(acts, scene_data.get("act_number", 1))
        }

        return cva

    def _compile_entity_context(
        self,
        entities: List[Dict[str, Any]],
        active_characters: List[str]
    ) -> List[Dict[str, Any]]:
        """Compile entity profiles for active characters."""
        entity_context = []

        for entity in entities:
            # Include all entities, but mark active ones
            is_active = entity.get("name", "") in active_characters or \
                       entity.get("entity_id", "") in active_characters

            entity_context.append({
                "name": entity.get("name", "Unknown"),
                "entity_type": entity.get("entity_type", "character"),
                "arc_type": entity.get("arc_type", "growth"),
                "current_emotional_point": entity.get("current_emotional_point", "NEUTRAL"),
                "current_stakes": entity.get("current_stakes", 0.5),
                "current_arc_position": entity.get("current_arc_position", 0.0),
                "is_active": is_active
            })

        return entity_context

    def _compile_continuity_context(
        self,
        previous_scenes: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Compile continuity information from previous scenes."""
        if not previous_scenes:
            return {"previous_scenes": [], "established_facts": []}

        # Take the most recent scenes
        recent = previous_scenes[-3:] if len(previous_scenes) > 3 else previous_scenes

        scene_summaries = []
        for scene in recent:
            scene_summaries.append({
                "scene_number": scene.get("scene_number", 0),
                "location": scene.get("location_tag", ""),
                "characters": scene.get("characters", []),
                "summary": self._extract_scene_summary(scene.get("prose", ""))
            })

        return {
            "previous_scenes": scene_summaries,
            "established_facts": []  # Could be populated from scene analysis
        }

    def _compile_structure_context(
        self,
        acts: List[Dict[str, Any]],
        current_act: int
    ) -> Dict[str, Any]:
        """Compile story structure context."""
        return {
            "total_acts": len(acts),
            "current_act": current_act,
            "act_titles": [
                act.get("content", {}).get("title", f"Act {i+1}")
                for i, act in enumerate(acts)
            ]
        }

    def _extract_scene_summary(self, prose: str, max_chars: int = 200) -> str:
        """Extract a summary from scene prose."""
        if not prose:
            return ""

        # Take first paragraph or first N characters
        first_para_end = prose.find("\n\n")
        if first_para_end > 0 and first_para_end < max_chars:
            return prose[:first_para_end].strip()

        return prose[:max_chars].strip() + "..."

    def format_cva_for_prompt(self, cva: Dict[str, Any]) -> str:
        """
        Format CVA for inclusion in LLM prompt.

        Args:
            cva: The compiled context vector array

        Returns:
            Formatted string for prompt
        """
        sections = []

        # Story context
        story = cva.get("story_context", {})
        sections.append(f"""STORY CONTEXT:
Title: {story.get('title', 'Untitled')}
Genre: {story.get('genre', 'General Fiction')}
Length Tier: {story.get('length_tier', 'medium_production')}
""")

        # Scene context
        scene = cva.get("scene_context", {})
        sections.append(f"""SCENE CONTEXT:
Scene {scene.get('scene_number', 1)} of Act {scene.get('act_number', 1)}
Location: {scene.get('location', 'Unknown')}
Characters: {', '.join(scene.get('characters', []))}
Purpose: {scene.get('purpose', '')}
""")

        # Active entities
        entities = cva.get("entities", [])
        active_entities = [e for e in entities if e.get("is_active")]
        if active_entities:
            entity_lines = []
            for e in active_entities:
                entity_lines.append(
                    f"- {e.get('name')}: {e.get('arc_type')} arc, "
                    f"emotional state: {e.get('current_emotional_point')}"
                )
            sections.append("ACTIVE CHARACTERS:\n" + "\n".join(entity_lines))

        # Continuity
        continuity = cva.get("continuity", {})
        prev_scenes = continuity.get("previous_scenes", [])
        if prev_scenes:
            sections.append("RECENT SCENE SUMMARIES:\n" +
                          "\n".join([f"- Scene {s.get('scene_number')}: {s.get('summary', '')}"
                                    for s in prev_scenes]))

        return "\n\n".join(sections)

    def build_scene_context(
        self,
        scene: Dict[str, Any],
        story: Dict[str, Any],
        act: Dict[str, Any],
        entities: Optional[List[Dict[str, Any]]] = None,
        previous_scenes: Optional[List[Dict[str, Any]]] = None
    ) -> str:
        """
        Build a context string for scene generation.

        This is a convenience method that compiles and formats in one step.
        """
        # Add act number to scene data
        scene_data = {**scene, "act_number": act.get("act_number", 1)}

        cva = self.compile_cva(
            scene_data=scene_data,
            story_context=story,
            entities=entities or [],
            previous_scenes=previous_scenes or [],
            acts=[act]
        )

        return self.format_cva_for_prompt(cva)


def get_context_engine() -> ContextEngine:
    """Get a context engine instance."""
    return ContextEngine()
