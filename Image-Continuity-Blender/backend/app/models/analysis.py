"""Analysis models for discrepancy detection."""
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime
from enum import Enum


class DiscrepancyType(str, Enum):
    CHARACTER = "character"
    POSITION = "position"
    ENVIRONMENT = "environment"
    PROPS = "props"


class SeverityLevel(str, Enum):
    CRITICAL = "critical"  # Major character inconsistency
    HIGH = "high"  # Noticeable costume/prop error
    MEDIUM = "medium"  # Minor visual inconsistency
    LOW = "low"  # Subtle difference


class Discrepancy(BaseModel):
    """A detected visual discrepancy."""
    id: Optional[str] = None
    frame_id: str
    entity_id: str
    discrepancy_type: DiscrepancyType
    severity: SeverityLevel
    description: str
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    source: Literal["reference", "neighbor", "script"] = "reference"
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class FrameAnalysis(BaseModel):
    """Complete analysis result for a frame."""
    id: Optional[str] = None
    frame_id: str
    production_id: str
    window_frames: list[str] = Field(default_factory=list)  # IDs of frames in rolling window
    discrepancies: list[Discrepancy] = Field(default_factory=list)
    grok_analysis: Optional[dict] = None  # Raw Grok response
    isaac_analysis: Optional[dict] = None  # Raw Isaac response
    status: Literal["pending", "in_progress", "completed", "failed"] = "pending"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class AnalysisRequest(BaseModel):
    """Request to analyze frames."""
    production_id: str
    frame_ids: Optional[list[str]] = None  # If None, analyze all pending frames
    force_reanalyze: bool = False


class AnalysisProgress(BaseModel):
    """Real-time analysis progress update."""
    production_id: str
    total_frames: int
    completed_frames: int
    current_frame_id: Optional[str] = None
    status: Literal["queued", "in_progress", "completed", "failed"] = "queued"
    error_message: Optional[str] = None

