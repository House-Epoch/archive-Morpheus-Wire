"""
Morpheus Agent Execution Layer.

Specialized agents for story generation with speed optimization.

Agent Types:
- OutlineAgent: Structure, act breakdowns (Claude 3.5 Sonnet, temp 0.5)
- SceneAgent: Prose generation (Grok-2, temp 0.76)
- DialogueAgent: Natural speech patterns (Grok-2, temp 0.8)
- ContinuityAgent: Consistency checks (Claude Haiku, temp 0.3)
- ConflictResolver: Continuity fixes (Claude 3.5 Sonnet, temp 0.5)
- ContextSynthesizer: CVA compilation (Claude Haiku, temp 0.3)

Performance Target: < 4,500ms for 3 outline options
"""

from .base_agent import (
    BaseAgent,
    AgentType,
    AgentConfig,
    AgentResult,
    PerformanceMetrics,
)
from .outline_agent import OutlineAgent
from .scene_agent import SceneAgent
from .dialogue_agent import DialogueAgent
from .continuity_agent import ContinuityAgent
from .conflict_resolver import ConflictResolver
from .context_synthesizer import ContextSynthesizer
from .sanitizer import OutputSanitizer
from .prompts import AgentPrompts

__all__ = [
    # Base
    "BaseAgent",
    "AgentType",
    "AgentConfig",
    "AgentResult",
    "PerformanceMetrics",
    # Agents
    "OutlineAgent",
    "SceneAgent",
    "DialogueAgent",
    "ContinuityAgent",
    "ConflictResolver",
    "ContextSynthesizer",
    # Utilities
    "OutputSanitizer",
    "AgentPrompts",
]
