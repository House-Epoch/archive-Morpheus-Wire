"""
Dialogue Agent - Natural speech pattern generation.

Uses Grok-2 with temperature 0.8 for natural,
character-differentiated dialogue.

Features:
- Voice signature adherence
- Subtext generation
- Character relationship awareness
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .base_agent import (
    AgentConfig,
    AgentResult,
    AgentType,
    BaseAgent,
    agent_log,
)
from .prompts import AgentPrompts
from .sanitizer import OutputSanitizer

logger = logging.getLogger("morpheus.agents.dialogue")


@dataclass
class DialogueContext:
    """Context for dialogue generation."""

    characters: List[str]
    pov_character: str
    situation: str
    goal: str  # What the dialogue needs to accomplish

    # Character details
    voice_signatures: Dict[str, str]
    character_relationships: Dict[str, Dict]

    # Emotional state
    emotional_beats: List[str]
    tension_level: float = 0.5

    # Subtext
    hidden_agendas: Optional[Dict[str, str]] = None


@dataclass
class DialogueOutput:
    """Output from dialogue generation."""

    dialogue: str
    word_count: int
    speakers: List[str]
    subtext_notes: Optional[str] = None
    voice_adherence: Dict[str, float] = None


class DialogueAgent(BaseAgent):
    """
    Agent for generating character dialogue.

    Uses Grok-2 at high temperature (0.8) for:
    - Natural, differentiated character voices
    - Strong subtext and tension
    - Relationship-aware interactions

    Key principle: What characters DON'T say is as important as what they do.
    """

    def __init__(self, config: AgentConfig):
        if config.agent_type != AgentType.DIALOGUE:
            config.agent_type = AgentType.DIALOGUE
        super().__init__(config)
        self.sanitizer = OutputSanitizer()

    def build_system_prompt(self) -> str:
        """Build system prompt for dialogue generation."""
        return AgentPrompts.get_dialogue_system_prompt()

    def build_user_prompt(self, context: DialogueContext) -> str:
        """Build user prompt with character context."""
        return AgentPrompts.get_dialogue_user_prompt(
            characters=context.characters,
            pov_character=context.pov_character,
            situation=context.situation,
            goal=context.goal,
            voice_signatures=context.voice_signatures,
            character_relationships=context.character_relationships,
            emotional_beats=context.emotional_beats,
            tension_level=context.tension_level,
            hidden_agendas=context.hidden_agendas,
        )

    async def execute(
        self,
        context: DialogueContext,
        entity_names: Optional[Dict[str, str]] = None,
    ) -> AgentResult[DialogueOutput]:
        """
        Generate dialogue for a scene or segment.

        Args:
            context: Full dialogue context
            entity_names: Mapping of tags to display names

        Returns:
            AgentResult containing DialogueOutput
        """
        self._start_operation("dialogue_generation")

        try:
            # Build prompts
            t_start = time.time()
            system_prompt = self.build_system_prompt()
            user_prompt = self.build_user_prompt(context)
            self.metrics.prompt_assembly_ms = (time.time() - t_start) * 1000

            # Call LLM
            t_start = time.time()
            from ..core.llm import call_grok

            response = await call_grok(
                prompt=user_prompt,
                system_prompt=system_prompt,
                model="grok-2",
                temperature=self.temperature,  # 0.8
                max_tokens=2000,
            )
            self.metrics.llm_call_ms = (time.time() - t_start) * 1000

            # Sanitize output
            t_start = time.time()
            sanitized = self.sanitizer.sanitize(response, entity_names)
            self.metrics.output_sanitization_ms = (time.time() - t_start) * 1000

            # Extract speakers
            speakers = self._extract_speakers(sanitized, context.characters)

            # Check voice adherence
            voice_adherence = self._check_voice_adherence(
                sanitized, context.voice_signatures
            )

            output = DialogueOutput(
                dialogue=sanitized,
                word_count=len(sanitized.split()),
                speakers=speakers,
                voice_adherence=voice_adherence,
            )

            self._end_operation(True)

            return AgentResult(
                success=True,
                data=output,
                metrics=self.metrics,
            )

        except Exception as e:
            self._end_operation(False, str(e))
            return AgentResult(
                success=False,
                error=str(e),
                metrics=self.metrics,
            )

    def _extract_speakers(
        self,
        dialogue: str,
        expected_characters: List[str]
    ) -> List[str]:
        """Extract unique speakers from dialogue."""
        import re

        # Look for dialogue attribution patterns
        # "text," Character said
        # Character: "text"
        patterns = [
            r'"[^"]+"\s+(\w+)\s+(?:said|asked|replied|whispered)',
            r'(\w+):\s*"',
            r'(\w+)\s+(?:said|asked|replied|whispered)',
        ]

        speakers = set()
        for pattern in patterns:
            matches = re.findall(pattern, dialogue)
            speakers.update(matches)

        # Filter to expected characters
        filtered = [s for s in speakers if s.lower() in
                   [c.lower() for c in expected_characters]]

        return list(filtered) or expected_characters[:2]

    def _check_voice_adherence(
        self,
        dialogue: str,
        voice_signatures: Dict[str, str]
    ) -> Dict[str, float]:
        """
        Check if dialogue matches character voice signatures.

        This is a simplified implementation - would use NLP in production.
        """
        adherence = {}

        for character, signature in voice_signatures.items():
            # Extract keywords from signature
            keywords = signature.lower().split()[:5]

            # Check for characteristic patterns
            char_lines = self._extract_character_lines(dialogue, character)

            if char_lines:
                score = 0.7  # Base score
                # Bonus for length variance (natural speech)
                if len(char_lines) > 1:
                    lengths = [len(l.split()) for l in char_lines]
                    if max(lengths) > min(lengths) * 1.5:
                        score += 0.1
                # Bonus for contractions (natural speech)
                if any("'" in line for line in char_lines):
                    score += 0.1
                adherence[character] = min(1.0, score)
            else:
                adherence[character] = 0.5

        return adherence

    def _extract_character_lines(
        self,
        dialogue: str,
        character: str
    ) -> List[str]:
        """Extract dialogue lines for a specific character."""
        import re

        lines = []
        # Pattern: "text," Character said
        pattern = rf'"([^"]+)"\s+{character}\s+'
        matches = re.findall(pattern, dialogue, re.IGNORECASE)
        lines.extend(matches)

        # Pattern: Character: "text"
        pattern = rf'{character}:\s*"([^"]+)"'
        matches = re.findall(pattern, dialogue, re.IGNORECASE)
        lines.extend(matches)

        return lines
