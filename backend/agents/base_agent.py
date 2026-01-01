"""
Base Agent for Morpheus Agent Execution Layer.

Provides the foundational class for all specialized agents with:
- Performance tracking and timing
- Context cache integration
- Rubric system for scope/focus calculation
- Verbose debug logging
"""

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, TypeVar, Generic

# ═══════════════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════════════
logger = logging.getLogger("morpheus.agents")


def agent_log(level: str, agent_name: str, msg: str, data: Any = None):
    """Unified agent logging."""
    prefix = f"[{agent_name}]"
    if data:
        getattr(logger, level)(f"{prefix} {msg}: {data}")
    else:
        getattr(logger, level)(f"{prefix} {msg}")


# ═══════════════════════════════════════════════════════════════════
# AGENT CONFIGURATION
# ═══════════════════════════════════════════════════════════════════
class AgentType(Enum):
    """Available agent types with their model configurations."""

    OUTLINE = ("outline", "claude-3-5-sonnet-20241022", 0.5)
    SCENE_WRITER = ("scene_writer", "grok-2", 0.76)
    DIALOGUE = ("dialogue", "grok-2", 0.8)
    CONTINUITY = ("continuity", "claude-3-haiku-20240307", 0.3)
    CONFLICT_RESOLVER = ("conflict_resolver", "claude-3-5-sonnet-20241022", 0.5)
    CONTEXT_SYNTHESIZER = ("context_synthesizer", "claude-3-haiku-20240307", 0.3)

    def __init__(self, name: str, model: str, temperature: float):
        self.agent_name = name
        self.model = model
        self.default_temperature = temperature


@dataclass
class AgentConfig:
    """Configuration for an agent instance."""

    agent_type: AgentType
    story_id: str
    length_tier: str = "medium_production"

    # Override defaults
    model: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: int = 4000

    # Performance settings
    timeout_ms: int = 3500
    max_retries: int = 2

    # Context settings
    use_cache: bool = True
    context_scope: float = 0.7

    def get_model(self) -> str:
        return self.model or self.agent_type.model

    def get_temperature(self) -> float:
        return self.temperature if self.temperature is not None else self.agent_type.default_temperature


@dataclass
class PerformanceMetrics:
    """Performance tracking for agent operations."""

    operation: str = ""
    start_time: float = 0.0
    end_time: float = 0.0

    # Timing breakdown (in ms)
    context_extraction_ms: float = 0.0
    rubric_calculation_ms: float = 0.0
    prompt_assembly_ms: float = 0.0
    llm_call_ms: float = 0.0
    output_sanitization_ms: float = 0.0

    # Token tracking
    input_tokens: int = 0
    output_tokens: int = 0

    # Status
    success: bool = False
    error: Optional[str] = None
    retries: int = 0

    @property
    def total_ms(self) -> float:
        if self.end_time and self.start_time:
            return (self.end_time - self.start_time) * 1000
        return 0.0

    @property
    def within_budget(self) -> bool:
        """Check if operation completed within 4500ms target."""
        return self.total_ms <= 4500

    def to_dict(self) -> Dict[str, Any]:
        return {
            "operation": self.operation,
            "total_ms": round(self.total_ms, 2),
            "breakdown": {
                "context_extraction_ms": round(self.context_extraction_ms, 2),
                "rubric_calculation_ms": round(self.rubric_calculation_ms, 2),
                "prompt_assembly_ms": round(self.prompt_assembly_ms, 2),
                "llm_call_ms": round(self.llm_call_ms, 2),
                "output_sanitization_ms": round(self.output_sanitization_ms, 2),
            },
            "tokens": {
                "input": self.input_tokens,
                "output": self.output_tokens,
            },
            "status": {
                "success": self.success,
                "error": self.error,
                "retries": self.retries,
                "within_budget": self.within_budget,
            }
        }


T = TypeVar('T')


@dataclass
class AgentResult(Generic[T]):
    """Result wrapper for agent operations."""

    success: bool
    data: Optional[T] = None
    error: Optional[str] = None
    metrics: PerformanceMetrics = field(default_factory=PerformanceMetrics)
    warnings: List[str] = field(default_factory=list)

    # For multi-option results (e.g., 3 outline options)
    alternatives: List[T] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════
# SCOPE RUBRIC
# ═══════════════════════════════════════════════════════════════════
class ScopeRubric:
    """
    Calculates scope (detail level) for operations.

    Scope values:
    - 1.0 (molecular): Full voice, appearance, emotional microbeats
    - 0.7 (focused): Motivation, goal, scene purpose
    - 0.5 (standard): Arc progression, key events
    - 0.3 (telescopic): Core conflict only
    - 0.1 (summary): One-line essence
    """

    TIER_BASE = {
        "short_form": 0.3,
        "short_story": 0.5,
        "medium_production": 0.7,
        "full_production": 0.85,
        "feature_length": 1.0
    }

    OPERATION_MODIFIERS = {
        "outline": 0.6,
        "scene_write": 1.0,
        "dialogue": 0.9,
        "description": 0.8,
        "action": 0.7,
        "summary": 0.3,
    }

    @classmethod
    def calculate(
        cls,
        length_tier: str,
        operation_type: str,
        story_position: float = 0.5,
        is_climax: bool = False
    ) -> float:
        """Calculate scope score 0.1 (telescopic) to 1.0 (molecular)."""
        base = cls.TIER_BASE.get(length_tier, 0.7)
        modifier = cls.OPERATION_MODIFIERS.get(operation_type, 0.8)
        position_boost = 0.1 if story_position > 0.7 else 0
        climax_boost = 0.15 if is_climax else 0

        return min(1.0, base * modifier + position_boost + climax_boost)


