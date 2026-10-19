"""Cascade models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class CascadeStatus(str, Enum):
    PENDING = "pending"
    APPLIED = "applied"
    DISMISSED = "dismissed"


class CascadeNotification(BaseModel):
    """Pending cascade suggestion."""
    id: UUID
    project_id: UUID
    trigger_entity_id: UUID
    trigger_entity_tag: str
    trigger_field_path: str
    trigger_old_value: Optional[str]
    trigger_new_value: Optional[str]
    affected_entity_id: UUID
    affected_entity_tag: str
    affected_field_path: str
    affected_current_value: Optional[str]
    suggested_action: str
    status: CascadeStatus
    weight: float
    created_at: datetime


class CascadeSummary(BaseModel):
    """Summary of cascade notifications."""
    total_pending: int
    by_entity: Dict[str, int]  # tag -> count
    high_priority: int  # weight >= 0.8


class CascadeAction(BaseModel):
    """Action on cascade notification."""
    notification_id: UUID
    action: str  # apply, dismiss, re_infer


class CascadeBulkAction(BaseModel):
    """Bulk action on cascades."""
    notification_ids: List[UUID]
    action: str  # apply_all, dismiss_all

