"""Extraction models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class ExtractionTier(str, Enum):
    EXPLICIT = "explicit"
    IMPLIED = "implied"


class ExtractionStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    MERGED = "merged"


class ExtractedEntity(BaseModel):
    """Entity extracted from story."""
    id: UUID
    suggested_tag: str
    category_prefix: str
    suggested_name: str
    confidence_tier: ExtractionTier
    confidence_score: Optional[float] = None
    source_quote: Optional[str] = None
    status: ExtractionStatus = ExtractionStatus.PENDING
    # Verbose description fields
    description: Optional[str] = None  # Full narrative description
    inferred_details: Optional[Dict[str, Any]] = None  # Logically inferred attributes
    relationships: Optional[List[str]] = None  # Connections to other entities
    narrative_role: Optional[str] = None  # Role in the story (protagonist, setting, macguffin, etc.)
    visual_details: Optional[str] = None  # Physical/visual description if applicable
    emotional_tone: Optional[str] = None  # Mood/atmosphere associated with entity


class ExtractionRequest(BaseModel):
    """Request to extract entities from story."""
    project_id: UUID
    input_text: str
    input_type: str  # synopsis, script, file


class ExtractionResult(BaseModel):
    """Full extraction result."""
    project_id: UUID
    extraction_run_id: UUID
    entities: List[ExtractedEntity]
    richness_score: float
    richness_breakdown: Dict[str, float]  # By category


class RichnessAnalysis(BaseModel):
    """Input richness analysis."""
    overall_score: float
    by_category: Dict[str, float]
    mode: str  # building, guided, assisted, verification

