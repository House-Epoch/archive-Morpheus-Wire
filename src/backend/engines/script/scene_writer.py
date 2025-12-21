"""
Lucid Lines AI - Scene Writer
Handles individual scene writing and editing.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class ElementType(Enum):
    """Types of screenplay elements."""
    SCENE_HEADING = "scene_heading"
    ACTION = "action"
    CHARACTER = "character"
    PARENTHETICAL = "parenthetical"
    DIALOGUE = "dialogue"
    TRANSITION = "transition"


@dataclass
class SceneElement:
    """A single element in a scene."""
    type: ElementType
    content: str
    character: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Scene:
    """A complete scene."""
    id: str
    scene_number: int
    heading: str
    elements: List[SceneElement] = field(default_factory=list)
    characters_present: List[str] = field(default_factory=list)
    location: str = ""
    time_of_day: str = ""
    int_ext: str = "INT"
    notes: str = ""
    status: str = "draft"


class SceneWriter:
    """
    Manages scene writing and formatting.
    Handles screenplay element creation and formatting.
    """
    
    def __init__(self):
        self.scenes: Dict[str, Scene] = {}
    
    def create_scene(
        self,
        scene_id: str,
        scene_number: int,
        location: str,
        time_of_day: str = "DAY",
        int_ext: str = "INT"
    ) -> Scene:
        """Create a new scene."""
        heading = f"{int_ext}. {location.upper()} - {time_of_day.upper()}"
        
        scene = Scene(
            id=scene_id,
            scene_number=scene_number,
            heading=heading,
            location=location,
            time_of_day=time_of_day,
            int_ext=int_ext
        )
        
        self.scenes[scene_id] = scene
        return scene
    
    def add_action(self, scene_id: str, text: str) -> Optional[SceneElement]:
        """Add an action line to a scene."""
        scene = self.scenes.get(scene_id)
        if not scene:
            return None
        
        element = SceneElement(
            type=ElementType.ACTION,
            content=text
        )
        scene.elements.append(element)
        return element
    
    def add_dialogue(
        self,
        scene_id: str,
        character: str,
        text: str,
        parenthetical: str = ""
    ) -> Optional[SceneElement]:
        """Add dialogue to a scene."""
        scene = self.scenes.get(scene_id)
        if not scene:
            return None
        
        # Add character to scene if not present
        if character not in scene.characters_present:
            scene.characters_present.append(character)
        
        # Add parenthetical if provided
        if parenthetical:
            paren_element = SceneElement(
                type=ElementType.PARENTHETICAL,
                content=f"({parenthetical})",
                character=character
            )
            scene.elements.append(paren_element)
        
        # Add dialogue
        element = SceneElement(
            type=ElementType.DIALOGUE,
            content=text,
            character=character
        )
        scene.elements.append(element)
        return element
    
    def add_transition(self, scene_id: str, transition: str) -> Optional[SceneElement]:
        """Add a transition to a scene."""
        scene = self.scenes.get(scene_id)
        if not scene:
            return None
        
        element = SceneElement(
            type=ElementType.TRANSITION,
            content=transition.upper()
        )
        scene.elements.append(element)
        return element
    
    def format_scene(self, scene_id: str) -> str:
        """Format a scene as screenplay text."""
        scene = self.scenes.get(scene_id)
        if not scene:
            return ""
        
        lines = [scene.heading, ""]
        
        for element in scene.elements:
            if element.type == ElementType.ACTION:
                lines.append(element.content)
                lines.append("")
            elif element.type == ElementType.CHARACTER:
                lines.append(f"                    {element.content.upper()}")
            elif element.type == ElementType.PARENTHETICAL:
                lines.append(f"               {element.content}")
            elif element.type == ElementType.DIALOGUE:
                if element.character:
                    lines.append(f"                    {element.character.upper()}")
                lines.append(f"          {element.content}")
                lines.append("")
            elif element.type == ElementType.TRANSITION:
                lines.append(f"                                        {element.content}")
                lines.append("")
        
        return "\n".join(lines)
    
    def get_scene(self, scene_id: str) -> Optional[Scene]:
        """Get a scene by ID."""
        return self.scenes.get(scene_id)
    
    def to_dict(self, scene_id: str) -> Optional[Dict[str, Any]]:
        """Convert a scene to dictionary."""
        scene = self.scenes.get(scene_id)
        if not scene:
            return None
        
        return {
            "id": scene.id,
            "scene_number": scene.scene_number,
            "heading": scene.heading,
            "location": scene.location,
            "time_of_day": scene.time_of_day,
            "int_ext": scene.int_ext,
            "characters_present": scene.characters_present,
            "elements": [
                {
                    "type": e.type.value,
                    "content": e.content,
                    "character": e.character,
                }
                for e in scene.elements
            ],
            "notes": scene.notes,
            "status": scene.status,
            "formatted_text": self.format_scene(scene_id),
        }

