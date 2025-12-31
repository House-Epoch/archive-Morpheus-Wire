"""
Script Parser Service

Parses markdown scripts to extract scenes, characters, props, and continuity notes.
Follows the format specified in the ICB design document.
"""

import re
from typing import Optional
from pathlib import Path
from ..models.entities import (
    Scene, Character, Prop, ContinuityNote, ScriptParseResult
)


class ScriptParser:
    """
    Parses markdown scripts following the ICB format:
    
    # Scene X: Title
    **Setting:** Description
    **Characters:** char1, char2
    **Props:** prop1, prop2
    
    ## Continuity Notes
    - [char_id] attribute: value
    """
    
    # Regex patterns for parsing
    SCENE_HEADER_PATTERN = re.compile(
        r'^#\s+Scene\s+(\d+):\s*(.+)$',
        re.MULTILINE | re.IGNORECASE
    )
    SETTING_PATTERN = re.compile(
        r'\*\*Setting:\*\*\s*(.+?)(?=\n\*\*|\n#|\n##|$)',
        re.DOTALL | re.IGNORECASE
    )
    CHARACTERS_PATTERN = re.compile(
        r'\*\*Characters:\*\*\s*(.+?)(?=\n\*\*|\n#|\n##|$)',
        re.DOTALL | re.IGNORECASE
    )
    PROPS_PATTERN = re.compile(
        r'\*\*Props:\*\*\s*(.+?)(?=\n\*\*|\n#|\n##|$)',
        re.DOTALL | re.IGNORECASE
    )
    CONTINUITY_SECTION_PATTERN = re.compile(
        r'##\s*Continuity\s*Notes?\s*\n(.*?)(?=\n#|\Z)',
        re.DOTALL | re.IGNORECASE
    )
    CONTINUITY_NOTE_PATTERN = re.compile(
        r'-\s*\[([^\]]+)\]\s*([^:]+):\s*(.+?)(?=\n-|\n#|\Z)',
        re.DOTALL
    )
    
    def __init__(self):
        self.characters: dict[str, Character] = {}
        self.props: dict[str, Prop] = {}
    
    def parse_script(self, content: str, production_id: str) -> ScriptParseResult:
        """Parse a markdown script and extract all structured data."""
        scenes = self._parse_scenes(content, production_id)
        continuity_notes = self._parse_continuity_notes(content)
        
        return ScriptParseResult(
            scenes=scenes,
            characters=list(self.characters.values()),
            props=list(self.props.values()),
            continuity_notes=continuity_notes
        )
    
    def parse_file(self, file_path: Path, production_id: str) -> ScriptParseResult:
        """Parse a script file."""
        content = file_path.read_text(encoding='utf-8')
        return self.parse_script(content, production_id)
    
    def _parse_scenes(self, content: str, production_id: str) -> list[Scene]:
        """Extract all scenes from the script."""
        scenes = []
        
        # Find all scene headers
        scene_matches = list(self.SCENE_HEADER_PATTERN.finditer(content))
        
        for i, match in enumerate(scene_matches):
            scene_num = int(match.group(1))
            scene_title = match.group(2).strip()
            
            # Get scene content (until next scene or end)
            start = match.end()
            end = scene_matches[i + 1].start() if i + 1 < len(scene_matches) else len(content)
            scene_content = content[start:end]
            
            # Extract scene details
            setting = self._extract_setting(scene_content)
            char_names = self._extract_characters(scene_content)
            prop_names = self._extract_props(scene_content)
            
            # Register characters and props
            for name in char_names:
                char_id = self._to_entity_id(name, 'char')
                if char_id not in self.characters:
                    self.characters[char_id] = Character(
                        entity_id=char_id,
                        display_name=name,
                        scenes=[scene_num]
                    )
                else:
                    if scene_num not in self.characters[char_id].scenes:
                        self.characters[char_id].scenes.append(scene_num)
            
            for name in prop_names:
                prop_id = self._to_entity_id(name, 'prop')
                if prop_id not in self.props:
                    self.props[prop_id] = Prop(
                        entity_id=prop_id,
                        display_name=name,
                        scenes=[scene_num]
                    )
                else:
                    if scene_num not in self.props[prop_id].scenes:
                        self.props[prop_id].scenes.append(scene_num)
            
            scenes.append(Scene(
                scene_number=scene_num,
                title=scene_title,
                setting=setting,
                characters=[self._to_entity_id(n, 'char') for n in char_names],
                props=[self._to_entity_id(n, 'prop') for n in prop_names],
                production_id=production_id
            ))
        
        return scenes
    
    def _extract_setting(self, content: str) -> Optional[str]:
        """Extract setting description from scene content."""
        match = self.SETTING_PATTERN.search(content)
        return match.group(1).strip() if match else None
    
    def _extract_characters(self, content: str) -> list[str]:
        """Extract character names from scene content."""
        match = self.CHARACTERS_PATTERN.search(content)
        if not match:
            return []
        chars_str = match.group(1).strip()
        return [c.strip() for c in chars_str.split(',') if c.strip()]
    
    def _extract_props(self, content: str) -> list[str]:
        """Extract prop names from scene content."""
        match = self.PROPS_PATTERN.search(content)
        if not match:
            return []
        props_str = match.group(1).strip()
        return [p.strip() for p in props_str.split(',') if p.strip()]
    
    def _parse_continuity_notes(self, content: str) -> list[ContinuityNote]:
        """Extract all continuity notes from the script."""
        notes = []
        
        # Find continuity sections
        sections = self.CONTINUITY_SECTION_PATTERN.findall(content)
        
        for section in sections:
            note_matches = self.CONTINUITY_NOTE_PATTERN.finditer(section)
            for match in note_matches:
                entity_id = match.group(1).strip()
                attribute = match.group(2).strip()
                value = match.group(3).strip()
                
                notes.append(ContinuityNote(
                    entity_id=entity_id,
                    attribute=attribute,
                    value=value
                ))
        
        return notes
    
    def _to_entity_id(self, name: str, prefix: str) -> str:
        """Convert a display name to an entity ID."""
        # Remove special characters and convert to lowercase
        clean = re.sub(r'[^a-zA-Z0-9\s]', '', name)
        clean = clean.lower().replace(' ', '_')
        return f"{prefix}_{clean}"

