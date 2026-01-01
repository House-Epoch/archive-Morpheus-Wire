"""
Outline Agent - Structure and act breakdown generation.

Uses Claude 3.5 Sonnet with temperature 0.5 for balanced,
structured outline generation.

Implements:
- Three Lenses variance system (A/B/C options)
- Four Questions framework
- Length tier adaptation
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .base_agent import (
    AgentConfig,
    AgentResult,
    AgentType,
    BaseAgent,
    PerformanceMetrics,
    agent_log,
)
from .prompts import AgentPrompts

logger = logging.getLogger("morpheus.agents.outline")


# ═══════════════════════════════════════════════════════════════════
# CREATIVE LENSES
# ═══════════════════════════════════════════════════════════════════
@dataclass
class CreativeLens:
    """A creative lens for generating varied options."""

    code: str
    name: str
    temperature: float
    focus: str
    instruction: str


CREATIVE_LENSES = {
    "A": CreativeLens(
        code="A",
        name="Expected Path",
        temperature=0.4,
        focus="structure",
        instruction="Deliver the competent, satisfying version that meets expectations"
    ),
    "B": CreativeLens(
        code="B",
        name="Character Lens",
        temperature=0.6,
        focus="character",
        instruction="Prioritize emotional truth over plot mechanics"
    ),
    "C": CreativeLens(
        code="C",
        name="Unexpected Angle",
        temperature=0.8,
        focus="surprise",
        instruction="Subvert ONE expectation meaningfully while remaining narratively earned"
    ),
}


# ═══════════════════════════════════════════════════════════════════
# FOUR QUESTIONS
# ═══════════════════════════════════════════════════════════════════
@dataclass
class FourQuestions:
    """The four questions every generation must answer."""

    want: str = ""       # What does the character WANT? (visceral, immediate)
    obstacle: str = ""   # What's STOPPING them? (obstacle that matters most)
    stakes: str = ""     # What's the WORST that could happen?
    surprise: str = ""   # What would be SURPRISING but INEVITABLE?

    def to_prompt(self) -> str:
        """Convert to prompt section."""
        return f"""THE FOUR QUESTIONS:
