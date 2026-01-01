"""
Context Synthesizer Agent - CVA compilation and context management.

Uses Claude Haiku with temperature 0.3 for fast,
accurate context synthesis.

Features:
- Context Vector Array compilation
- Entity context prioritization
- Rolling context management
- Token budget allocation
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .base_agent import (
    AgentConfig,
    AgentResult,
    AgentType,
    BaseAgent,
    agent_log,
)

logger = logging.getLogger("morpheus.agents.context_synthesizer")


@dataclass
class EntityContextData:
    """Processed context for an entity."""

    tag: str
    name: str
    priority: float
    summary: str
    voice_signature: Optional[str] = None
    current_state: Optional[Dict] = None
    relationships: List[Dict] = field(default_factory=list)


@dataclass
class SynthesizedContext:
    """Full synthesized context ready for generation."""

    # Entities (sorted by priority)
    entities: List[EntityContextData]

    # Scene context
    location: str
    time_of_day: str
    pov_character: str

    # Emotional targeting
    target_emotional_point: Optional[str] = None
    target_stakes: float = 0.5

    # Rolling context
    rolling_context: List[str]

    # Token allocation
    total_tokens: int
    allocation: Dict[str, int]

    # Compiled prompt text
    prompt_text: str = ""


class ContextSynthesizer(BaseAgent):
    """
    Agent for synthesizing context into generation-ready format.

    Uses Claude Haiku for:
    - Fast context compilation
    - Accurate summarization
    - Low cost per operation

    Performance target: < 200ms for context compilation
    """

    # Token allocation weights by tier
    TOKEN_ALLOCATION = {
        "short_form": {
            "entities": 0.20,
            "relationships": 0.05,
            "rolling_context": 0.10,
            "scene_context": 0.10,
            "generation": 0.55,
        },
        "medium_production": {
            "entities": 0.30,
            "relationships": 0.10,
            "rolling_context": 0.15,
            "scene_context": 0.10,
            "generation": 0.35,
        },
        "feature_length": {
            "entities": 0.35,
            "relationships": 0.15,
            "rolling_context": 0.15,
            "scene_context": 0.10,
            "generation": 0.25,
        },
    }

    # Priority weights
    PRIORITY_WEIGHTS = {
        "pov_character": 1.0,
        "main_character": 0.8,
        "scene_character": 0.7,
        "mentioned_character": 0.5,
        "location": 0.6,
        "prop": 0.4,
    }

    def __init__(self, config: AgentConfig):
        if config.agent_type != AgentType.CONTEXT_SYNTHESIZER:
            config.agent_type = AgentType.CONTEXT_SYNTHESIZER
        super().__init__(config)

    async def execute(
        self,
        entities: List[Dict],
        relationships: List[Dict] = None,
        location: str = "",
        time_of_day: str = "",
        pov_character: str = "",
        previous_scenes: List[Dict] = None,
        target_emotional_point: str = None,
        target_stakes: float = 0.5,
        total_tokens: int = 4000,
    ) -> AgentResult[SynthesizedContext]:
        """
        Synthesize context for generation.

        Args:
            entities: List of entity data dicts
            relationships: List of relationship data dicts
            location: Scene location
            time_of_day: Time of day
            pov_character: POV character tag
            previous_scenes: Previous scenes for rolling context
            target_emotional_point: Target emotional state
            target_stakes: Target stakes level
            total_tokens: Total token budget

        Returns:
            AgentResult containing SynthesizedContext
        """
        self._start_operation("context_synthesis")

        try:
            t_start = time.time()

            # Calculate token allocation
            allocation = self._calculate_allocation(total_tokens)

            # Process entities with priority
            processed_entities = self._process_entities(
                entities,
                pov_character,
                allocation.get("entities", 1000),
            )

            # Build rolling context
            rolling = self._build_rolling_context(
                previous_scenes or [],
                allocation.get("rolling_context", 500),
            )

            self.metrics.context_extraction_ms = (time.time() - t_start) * 1000

            # Compile to prompt text
            t_start = time.time()
            prompt_text = self._compile_prompt_text(
                processed_entities,
                relationships or [],
                location,
                time_of_day,
                pov_character,
                rolling,
                target_emotional_point,
                target_stakes,
            )
            self.metrics.prompt_assembly_ms = (time.time() - t_start) * 1000

            result = SynthesizedContext(
                entities=processed_entities,
                location=location,
                time_of_day=time_of_day,
                pov_character=pov_character,
                target_emotional_point=target_emotional_point,
                target_stakes=target_stakes,
                rolling_context=rolling,
                total_tokens=total_tokens,
                allocation=allocation,
                prompt_text=prompt_text,
            )

            self._end_operation(True)

            return AgentResult(
                success=True,
                data=result,
                metrics=self.metrics,
            )

        except Exception as e:
            self._end_operation(False, str(e))
            return AgentResult(
                success=False,
                error=str(e),
                metrics=self.metrics,
            )

    def _calculate_allocation(self, total_tokens: int) -> Dict[str, int]:
        """Calculate token allocation based on tier."""
        weights = self.TOKEN_ALLOCATION.get(
            self.config.length_tier,
            self.TOKEN_ALLOCATION["medium_production"]
        )

        return {
            key: int(total_tokens * weight)
            for key, weight in weights.items()
        }

    def _process_entities(
        self,
        entities: List[Dict],
        pov_character: str,
        token_budget: int,
    ) -> List[EntityContextData]:
        """Process entities with priority weighting."""
        processed = []

        for entity in entities:
            tag = entity.get("entity_id") or entity.get("tag", "")
            entity_type = entity.get("entity_type", "character")

            # Calculate priority
            if tag == pov_character:
                priority = self.PRIORITY_WEIGHTS["pov_character"]
            elif entity_type == "character":
                priority = self.PRIORITY_WEIGHTS["main_character"]
            elif entity_type == "location":
                priority = self.PRIORITY_WEIGHTS["location"]
            else:
                priority = self.PRIORITY_WEIGHTS.get(entity_type, 0.5)

            # Build summary
            summary = self._build_entity_summary(entity, priority)

            processed.append(EntityContextData(
                tag=tag,
                name=entity.get("name", tag),
                priority=priority,
                summary=summary,
                voice_signature=entity.get("voice_signature"),
                current_state={
                    "emotional_point": entity.get("current_emotional_point"),
                    "stakes": entity.get("current_stakes"),
                    "arc_position": entity.get("current_arc_position"),
                },
                relationships=entity.get("relationships", []),
            ))

        # Sort by priority
        processed.sort(key=lambda e: e.priority, reverse=True)

        # Trim to budget (rough estimate: 50 tokens per entity)
        max_entities = max(1, token_budget // 50)
        return processed[:max_entities]

    def _build_entity_summary(self, entity: Dict, priority: float) -> str:
        """Build summary based on priority level."""
        name = entity.get("name", entity.get("entity_id", "Unknown"))

        if priority >= 0.9:
            # Full summary for POV
            parts = [name]
            if entity.get("arc_type"):
                parts.append(f"Arc: {entity['arc_type']}")
            if entity.get("core_tension"):
                parts.append(f"Tension: {entity['core_tension']}")
            if entity.get("current_emotional_point"):
                parts.append(f"Emotional state: {entity['current_emotional_point']}")
            return " | ".join(parts)

        elif priority >= 0.7:
            # Focused summary
            parts = [name]
            if entity.get("arc_type"):
                parts.append(f"({entity['arc_type']})")
            return " ".join(parts)

        else:
            # Minimal summary
            return name

    def _build_rolling_context(
        self,
        previous_scenes: List[Dict],
        token_budget: int,
    ) -> List[str]:
        """Build rolling context from previous scenes."""
        context_items = []
        decay_factor = 0.85

        # Take last 5 scenes
        for i, scene in enumerate(reversed(previous_scenes[-5:])):
            weight = decay_factor ** i

            if weight < 0.4:
                continue

            summary = scene.get("summary") or scene.get("purpose", "")
            if summary:
                context_items.append(f"[{weight:.2f}] {summary[:100]}")

        # Trim to budget (rough estimate: 20 tokens per item)
        max_items = max(1, token_budget // 20)
        return context_items[:max_items]

    def _compile_prompt_text(
        self,
        entities: List[EntityContextData],
        relationships: List[Dict],
        location: str,
        time_of_day: str,
        pov_character: str,
        rolling_context: List[str],
        target_emotional_point: Optional[str],
        target_stakes: float,
    ) -> str:
        """Compile all context into prompt-ready text."""
        sections = []

        # Scene context
        if location or time_of_day:
            sections.append(f"SCENE: {location} | {time_of_day}")

        if pov_character:
            sections.append(f"POV: {pov_character}")

        # Entities
        if entities:
            sections.append("\nCHARACTERS & ENTITIES:")
            for entity in entities:
                sections.append(f"  {entity.summary}")

        # Relationships
        if relationships:
            sections.append("\nRELATIONSHIPS:")
            for rel in relationships[:5]:
                sections.append(
                    f"  {rel.get('entity_a_id')} ⇄ {rel.get('entity_b_id')}: "
                    f"{rel.get('relationship_type')} "
                    f"(valence: {rel.get('current_valence', 0):.1f})"
                )

        # Rolling context
        if rolling_context:
            sections.append("\nPREVIOUS CONTEXT:")
            for item in rolling_context:
                sections.append(f"  {item}")

        # Emotional target
        if target_emotional_point:
            sections.append(f"\nTARGET EMOTION: {target_emotional_point}")
            sections.append(f"STAKES LEVEL: {target_stakes:.1f}")

        return "\n".join(sections)
