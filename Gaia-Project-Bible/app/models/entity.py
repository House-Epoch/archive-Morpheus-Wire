"""Entity models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class EntityStatus(str, Enum):
    PENDING = "pending"
    FOUNDATION = "foundation"
    BUILDING = "building"
    COMPLETE = "complete"
    NEEDS_REVIEW = "needs_review"


class ExtractionConfidence(str, Enum):
    EXPLICIT = "explicit"
    IMPLIED = "implied"
    MANUAL = "manual"


class TabCompletion(BaseModel):
    """Completion status for a single tab."""
    complete: bool = False
    percent: float = 0.0


class Entity(BaseModel):
    """World Bible Entity."""
    id: UUID
    project_id: UUID
    tag: str
    category_prefix: str
    name: str
    parent_tag: Optional[str] = None
    foundation_complete: bool = False
    foundation_data: Dict[str, Any] = Field(default_factory=dict)
    profile_data: Dict[str, Any] = Field(default_factory=dict)
    completion_percent: float = 0.0
    status: EntityStatus = EntityStatus.PENDING
    tab_completion: Dict[str, TabCompletion] = Field(default_factory=dict)
    extraction_confidence: Optional[ExtractionConfidence] = None
    extraction_source: Optional[str] = None
    proposal_status: Optional[str] = None  # generating, ready, failed
    created_at: datetime
    updated_at: datetime


class EntityCreate(BaseModel):
    """Create entity request."""
    tag: str
    category_prefix: str
    name: str
    extraction_confidence: Optional[ExtractionConfidence] = ExtractionConfidence.MANUAL
    extraction_source: Optional[str] = None


class EntityUpdate(BaseModel):
    """Update entity request."""
    name: Optional[str] = None
    tag: Optional[str] = None  # For rename
    status: Optional[EntityStatus] = None


class EntitySummary(BaseModel):
    """Entity summary for lists."""
    id: UUID
    tag: str
    category_prefix: str
    name: str
    role: Optional[str] = None  # For characters
    completion_percent: float
    status: EntityStatus
    foundation_complete: bool
    proposal_status: Optional[str] = None  # generating, ready, failed


class EntityWithFields(Entity):
    """Entity with all field data."""
    fields: Dict[str, Any] = Field(default_factory=dict)  # Organized by tab


class EntityMerge(BaseModel):
    """Merge entities request."""
    source_entity_id: UUID
    target_entity_id: UUID

