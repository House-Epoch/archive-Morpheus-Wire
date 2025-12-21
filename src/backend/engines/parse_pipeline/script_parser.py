"""
Lucid Lines AI - Script Parser
Parses screenplay format text into structured data.
"""

import re
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class DialogueLine:
    """A single line of dialogue."""
    character: str
    text: str
    parenthetical: Optional[str] = None
    line_number: int = 0


@dataclass
class SceneHeading:
    """A scene heading (slugline)."""
    int_ext: str  # INT or EXT
    location: str
    time_of_day: str
    line_number: int = 0


@dataclass
class ActionLine:
    """An action/description line."""
    text: str
    line_number: int = 0


@dataclass
class ParsedScene:
    """A parsed scene with all its elements."""
    heading: SceneHeading
    elements: List[Any] = field(default_factory=list)
    characters_present: List[str] = field(default_factory=list)
    scene_number: int = 0


@dataclass
class ParsedScript:
    """A fully parsed script."""
    title: str = ""
    scenes: List[ParsedScene] = field(default_factory=list)
    all_characters: List[str] = field(default_factory=list)
    all_locations: List[str] = field(default_factory=list)


class ScriptParser:
    """
    Parses screenplay format text into structured data.
    Supports standard screenplay formatting conventions.
    """
    
    # Regex patterns for screenplay elements
    SCENE_HEADING_PATTERN = re.compile(
        r'^(INT\.|EXT\.|INT/EXT\.|I/E\.)\s*(.+?)\s*[-–—]\s*(.+)$',
        re.IGNORECASE
    )
    
    CHARACTER_CUE_PATTERN = re.compile(
        r'^([A-Z][A-Z\s\.\'\-]+)(\s*\(.*\))?$'
    )
    
    PARENTHETICAL_PATTERN = re.compile(
        r'^\((.+)\)$'
    )
    
    TRANSITION_PATTERN = re.compile(
        r'^(FADE IN:|FADE OUT\.|CUT TO:|DISSOLVE TO:|SMASH CUT TO:).*$',
        re.IGNORECASE
    )
    
    def __init__(self):
        self.current_character: Optional[str] = None
        self.current_scene: Optional[ParsedScene] = None
    
    def parse(self, script_text: str) -> ParsedScript:
        """Parse a screenplay text into structured data."""
        result = ParsedScript()
        lines = script_text.split('\n')
        
        scene_number = 0
        all_characters = set()
        all_locations = set()
        
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            line_number = i + 1
            
            if not line:
                i += 1
                continue
            
            # Check for scene heading
            scene_match = self.SCENE_HEADING_PATTERN.match(line)
            if scene_match:
                scene_number += 1
                int_ext = scene_match.group(1).upper().rstrip('.')
                location = scene_match.group(2).strip()
                time_of_day = scene_match.group(3).strip()
                
                heading = SceneHeading(
                    int_ext=int_ext,
                    location=location,
                    time_of_day=time_of_day,
                    line_number=line_number
                )
                
                self.current_scene = ParsedScene(
                    heading=heading,
                    scene_number=scene_number
                )
                result.scenes.append(self.current_scene)
                all_locations.add(location)
                
                self.current_character = None
                i += 1
                continue
            
            # Check for transition
            if self.TRANSITION_PATTERN.match(line):
                i += 1
                continue
            
            # Check for character cue
            char_match = self.CHARACTER_CUE_PATTERN.match(line)
            if char_match and len(line) < 40:  # Character names are typically short
                character = char_match.group(1).strip()
                
                # Skip common non-character uppercase words
                skip_words = {'CONTINUED', 'MORE', 'CONT\'D', 'THE', 'FADE', 'CUT'}
                if character not in skip_words:
                    self.current_character = character
                    all_characters.add(character)
                    
                    if self.current_scene:
                        if character not in self.current_scene.characters_present:
                            self.current_scene.characters_present.append(character)
                    
                    i += 1
                    continue
            
            # Check for parenthetical
            paren_match = self.PARENTHETICAL_PATTERN.match(line)
            if paren_match and self.current_character:
                # Parenthetical will be attached to next dialogue
                i += 1
                continue
            
            # Check for dialogue (follows character cue)
            if self.current_character and self.current_scene:
                dialogue = DialogueLine(
                    character=self.current_character,
                    text=line,
                    line_number=line_number
                )
                self.current_scene.elements.append(dialogue)
                self.current_character = None
                i += 1
                continue
            
            # Default: action line
            if self.current_scene:
                action = ActionLine(text=line, line_number=line_number)
                self.current_scene.elements.append(action)
            
            i += 1
        
        result.all_characters = sorted(list(all_characters))
        result.all_locations = sorted(list(all_locations))
        
        logger.info(
            f"Parsed script: {len(result.scenes)} scenes, "
            f"{len(result.all_characters)} characters, "
            f"{len(result.all_locations)} locations"
        )
        
        return result
    
    def to_dict(self, parsed: ParsedScript) -> Dict[str, Any]:
        """Convert parsed script to dictionary."""
        return {
            "title": parsed.title,
            "scenes": [self._scene_to_dict(s) for s in parsed.scenes],
            "all_characters": parsed.all_characters,
            "all_locations": parsed.all_locations,
        }
    
    def _scene_to_dict(self, scene: ParsedScene) -> Dict[str, Any]:
        """Convert a scene to dictionary."""
        return {
            "scene_number": scene.scene_number,
            "heading": {
                "int_ext": scene.heading.int_ext,
                "location": scene.heading.location,
                "time_of_day": scene.heading.time_of_day,
            },
            "characters_present": scene.characters_present,
            "elements": [self._element_to_dict(e) for e in scene.elements],
        }
    
    def _element_to_dict(self, element: Any) -> Dict[str, Any]:
        """Convert a scene element to dictionary."""
        if isinstance(element, DialogueLine):
            return {
                "type": "dialogue",
                "character": element.character,
                "text": element.text,
                "parenthetical": element.parenthetical,
            }
        elif isinstance(element, ActionLine):
            return {
                "type": "action",
                "text": element.text,
            }
        return {"type": "unknown"}

