#!/usr/bin/env python3
"""Reasoning Engine - Structured reasoning for Prometheus agentic workflows.

This module provides a unified reasoning system that enables transparent,
step-by-step decision making across all Prometheus components.

Based on Agentic Design Patterns:
- Reflection Pattern: Self-evaluation and iterative improvement
- Planning Pattern: Strategic task decomposition
- Goal Setting Pattern: Define objectives and track progress

Usage:
    from reasoning_engine import ReasoningEngine, ReasoningStep

    engine = ReasoningEngine(llm_call_fn, component="writer")

    # Analyze input
    analysis = engine.analyze(content, goal="Extract story elements")

    # Plan tasks
    plan = engine.plan(analysis, constraints=["max 8 sequences"])

    # Reflect on output
    reflection = engine.reflect(output, goal="Quality world bible")
"""

from __future__ import annotations

import json
import re
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from json_configurator import JSONConfigurator
    HAS_JSON_CONFIGURATOR = True
except ImportError:
    HAS_JSON_CONFIGURATOR = False

logger = logging.getLogger(__name__)


# =============================================================================
#  DATA CLASSES
# =============================================================================

class ReasoningType(Enum):
    """Types of reasoning steps."""
    ANALYSIS = "analysis"      # Understanding the problem
    PLANNING = "planning"      # Creating a strategy
    DECISION = "decision"      # Choosing between options
    EXECUTION = "execution"    # Carrying out an action
    REFLECTION = "reflection"  # Evaluating results


@dataclass
class ReasoningStep:
    """A single step in the reasoning process."""
    step_id: str
    step_type: ReasoningType
    input_context: str
    reasoning_trace: str  # The actual thinking process
    conclusion: str       # What was decided/learned
    confidence: float     # 0.0 to 1.0
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "step_id": self.step_id,
            "step_type": self.step_type.value,
            "input_context": self.input_context[:500],  # Truncate for display
            "reasoning_trace": self.reasoning_trace,
            "conclusion": self.conclusion,
            "confidence": self.confidence,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata
        }


@dataclass
class ReasoningContext:
    """Context for a reasoning session."""
    session_id: str
    component: str  # "writer", "director", "assistant"
    goal: str
    constraints: List[str] = field(default_factory=list)
    available_tools: List[str] = field(default_factory=list)
    current_state: Dict[str, Any] = field(default_factory=dict)
    reasoning_history: List[ReasoningStep] = field(default_factory=list)

    def add_step(self, step: ReasoningStep):
        """Add a reasoning step to history."""
        self.reasoning_history.append(step)

    def get_summary(self) -> str:
        """Get a summary of the reasoning session."""
        if not self.reasoning_history:
            return "No reasoning steps recorded."

        lines = [f"Session: {self.session_id}", f"Goal: {self.goal}", ""]
        for step in self.reasoning_history:
            lines.append(f"[{step.step_type.value.upper()}] {step.conclusion} (conf: {step.confidence:.0%})")
        return "\n".join(lines)

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "session_id": self.session_id,
            "component": self.component,
            "goal": self.goal,
            "constraints": self.constraints,
            "steps": [s.to_dict() for s in self.reasoning_history],
            "total_steps": len(self.reasoning_history),
            "avg_confidence": sum(s.confidence for s in self.reasoning_history) / len(self.reasoning_history) if self.reasoning_history else 0
        }


# =============================================================================
#  REASONING PROMPTS
# =============================================================================