1. WANT: {self.want or "[To be determined by generation]"}
2. OBSTACLE: {self.obstacle or "[To be determined by generation]"}
3. STAKES: {self.stakes or "[To be determined by generation]"}
4. SURPRISE: {self.surprise or "[To be determined by generation]"}"""


# ═══════════════════════════════════════════════════════════════════
# OUTLINE AGENT
# ═══════════════════════════════════════════════════════════════════
class OutlineAgent(BaseAgent):
    """
    Agent for generating story outlines with act/scene structure.

    Features:
    - Three Lenses parallel generation (A/B/C options)
    - Four Questions framework integration
    - Length tier adaptive structure
    - World config integration

    Performance target: < 3,500ms for all three options (parallel)
    """

    # Length tier configurations
    TIER_STRUCTURE = {
        "short_form": {"acts": 1, "scenes_per_act": 2},
        "short_story": {"acts": 3, "scenes_per_act": 2},
        "medium_production": {"acts": 3, "scenes_per_act": 4},
        "full_production": {"acts": 3, "scenes_per_act": 8},
        "feature_length": {"acts": 3, "scenes_per_act": 15},
    }

    def __init__(self, config: AgentConfig):
        # Ensure correct agent type
        if config.agent_type != AgentType.OUTLINE:
            config.agent_type = AgentType.OUTLINE
        super().__init__(config)

    def get_structure(self) -> Dict[str, int]:
        """Get act/scene structure for current length tier."""
        return self.TIER_STRUCTURE.get(
            self.config.length_tier,
            self.TIER_STRUCTURE["medium_production"]
        )

    def build_system_prompt(self, lens: CreativeLens) -> str:
        """Build system prompt for outline generation."""
        return AgentPrompts.get_outline_system_prompt(lens)

    def build_user_prompt(
        self,
        title: str,
        premise: str,
        genre: str,
        world_config: Optional[Dict] = None,
        four_questions: Optional[FourQuestions] = None,
    ) -> str:
        """Build user prompt for outline generation."""
        structure = self.get_structure()

        world_context = ""
        if world_config:
            world_context = self._format_world_config(world_config)

        four_q_section = ""
        if four_questions:
            four_q_section = f"\n\n{four_questions.to_prompt()}"

        return AgentPrompts.get_outline_user_prompt(
            title=title,
            premise=premise,
            genre=genre,
            length_tier=self.config.length_tier,
            num_acts=structure["acts"],
            scenes_per_act=structure["scenes_per_act"],
            world_context=world_context,
            four_questions=four_q_section,
        )

    def _format_world_config(self, world_config: Dict) -> str:
        """Format world config for prompt inclusion."""
        lines = []
        for key, value in world_config.items():
            if isinstance(value, dict):
                lines.append(f"{key}:")
                for k, v in list(value.items())[:5]:
                    lines.append(f"  - {k}: {v}")
            elif isinstance(value, list):
                lines.append(f"{key}: {', '.join(str(v) for v in value[:5])}")
            else:
                lines.append(f"{key}: {value}")
        return "\n".join(lines[:20])

    async def execute(
        self,
        title: str,
        premise: str,
        genre: str = "General Fiction",
        world_config: Optional[Dict] = None,
        four_questions: Optional[FourQuestions] = None,
        lens: Optional[str] = None,
    ) -> AgentResult[List[Dict]]:
        """
        Generate a single outline using specified lens.

        For parallel three-lens generation, use execute_parallel().
        """
        self._start_operation("outline_single")

        selected_lens = CREATIVE_LENSES.get(lens or "A", CREATIVE_LENSES["A"])

        try:
            # Build prompts
            t_start = time.time()
            system_prompt = self.build_system_prompt(selected_lens)
            user_prompt = self.build_user_prompt(
                title, premise, genre, world_config, four_questions
            )
            self.metrics.prompt_assembly_ms = (time.time() - t_start) * 1000

            # Call LLM
            t_start = time.time()
            from ..core.llm import call_grok

            response = await call_grok(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=selected_lens.temperature,
                max_tokens=self.config.max_tokens,
            )
            self.metrics.llm_call_ms = (time.time() - t_start) * 1000

            # Parse JSON response
            acts = self._parse_response(response)

            self._end_operation(True)
            return AgentResult(
                success=True,
                data=acts,
                metrics=self.metrics
            )

        except Exception as e:
            self._end_operation(False, str(e))
            return AgentResult(
                success=False,
                error=str(e),
                metrics=self.metrics
            )

    async def execute_parallel(
        self,
        title: str,
        premise: str,
        genre: str = "General Fiction",
        world_config: Optional[Dict] = None,
        four_questions: Optional[FourQuestions] = None,
    ) -> AgentResult[Dict[str, List[Dict]]]:
        """
        Generate three outline options in parallel using all creative lenses.

        Returns a dict with keys A, B, C containing the outline for each lens.
        Target: < 3,500ms for all three (parallel execution).
        """
        self._start_operation("outline_parallel_3")

        try:
            # Run all three lenses in parallel
            tasks = [
                self.execute(
                    title=title,
                    premise=premise,
                    genre=genre,
                    world_config=world_config,
                    four_questions=four_questions,
                    lens=lens_code
                )
                for lens_code in ["A", "B", "C"]
            ]

            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Collect results
            options = {}
            warnings = []
            all_success = True

            for lens_code, result in zip(["A", "B", "C"], results):
                if isinstance(result, Exception):
                    warnings.append(f"Lens {lens_code} failed: {result}")
                    all_success = False
                elif isinstance(result, AgentResult):
                    if result.success:
                        options[lens_code] = result.data
                    else:
                        warnings.append(f"Lens {lens_code} failed: {result.error}")
                        all_success = False

            self._end_operation(len(options) > 0)

            return AgentResult(
                success=len(options) > 0,
                data=options,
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

    def _parse_response(self, response: str) -> List[Dict]:
        """Parse JSON response from LLM."""
        import re

        cleaned = response.strip()

        # Extract from markdown code blocks
        if "```" in cleaned:
            code_block_pattern = r"```(?:json)?\s*([\s\S]*?)```"
            matches = re.findall(code_block_pattern, cleaned)
            if matches:
                cleaned = max(matches, key=len).strip()

        # Find JSON array
        first_bracket = cleaned.find('[')
        last_bracket = cleaned.rfind(']')
        if first_bracket != -1 and last_bracket > first_bracket:
            cleaned = cleaned[first_bracket:last_bracket + 1]

        # Parse
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            # Try basic repairs
            cleaned = re.sub(r',\s*([}\]])', r'\1', cleaned)
            cleaned = re.sub(r'}\s*{', r'}, {', cleaned)
            return json.loads(cleaned)
