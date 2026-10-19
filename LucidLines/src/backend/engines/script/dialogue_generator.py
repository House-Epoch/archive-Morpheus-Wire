"""
Lucid Lines AI - Dialogue Generator
Generates character-consistent dialogue.
"""

import logging
from typing import Dict, List, Any, Optional

from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper
from ..context_engine import ContextEngine

logger = logging.getLogger(__name__)


class DialogueGenerator:
    """
    Generates dialogue that maintains character voice consistency.
    Uses context engine for character information.
    """
    
    def __init__(
        self,
        llm_handler: LLMHandler,
        context_engine: Optional[ContextEngine] = None
    ):
        self.llm = llm_handler
        self.context_engine = context_engine
        self.json_wrapper = JSONWrapper()
        
        # Cache for character voice profiles
        self.voice_profiles: Dict[str, Dict[str, Any]] = {}
    
    async def generate_dialogue(
        self,
        character: Dict[str, Any],
        situation: str,
        emotion: str = "neutral",
        speaking_to: Optional[str] = None,
        previous_lines: List[str] = None
    ) -> str:
        """
        Generate a dialogue line for a character.
        
        Args:
            character: Character data
            situation: What's happening in the scene
            emotion: Character's emotional state
            speaking_to: Who they're speaking to
            previous_lines: Recent dialogue for context
            
        Returns:
            Generated dialogue line
        """
        char_name = character.get("name", "Character")
        voice_profile = await self._get_voice_profile(character)
        
        context_lines = ""
        if previous_lines:
            context_lines = "\n".join(previous_lines[-5:])
        
        prompt = f"""Generate a dialogue line for this character:

CHARACTER: {char_name}
PERSONALITY: {', '.join(character.get('personality_traits', []))}
SPEAKING STYLE: {voice_profile.get('speaking_style', 'natural')}
VOCABULARY: {voice_profile.get('vocabulary_level', 'standard')}
SPEECH PATTERNS: {voice_profile.get('patterns', 'none specific')}

SITUATION: {situation}
EMOTION: {emotion}
SPEAKING TO: {speaking_to or 'general'}

RECENT DIALOGUE:
{context_lines or 'This is the start of the conversation.'}

Write ONE dialogue line that:
1. Matches the character's voice and personality
2. Fits the emotional context
3. Advances the conversation naturally

Return ONLY the dialogue line, no character name or quotes."""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="claude",
            max_tokens=200
        )
        
        # Clean up the response
        dialogue = response.strip().strip('"').strip("'")
        return dialogue
    
    async def generate_exchange(
        self,
        characters: List[Dict[str, Any]],
        situation: str,
        num_lines: int = 6,
        conflict_level: float = 0.5
    ) -> List[Dict[str, str]]:
        """
        Generate a dialogue exchange between characters.
        
        Args:
            characters: Characters in the exchange
            situation: What's happening
            num_lines: Number of dialogue lines to generate
            conflict_level: 0-1, how confrontational the exchange is
            
        Returns:
            List of {character, line} dictionaries
        """
        if len(characters) < 2:
            return []
        
        char_descriptions = []
        for char in characters:
            desc = f"{char.get('name')}: {', '.join(char.get('personality_traits', []))}"
            char_descriptions.append(desc)
        
        conflict_desc = "friendly" if conflict_level < 0.3 else "tense" if conflict_level < 0.7 else "confrontational"
        
        prompt = f"""Write a {conflict_desc} dialogue exchange between these characters:

CHARACTERS:
{chr(10).join(char_descriptions)}

SITUATION: {situation}

Write {num_lines} lines of dialogue alternating between characters.
Make each line reflect the character's personality.

Return JSON array:
[
  {{"character": "Name", "line": "Dialogue"}},
  ...
]"""
        
        response = await self.llm.generate(
            prompt=prompt,
            model="claude",
            max_tokens=1000
        )
        
        result = self.json_wrapper.extract_json(response)
        
        if not result or not isinstance(result, list):
            return []
        
        return result
    
    async def _get_voice_profile(self, character: Dict[str, Any]) -> Dict[str, Any]:
        """Get or generate a voice profile for a character."""
        char_name = character.get("name", "")
        
        if char_name in self.voice_profiles:
            return self.voice_profiles[char_name]
        
        # Generate voice profile
        traits = character.get("personality_traits", [])
        role = character.get("role", "")
        
        # Simple heuristic-based profile
        profile = {
            "speaking_style": "direct" if "confident" in traits else "hesitant" if "shy" in traits else "natural",
            "vocabulary_level": "sophisticated" if "intelligent" in traits else "simple" if "uneducated" in traits else "standard",
            "patterns": self._infer_patterns(traits, role),
        }
        
        self.voice_profiles[char_name] = profile
        return profile
    
    def _infer_patterns(self, traits: List[str], role: str) -> str:
        """Infer speech patterns from traits and role."""
        patterns = []
        
        if "sarcastic" in traits:
            patterns.append("uses sarcasm and dry humor")
        if "formal" in traits or "professional" in role.lower():
            patterns.append("speaks formally")
        if "nervous" in traits or "anxious" in traits:
            patterns.append("tends to ramble or stutter")
        if "wise" in traits or "mentor" in role.lower():
            patterns.append("speaks in metaphors and lessons")
        
        return "; ".join(patterns) if patterns else "natural speech patterns"

