#!/usr/bin/env python3
"""Agentic Reasoning Orchestrator - Multi-level reasoning system.

Implements the Reflection and Reasoning Techniques patterns.
Provides transparent, multi-level reasoning: Perception → Analysis → Planning → Execution → Reflection
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Any, Optional
from datetime import datetime
import json

from verbose_logger import VerboseLogger


class ReasoningLevel(Enum):
    """Levels of reasoning depth."""
    TACTICAL = "tactical"      # Immediate task execution
    STRATEGIC = "strategic"    # Long-term goal planning
    REFLECTIVE = "reflective"  # Learning and adaptation


class ReasoningPhase(Enum):
    """Phases of the agentic reasoning loop."""
    PERCEPTION = "perception"      # Understand intent and context
    ANALYSIS = "analysis"          # Decompose and identify patterns
    PLANNING = "planning"          # Create execution strategy
    EXECUTION = "execution"        # Execute tasks
    REFLECTION = "reflection"      # Evaluate and learn


@dataclass
class ReasoningStep:
    """A single step in the reasoning process."""
    phase: ReasoningPhase
    level: ReasoningLevel
    description: str
    reasoning: str
    conclusion: str
    confidence: float = 0.5  # 0.0 to 1.0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "phase": self.phase.value,
            "level": self.level.value,
            "description": self.description,
            "reasoning": self.reasoning,
            "conclusion": self.conclusion,
            "confidence": self.confidence,
            "timestamp": self.timestamp
        }


@dataclass
class ReasoningTrace:
    """Complete trace of reasoning for a goal."""
    goal: str
    steps: List[ReasoningStep] = field(default_factory=list)
    final_decision: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def add_step(self, step: ReasoningStep) -> None:
        """Add a reasoning step."""
        self.steps.append(step)

    def get_phase_steps(self, phase: ReasoningPhase) -> List[ReasoningStep]:
        """Get all steps for a specific phase."""
        return [s for s in self.steps if s.phase == phase]

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "goal": self.goal,
            "steps": [s.to_dict() for s in self.steps],
            "final_decision": self.final_decision,
            "created_at": self.created_at
        }


class ReasoningOrchestrator:
    """Orchestrates multi-level reasoning for agent decisions."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.logger = VerboseLogger("ReasoningOrchestrator", verbose=verbose)
        self.traces: Dict[str, ReasoningTrace] = {}
        self.current_trace: Optional[ReasoningTrace] = None

    def start_reasoning(self, goal: str) -> ReasoningTrace:
        """Start a new reasoning session."""
        trace = ReasoningTrace(goal=goal)
        self.current_trace = trace
        self.logger.log('reasoning', f"Starting reasoning for: {goal}")
        return trace

    def perceive(self, context: Dict[str, Any]) -> ReasoningStep:
        """Perception phase: Understand intent and gather context."""
        step = ReasoningStep(
            phase=ReasoningPhase.PERCEPTION,
            level=ReasoningLevel.TACTICAL,
            description="Perceive environment and understand intent",
            reasoning=f"Analyzing context: {json.dumps(context, default=str)[:200]}",
            conclusion="Context understood, ready for analysis"
        )
        if self.current_trace:
            self.current_trace.add_step(step)
        self.logger.reasoning_step("Perception", step.conclusion)
        return step

    def analyze(self, perception: Dict[str, Any]) -> ReasoningStep:
        """Analysis phase: Decompose goal and identify patterns."""
        step = ReasoningStep(
            phase=ReasoningPhase.ANALYSIS,
            level=ReasoningLevel.STRATEGIC,
            description="Analyze goal and identify dependencies",
            reasoning=f"Decomposing goal based on: {json.dumps(perception, default=str)[:200]}",
            conclusion="Goal decomposed into sub-tasks"
        )
        if self.current_trace:
            self.current_trace.add_step(step)
        self.logger.reasoning_step("Analysis", step.conclusion)
        return step

    def plan(self, analysis: Dict[str, Any]) -> ReasoningStep:
        """Planning phase: Create execution strategy."""
        step = ReasoningStep(
            phase=ReasoningPhase.PLANNING,
            level=ReasoningLevel.STRATEGIC,
            description="Create execution strategy and allocate resources",
            reasoning=f"Planning based on analysis: {json.dumps(analysis, default=str)[:200]}",
            conclusion="Execution plan created"
        )
        if self.current_trace:
            self.current_trace.add_step(step)
        self.logger.reasoning_step("Planning", step.conclusion)
        return step

    def execute(self, plan: Dict[str, Any]) -> ReasoningStep:
        """Execution phase: Execute tasks."""
        step = ReasoningStep(
            phase=ReasoningPhase.EXECUTION,
            level=ReasoningLevel.TACTICAL,
            description="Execute planned tasks",
            reasoning=f"Executing plan: {json.dumps(plan, default=str)[:200]}",
            conclusion="Tasks executed"
        )
        if self.current_trace:
            self.current_trace.add_step(step)
        if self.verbose:
            print(f"  ⚙️  Execution: {step.conclusion}")
        return step

    def reflect(self, execution_result: Dict[str, Any]) -> ReasoningStep:
        """Reflection phase: Evaluate and learn."""
        step = ReasoningStep(
            phase=ReasoningPhase.REFLECTION,
            level=ReasoningLevel.REFLECTIVE,
            description="Evaluate outcomes and learn",
            reasoning=f"Reflecting on results: {json.dumps(execution_result, default=str)[:200]}",
            conclusion="Lessons learned for future improvement"
        )
        if self.current_trace:
            self.current_trace.add_step(step)
        if self.verbose:
            print(f"  🔄 Reflection: {step.conclusion}")
        return step

    def get_reasoning_trace(self) -> Optional[ReasoningTrace]:
        """Get the current reasoning trace."""
        return self.current_trace

    def save_trace(self, trace_id: str) -> None:
        """Save the current trace."""
        if self.current_trace:
            self.traces[trace_id] = self.current_trace

