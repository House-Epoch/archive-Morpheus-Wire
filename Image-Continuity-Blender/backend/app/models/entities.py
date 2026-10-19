"""Entity models for characters, locations, and props."""
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime
from enum import Enum


class EntityType(str, Enum):
    CHARACTER = "character"
    LOCATION = "location"
    PROP = "prop"


class EntityBase(BaseModel):
    """Base entity model."""
    entity_id: str = Field(..., description="Unique entity identifier, e.g., CHAR_MEI")
    display_name: str = Field(..., description="Human-readable name")
    entity_type: EntityType
    

class CharacterAttributes(BaseModel):
    """Canonical character attributes extracted from reference sheet."""
    hair_color: Optional[str] = None
    hair_style: Optional[str] = None
    eye_color: Optional[str] = None
    skin_tone: Optional[str] = None
    costume_description: Optional[str] = None
    accessories: list[str] = Field(default_factory=list)
    distinguishing_features: list[str] = Field(default_factory=list)
    age_appearance: Optional[str] = None
    build: Optional[str] = None


class LocationAttributes(BaseModel):
    """Canonical location attributes extracted from reference sheet."""
    lighting: Optional[str] = None
    color_palette: list[str] = Field(default_factory=list)
    key_elements: list[str] = Field(default_factory=list)
    atmosphere: Optional[str] = None
    time_of_day: Optional[str] = None


class PropAttributes(BaseModel):
    """Canonical prop attributes extracted from reference sheet."""
    material: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    distinctive_features: list[str] = Field(default_factory=list)


class ReferenceSheet(BaseModel):
    """Reference sheet with canonical attributes."""
    id: Optional[str] = None
    production_id: Optional[str] = None  # Project ID
    entity_id: str
    entity_type: str  # 'character', 'location', 'prop', or 'unknown'
    display_name: Optional[str] = None
    file_path: str
    file_url: Optional[str] = None
    original_filename: Optional[str] = None
    attributes: Optional[CharacterAttributes | LocationAttributes | PropAttributes | dict] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    

class Project(BaseModel):
    """A project containing frames to analyze."""
    id: Optional[str] = None
    name: str
    description: Optional[str] = None
    folder_path: Optional[str] = None  # Virtual path in storage (auto-generated)
    script_content: Optional[str] = None  # Script content stored in database
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    frame_count: int = 0
    reference_count: int = 0
    status: str = 'active'  # active, analyzing, completed, archived


# Backwards compatibility alias
Production = Project


class Frame(BaseModel):
    """A single frame from the production."""
    id: Optional[str] = None
    production_id: str
    scene_number: int
    frame_number: int  # Global frame number (scene * 1000 + frame_in_scene)
    frame_in_scene: int = 0  # Frame number within scene
    suffix: Optional[str] = None  # Optional suffix (e.g., cA, cB)
    file_path: str
    file_url: Optional[str] = None
    original_filename: Optional[str] = None
    status: Literal["pending", "analyzing", "needs_edit", "editing", "verified", "approved"] = "pending"
    entities_detected: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Scene(BaseModel):
    """Scene extracted from script."""
    scene_number: int
    title: str
    location_id: Optional[str] = None
    setting: Optional[str] = None
    description: Optional[str] = None
    characters: list[str] = Field(default_factory=list)
    props: list[str] = Field(default_factory=list)
    production_id: Optional[str] = None


class Character(BaseModel):
    """Character entity extracted from script."""
    entity_id: str
    display_name: str
    scenes: list[int] = Field(default_factory=list)
    attributes: Optional[CharacterAttributes] = None


class Prop(BaseModel):
    """Prop entity extracted from script."""
    entity_id: str
    display_name: str
    scenes: list[int] = Field(default_factory=list)
    attributes: Optional[PropAttributes] = None


class ContinuityNote(BaseModel):
    """Continuity note from script."""
    entity_id: str
    attribute: str
    value: str
    scene_number: Optional[int] = None


class ScriptParseResult(BaseModel):
    """Result of parsing a script."""
    scenes: list[Scene] = Field(default_factory=list)
    characters: list[Character] = Field(default_factory=list)
    props: list[Prop] = Field(default_factory=list)
    continuity_notes: list[ContinuityNote] = Field(default_factory=list)


class FrameMetadata(BaseModel):
    """Metadata extracted from frame filename."""
    scene_number: int
    frame_in_scene: int
    suffix: Optional[str] = None