ANALYSIS_PROMPT = """# ANALYSIS TASK

You are analyzing input to understand the problem before taking action.

## GOAL
{goal}

## INPUT TO ANALYZE
{input_content}

## ANALYSIS PROTOCOL

Think step-by-step:
1. **IDENTIFY** - What are the key elements in this input?
2. **CATEGORIZE** - What type of content is this? What patterns do I see?
3. **ASSESS** - What is the complexity? What challenges exist?
4. **EXTRACT** - What specific information is relevant to the goal?
5. **CONCLUDE** - What is my understanding of this input?

## OUTPUT FORMAT (JSON)

```json
{{
  "key_elements": ["element1", "element2", ...],
  "content_type": "pitch|script|outline|other",
  "complexity": "low|medium|high",
  "complexity_factors": ["factor1", "factor2"],
  "challenges": ["challenge1", "challenge2"],
  "relevant_info": {{"key": "value"}},
  "conclusion": "One paragraph summary of understanding",
  "confidence": 0.0-1.0
}}
```

Respond with ONLY the JSON, no additional text."""


PLANNING_PROMPT = """# PLANNING TASK

You are creating a strategic plan based on analysis.

## GOAL
{goal}

## ANALYSIS RESULTS
{analysis}

## CONSTRAINTS
{constraints}

## PLANNING PROTOCOL

Think step-by-step:
1. **OBJECTIVE** - What specific outcome am I trying to achieve?
2. **RESOURCES** - What do I have to work with?
3. **APPROACH** - What strategy will best achieve the objective?
4. **STEPS** - What specific steps are needed?
5. **RISKS** - What could go wrong? How to mitigate?
6. **SUCCESS** - How will I know the plan succeeded?

## OUTPUT FORMAT (JSON)

```json
{{
  "objective": "Clear statement of what to achieve",
  "approach": "High-level strategy description",
  "steps": [
    {{"step": 1, "action": "description", "expected_output": "what this produces"}},
    {{"step": 2, "action": "description", "expected_output": "what this produces"}}
  ],
  "risks": [{{"risk": "description", "mitigation": "how to handle"}}],
  "success_criteria": ["criterion1", "criterion2"],
  "estimated_complexity": "low|medium|high",
  "confidence": 0.0-1.0
}}
```

Respond with ONLY the JSON, no additional text."""


REFLECTION_PROMPT = """# REFLECTION TASK

You are evaluating output against the original goal.

## ORIGINAL GOAL
{goal}

## OUTPUT TO EVALUATE
{output}

## QUALITY CRITERIA
{criteria}

## REFLECTION PROTOCOL

Think step-by-step:
1. **COMPARE** - Does the output match the goal?
2. **ASSESS** - What is the quality level?
3. **IDENTIFY** - What works well? What needs improvement?
4. **DIAGNOSE** - Why did any issues occur?
5. **RECOMMEND** - What specific changes would improve this?

## OUTPUT FORMAT (JSON)

```json
{{
  "goal_alignment": 0.0-1.0,
  "quality_assessment": "poor|fair|good|excellent",
  "strengths": ["strength1", "strength2"],
  "weaknesses": ["weakness1", "weakness2"],
  "root_causes": ["cause1", "cause2"],
  "recommendations": ["recommendation1", "recommendation2"],
  "should_revise": true|false,
  "revision_priority": "none|low|medium|high",
  "confidence": 0.0-1.0
}}
```

Respond with ONLY the JSON, no additional text."""


DECISION_PROMPT = """# DECISION TASK

You are choosing between options based on criteria.

## GOAL
{goal}

## OPTIONS
{options}

## DECISION CRITERIA
{criteria}

## CONTEXT
{context}

## DECISION PROTOCOL

Think step-by-step:
1. **UNDERSTAND** - What am I deciding between?
2. **EVALUATE** - How does each option score on each criterion?
3. **COMPARE** - Which option best satisfies the criteria?
4. **JUSTIFY** - Why is this the best choice?
5. **PLAN** - What are the next steps after this decision?

## OUTPUT FORMAT (JSON)

```json
{{
  "options_evaluated": [
    {{"option": "name", "scores": {{"criterion1": 0.0-1.0}}, "pros": [], "cons": []}}
  ],
  "selected_option": "name of chosen option",
  "justification": "Why this option was selected",
  "next_steps": ["step1", "step2"],
  "confidence": 0.0-1.0
}}
```

Respond with ONLY the JSON, no additional text."""


