"""Proposal models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class SelectionType(str, Enum):
    SELECT = "select"
    MERGE = "merge"
    CUSTOM = "custom"


class Proposal(BaseModel):
    """Single proposal from fast layer."""
    id: str  # A, B, or C
    fields: Dict[str, Any]
    reasoning: Optional[str] = None


class ProposalSet(BaseModel):
    """Set of 3 proposals."""
    id: UUID
    entity_id: UUID
    proposals: List[Proposal]
    generation_context: Optional[Dict[str, Any]] = None
    user_guidance: Optional[str] = None
    created_at: datetime


class ProposalRequest(BaseModel):
    """Request for proposals."""
    entity_id: UUID
    user_guidance: Optional[str] = None
    refresh: bool = False


class ProposalSelection(BaseModel):
    """User's selection from proposals."""
    proposal_set_id: UUID
    selected_id: Optional[str] = None  # A, B, or C
    selection_type: SelectionType
    merged_from: Optional[List[Dict[str, Any]]] = None
    # merged_from structure: [{"proposal_id": "A", "fields": ["name", "concept"]}]
    custom_input: Optional[str] = None

