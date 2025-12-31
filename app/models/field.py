"""Field models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, Any, List, Dict
from uuid import UUID
from datetime import datetime
from enum import Enum


class FieldSource(str, Enum):
    EMPTY = "empty"
    EXTRACTED = "extracted"
    AI_GENERATED = "ai_generated"
    USER_EDITED = "user_edited"
    INHERITED = "inherited"


class EntityField(BaseModel):
    """Individual field value with metadata."""
    id: UUID
    entity_id: UUID
    tab_number: int
    field_path: str
    field_value: Optional[str] = None
    field_value_json: Optional[Any] = None
    source: FieldSource = FieldSource.EMPTY
    confidence: float = 0.0
    stale: bool = False
    inherited_from: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class FieldUpdate(BaseModel):
    """Update field request."""
    field_value: Optional[str] = None
    field_value_json: Optional[Any] = None
    source: Optional[FieldSource] = None


class FieldBulkUpdate(BaseModel):
    """Bulk update fields request."""
    updates: List[Dict[str, Any]]
    # Each dict: { "tab_number": 1, "field_path": "name", "value": "..." }


class FieldVersion(BaseModel):
    """Field version history entry."""
    id: UUID
    entity_id: UUID
    field_id: Optional[UUID]
    tab_number: int
    field_path: str
    old_value: Optional[str]
    new_value: Optional[str]
    change_type: str
    changed_by: str
    version_number: int
    created_at: datetime

