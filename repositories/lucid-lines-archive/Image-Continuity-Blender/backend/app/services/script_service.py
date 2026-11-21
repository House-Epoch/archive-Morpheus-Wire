"""Script parsing service using Grok 4.1 Fast."""
import re
from pathlib import Path
from typing import Optional
from ..clients.grok_client import GrokClient
from ..models.entities import Scene, EntityType


class ScriptService:
    """Service for parsing scripts and extracting entities."""
    
    # Regex patterns for entity extraction
    CHAR_PATTERN = re.compile(r'\[CHAR_([A-Z_]+)\]')
    LOC_PATTERN = re.compile(r'\[LOC_([A-Z_]+(?:_DIR_[NSEW])?)\]')
    PROP_PATTERN = re.compile(r'\[PROP_([A-Z_]+)\]')
    SCENE_PATTERN = re.compile(r'^## Scene (\d+):\s*\n(.+?)(?=\n\n|\n##|$)', re.MULTILINE | re.DOTALL)
    
    def __init__(self):
        self.grok_client = GrokClient()
    
    async def parse_script(self, script_path: str) -> dict:
        """Parse script file and extract all entities and scenes."""
        content = Path(script_path).read_text(encoding='utf-8')
        
        # Extract entities using regex (fast, local)
        characters = list(set(self.CHAR_PATTERN.findall(content)))
        locations = list(set(self.LOC_PATTERN.findall(content)))
        props = list(set(self.PROP_PATTERN.findall(content)))
        
        # Parse scenes
        scenes = self._extract_scenes(content)
        
        # Use Grok for deeper analysis if needed
        grok_analysis = await self.grok_client.parse_script(content)
        
        return {
            "characters": [f"CHAR_{c}" for c in characters],
            "locations": [f"LOC_{l}" for l in locations],
            "props": [f"PROP_{p}" for p in props],
            "scenes": scenes,
            "grok_analysis": grok_analysis
        }
    
    def _extract_scenes(self, content: str) -> list[dict]:
        """Extract scene information from script."""
        scenes = []
        
        # Split by scene headers
        scene_blocks = re.split(r'## Scene (\d+):', content)
        
        for i in range(1, len(scene_blocks), 2):
            scene_num = int(scene_blocks[i])
            scene_content = scene_blocks[i + 1] if i + 1 < len(scene_blocks) else ""
            
            # Get title (first line)
            lines = scene_content.strip().split('\n')
            title = lines[0].strip() if lines else ""
            description = '\n'.join(lines[1:]).strip() if len(lines) > 1 else ""
            
            # Extract entities in this scene
            chars = list(set(self.CHAR_PATTERN.findall(scene_content)))
            locs = list(set(self.LOC_PATTERN.findall(scene_content)))
            props_found = list(set(self.PROP_PATTERN.findall(scene_content)))
            
            # Determine primary location
            location_id = f"LOC_{locs[0]}" if locs else None
            
            scenes.append({
                "scene_number": scene_num,
                "title": title,
                "location_id": location_id,
                "description": description[:500],  # Truncate for storage
                "characters": [f"CHAR_{c}" for c in chars],
                "props": [f"PROP_{p}" for p in props_found]
            })
        
        return scenes
    
    def get_scene_for_frame(self, scenes: list[dict], frame_number: float) -> Optional[dict]:
        """Get the scene that contains a given frame number."""
        scene_num = int(frame_number)
        for scene in scenes:
            if scene["scene_number"] == scene_num:
                return scene
        return None
    
    async def get_expected_entities(self, script_path: str, frame_number: float) -> list[str]:
        """Get expected entities for a specific frame based on script."""
        result = await self.parse_script(script_path)
        scene = self.get_scene_for_frame(result["scenes"], frame_number)
        
        if not scene:
            return []
        
        entities = scene.get("characters", []).copy()
        if scene.get("location_id"):
            entities.append(scene["location_id"])
        entities.extend(scene.get("props", []))
        
        return entities

