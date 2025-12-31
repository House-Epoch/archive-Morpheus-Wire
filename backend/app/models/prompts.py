"""Edit prompt models for Nano Banana Pro."""
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime


class EditInstruction(BaseModel):
    """Single edit instruction using arrow notation."""
    category: Literal["character", "position", "environment", "props"]
    entity_id: str
    attribute: str
    current_value: str
    target_value: str
    arrow_notation: str  # e.g., "red dress → blue dress"
    priority: int = Field(ge=1, le=4, description="1=highest (character), 4=lowest (props)")


class EditPrompt(BaseModel):
    """Complete edit prompt for Nano Banana Pro."""
    id: Optional[str] = None
    frame_id: str
    analysis_id: str
    instructions: list[EditInstruction] = Field(default_factory=list)
    full_prompt: str  # Generated prompt text
    json_payload: dict  # Structured JSON for API
    status: Literal["pending", "executing", "completed", "failed", "verified"] = "pending"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class EditResult(BaseModel):
    """Result of edit execution."""
    id: Optional[str] = None
    prompt_id: str
    frame_id: str
    original_file_path: str
    edited_file_path: Optional[str] = None
    edited_file_url: Optional[str] = None
    execution_time_ms: Optional[int] = None
    status: Literal["pending", "success", "failed", "needs_retry"] = "pending"
    error_message: Optional[str] = None
    verification_status: Optional[Literal["pending", "passed", "failed"]] = None
    verification_notes: Optional[str] = None
    retry_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class EditQueueItem(BaseModel):
    """Item in the edit execution queue."""
    prompt_id: str
    frame_id: str
    priority: int  # Based on highest priority instruction
    retry_count: int = 0
    status: Literal["queued", "processing", "completed", "failed"] = "queued"


class ExportPackage(BaseModel):
    """Export package with corrected frames."""
    id: Optional[str] = None
    production_id: str
    frame_count: int
    corrected_count: int
    verified_count: int
    manifest_path: str
    archive_path: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

