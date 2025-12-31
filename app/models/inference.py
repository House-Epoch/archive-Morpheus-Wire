"""Inference models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class InferenceType(str, Enum):
    FIELD = "field"
    SECTION = "section"
    ALL = "all"


class InferenceRequest(BaseModel):
    """Request for AI inference."""
    entity_id: UUID
    inference_type: InferenceType
    tab_number: Optional[int] = None  # For section
    field_path: Optional[str] = None  # For field


class InferenceResult(BaseModel):
    """Result from inference."""
    entity_id: UUID
    inference_type: InferenceType
    inferred_fields: Dict[str, Any]
    rolling_context_updated: bool
    created_at: datetime


class StreamingInferenceChunk(BaseModel):
    """Streaming inference chunk."""
    field_path: str
    partial_value: str
    complete: bool
    tab_number: Optional[int] = None