# ═══════════════════════════════════════════════════════════════════
# FOCUS RUBRIC
# ═══════════════════════════════════════════════════════════════════
@dataclass
class FocusLevel:
    """Defines what to include at a scope level."""

    name: str
    includes: List[str]
    character_fields: List[str]
    description_ratio: float


class FocusRubric:
    """Determines WHAT to include at each scope level."""

    LEVELS = {
        "molecular": FocusLevel(
            name="molecular",
            includes=["voice", "appearance", "micro_reactions", "sensory"],
            character_fields=["all_tabs"],
            description_ratio=0.45
        ),
        "focused": FocusLevel(
            name="focused",
            includes=["motivation", "goal", "obstacle", "key_trait"],
            character_fields=["essence", "voice", "psyche"],
            description_ratio=0.35
        ),
        "standard": FocusLevel(
            name="standard",
            includes=["arc_beat", "scene_purpose", "core_tension"],
            character_fields=["essence", "core_tension"],
            description_ratio=0.30
        ),
        "telescopic": FocusLevel(
            name="telescopic",
            includes=["conflict", "outcome"],
            character_fields=["name", "role"],
            description_ratio=0.20
        ),
        "summary": FocusLevel(
            name="summary",
            includes=["one_line"],
            character_fields=["name"],
            description_ratio=0.10
        ),
    }

    @classmethod
    def get_focus(cls, scope: float) -> FocusLevel:
        """Get focus level for a scope value."""
        if scope >= 0.9:
            return cls.LEVELS["molecular"]
        elif scope >= 0.7:
            return cls.LEVELS["focused"]
        elif scope >= 0.5:
            return cls.LEVELS["standard"]
        elif scope >= 0.3:
            return cls.LEVELS["telescopic"]
        else:
            return cls.LEVELS["summary"]


# ═══════════════════════════════════════════════════════════════════
# BASE AGENT CLASS
# ═══════════════════════════════════════════════════════════════════
class BaseAgent(ABC):
    """
    Abstract base class for all Morpheus agents.

    Provides:
    - Configuration management
    - Performance tracking
    - Rubric calculation
    - Logging infrastructure
    - Retry logic
    """

    def __init__(self, config: AgentConfig):
        self.config = config
        self.metrics = PerformanceMetrics()
        self._operation_start: float = 0

        agent_log("info", self.name, "Agent initialized", {
            "story_id": config.story_id,
            "length_tier": config.length_tier,
            "model": config.get_model(),
            "temperature": config.get_temperature()
        })

    @property
    def name(self) -> str:
        return self.config.agent_type.agent_name

    @property
    def model(self) -> str:
        return self.config.get_model()

    @property
    def temperature(self) -> float:
        return self.config.get_temperature()

    def _start_operation(self, operation: str) -> None:
        """Start timing an operation."""
        self._operation_start = time.time()
        self.metrics = PerformanceMetrics(
            operation=operation,
            start_time=self._operation_start
        )
        agent_log("info", self.name, f"Starting operation: {operation}")

    def _end_operation(self, success: bool, error: Optional[str] = None) -> None:
        """End timing an operation."""
        self.metrics.end_time = time.time()
        self.metrics.success = success
        self.metrics.error = error

        agent_log(
            "info" if success else "error",
            self.name,
            f"Operation complete: {self.metrics.operation}",
            self.metrics.to_dict()
        )

    def _time_step(self, step_name: str) -> float:
        """Get elapsed time since operation start and log it."""
        elapsed = (time.time() - self._operation_start) * 1000
        agent_log("debug", self.name, f"Step timing: {step_name}", f"{elapsed:.2f}ms")
        return elapsed

    def calculate_scope(
        self,
        operation_type: str,
        story_position: float = 0.5,
        is_climax: bool = False
    ) -> float:
        """Calculate scope for the current operation."""
        return ScopeRubric.calculate(
            self.config.length_tier,
            operation_type,
            story_position,
            is_climax
        )

    def get_focus(self, scope: float) -> FocusLevel:
        """Get focus level for a scope value."""
        return FocusRubric.get_focus(scope)

    @abstractmethod
    async def execute(self, **kwargs) -> AgentResult:
        """Execute the agent's main operation."""
        pass

    async def execute_with_retry(self, **kwargs) -> AgentResult:
        """Execute with automatic retry on failure."""
        last_error = None

        for attempt in range(self.config.max_retries + 1):
            try:
                result = await self.execute(**kwargs)
                if result.success:
                    return result
                last_error = result.error
            except Exception as e:
                last_error = str(e)
                agent_log("warning", self.name, f"Attempt {attempt + 1} failed", str(e))

            self.metrics.retries = attempt + 1

            if attempt < self.config.max_retries:
                # Exponential backoff: 100ms, 200ms, 400ms...
                await asyncio.sleep(0.1 * (2 ** attempt))

        return AgentResult(
            success=False,
            error=f"Failed after {self.config.max_retries + 1} attempts: {last_error}",
            metrics=self.metrics
        )
