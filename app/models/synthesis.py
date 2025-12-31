"""Synthesis models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime


class SynthesisRequest(BaseModel):
    """Request for synthesis lock-in."""
    entity_id: UUID
    selection: Dict[str, Any]  # Selected/merged/custom data
    selection_type: str


class SynthesisResult(BaseModel):
    """Result from synthesis pass."""
    id: UUID
    entity_id: UUID
    synthesized_data: Dict[str, Any]
    consistency_notes: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    created_at: datetime


class FieldMetadata(BaseModel):
    """Metadata for synthesized field."""
    confidence: float
    source: str
    stale: bool = False

