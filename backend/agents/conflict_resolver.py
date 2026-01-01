"""
Conflict Resolver Agent - Automatic continuity fixes.

Uses Claude 3.5 Sonnet with temperature 0.5 for
accurate, contextual conflict resolution.

Features:
- Auto-fix for simple conflicts
- Suggested fixes for complex conflicts
- Minimal prose modification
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
from .continuity_agent import ContinuityConflict, ConflictType, ConflictSeverity

logger = logging.getLogger("morpheus.agents.conflict_resolver")


@dataclass
class ResolutionResult:
    """Result of conflict resolution."""

    conflict: ContinuityConflict
    resolved: bool
    resolution_type: str  # "auto_fix", "suggestion", "manual_required"
    original_text: Optional[str] = None
    fixed_text: Optional[str] = None
    suggestion: Optional[str] = None
    explanation: str = ""


class ConflictResolver(BaseAgent):
    """
    Agent for resolving continuity conflicts.

    Uses Claude 3.5 Sonnet for:
    - Accurate contextual understanding
    - Minimal, targeted fixes
    - Preservation of author's style

    Resolution strategies:
    1. Auto-fix: Simple fixes that can be applied automatically
    2. Suggestion: Provide fix options for user approval
    3. Manual: Flag for human resolution
    """

    # Conflict types that can be auto-fixed
    AUTO_FIXABLE_TYPES = [
        ConflictType.EMOTIONAL,
    ]

    # Severity threshold for auto-fix
    MAX_AUTO_FIX_SEVERITY = ConflictSeverity.MEDIUM

    def __init__(self, config: AgentConfig):
        if config.agent_type != AgentType.CONFLICT_RESOLVER:
            config.agent_type = AgentType.CONFLICT_RESOLVER
        super().__init__(config)

    async def execute(
        self,
        conflict: ContinuityConflict,
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> AgentResult[ResolutionResult]:
        """
        Attempt to resolve a single conflict.

        Args:
            conflict: The conflict to resolve
            scene_prose: Current scene prose
            context: Additional context (entity states, previous scenes)

        Returns:
            AgentResult containing ResolutionResult
        """
        self._start_operation("conflict_resolution")

        try:
            # Determine resolution strategy
            if self._can_auto_fix(conflict):
                result = await self._auto_fix(conflict, scene_prose, context)
            else:
                result = await self._generate_suggestion(conflict, scene_prose, context)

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

    async def resolve_multiple(
        self,
        conflicts: List[ContinuityConflict],
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> AgentResult[List[ResolutionResult]]:
        """
        Resolve multiple conflicts for a scene.

        Processes conflicts in severity order (highest first).
        """
        self._start_operation("multi_conflict_resolution")

        results = []

        try:
            # Sort by severity
            sorted_conflicts = sorted(
                conflicts,
                key=lambda c: list(ConflictSeverity).index(c.severity),
                reverse=True
            )

            current_prose = scene_prose

            for conflict in sorted_conflicts:
                result = await self.execute(conflict, current_prose, context)

                if result.success and result.data:
                    results.append(result.data)

                    # Update prose if auto-fixed
                    if result.data.resolved and result.data.fixed_text:
                        current_prose = current_prose.replace(
                            result.data.original_text or "",
                            result.data.fixed_text
                        )

            self._end_operation(True)

            return AgentResult(
                success=True,
                data=results,
                metrics=self.metrics,
            )

        except Exception as e:
            self._end_operation(False, str(e))
            return AgentResult(
                success=False,
                error=str(e),
                metrics=self.metrics,
            )

    def _can_auto_fix(self, conflict: ContinuityConflict) -> bool:
        """Determine if a conflict can be auto-fixed."""
        if conflict.severity.value in ["high", "critical"]:
            return False

        if conflict.auto_fixable:
            return True

        if conflict.conflict_type in self.AUTO_FIXABLE_TYPES:
            return conflict.severity.value in ["low", "medium"]

        return False

    async def _auto_fix(
        self,
        conflict: ContinuityConflict,
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> ResolutionResult:
        """Apply automatic fix for a conflict."""

        if conflict.conflict_type == ConflictType.EMOTIONAL:
            return await self._fix_emotional_conflict(conflict, scene_prose, context)

        # Default: use LLM for auto-fix
        return await self._llm_auto_fix(conflict, scene_prose, context)

    async def _fix_emotional_conflict(
        self,
        conflict: ContinuityConflict,
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> ResolutionResult:
        """Fix emotional continuity issue by adding transition."""

        # Find the first paragraph
        paragraphs = scene_prose.split("\n\n")
        if not paragraphs:
            return ResolutionResult(
                conflict=conflict,
                resolved=False,
                resolution_type="manual_required",
                explanation="Could not identify paragraph structure",
            )

        # Generate transitional beat
        from ..core.llm import call_grok

        prompt = f"""Add a brief transitional sentence or beat to smooth an emotional shift.

