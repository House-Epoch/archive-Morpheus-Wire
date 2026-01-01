"""
Outline Pipeline - Story outline generation orchestration.

Coordinates:
- Context preparation
- Three-lens parallel generation
- Quality validation
- Conflict detection
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..agents import OutlineAgent, AgentConfig, AgentType
from ..agents.outline_agent import FourQuestions, CREATIVE_LENSES
from ..context import ContextCache
from ..creative import QualityScorer
from ..narrative import get_genre_template

logger = logging.getLogger("morpheus.pipelines.outline")


@dataclass
class OutlineOption:
    """A single outline option from the three-lens generation."""

    lens_code: str
    lens_name: str
    acts: List[Dict]
    quality_score: float = 0.0
    generation_time_ms: float = 0.0


@dataclass
class OutlinePipelineResult:
    """Result from the outline pipeline."""

    success: bool
    options: Dict[str, OutlineOption]  # A, B, C -> OutlineOption
    errors: List[str]
    total_time_ms: float

    # Metrics
    within_budget: bool  # < 4500ms target


class OutlinePipeline:
    """
    High-level pipeline for story outline generation.

    Orchestrates:
    1. Context preparation (from cache if available)
    2. Prompt building with four questions
    3. Parallel three-lens generation
    4. Quality scoring of results
    5. Error handling and retry logic

    Performance target: < 4,500ms for all three options
    """

    PERFORMANCE_BUDGET_MS = 4500

    def __init__(
        self,
        story_id: str,
        length_tier: str = "medium_production",
    ):
        self.story_id = story_id
        self.length_tier = length_tier

        self.agent = OutlineAgent(AgentConfig(
            agent_type=AgentType.OUTLINE,
            story_id=story_id,
            length_tier=length_tier,
        ))

        self.quality_scorer = QualityScorer()
        self._start_time: float = 0

    async def run(
        self,
        title: str,
        premise: str,
        genre: str = "General Fiction",
        world_config: Optional[Dict] = None,
        four_questions: Optional[FourQuestions] = None,
    ) -> OutlinePipelineResult:
        """
        Run the complete outline generation pipeline.

        Args:
            title: Story title
            premise: Story premise/logline
            genre: Story genre
            world_config: World configuration (entities, rules, etc.)
            four_questions: Pre-filled four questions (optional)

        Returns:
            OutlinePipelineResult with up to 3 outline options
        """
        self._start_time = time.time()
        errors = []

        logger.info(f"[OutlinePipeline] Starting for '{title}'")

        try:
            # Run parallel three-lens generation
            result = await self.agent.execute_parallel(
                title=title,
                premise=premise,
                genre=genre,
                world_config=world_config,
                four_questions=four_questions,
            )

            if not result.success:
                return OutlinePipelineResult(
                    success=False,
                    options={},
                    errors=[result.error or "Generation failed"],
                    total_time_ms=self._elapsed_ms(),
                    within_budget=False,
                )

            # Build options from results
            options = {}
            for lens_code, acts in result.data.items():
                lens = CREATIVE_LENSES.get(lens_code)
                if acts and lens:
                    # Score the outline quality (convert to prose for scoring)
                    prose_sample = self._acts_to_prose_sample(acts)
                    quality = self.quality_scorer.score(prose_sample)

                    options[lens_code] = OutlineOption(
                        lens_code=lens_code,
                        lens_name=lens.name,
                        acts=acts,
                        quality_score=quality.overall_score,
                        generation_time_ms=result.metrics.llm_call_ms / 3,
                    )

            errors.extend(result.warnings)

            total_time = self._elapsed_ms()

            logger.info(
                f"[OutlinePipeline] Complete in {total_time:.0f}ms - "
                f"{len(options)} options generated"
            )

            return OutlinePipelineResult(
                success=len(options) > 0,
                options=options,
                errors=errors,
                total_time_ms=total_time,
                within_budget=total_time <= self.PERFORMANCE_BUDGET_MS,
            )

        except Exception as e:
            logger.error(f"[OutlinePipeline] Failed: {e}")
            return OutlinePipelineResult(
                success=False,
                options={},
                errors=[str(e)],
                total_time_ms=self._elapsed_ms(),
                within_budget=False,
            )

    def _elapsed_ms(self) -> float:
        return (time.time() - self._start_time) * 1000

    def _acts_to_prose_sample(self, acts: List[Dict]) -> str:
        """Convert acts to prose sample for quality scoring."""
        parts = []
        for act in acts:
            parts.append(f"Act {act.get('act_number', '?')}: {act.get('title', '')}")
            parts.append(act.get('summary', ''))

            for scene in act.get('scenes', [])[:2]:
                parts.append(f"  Scene: {scene.get('title', '')}")
                parts.append(f"  {scene.get('summary', '')}")

        return "\n".join(parts)

    async def run_single(
        self,
        title: str,
        premise: str,
        genre: str = "General Fiction",
        lens: str = "A",
        world_config: Optional[Dict] = None,
        four_questions: Optional[FourQuestions] = None,
    ) -> OutlinePipelineResult:
        """
        Run outline generation with a single lens.

        Useful for focused regeneration or when only one option is needed.
        """
        self._start_time = time.time()

        try:
            result = await self.agent.execute(
                title=title,
                premise=premise,
                genre=genre,
                world_config=world_config,
                four_questions=four_questions,
                lens=lens,
            )

            if not result.success:
                return OutlinePipelineResult(
                    success=False,
                    options={},
                    errors=[result.error or "Generation failed"],
                    total_time_ms=self._elapsed_ms(),
                    within_budget=True,
                )

            lens_obj = CREATIVE_LENSES.get(lens)
            prose_sample = self._acts_to_prose_sample(result.data)
            quality = self.quality_scorer.score(prose_sample)

            option = OutlineOption(
                lens_code=lens,
                lens_name=lens_obj.name if lens_obj else lens,
                acts=result.data,
                quality_score=quality.overall_score,
                generation_time_ms=result.metrics.llm_call_ms,
            )

            return OutlinePipelineResult(
                success=True,
                options={lens: option},
                errors=[],
                total_time_ms=self._elapsed_ms(),
                within_budget=True,
            )

        except Exception as e:
            return OutlinePipelineResult(
                success=False,
                options={},
                errors=[str(e)],
                total_time_ms=self._elapsed_ms(),
                within_budget=True,
            )
