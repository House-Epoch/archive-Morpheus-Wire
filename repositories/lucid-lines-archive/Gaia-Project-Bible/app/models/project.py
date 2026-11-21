"""Project models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum


class User(BaseModel):
    """Authenticated user."""
    id: UUID
    email: str


class ProjectStatus(str, Enum):
    INPUT = "input"
    EXTRACTING = "extracting"
    DISCOVERY = "discovery"
    BUILDING = "building"
    COMPLETE = "complete"


class InputType(str, Enum):
    SYNOPSIS = "synopsis"
    SCRIPT = "script"
    IMPORT = "import"
    FILE = "file"


class WorldConfig(BaseModel):
    """Global world configuration."""
    era: Optional[str] = None
    tech_level: Optional[str] = None
    visual_style: Optional[str] = None
    tone: Optional[str] = None
    setting: Optional[str] = None
    themes: List[str] = Field(default_factory=list)
    dominant_style: Optional[str] = None
    dominant_political: Optional[str] = None
    dominant_biomes: List[str] = Field(default_factory=list)
    celestial_context: Optional[str] = None


class Project(BaseModel):
    """World Bible Project."""
    id: UUID
    user_id: UUID
    name: str
    description: Optional[str] = None
    input_type: Optional[InputType] = None
    original_input: Optional[str] = None
    richness_score: float = 0.0
    world_config: WorldConfig = Field(default_factory=WorldConfig)
    status: ProjectStatus = ProjectStatus.INPUT
    overall_completion: float = 0.0
    entity_count: int = 0
    created_at: datetime
    updated_at: datetime


class ProjectCreate(BaseModel):
    """Create project request."""
    name: str
    description: Optional[str] = None


class ProjectUpdate(BaseModel):
    """Update project request."""
    name: Optional[str] = None
    description: Optional[str] = None
    world_config: Optional[WorldConfig] = None
    status: Optional[ProjectStatus] = None


class ProjectWithEntities(Project):
    """Project with entity summaries."""
    entities_by_category: Dict[str, int] = Field(default_factory=dict)
    incomplete_count: int = 0
    cascade_pending_count: int = 0

