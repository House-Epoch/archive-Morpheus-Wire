"""Executable stage-contract registry."""

from pipeline.contracts.models import StageDefinition, StageExecutionTemplate
from pipeline.contracts.registry import STAGES, STAGES_BY_KEY, STAGES_BY_PHASE, get_stage
from pipeline.contracts.validation import validate_stage_io

__all__ = [
    "STAGES",
    "STAGES_BY_KEY",
    "STAGES_BY_PHASE",
    "StageDefinition",
    "StageExecutionTemplate",
    "get_stage",
    "validate_stage_io",
]