# =============================================================================
#  REASONING ENGINE CLASS
# =============================================================================

class ReasoningEngine:
    """Unified reasoning engine for Prometheus components.

    Provides structured reasoning capabilities:
    - analyze(): Understand input and identify key elements
    - plan(): Create strategic task decomposition
    - decide(): Choose between options with justification
    - reflect(): Evaluate output against goals
    """

    def __init__(self, llm_call_fn: Callable[[str, str], str],
                 component: str = "writer",
                 verbose: bool = True):
        """Initialize the reasoning engine.

        Args:
            llm_call_fn: Function that takes (system_prompt, user_prompt) and returns response
            component: Which Prometheus component ("writer", "director", "assistant")
            verbose: Whether to print reasoning traces to console
        """
        self.llm_call = llm_call_fn
        self.component = component
        self.verbose = verbose
        self.context: Optional[ReasoningContext] = None
        self._step_counter = 0

    def _generate_step_id(self) -> str:
        """Generate a unique step ID."""
        self._step_counter += 1
        return f"{self.component}_{self._step_counter:03d}"

    def _parse_json_response(self, response: str) -> Dict:
        """Parse JSON from LLM response, handling markdown code blocks."""
        if not response:
            return {"error": "Empty response", "raw": ""}

        original_response = response

        # Try to extract JSON from code blocks (```json ... ``` or ``` ... ```)
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', response)
        if json_match:
            response = json_match.group(1)

        # Clean up common issues
        response = response.strip()

        # Use JSONConfigurator if available for robust parsing
        if HAS_JSON_CONFIGURATOR:
            configurator = JSONConfigurator(verbose=False)
            result = configurator.repair_and_parse(response)
            if result.success:
                return result.data

        # Fallback to legacy parsing if JSONConfigurator not available
        # Remove any leading/trailing text before/after JSON
        # Find the first { and last }
        first_brace = response.find('{')
        last_brace = response.rfind('}')
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            response = response[first_brace:last_brace + 1]

        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Try to fix common JSON issues
            # 1. Replace single quotes with double quotes
            try:
                fixed = response.replace("'", '"')
                return json.loads(fixed)
            except json.JSONDecodeError:
                pass

            # 2. Try to find any JSON object in the original response
            obj_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', original_response)
            if obj_match:
                try:
                    return json.loads(obj_match.group(0))
                except json.JSONDecodeError:
                    pass

            # 3. Return a structured fallback that won't break downstream code
            logger.warning(f"Failed to parse JSON response: {original_response[:200]}")
            return {
                "error": "Failed to parse response",
                "raw": original_response[:500],
                "conclusion": original_response[:200] if original_response else "No response",
                "confidence": 0.5,
                "key_elements": [],
                "content_type": "unknown",
                "complexity": "medium",
                "challenges": []
            }

    def start_session(self, goal: str, constraints: List[str] = None) -> ReasoningContext:
        """Start a new reasoning session."""
        session_id = f"rs_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self.component}"
        self.context = ReasoningContext(
            session_id=session_id,
            component=self.component,
            goal=goal,
            constraints=constraints or []
        )
        self._step_counter = 0
        return self.context

    def analyze(self, input_content: str, goal: str) -> ReasoningStep:
        """Analyze input to understand the problem.

        Args:
            input_content: The content to analyze
            goal: What we are trying to achieve

        Returns:
            ReasoningStep with analysis results
        """
        prompt = ANALYSIS_PROMPT.format(
            goal=goal,
            input_content=input_content[:8000]  # Limit input size
        )

        response = self.llm_call("You are a reasoning agent.", prompt)
        result = self._parse_json_response(response)

        step = ReasoningStep(
            step_id=self._generate_step_id(),
            step_type=ReasoningType.ANALYSIS,
            input_context=input_content[:500],
            reasoning_trace=result.get("conclusion", "Analysis complete"),
            conclusion=result.get("conclusion", ""),
            confidence=float(result.get("confidence", 0.7)),
            metadata={
                "key_elements": result.get("key_elements", []),
                "content_type": result.get("content_type", "unknown"),
                "complexity": result.get("complexity", "medium"),
                "challenges": result.get("challenges", [])
            }
        )

        if self.context:
            self.context.add_step(step)

        if self.verbose:
            self._print_step(step)

        return step

    def plan(self, analysis: ReasoningStep, goal: str = None,
             constraints: List[str] = None) -> ReasoningStep:
        """Create a strategic plan based on analysis.

        Args:
            analysis: Previous analysis step
            goal: Override goal (uses context goal if not provided)
            constraints: Additional constraints

        Returns:
            ReasoningStep with plan
        """
        goal = goal or (self.context.goal if self.context else "Complete the task")
        constraints = constraints or (self.context.constraints if self.context else [])

        prompt = PLANNING_PROMPT.format(
            goal=goal,
            analysis=json.dumps(analysis.metadata, indent=2),
            constraints="\n".join([f"- {c}" for c in constraints]) or "None specified"
        )

        response = self.llm_call("You are a strategic planning agent.", prompt)
        result = self._parse_json_response(response)

        step = ReasoningStep(
            step_id=self._generate_step_id(),
            step_type=ReasoningType.PLANNING,
            input_context=analysis.conclusion,
            reasoning_trace=result.get("approach", "Plan created"),
            conclusion=result.get("objective", ""),
            confidence=float(result.get("confidence", 0.7)),
            metadata={
                "steps": result.get("steps", []),
                "risks": result.get("risks", []),
                "success_criteria": result.get("success_criteria", []),
                "complexity": result.get("estimated_complexity", "medium")
            }
        )

        if self.context:
            self.context.add_step(step)

        if self.verbose:
            self._print_step(step)

        return step



    def reflect(self, output: str, goal: str = None,
                criteria: List[str] = None) -> ReasoningStep:
        """Evaluate output against the goal.

        Args:
            output: The output to evaluate
            goal: The goal to evaluate against
            criteria: Quality criteria to check

        Returns:
            ReasoningStep with reflection results
        """
        goal = goal or (self.context.goal if self.context else "Produce quality output")
        criteria = criteria or ["accuracy", "completeness", "clarity", "relevance"]

        prompt = REFLECTION_PROMPT.format(
            goal=goal,
            output=output[:6000],  # Limit output size
            criteria="\n".join([f"- {c}" for c in criteria])
        )

        response = self.llm_call("You are a quality evaluation agent.", prompt)
        result = self._parse_json_response(response)

        step = ReasoningStep(
            step_id=self._generate_step_id(),
            step_type=ReasoningType.REFLECTION,
            input_context=output[:500],
            reasoning_trace=f"Quality: {result.get('quality_assessment', 'unknown')}",
            conclusion=f"Goal alignment: {result.get('goal_alignment', 0):.0%}",
            confidence=float(result.get("confidence", 0.7)),
            metadata={
                "goal_alignment": result.get("goal_alignment", 0),
                "quality": result.get("quality_assessment", "unknown"),
                "strengths": result.get("strengths", []),
                "weaknesses": result.get("weaknesses", []),
                "recommendations": result.get("recommendations", []),
                "should_revise": result.get("should_revise", False),
                "revision_priority": result.get("revision_priority", "none")
            }
        )

        if self.context:
            self.context.add_step(step)

        if self.verbose:
            self._print_step(step)

        return step

    def decide(self, options: List[str], criteria: List[str],
               goal: str = None, context: str = "") -> ReasoningStep:
        """Make a decision between options.

        Args:
            options: List of options to choose from
            criteria: Criteria for evaluation
            goal: The goal this decision serves
            context: Additional context

        Returns:
            ReasoningStep with decision
        """
        goal = goal or (self.context.goal if self.context else "Make the best choice")

        prompt = DECISION_PROMPT.format(
            goal=goal,
            options="\n".join([f"- {o}" for o in options]),
            criteria="\n".join([f"- {c}" for c in criteria]),
            context=context or "No additional context"
        )

        response = self.llm_call("You are a decision-making agent.", prompt)
        result = self._parse_json_response(response)

        step = ReasoningStep(
            step_id=self._generate_step_id(),
            step_type=ReasoningType.DECISION,
            input_context=f"Options: {', '.join(options)}",
            reasoning_trace=result.get("justification", "Decision made"),
            conclusion=result.get("selected_option", options[0] if options else ""),
            confidence=float(result.get("confidence", 0.7)),
            metadata={
                "selected_option": result.get("selected_option", ""),
                "justification": result.get("justification", ""),
                "next_steps": result.get("next_steps", []),
                "options_evaluated": result.get("options_evaluated", [])
            }
        )

        if self.context:
            self.context.add_step(step)

        if self.verbose:
            self._print_step(step)

        return step

    def _print_step(self, step: ReasoningStep):
        """Print a reasoning step to console with formatting."""
        icons = {
            ReasoningType.ANALYSIS: "🔍",
            ReasoningType.PLANNING: "📋",
            ReasoningType.DECISION: "⚖️",
            ReasoningType.EXECUTION: "⚡",
            ReasoningType.REFLECTION: "🪞"
        }

        icon = icons.get(step.step_type, "💭")
        conf_bar = "█" * int(step.confidence * 10) + "░" * (10 - int(step.confidence * 10))

        print(f"\n  {icon} {step.step_type.value.upper()}")
        print(f"  {'─' * 50}")
        print(f"  {step.reasoning_trace[:100]}{'...' if len(step.reasoning_trace) > 100 else ''}")
        print(f"  → {step.conclusion[:80]}{'...' if len(step.conclusion) > 80 else ''}")
        print(f"  Confidence: [{conf_bar}] {step.confidence:.0%}")

    def get_session_summary(self) -> str:
        """Get a formatted summary of the current reasoning session."""
        if not self.context:
            return "No active reasoning session."
        return self.context.get_summary()

    def export_session(self) -> Dict:
        """Export the current session as a dictionary."""
        if not self.context:
            return {}
        return self.context.to_dict()


