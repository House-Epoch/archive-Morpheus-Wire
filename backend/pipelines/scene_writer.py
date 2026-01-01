"""
Scene Writer Pipeline - Scene prose generation orchestration.

Coordinates:
- Context Vector Array compilation
- Scene prose generation
- Quality validation and retry
- Output sanitization
- Continuity checking
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..agents import (
    SceneAgent,
    ContinuityAgent,
    AgentConfig,
    AgentType,
    OutputSanitizer,
)
from ..agents.scene_agent import SceneContext, SceneOutput
from ..agents.continuity_agent import ContinuityCheckInput, ContinuityConflict
from ..context import ContextCache, ContextVectorArray, RollingContext
from ..creative import QualityScorer

logger = logging.getLogger("morpheus.pipelines.scene_writer")


@dataclass
class ScenePipelineResult:
    """Result from the scene writer pipeline."""

    success: bool
    prose: str
    word_count: int

    # Quality
    quality_score: float
    quality_passed: bool

    # Continuity
    conflicts: List[ContinuityConflict]
    conflicts_found: int

    # Metrics
    total_time_ms: float
    generation_time_ms: float
    continuity_check_time_ms: float

    # For retry logic
    regenerated: bool = False
    regeneration_reason: Optional[str] = None


class SceneWriterPipeline:
    """
    High-level pipeline for scene prose generation.

    Orchestrates:
    1. Context Vector Array (CVA) compilation
    2. Scene prose generation with Grok
    3. Output sanitization
    4. Quality scoring
    5. Continuity checking
    6. Auto-regeneration if quality fails

    Performance target: < 3,500ms per scene
    """

    PERFORMANCE_BUDGET_MS = 3500
    QUALITY_THRESHOLD = 0.6
    MAX_REGENERATIONS = 1

    def __init__(
        self,
        story_id: str,
        length_tier: str = "medium_production",
        context_cache: Optional[ContextCache] = None,
        rolling_context: Optional[RollingContext] = None,
    ):
        self.story_id = story_id
        self.length_tier = length_tier
        self.context_cache = context_cache
        self.rolling_context = rolling_context

        self.scene_agent = SceneAgent(AgentConfig(
            agent_type=AgentType.SCENE_WRITER,
            story_id=story_id,
            length_tier=length_tier,
        ))

        self.continuity_agent = ContinuityAgent(AgentConfig(
            agent_type=AgentType.CONTINUITY,
            story_id=story_id,
            length_tier=length_tier,
        ))

        self.quality_scorer = QualityScorer()
        self.sanitizer = OutputSanitizer()

        self._start_time: float = 0

    async def run(
        self,
        scene_id: str,
        location: str,
        time_of_day: str,
        pov_character: str,
        characters: List[str],
        beats: List[str],
        purpose: str,
        genre: str = "General Fiction",
        target_emotional_point: Optional[str] = None,
        target_stakes: float = 0.5,
        previous_scene: Optional[Dict] = None,
        entity_names: Optional[Dict[str, str]] = None,
    ) -> ScenePipelineResult:
        """
        Run the complete scene generation pipeline.

        Args:
            scene_id: Unique scene identifier
            location: Scene location
            time_of_day: Time of day
            pov_character: POV character tag
            characters: List of character tags in scene
            beats: List of story beats to hit
            purpose: Scene's dramatic purpose
            genre: Story genre
            target_emotional_point: Target emotional state
            target_stakes: Target stakes level
            previous_scene: Previous scene data for continuity
            entity_names: Tag to name mapping for sanitization

        Returns:
            ScenePipelineResult with prose and quality metrics
        """
        self._start_time = time.time()
        regenerated = False
        regen_reason = None

        logger.info(f"[ScenePipeline] Starting scene {scene_id}")

        # Build scene context
        scene_context = SceneContext(
            location=location,
            time_of_day=time_of_day,
            pov_character=pov_character,
            characters=characters,
            beats=beats,
            purpose=purpose,
            target_emotional_point=target_emotional_point,
            target_stakes=target_stakes,
        )

        # Add context from cache if available
        if self.context_cache:
            scene_context.entity_context = self._build_entity_context(characters)
            scene_context.voice_signatures = self._build_voice_signatures(characters)

        if self.rolling_context:
            scene_context.rolling_context = self.rolling_context.get_for_scene(
                characters_in_scene=characters,
                location=location,
            )

        # Generate scene
        gen_start = time.time()
        result = await self.scene_agent.execute(
            scene_context=scene_context,
            genre=genre,
            entity_names=entity_names,
        )
        gen_time_ms = (time.time() - gen_start) * 1000

        if not result.success:
            return ScenePipelineResult(
                success=False,
                prose="",
                word_count=0,
                quality_score=0.0,
                quality_passed=False,
                conflicts=[],
                conflicts_found=0,
                total_time_ms=self._elapsed_ms(),
                generation_time_ms=gen_time_ms,
                continuity_check_time_ms=0,
            )

        scene_output = result.data
        prose = scene_output.prose
        quality_score = scene_output.quality_score

        # Check if regeneration needed
        if quality_score < self.QUALITY_THRESHOLD:
            logger.info(f"[ScenePipeline] Quality {quality_score:.2f} below threshold, regenerating")

            # Try regeneration with adjusted parameters
            regen_result = await self._regenerate_with_recovery(
                scene_context=scene_context,
                genre=genre,
                entity_names=entity_names,
                quality_feedback=quality_score,
            )

            if regen_result and regen_result.data:
                if regen_result.data.quality_score > quality_score:
                    prose = regen_result.data.prose
                    quality_score = regen_result.data.quality_score
                    regenerated = True
                    regen_reason = f"Quality improved from {scene_output.quality_score:.2f}"

        # Run continuity check
        cont_start = time.time()
        cont_result = await self.continuity_agent.execute(
            ContinuityCheckInput(
                scene_id=scene_id,
                scene_prose=prose,
                scene_position=0.5,  # Would come from scene data
                characters_in_scene=characters,
                location_tag=location,
                time_of_day=time_of_day,
                previous_scene_summary=previous_scene.get("summary") if previous_scene else None,
                previous_emotional_state=previous_scene.get("target_emotional_point") if previous_scene else None,
            )
        )
        cont_time_ms = (time.time() - cont_start) * 1000

        conflicts = []
        if cont_result.success and cont_result.data:
            conflicts = cont_result.data.conflicts

        # Update rolling context with this scene
        if self.rolling_context:
            self.rolling_context.add(
                f"Scene at {location}: {purpose}",
                weight=0.85,
                scene_id=scene_id,
                entity_tags=characters,
            )

        total_time = self._elapsed_ms()

        logger.info(
            f"[ScenePipeline] Complete in {total_time:.0f}ms - "
            f"Quality: {quality_score:.2f}, Conflicts: {len(conflicts)}"
        )

        return ScenePipelineResult(
            success=True,
            prose=prose,
            word_count=len(prose.split()),
            quality_score=quality_score,
            quality_passed=quality_score >= self.QUALITY_THRESHOLD,
            conflicts=conflicts,
            conflicts_found=len(conflicts),
            total_time_ms=total_time,
            generation_time_ms=gen_time_ms,
            continuity_check_time_ms=cont_time_ms,
            regenerated=regenerated,
            regeneration_reason=regen_reason,
        )

    async def _regenerate_with_recovery(
        self,
        scene_context: SceneContext,
        genre: str,
        entity_names: Optional[Dict[str, str]],
        quality_feedback: float,
    ):
        """Attempt regeneration with adjusted parameters."""
        # Adjust context for recovery
        recovery_context = scene_context
        recovery_context.rolling_context = (recovery_context.rolling_context or []) + [
            "RECOVERY: Previous generation lacked engagement. Focus on sensory details and strong verbs."
        ]

        # Regenerate with higher temperature
        original_temp = self.scene_agent.temperature
        self.scene_agent.config.temperature = min(1.0, original_temp + 0.1)

        result = await self.scene_agent.execute(
            scene_context=recovery_context,
            genre=genre,
            entity_names=entity_names,
        )

        # Restore temperature
        self.scene_agent.config.temperature = original_temp

        return result

    def _build_entity_context(self, characters: List[str]) -> Dict[str, Any]:
        """Build entity context from cache."""
        if not self.context_cache:
            return {}

        context = {}
        for char in characters:
            summary = self.context_cache.get_entity_summary(char)
            if summary:
                context[char] = summary

        return context

    def _build_voice_signatures(self, characters: List[str]) -> Dict[str, str]:
        """Build voice signatures from cache."""
        if not self.context_cache:
            return {}

        signatures = {}
        for char in characters:
            sig = self.context_cache.get_voice_signature(char)
            if sig:
                signatures[char] = sig

        return signatures

    def _elapsed_ms(self) -> float:
        return (time.time() - self._start_time) * 1000
