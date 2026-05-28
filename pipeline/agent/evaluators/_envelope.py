"""EvaluatorResult envelope — typed pydantic-validated output of any evaluator."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvaluatorResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str = Field(description="Evaluator identifier (e.g. 'visual_consistency_chunk')")
    inputs_ref: dict[str, Any] = Field(
        default_factory=dict,
        description="Compact reference describing the inputs evaluated (e.g. frame_ids, brief_id)",
    )
    schema_version: int = 1
    body: dict[str, Any] = Field(description="Pydantic-validated body matching the evaluator's output schema")
    evaluator_call_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