# =============================================================================
#  DISPLAY UTILITIES
# =============================================================================

def format_reasoning_display(step: ReasoningStep, width: int = 70) -> str:
    """Format a reasoning step for console display."""
    icons = {
        ReasoningType.ANALYSIS: "🔍 ANALYSIS",
        ReasoningType.PLANNING: "📋 PLANNING",
        ReasoningType.DECISION: "⚖️ DECISION",
        ReasoningType.EXECUTION: "⚡ EXECUTION",
        ReasoningType.REFLECTION: "🪞 REFLECTION"
    }

    header = icons.get(step.step_type, "💭 REASONING")
    conf_pct = f"{step.confidence:.0%}"

    lines = [
        "┌" + "─" * (width - 2) + "┐",
        f"│ {header:<{width-4}} │",
        "├" + "─" * (width - 2) + "┤",
    ]

    # Wrap reasoning trace
    trace = step.reasoning_trace
    while len(trace) > width - 4:
        lines.append(f"│ {trace[:width-4]} │")
        trace = trace[width-4:]
    if trace:
        lines.append(f"│ {trace:<{width-4}} │")

    lines.append("├" + "─" * (width - 2) + "┤")

    # Conclusion
    conclusion = f"→ {step.conclusion}"
    while len(conclusion) > width - 4:
        lines.append(f"│ {conclusion[:width-4]} │")
        conclusion = conclusion[width-4:]
    if conclusion:
        lines.append(f"│ {conclusion:<{width-4}} │")

    # Confidence bar
    conf_bar = "█" * int(step.confidence * 20) + "░" * (20 - int(step.confidence * 20))
    lines.append(f"│ Confidence: [{conf_bar}] {conf_pct:<{width-40}} │")

    lines.append("└" + "─" * (width - 2) + "┘")

    return "\n".join(lines)


