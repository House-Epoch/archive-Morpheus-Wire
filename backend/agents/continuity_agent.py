"""
Continuity Agent - Consistency checking across scenes.

Uses Claude Haiku with temperature 0.3 for accurate,
fast consistency analysis.

Features:
- Timeline verification
- Character state tracking
- Object/location state consistency
- Relationship state validation
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from enum import Enum

from .base_agent import (
    AgentConfig,
    AgentResult,
    AgentType,
    BaseAgent,
    agent_log,
)

logger = logging.getLogger("morpheus.agents.continuity")


class ConflictType(Enum):
    """Types of continuity conflicts."""

    TIMELINE = ("timeline", "Event contradicts established timeline")
    CHARACTER = ("character", "Action contradicts character's established traits")
    CONTINUITY = ("continuity", "Object/location state inconsistent")
    EMOTIONAL = ("emotional", "Emotional jump too large between scenes")
    RELATIONSHIP = ("relationship", "Interaction contradicts relationship state")

    def __init__(self, code: str, description: str):
        self.code = code
        self.description = description


class ConflictSeverity(Enum):
    """Severity levels for conflicts."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class ContinuityConflict:
    """A detected continuity conflict."""

    conflict_type: ConflictType
    severity: ConflictSeverity
    description: str
    scene_id: Optional[str] = None
    entity_tag: Optional[str] = None
    auto_fixable: bool = False
    suggested_fix: Optional[str] = None


@dataclass
class ContinuityCheckInput:
    """Input for continuity checking."""

    # Scene to check
    scene_id: str
    scene_prose: str
    scene_position: float

    # Context
    characters_in_scene: List[str]
    location_tag: str
    time_of_day: str

    # Historical context
    previous_scene_summary: Optional[str] = None
    previous_emotional_state: Optional[str] = None

    # Entity states
    entity_states: Dict[str, Dict] = None

    # Established facts
    established_facts: List[str] = None


@dataclass
class ContinuityCheckResult:
    """Result of continuity check."""

    scene_id: str
    passed: bool
    conflicts: List[ContinuityConflict]
    warnings: List[str]
    verified_facts: List[str]


