"""OperationContext envelope — what an operation receives at invocation time.

Pre-fetched ContextSnapshots, an append-only trace of skill/evaluator
results, and a job_key the runner uses to update the pipeline_jobs row.
The operation body never fetches context; everything it needs is in the
context_snapshots dict by snapshot kind.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from pipeline.agent.context._envelope import ContextSnapshot


class OperationContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    project_id: str
    job_key: str = Field(description="pipeline_jobs row key the runner updates as work progresses")
    context_snapshots: list[ContextSnapshot] = Field(default_factory=list)
    trace: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Append-only trace of skill/evaluator artifact refs in execution order",
    )

    def snapshots_of(self, kind: str) -> list[ContextSnapshot]:
        return [s for s in self.context_snapshots if s.kind == kind]