# =============================================================================
#  CONVENIENCE FUNCTIONS
# =============================================================================

def create_writer_reasoning_engine(llm_call_fn: Callable, verbose: bool = True) -> ReasoningEngine:
    """Create a reasoning engine configured for Prometheus Writer."""
    return ReasoningEngine(llm_call_fn, component="writer", verbose=verbose)


def create_director_reasoning_engine(llm_call_fn: Callable, verbose: bool = True) -> ReasoningEngine:
    """Create a reasoning engine configured for Prometheus Director."""
    return ReasoningEngine(llm_call_fn, component="director", verbose=verbose)


def create_assistant_reasoning_engine(llm_call_fn: Callable, verbose: bool = True) -> ReasoningEngine:
    """Create a reasoning engine configured for Prometheus Assistant."""
    return ReasoningEngine(llm_call_fn, component="assistant", verbose=verbose)


# =============================================================================
#  TEST / DEMO
# =============================================================================

if __name__ == "__main__":
    # Demo with mock LLM
    def mock_llm(system: str, user: str) -> str:
        """Mock LLM for testing."""
        if "ANALYSIS" in user:
            return json.dumps({
                "key_elements": ["detective", "1940s LA", "murder mystery"],
                "content_type": "pitch",
                "complexity": "medium",
                "complexity_factors": ["period setting", "noir genre"],
                "challenges": ["historical accuracy", "genre conventions"],
                "relevant_info": {"genre": "noir", "era": "1940s"},
                "conclusion": "This is a noir detective pitch set in 1940s Los Angeles",
                "confidence": 0.88
            })
        elif "PLANNING" in user:
            return json.dumps({
                "objective": "Create comprehensive world bible for noir detective story",
                "approach": "Research period, define locations, develop characters",
                "steps": [
                    {"step": 1, "action": "Define 5-7 key locations", "expected_output": "Location list"},
                    {"step": 2, "action": "Create 4-6 characters", "expected_output": "Character profiles"}
                ],
                "risks": [{"risk": "Historical inaccuracy", "mitigation": "Research 1940s LA"}],
                "success_criteria": ["Complete world bible", "Consistent tone"],
                "estimated_complexity": "medium",
                "confidence": 0.85
            })
        elif "REFLECTION" in user:
            return json.dumps({
                "goal_alignment": 0.9,
                "quality_assessment": "good",
                "strengths": ["Rich period detail", "Strong character voices"],
                "weaknesses": ["Could use more locations"],
                "root_causes": ["Limited initial research"],
                "recommendations": ["Add 2 more locations", "Deepen antagonist"],
                "should_revise": False,
                "revision_priority": "low",
                "confidence": 0.82
            })
        return '{"error": "Unknown prompt type"}'

    print("=" * 60)
    print("  REASONING ENGINE DEMO")
    print("=" * 60)

    engine = ReasoningEngine(mock_llm, component="writer", verbose=True)

    # Start session
    engine.start_session(
        goal="Create world bible from pitch",
        constraints=["Max 8 sequences", "Noir genre conventions"]
    )

    # Analyze
    analysis = engine.analyze(
        "A hard-boiled detective in 1940s Los Angeles investigates a murder...",
        goal="Understand the story pitch"
    )

    # Plan
    plan = engine.plan(analysis)

    # Reflect
    reflection = engine.reflect(
        "World bible with 5 locations, 4 characters, noir tone established...",
        criteria=["completeness", "period accuracy", "genre fit"]
    )

    print("\n" + "=" * 60)
    print("  SESSION SUMMARY")
    print("=" * 60)
    print(engine.get_session_summary())
