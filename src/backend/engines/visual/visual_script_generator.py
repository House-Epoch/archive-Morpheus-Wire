"""
Lucid Lines AI - Visual Script Generator
Converts screenplay scenes into visual frame descriptions.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum

from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper

logger = logging.getLogger(__name__)


class ShotType(Enum):
    """Standard cinematography shot types."""
    EXTREME_WIDE = "extreme_wide"
    WIDE = "wide"
    FULL = "full"
    MEDIUM_WIDE = "medium_wide"
    MEDIUM = "medium"
    MEDIUM_CLOSE = "medium_close"
    CLOSE_UP = "close_up"
    EXTREME_CLOSE_UP = "extreme_close_up"
    OVER_SHOULDER = "over_shoulder"
    POV = "pov"
    TWO_SHOT = "two_shot"
    INSERT = "insert"


class CameraMovement(Enum):
    """Camera movement types."""
    STATIC = "static"
    PAN = "pan"
    TILT = "tilt"
    DOLLY = "dolly"
    TRACKING = "tracking"
    CRANE = "crane"
    HANDHELD = "handheld"
    ZOOM = "zoom"
    STEADICAM = "steadicam"


@dataclass
class VisualFrame:
    """A single visual frame in the storyboard."""
    id: str
    frame_number: int
    scene_id: str
    shot_type: ShotType
    camera_movement: CameraMovement
    description: str
    action: str
    dialogue: str = ""
    character_focus: List[str] = field(default_factory=list)
    mood: str = ""
    lighting: str = ""
    duration_seconds: float = 3.0
    image_prompt: str = ""
    image_url: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class VisualScriptGenerator:
    """
    Generates visual script breakdowns from screenplay scenes.
    Creates frame-by-frame descriptions for storyboarding.
    """
    
    def __init__(self, llm_handler: LLMHandler):
        self.llm = llm_handler
        self.json_wrapper = JSONWrapper()
    
    async def generate_visual_breakdown(
        self,
        scene_content: str,
        scene_id: str,
        characters: List[Dict[str, Any]] = None,
        style_guide: str = ""
    ) -> List[Dict[str, Any]]:
        """
        Generate visual frame breakdown from a scene.
        
        Args:
            scene_content: The screenplay scene text
            scene_id: Scene identifier
            characters: Character data for consistency
            style_guide: Visual style guidance
            
        Returns:
            List of frame descriptions
        """
        char_descriptions = ""
        if characters:
            char_descriptions = "\n".join([
                f"- {c.get('name')}: {c.get('description', '')}"
                for c in characters
            ])
        
        prompt = f"""Break down this screenplay scene into visual storyboard frames.

SCENE:
{scene_content}

CHARACTERS:
{char_descriptions or 'Use character names from the scene.'}

STYLE GUIDE:
{style_guide or 'Cinematic, dramatic lighting, modern visual style.'}

For each significant moment, create a frame with:
1. Shot type (wide, medium, close-up, etc.)
2. Camera movement (static, pan, dolly, etc.)
3. Visual description (what we see)
4. Action (what's happening)
5. Dialogue (if any)
6. Mood/atmosphere
7. Lighting notes

Return JSON array:
[
  {{
    "frame_number": 1,
    "shot_type": "wide|medium|close_up|etc",
    "camera_movement": "static|pan|dolly|etc",
    "description": "Visual description of the frame",
    "action": "What's happening",
    "dialogue": "Any dialogue in this frame",
    "character_focus": ["Character names in frame"],
    "mood": "Emotional tone",
    "lighting": "Lighting description",
    "duration_seconds": 3.0
  }}
]

Create 5-10 frames that capture the key visual moments."""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="gemini_flash",
            max_tokens=3000
        )
        
        frames = self.json_wrapper.extract_json(response)
        
        if not frames or not isinstance(frames, list):
            return []
        
        # Process and validate frames
        processed_frames = []
        for i, frame in enumerate(frames):
            processed = self._process_frame(frame, scene_id, i + 1)
            processed_frames.append(processed)
        
        return processed_frames
    
    def _process_frame(
        self,
        frame_data: Dict[str, Any],
        scene_id: str,
        frame_number: int
    ) -> Dict[str, Any]:
        """Process and validate a frame."""
        import uuid
        
        # Map shot type
        shot_type_str = frame_data.get("shot_type", "medium").lower().replace(" ", "_")
        try:
            shot_type = ShotType(shot_type_str)
        except ValueError:
            shot_type = ShotType.MEDIUM
        
        # Map camera movement
        movement_str = frame_data.get("camera_movement", "static").lower()
        try:
            camera_movement = CameraMovement(movement_str)
        except ValueError:
            camera_movement = CameraMovement.STATIC
        
        return {
            "id": str(uuid.uuid4())[:8],
            "frame_number": frame_number,
            "scene_id": scene_id,
            "shot_type": shot_type.value,
            "camera_movement": camera_movement.value,
            "description": frame_data.get("description", ""),
            "action": frame_data.get("action", ""),
            "dialogue": frame_data.get("dialogue", ""),
            "character_focus": frame_data.get("character_focus", []),
            "mood": frame_data.get("mood", ""),
            "lighting": frame_data.get("lighting", ""),
            "duration_seconds": frame_data.get("duration_seconds", 3.0),
            "image_prompt": "",
            "image_url": None,
        }
    
    async def generate_image_prompt(
        self,
        frame: Dict[str, Any],
        characters: List[Dict[str, Any]] = None,
        style: str = "cinematic"
    ) -> str:
        """Generate an image generation prompt for a frame."""
        char_looks = {}
        if characters:
            for char in characters:
                char_looks[char.get("name", "")] = char.get("visual_description", char.get("description", ""))
        
        # Build character descriptions for the prompt
        char_in_frame = frame.get("character_focus", [])
        char_desc = ""
        for name in char_in_frame:
            if name in char_looks:
                char_desc += f"{name}: {char_looks[name]}. "
        
        prompt_parts = [
            f"{style} shot,",
            f"{frame.get('shot_type', 'medium').replace('_', ' ')} shot,",
            frame.get("description", ""),
            f"Mood: {frame.get('mood', 'dramatic')}.",
            f"Lighting: {frame.get('lighting', 'cinematic lighting')}.",
        ]
        
        if char_desc:
            prompt_parts.append(f"Characters: {char_desc}")
        
        return " ".join(prompt_parts)

