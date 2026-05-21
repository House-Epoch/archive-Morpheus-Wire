"""Morpheus Pipeline Orchestrator — §5.1 of morpheuswire_plan.md.

Coordinates the five-stage pipeline:
  Stage 1: Normalizer (§4.1) — deterministic
  Stage 2: Outline Agent (§4.2) — LLM
  Stage 3: Story Agent (§4.3) — LLM
  Stage 4: Beat-row workers (§4.5) — 3 agents × N beats × ripple waves
  Stage 5: Frame-row workers (§4.6) — 2 agents × N frames × ripple waves

The orchestrator manages job state transitions, concurrency, approval gates,
and failure/retry logic.  It delegates LLM calls to the existing
``pipeline.llm`` infrastructure.

This module defines the data model and state machine.  Actual execution is
triggered by ``run_pipeline.py`` or equivalent entrypoint.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# Job states (§5.1)
# ═══════════════════════════════════════════════════════════════════════════════


class JobState(str, Enum):
    DRAFT = "draft"
    NORMALIZING = "normalizing"
    OUTLINING = "outlining"
    STORY_PLANNING = "story_planning"
    AWAITING_OUTLINE_APPROVAL = "awaiting_outline_approval"
    REF_GENERATING = "ref_generating"
    BEAT_WRITING = "beat_writing"
    AWAITING_SCRIPT_APPROVAL = "awaiting_script_approval"
    FRAME_WRITING = "frame_writing"
    ASSEMBLED = "assembled"
    DONE = "done"
    # Terminal failure states
    OUTLINE_REJECTED = "outline_rejected"
    SCRIPT_REJECTED = "script_rejected"
    REF_SERVICE_UNAVAILABLE = "ref_service_unavailable"
    AWAITING_APPROVAL_EXPIRED = "awaiting_approval_expired"
    AGENT_FAILURE_UNRECOVERABLE = "agent_failure_unrecoverable"


class ApprovalMode(str, Enum):
    REQUIRED = "required"
    AUTO = "auto"


class CreativeFreedom(str, Enum):
    STRICT = "strict"
    BALANCED = "balanced"
    CREATIVE = "creative"
    UNBOUND = "unbound"


# ═══════════════════════════════════════════════════════════════════════════════
# Job model
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class StyleConfig:
    """Operator-set aesthetic configuration per §5.1."""
    film_stock: str = "35mm"
    palette: str = "natural"
    aspect_ratio: str = "16:9"
    genre_register: str = "drama"
    lighting_style: str = "natural"
    additional_hints: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "film_stock": self.film_stock,
            "palette": self.palette,
            "aspect_ratio": self.aspect_ratio,
            "genre_register": self.genre_register,
            "lighting_style": self.lighting_style,
            "additional_hints": self.additional_hints,
        }


@dataclass
class JobInput:
    """Input to a Morpheus pipeline job per §5.1."""
    source_text: str = ""
    creative_freedom: CreativeFreedom = CreativeFreedom.BALANCED
    approval_mode: ApprovalMode = ApprovalMode.REQUIRED
    tone_directive: str = ""
    world_constraints: str = ""
    style_config: StyleConfig = field(default_factory=StyleConfig)


@dataclass
class StageRecord:
    """Per-stage execution record."""
    stage_name: str = ""
    status: str = "pending"
    started_at: str = ""
    ended_at: str = ""
    cost: float = 0.0
    retries: int = 0


@dataclass
class ApprovalRecord:
    """Approval gate record."""
    gate_name: str = ""
    state: str = "pending"
    decided_by: str = ""
    decided_at: str = ""
    notes: str = ""
    edits_applied: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class MorpheusJob:
    """Top-level job container per §5.1."""
    job_id: str = ""
    state: JobState = JobState.DRAFT
    job_input: JobInput = field(default_factory=JobInput)
    stages: dict[str, StageRecord] = field(default_factory=dict)
    outline_approval: ApprovalRecord = field(default_factory=lambda: ApprovalRecord(gate_name="outline_approval"))
    script_approval: ApprovalRecord = field(default_factory=lambda: ApprovalRecord(gate_name="script_approval"))
    artifacts: dict[str, Any] = field(default_factory=dict)
    diff_log: list[dict[str, Any]] = field(default_factory=list)

    def transition(self, new_state: JobState) -> None:
        """Transition the job to a new state with logging."""
        old = self.state
        self.state = new_state
        logger.info("Job %s: %s → %s", self.job_id, old.value, new_state.value)


# ═══════════════════════════════════════════════════════════════════════════════
# Model assignment (§5.6)
# ═══════════════════════════════════════════════════════════════════════════════

DEFAULT_MORPHEUS_MODEL = os.getenv("MORPHEUSWIRE_MORPHEUS_MODEL", "grok-4.3-latest")


def _morpheus_model(agent_name: str) -> str:
    env_name = f"MORPHEUSWIRE_MORPHEUS_{agent_name.upper()}_MODEL"
    return os.getenv(env_name, DEFAULT_MORPHEUS_MODEL)


MODEL_CONFIG: dict[str, str] = {
    "outline_agent": _morpheus_model("outline_agent"),
    "story_agent": _morpheus_model("story_agent"),
    "beat_writer": _morpheus_model("beat_writer"),
    "state_manager": _morpheus_model("state_manager"),
    "location_tracker": _morpheus_model("location_tracker"),
    "shot_description": _morpheus_model("shot_description"),
    "blocking_agent": _morpheus_model("blocking_agent"),
}


# ═══════════════════════════════════════════════════════════════════════════════
# Concurrency rules (§5.2) — documented as constants
# ═══════════════════════════════════════════════════════════════════════════════

BEAT_AGENTS_MICRO_SEQUENCE = ["location_tracker", "state_manager", "beat_writer"]
FRAME_AGENTS_MICRO_SEQUENCE = ["shot_description_agent", "blocking_agent"]
FRAMES_PER_BEAT_DEFAULT = 3
MAX_AGENT_RETRIES = 2
APPROVAL_TIMEOUT_HOURS = 24
