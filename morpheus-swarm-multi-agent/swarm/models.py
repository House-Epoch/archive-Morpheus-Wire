from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WaveName(str, Enum):
    WAVE_1_INITIAL = "wave_1_initial"
    WAVE_2_REVIEW = "wave_2_review"
    WAVE_3_ENRICHMENT = "wave_3_enrichment"


class CandidateOpType(str, Enum):
    UPSERT_NODE = "upsert_node"
    UPSERT_FRAME_STATE = "upsert_frame_state"
    CREATE_EDGE = "create_edge"
    PATCH_GRAPH = "patch_graph"


class MergeDecisionType(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    REWRITE = "rewrite"
    DEFER = "defer"


class SourceRef(BaseModel):
    path: str
    excerpt: str = ""
    scene_id: Optional[str] = None
    frame_id: Optional[str] = None
    chunk_id: Optional[str] = None


class ChunkSpec(BaseModel):
    chunk_id: str
    label: str
    source_path: str
    source_kind: str
    scene_id: Optional[str] = None
    scene_number: Optional[int] = None
    location_id: Optional[str] = None
    cast_ids: list[str] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    dialogue_ids: list[str] = Field(default_factory=list)
    excerpt: str = ""


class CandidateOperation(BaseModel):
    op_id: str
    wave: WaveName
    agent_id: str
    chunk_id: str
    op_type: CandidateOpType
    target_type: str
    target_id: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance_excerpt: str = ""
    source_refs: list[SourceRef] = Field(default_factory=list)
    confidence: float = 0.5
    rationale: str = ""
    created_at: str = Field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewFinding(BaseModel):
    finding_id: str
    wave: WaveName = WaveName.WAVE_2_REVIEW
    agent_id: str
    chunk_id: str
    finding_type: str
    severity: str = "warning"
    title: str
    description: str
    related_op_ids: list[str] = Field(default_factory=list)
    related_node_ids: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)
    recommendation: str = ""
    confidence: float = 0.5
    created_at: str = Field(default_factory=utc_now_iso)


class MergeDecision(BaseModel):
    decision_id: str
    checkpoint: str
    agent_id: str = "morpheus_governor"
    decision: MergeDecisionType
    op_ids: list[str] = Field(default_factory=list)
    rationale: str = ""
    rewritten_ops: list[CandidateOperation] = Field(default_factory=list)
    apply_to_graph: bool = True
    created_at: str = Field(default_factory=utc_now_iso)


class AssignmentPacket(BaseModel):
    assignment_id: str
    wave: WaveName
    role: str
    chunk: ChunkSpec
    prompt_template: str
    graph_slice_path: Optional[str] = None
    expected_output_path: str
    compatibility_path: Optional[str] = None
    notes: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class GovernorCheckpoint(BaseModel):
    checkpoint_id: str
    stage: str
    created_at: str = Field(default_factory=utc_now_iso)
    summary: dict[str, Any] = Field(default_factory=dict)
    input_files: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
