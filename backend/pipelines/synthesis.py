"""
Synthesis Pipeline - Context preparation and compilation.

Coordinates:
- Context cache building
- CVA compilation
- Entity context preparation
- Rolling context management
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..agents import ContextSynthesizer, AgentConfig, AgentType
from ..context import ContextCache, ContextVectorArray, RollingContext

logger = logging.getLogger("morpheus.pipelines.synthesis")


@dataclass
class SynthesisPipelineResult:
    """Result from the synthesis pipeline."""

    success: bool
    cva: Optional[ContextVectorArray]
    cache_built: bool

    # Metrics
    total_time_ms: float
    cache_build_time_ms: float
    synthesis_time_ms: float


class SynthesisPipeline:
    """
    High-level pipeline for context synthesis.

    Orchestrates:
    1. Context cache building/updating
    2. Context Vector Array compilation
    3. Rolling context integration
    4. Token budget allocation

    This pipeline should be run before scene/outline generation
    to ensure context is ready.
    """

    CACHE_BUILD_TARGET_MS = 500

    def __init__(
        self,
        story_id: str,
        length_tier: str = "medium_production",
    ):
        self.story_id = story_id
        self.length_tier = length_tier

        self.synthesizer = ContextSynthesizer(AgentConfig(
            agent_type=AgentType.CONTEXT_SYNTHESIZER,
            story_id=story_id,
            length_tier=length_tier,
        ))

        self.cache = ContextCache(story_id)
        self.rolling = RollingContext(story_id)

        self._start_time: float = 0

    async def prepare_context(
        self,
        entities: List[Dict],
        relationships: List[Dict] = None,
        recent_scenes: List[Dict] = None,
        rebuild_cache: bool = False,
    ) -> SynthesisPipelineResult:
        """
        Prepare context for generation by building/updating cache.

        Args:
            entities: List of entity data dicts
            relationships: List of relationship data dicts
            recent_scenes: Recent scenes for rolling context
            rebuild_cache: Force cache rebuild

        Returns:
            SynthesisPipelineResult with cache and timing info
        """
        self._start_time = time.time()
        cache_built = False

        logger.info(f"[SynthesisPipeline] Preparing context for {len(entities)} entities")

        # Build/rebuild cache if needed
        cache_start = time.time()
        if not self.cache.is_built or rebuild_cache:
            await self.cache.build(
                entities=entities,
                relationships=relationships or [],
                recent_scenes=recent_scenes or [],
            )
            cache_built = True
        cache_time_ms = (time.time() - cache_start) * 1000

        # Update rolling context from recent scenes
        if recent_scenes:
            for scene in recent_scenes:
                self.rolling.add_from_scene(scene)

        total_time = self._elapsed_ms()

        logger.info(
            f"[SynthesisPipeline] Context prepared in {total_time:.0f}ms "
            f"(cache: {cache_time_ms:.0f}ms)"
        )

        return SynthesisPipelineResult(
            success=True,
            cva=None,  # CVA built on demand
            cache_built=cache_built,
            total_time_ms=total_time,
            cache_build_time_ms=cache_time_ms,
            synthesis_time_ms=0,
        )

    async def synthesize_for_scene(
        self,
        scene_entities: List[str],
        location: str,
        time_of_day: str,
        pov_character: str,
        target_emotional_point: Optional[str] = None,
        target_stakes: float = 0.5,
        total_tokens: int = 4000,
    ) -> SynthesisPipelineResult:
        """
        Synthesize context specifically for a scene.

        Args:
            scene_entities: Entity tags present in scene
            location: Scene location
            time_of_day: Time of day
            pov_character: POV character tag
            target_emotional_point: Target emotional state
            target_stakes: Target stakes level
            total_tokens: Token budget

        Returns:
            SynthesisPipelineResult with compiled CVA
        """
        self._start_time = time.time()

        logger.info(
            f"[SynthesisPipeline] Synthesizing for scene at {location} "
            f"with {len(scene_entities)} entities"
        )

        # Build entity data from cache
        entity_data = []
        for tag in scene_entities:
            entity_state = self.cache.get_entity_state(tag)
            entity_summary = self.cache.get_entity_summary(tag)

            entity_data.append({
                "entity_id": tag,
                "name": tag,  # Would be resolved from entity data
                "entity_type": "character" if tag.startswith("[CHAR_") else "other",
                "is_pov": tag == pov_character,
                **(entity_state or {}),
                "summary": entity_summary,
            })

        # Build relationship data from cache
        relationship_data = []
        for i, tag_a in enumerate(scene_entities):
            for tag_b in scene_entities[i+1:]:
                rel_state = self.cache.get_relationship_state(tag_a, tag_b)
                if rel_state:
                    relationship_data.append({
                        "entity_a_id": tag_a,
                        "entity_b_id": tag_b,
                        **rel_state,
                    })

        # Get rolling context for scene
        rolling = self.rolling.get_for_scene(
            characters_in_scene=scene_entities,
            location=location,
        )

        # Previous scenes would come from scene data
        previous_scenes = []

        # Synthesize
        synth_start = time.time()
        result = await self.synthesizer.execute(
            entities=entity_data,
            relationships=relationship_data,
            location=location,
            time_of_day=time_of_day,
            pov_character=pov_character,
            previous_scenes=previous_scenes,
            target_emotional_point=target_emotional_point,
            target_stakes=target_stakes,
            total_tokens=total_tokens,
        )
        synth_time_ms = (time.time() - synth_start) * 1000

        if not result.success:
            logger.error(f"[SynthesisPipeline] Synthesis failed: {result.error}")
            return SynthesisPipelineResult(
                success=False,
                cva=None,
                cache_built=False,
                total_time_ms=self._elapsed_ms(),
                cache_build_time_ms=0,
                synthesis_time_ms=synth_time_ms,
            )

        # Convert synthesized context to CVA
        cva = self._build_cva(result.data, rolling)

        total_time = self._elapsed_ms()

        logger.info(
            f"[SynthesisPipeline] Synthesis complete in {total_time:.0f}ms - "
            f"CVA with {cva.entity_count} entities"
        )

        return SynthesisPipelineResult(
            success=True,
            cva=cva,
            cache_built=False,
            total_time_ms=total_time,
            cache_build_time_ms=0,
            synthesis_time_ms=synth_time_ms,
        )

    def _build_cva(
        self,
        synthesized,
        rolling_context: List[str],
    ) -> ContextVectorArray:
        """Build CVA from synthesized context."""
        from ..context.vector_array import EntityContext, RelationshipContext

        cva = ContextVectorArray(
            location_context=synthesized.location,
            time_context=synthesized.time_of_day,
            pov_character=synthesized.pov_character,
            target_emotional_point=synthesized.target_emotional_point,
            target_stakes=synthesized.target_stakes,
            rolling_context=rolling_context,
            total_tokens=synthesized.total_tokens,
            allocation=synthesized.allocation,
        )

        # Add entities
        for entity_data in synthesized.entities:
            ctx = EntityContext(
                tag=entity_data.tag,
                name=entity_data.name,
                priority=entity_data.priority,
                compressed=entity_data.summary,
                voice_signature=entity_data.voice_signature,
            )
            if entity_data.current_state:
                ctx.emotional_point = entity_data.current_state.get("emotional_point")
                ctx.stakes = entity_data.current_state.get("stakes", 0.5)
                ctx.arc_position = entity_data.current_state.get("arc_position", 0.0)

            cva.entities[entity_data.tag] = ctx

        cva.entity_count = len(cva.entities)
        cva.relationship_count = 0  # Would add relationship processing

        return cva

    def _elapsed_ms(self) -> float:
        return (time.time() - self._start_time) * 1000

    # ═══════════════════════════════════════════════════════════════
    # CACHE MANAGEMENT
    # ═══════════════════════════════════════════════════════════════

    def invalidate_entity(self, entity_tag: str) -> None:
        """Invalidate cache for an entity."""
        self.cache.invalidate_entity(entity_tag)

    def invalidate_relationship(self, entity_a: str, entity_b: str) -> None:
        """Invalidate cache for a relationship."""
        self.cache.invalidate_relationship(entity_a, entity_b)

    def add_rolling_context(
        self,
        fact: str,
        scene_id: Optional[str] = None,
        entity_tags: List[str] = None,
    ) -> None:
        """Add a fact to rolling context."""
        self.rolling.add(
            fact=fact,
            scene_id=scene_id,
            entity_tags=entity_tags or [],
        )

    def decay_rolling_context(self) -> None:
        """Apply decay to rolling context (call after each scene)."""
        self.rolling.decay_all()