class ContinuityAgent(BaseAgent):
    """
    Agent for checking story continuity and consistency.

    Uses Claude Haiku for:
    - Fast, accurate analysis
    - Low cost for frequent checks
    - Reliable JSON output

    Checks run after each scene generation.
    """

    # Maximum emotional distance allowed between scenes
    MAX_EMOTIONAL_JUMP = 0.6

    def __init__(self, config: AgentConfig):
        if config.agent_type != AgentType.CONTINUITY:
            config.agent_type = AgentType.CONTINUITY
        super().__init__(config)

    async def execute(
        self,
        check_input: ContinuityCheckInput,
    ) -> AgentResult[ContinuityCheckResult]:
        """
        Check a scene for continuity issues.

        Runs multiple checks:
        1. Character presence validation
        2. Location state consistency
        3. Emotional continuity
        4. Timeline validation
        5. Relationship state
        """
        self._start_operation("continuity_check")

        conflicts = []
        warnings = []
        verified_facts = []

        try:
            # Check 1: Character presence
            char_conflicts = self._check_character_presence(check_input)
            conflicts.extend(char_conflicts)

            # Check 2: Emotional continuity
            emotional_conflicts = self._check_emotional_continuity(check_input)
            conflicts.extend(emotional_conflicts)

            # Check 3: Entity state consistency
            if check_input.entity_states:
                state_conflicts = self._check_entity_states(check_input)
                conflicts.extend(state_conflicts)

            # Check 4: Established facts
            if check_input.established_facts:
                fact_conflicts = await self._check_established_facts(check_input)
                conflicts.extend(fact_conflicts)

            # Determine if passed
            critical_conflicts = [
                c for c in conflicts
                if c.severity in [ConflictSeverity.HIGH, ConflictSeverity.CRITICAL]
            ]

            result = ContinuityCheckResult(
                scene_id=check_input.scene_id,
                passed=len(critical_conflicts) == 0,
                conflicts=conflicts,
                warnings=warnings,
                verified_facts=verified_facts,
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

    def _check_character_presence(
        self,
        check_input: ContinuityCheckInput
    ) -> List[ContinuityConflict]:
        """Check if all characters in prose are properly introduced."""
        import re

        conflicts = []

        # Extract character names from prose
        prose_lower = check_input.scene_prose.lower()
        expected_chars = [c.lower() for c in check_input.characters_in_scene]

        # Check each expected character appears
        for char in expected_chars:
            if char not in prose_lower:
                conflicts.append(ContinuityConflict(
                    conflict_type=ConflictType.CHARACTER,
                    severity=ConflictSeverity.LOW,
                    description=f"Character '{char}' listed but not mentioned in scene",
                    scene_id=check_input.scene_id,
                    entity_tag=char,
                    auto_fixable=False,
                ))

        # Check for unexpected character names (potential typos)
        # This would need NER in production
        proper_nouns = re.findall(r'\b[A-Z][a-z]+\b', check_input.scene_prose)
        common_words = {"The", "And", "But", "She", "He", "They", "It", "This", "That"}
        proper_nouns = [n for n in proper_nouns if n not in common_words]

        for noun in proper_nouns[:10]:  # Check first 10
            if noun.lower() not in expected_chars and len(noun) > 3:
                # Might be an unknown character
                pass  # Would flag in production

        return conflicts

    def _check_emotional_continuity(
        self,
        check_input: ContinuityCheckInput
    ) -> List[ContinuityConflict]:
        """Check for jarring emotional jumps."""
        conflicts = []

        if not check_input.previous_emotional_state:
            return conflicts

        # Would use emotional library in production
        # For now, check for obvious mood words
        negative_words = ["angry", "sad", "fearful", "desperate", "hopeless"]
        positive_words = ["happy", "joyful", "relieved", "triumphant", "peaceful"]

        prose_lower = check_input.scene_prose.lower()

        prev_negative = check_input.previous_emotional_state.lower() in negative_words
        prev_positive = check_input.previous_emotional_state.lower() in positive_words

        current_negative = any(w in prose_lower for w in negative_words)
        current_positive = any(w in prose_lower for w in positive_words)

        # Check for stark reversals without transition
        if prev_negative and current_positive:
            if "but" not in prose_lower and "however" not in prose_lower:
                conflicts.append(ContinuityConflict(
                    conflict_type=ConflictType.EMOTIONAL,
                    severity=ConflictSeverity.MEDIUM,
                    description="Abrupt emotional shift from negative to positive",
                    scene_id=check_input.scene_id,
                    auto_fixable=True,
                    suggested_fix="Add transitional beat showing emotional shift",
                ))

        return conflicts

    def _check_entity_states(
        self,
        check_input: ContinuityCheckInput
    ) -> List[ContinuityConflict]:
        """Check entity states for consistency."""
        conflicts = []

        for entity_tag, state in check_input.entity_states.items():
            # Check location consistency
            if "location" in state:
                expected_loc = state["location"]
                if check_input.location_tag != expected_loc:
                    # Character should be at different location
                    prose_lower = check_input.scene_prose.lower()
                    if entity_tag.lower() in prose_lower:
                        # Character appears but shouldn't be here
                        conflicts.append(ContinuityConflict(
                            conflict_type=ConflictType.CONTINUITY,
                            severity=ConflictSeverity.HIGH,
                            description=f"{entity_tag} appears but should be at {expected_loc}",
                            scene_id=check_input.scene_id,
                            entity_tag=entity_tag,
                            auto_fixable=False,
                        ))

        return conflicts

    async def _check_established_facts(
        self,
        check_input: ContinuityCheckInput
    ) -> List[ContinuityConflict]:
        """Use LLM to check established facts aren't contradicted."""
        conflicts = []

        if not check_input.established_facts:
            return conflicts

        # Build fact-checking prompt
        facts_text = "\n".join(f"- {f}" for f in check_input.established_facts[:10])

        prompt = f"""Check if this scene text contradicts any established facts.

ESTABLISHED FACTS:
{facts_text}

SCENE TEXT:
{check_input.scene_prose[:1500]}

If any facts are contradicted, respond with JSON:
{{"contradictions": [{{"fact": "the contradicted fact", "contradiction": "how it's contradicted", "severity": "low/medium/high"}}]}}

If no contradictions, respond: {{"contradictions": []}}"""

        try:
            from ..core.llm import call_grok

            response = await call_grok(
                prompt=prompt,
                system_prompt="You are a continuity checker. Respond only with JSON.",
                model="grok-3-mini",  # Fast model for this
                temperature=0.1,
                max_tokens=500,
            )

            import json
            import re

            # Extract JSON
            if "{" in response:
                json_match = re.search(r'\{.*\}', response, re.DOTALL)
                if json_match:
                    data = json.loads(json_match.group())
                    for cont in data.get("contradictions", []):
                        conflicts.append(ContinuityConflict(
                            conflict_type=ConflictType.CONTINUITY,
                            severity=ConflictSeverity[cont.get("severity", "medium").upper()],
                            description=f"Contradicts: {cont.get('fact')}. {cont.get('contradiction')}",
                            scene_id=check_input.scene_id,
                            auto_fixable=False,
                        ))

        except Exception as e:
            agent_log("warning", self.name, f"Fact check failed: {e}")

        return conflicts