ISSUE: {conflict.description}

CURRENT OPENING:
{paragraphs[0][:300]}

Write ONE transitional sentence (15-25 words) that acknowledges the emotional shift.
Return ONLY the sentence, no explanation."""

        try:
            transition = await call_grok(
                prompt=prompt,
                system_prompt="You are a prose editor. Write clean, atmospheric transitions.",
                temperature=0.5,
                max_tokens=100,
            )

            transition = transition.strip().strip('"')

            # Insert transition at start of first paragraph
            fixed_first = f"{transition} {paragraphs[0]}"
            fixed_prose = "\n\n".join([fixed_first] + paragraphs[1:])

            return ResolutionResult(
                conflict=conflict,
                resolved=True,
                resolution_type="auto_fix",
                original_text=paragraphs[0],
                fixed_text=fixed_first,
                explanation=f"Added transitional beat: '{transition}'",
            )

        except Exception as e:
            agent_log("warning", self.name, f"Auto-fix failed: {e}")
            return ResolutionResult(
                conflict=conflict,
                resolved=False,
                resolution_type="manual_required",
                explanation=f"Auto-fix failed: {e}",
            )

    async def _llm_auto_fix(
        self,
        conflict: ContinuityConflict,
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> ResolutionResult:
        """Use LLM to generate auto-fix."""

        from ..core.llm import call_grok

        prompt = f"""Fix this continuity issue with minimal changes to the prose.

ISSUE:
Type: {conflict.conflict_type.description}
Description: {conflict.description}
{'Entity: ' + conflict.entity_tag if conflict.entity_tag else ''}

SCENE PROSE:
{scene_prose[:1500]}

Provide a minimal fix. Return JSON:
{{
  "original_text": "the specific text to replace",
  "fixed_text": "the corrected text",
  "explanation": "brief explanation of the fix"
}}"""

        try:
            response = await call_grok(
                prompt=prompt,
                system_prompt="You are a continuity editor. Make minimal, targeted fixes.",
                temperature=0.3,
                max_tokens=500,
            )

            import json
            import re

            # Extract JSON
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())

                return ResolutionResult(
                    conflict=conflict,
                    resolved=True,
                    resolution_type="auto_fix",
                    original_text=data.get("original_text"),
                    fixed_text=data.get("fixed_text"),
                    explanation=data.get("explanation", ""),
                )

        except Exception as e:
            agent_log("warning", self.name, f"LLM auto-fix failed: {e}")

        return ResolutionResult(
            conflict=conflict,
            resolved=False,
            resolution_type="manual_required",
            explanation="Could not generate auto-fix",
        )

    async def _generate_suggestion(
        self,
        conflict: ContinuityConflict,
        scene_prose: str,
        context: Optional[Dict] = None,
    ) -> ResolutionResult:
        """Generate fix suggestion for user approval."""

        from ..core.llm import call_grok

        prompt = f"""Suggest a fix for this continuity issue.

ISSUE:
Type: {conflict.conflict_type.description}
Severity: {conflict.severity.value}
Description: {conflict.description}
{'Entity: ' + conflict.entity_tag if conflict.entity_tag else ''}

SCENE PROSE:
{scene_prose[:1500]}

Provide 2-3 fix options. Return JSON:
{{
  "suggestions": [
    {{"option": "description of option 1", "impact": "low/medium/high"}},
    {{"option": "description of option 2", "impact": "low/medium/high"}}
  ],
  "recommended": 1
}}"""

        try:
            response = await call_grok(
                prompt=prompt,
                system_prompt="You are a story continuity editor. Suggest practical fixes.",
                temperature=0.5,
                max_tokens=500,
            )

            import json
            import re

            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                suggestions = data.get("suggestions", [])
                recommended = data.get("recommended", 1)

                suggestion_text = "\n".join(
                    f"{i+1}. {s['option']} (Impact: {s['impact']})"
                    for i, s in enumerate(suggestions)
                )

                return ResolutionResult(
                    conflict=conflict,
                    resolved=False,
                    resolution_type="suggestion",
                    suggestion=suggestion_text,
                    explanation=f"Recommended option: {recommended}",
                )

        except Exception as e:
            agent_log("warning", self.name, f"Suggestion generation failed: {e}")

        return ResolutionResult(
            conflict=conflict,
            resolved=False,
            resolution_type="manual_required",
            explanation="Could not generate suggestions",
        )
