"""mass_edit pydantic schemas.

Five typed shapes:
- MassEditInput        — operation invocation payload
- FrameEditDirective   — per-frame fix the evaluator emits
- ChunkEvaluationForm  — what visual_consistency_chunk fills
- ChunkResult          — outcome of one chunk pass
- MassEditResult       — overall return value of the operation
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from pipeline.agent.skills.media_tools._schema import EditMediaResult, FrameRef


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


IssueKind = Literal[
    "missing_structure",
    "stale_composition",
    "visual_mismatch",
    "detail_error",
]


class FrameIssue(_Frozen):
    kind: IssueKind
    description: str


class FrameScope(_Frozen):
    frame_ids: list[str] = Field(min_length=1)


class MassEditInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: str
    scope: Literal["all_frames"] | FrameScope = "all_frames"
    chunk_size: int = Field(default=8, ge=1, le=8)


class FrameEditDirective(_Frozen):
    frame_id: str
    needs_edit: bool
    issues: list[FrameIssue] = Field(default_factory=list)
    edit_prompt: str | None = None
    reference_frame_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_prompt_when_edit(self) -> FrameEditDirective:
        if self.needs_edit and not (self.edit_prompt and self.edit_prompt.strip()):
            raise ValueError("edit_prompt is required when needs_edit is true")
        return self


class ChunkEvaluationForm(_Frozen):
    chunk_index: int = Field(ge=0)
    frame_ids: list[str] = Field(min_length=1, max_length=8)
    directives: list[FrameEditDirective]

    @model_validator(mode="after")
    def _check_alignment(self) -> ChunkEvaluationForm:
        if len(self.directives) != len(self.frame_ids):
            raise ValueError("directives length must match frame_ids length")
        for fid, directive in zip(self.frame_ids, self.directives, strict=True):
            if directive.frame_id != fid:
                raise ValueError(
                    f"directive order must match frame_ids order; expected {fid}, got {directive.frame_id}"
                )
        return self


ChunkStatus = Literal["committed", "failed", "skipped_no_edits"]


class ChunkResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_index: int
    evaluation: ChunkEvaluationForm
    skill_results: list[EditMediaResult] = Field(default_factory=list)
    manifest_commit_id: str | None = None
    status: ChunkStatus
    failure_reason: str | None = None


class MassEditResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    chunks: list[ChunkResult] = Field(default_factory=list)
    total_frames_edited: int = 0
    halted_at_chunk_index: int | None = None


def selected_frame_ids(scope: Literal["all_frames"] | FrameScope, all_frames: list[FrameRef]) -> list[str]:
    """Resolve a MassEditInput.scope into an ordered list of frame_ids.

    Preserves the order of `all_frames` (timeline order). When scope is a
    FrameScope, filters to the requested ids while keeping timeline order.
    """

    timeline_order = [f.frame_id for f in all_frames]
    if scope == "all_frames":
        return timeline_order
    requested = set(scope.frame_ids)
    return [fid for fid in timeline_order if fid in requested]
