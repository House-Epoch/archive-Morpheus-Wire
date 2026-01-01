"""
Scene Agent - Prose generation for scenes.

Uses Grok-2 with temperature 0.76 for creative,
natural prose generation with strong voice differentiation.

Features:
- Context Vector Array (CVA) integration
- Emotional targeting
- Voice signature adherence
- Quality scoring integration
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

logger = logging.getLogger("morpheus.agents.scene")


@dataclass
class SceneContext:
    """Context for scene generation."""

    location: str
    time_of_day: str
    pov_character: str
    characters: List[str]
    beats: List[str]
    purpose: str

    # Emotional targeting
    target_emotional_point: Optional[str] = None
    target_stakes: float = 0.5

    # From CVA
    entity_context: Dict[str, Any] = None
    relationship_context: List[Dict] = None
    rolling_context: List[str] = None
    voice_signatures: Dict[str, str] = None


@dataclass
class SceneOutput:
    """Output from scene generation."""

    prose: str
    word_count: int
    emotional_point_achieved: Optional[str] = None
    quality_score: float = 0.0
    voice_adherence: Dict[str, float] = None
    sensory_density: float = 0.0


class SceneAgent(BaseAgent):
    """
    Agent for generating scene prose.

    Uses Grok-2 for:
    - Higher temperature tolerance without going off-rails
    - Strong voice differentiation between characters
    - "Surprising but inevitable" plot beats
    - Cost-effective high-volume prose generation

    Performance target: < 3,500ms per scene
    """

    # Target words per scene by tier
    TIER_WORD_TARGETS = {
        "short_form": 400,
        "short_story": 600,
        "medium_production": 800,
        "full_production": 1000,
        "feature_length": 1200,
    }

    def __init__(self, config: AgentConfig):
        if config.agent_type != AgentType.SCENE_WRITER:
            config.agent_type = AgentType.SCENE_WRITER
        super().__init__(config)
        self.sanitizer = OutputSanitizer()

    def get_target_words(self) -> int:
        """Get target word count for current tier."""
        return self.TIER_WORD_TARGETS.get(
            self.config.length_tier,
            800
        )

    def build_system_prompt(self, genre: str) -> str:
        """Build system prompt for scene generation."""
        return AgentPrompts.get_scene_system_prompt(genre)

    def build_user_prompt(
        self,
        scene_context: SceneContext,
        genre: str,
    ) -> str:
        """Build user prompt with full context."""
        target_words = self.get_target_words()
        scope = self.calculate_scope("scene_write")
        focus = self.get_focus(scope)

        return AgentPrompts.get_scene_user_prompt(
            location=scene_context.location,
            time_of_day=scene_context.time_of_day,
            pov_character=scene_context.pov_character,
            characters=scene_context.characters,
            beats=scene_context.beats,
            purpose=scene_context.purpose,
            target_emotional_point=scene_context.target_emotional_point,
            target_stakes=scene_context.target_stakes,
            entity_context=scene_context.entity_context,
            relationship_context=scene_context.relationship_context,
            rolling_context=scene_context.rolling_context,
            voice_signatures=scene_context.voice_signatures,
            target_words=target_words,
            description_ratio=focus.description_ratio,
            genre=genre,
        )

    async def execute(
        self,
        scene_context: SceneContext,
        genre: str = "General Fiction",
        entity_names: Optional[Dict[str, str]] = None,
    ) -> AgentResult[SceneOutput]:
        """
        Generate prose for a scene.

        Args:
            scene_context: Full context for the scene
            genre: Story genre
            entity_names: Mapping of tags to display names for sanitization

        Returns:
            AgentResult containing SceneOutput with prose and metrics
        """
        self._start_operation("scene_write")

        try:
            # Build prompts
            t_start = time.time()
            system_prompt = self.build_system_prompt(genre)
            user_prompt = self.build_user_prompt(scene_context, genre)
            self.metrics.prompt_assembly_ms = (time.time() - t_start) * 1000

            # Call LLM
            t_start = time.time()
            from ..core.llm import call_grok

            response = await call_grok(
                prompt=user_prompt,
                system_prompt=system_prompt,
                model="grok-2",
                temperature=self.temperature,
                max_tokens=self.config.max_tokens,
            )
            self.metrics.llm_call_ms = (time.time() - t_start) * 1000

            # Sanitize output
            t_start = time.time()
            sanitized_prose = self.sanitizer.sanitize(response, entity_names)
            self.metrics.output_sanitization_ms = (time.time() - t_start) * 1000

            # Calculate quality metrics
            word_count = len(sanitized_prose.split())
            quality_score = self._calculate_quality_score(sanitized_prose)
            voice_adherence = self._check_voice_adherence(
                sanitized_prose,
                scene_context.voice_signatures or {}
            )
            sensory_density = self._calculate_sensory_density(sanitized_prose)

            output = SceneOutput(
                prose=sanitized_prose,
                word_count=word_count,
                target_emotional_point=scene_context.target_emotional_point,
                quality_score=quality_score,
                voice_adherence=voice_adherence,
                sensory_density=sensory_density,
            )

            self._end_operation(True)

            # Check if quality is acceptable
            warnings = []
            if quality_score < 0.6:
                warnings.append(f"Quality score below threshold: {quality_score:.2f}")

            return AgentResult(
                success=True,
                data=output,
                metrics=self.metrics,
                warnings=warnings
            )

        except Exception as e:
            self._end_operation(False, str(e))
            return AgentResult(
                success=False,
                error=str(e),
                metrics=self.metrics
            )

    def _calculate_quality_score(self, prose: str) -> float:
        """
        Calculate quality score for generated prose.

        Dimensions (from Creative Mechanics):
        - voice_variance: 0.15
        - sensory_density: 0.15
        - verb_strength: 0.15
        - rhythm_variance: 0.15
        - subtext_presence: 0.20
        - specificity: 0.20
        """
        scores = {}

        # Sensory density (2-5% optimal)
        sensory_words = ["saw", "heard", "felt", "smelled", "tasted", "touched",
                         "warm", "cold", "bright", "dark", "loud", "soft"]
        word_count = len(prose.split())
        sensory_count = sum(1 for word in prose.lower().split()
                           if any(sw in word for sw in sensory_words))
        sensory_ratio = sensory_count / max(1, word_count)
        scores["sensory_density"] = min(1.0, sensory_ratio / 0.05) * 0.15

        # Sentence rhythm variance
        sentences = [s.strip() for s in prose.split('.') if s.strip()]
        if len(sentences) >= 2:
            lengths = [len(s.split()) for s in sentences]
            avg_len = sum(lengths) / len(lengths)
            variance = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)
            # Good variance is between 15-50
            rhythm_score = min(1.0, variance / 30)
            scores["rhythm_variance"] = rhythm_score * 0.15
        else:
            scores["rhythm_variance"] = 0.0

        # Verb strength (penalize weak verbs + adverbs)
        weak_patterns = ["was ", "were ", "is ", "are ", "very ", "really "]
        weak_count = sum(prose.lower().count(p) for p in weak_patterns)
        weak_ratio = weak_count / max(1, word_count)
        scores["verb_strength"] = max(0, 1 - weak_ratio * 10) * 0.15

        # Specificity (concrete nouns, proper nouns)
        import re
        proper_nouns = len(re.findall(r'\b[A-Z][a-z]+\b', prose))
        specificity_ratio = proper_nouns / max(1, word_count)
        scores["specificity"] = min(1.0, specificity_ratio * 20) * 0.20

        # Subtext (dialogue with action beats)
        dialogue_count = prose.count('"')
        action_beats = len(re.findall(r'"\s*[A-Z]', prose))
        if dialogue_count > 0:
            subtext_ratio = action_beats / (dialogue_count / 2)
            scores["subtext_presence"] = min(1.0, subtext_ratio) * 0.20
        else:
            scores["subtext_presence"] = 0.10

        # Voice variance (placeholder - would need character-specific analysis)
        scores["voice_variance"] = 0.10

        return sum(scores.values())

    def _check_voice_adherence(
        self,
        prose: str,
        voice_signatures: Dict[str, str]
    ) -> Dict[str, float]:
        """Check if character voices match their signatures."""
        adherence = {}
        # Placeholder - would need NLP analysis
        for char, signature in voice_signatures.items():
            adherence[char] = 0.8  # Default score
        return adherence

    def _calculate_sensory_density(self, prose: str) -> float:
        """Calculate sensory detail density."""
        sensory_words = [
            "saw", "see", "seeing", "watched", "looked",
            "heard", "hear", "listening", "sound",
            "felt", "feel", "touched", "warm", "cold", "rough", "smooth",
            "smelled", "smell", "scent", "odor", "fragrance",
            "tasted", "taste", "sweet", "bitter", "sour",
        ]
        word_count = len(prose.split())
        sensory_count = sum(
            1 for word in prose.lower().split()
            if word in sensory_words
        )
        return sensory_count / max(1, word_count)
