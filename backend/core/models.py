"""Pydantic models for Morpheus Script v2."""
from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════
# STORY MODELS
# ═══════════════════════════════════════════════════════════════════

class StoryBase(BaseModel):
    title: str
    prompt: Optional[str] = None
    genre: Optional[str] = None
    length_tier: Optional[str] = None
    world_config: Optional[Dict[str, Any]] = None
    active_entities: Optional[List[str]] = None


class StoryCreate(StoryBase):
    pass


class StoryUpdate(BaseModel):
    title: Optional[str] = None
    prompt: Optional[str] = None
    genre: Optional[str] = None
    length_tier: Optional[str] = None
    status: Optional[str] = None
    world_config: Optional[Dict[str, Any]] = None
    active_entities: Optional[List[str]] = None


class Story(StoryBase):
    id: UUID
    user_id: UUID
    status: str = "draft"
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# PITCH MODELS
# ═══════════════════════════════════════════════════════════════════

class PitchBase(BaseModel):
    title: str
    prompt: str
    genre: Optional[str] = None
    source_program: Optional[str] = None
    source_color: Optional[str] = None


class PitchCreate(PitchBase):
    pass


class Pitch(PitchBase):
    id: UUID
    user_id: UUID
    created_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# ACT MODELS
# ═══════════════════════════════════════════════════════════════════

class ActBase(BaseModel):
    act_number: int
    content: Dict[str, Any]
    user_guidance: Optional[str] = None
    operator_mode: Optional[str] = None


class ActCreate(ActBase):
    story_id: UUID


class Act(ActBase):
    id: UUID
    story_id: UUID
    version: int = 1
    status: str = "pending"
    is_current: bool = True
    created_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# SCENE MODELS
# ═══════════════════════════════════════════════════════════════════

class SceneBase(BaseModel):
    scene_number: int
    location_tag: Optional[str] = None
    time_of_day: Optional[str] = None
    pov_character: Optional[str] = None
    characters: Optional[List[str]] = None
    beats: Optional[List[str]] = None
    purpose: Optional[str] = None
    target_emotional_point: Optional[str] = None
    target_stakes: Optional[float] = None


class SceneCreate(SceneBase):
    act_id: UUID


class SceneUpdate(BaseModel):
    location_tag: Optional[str] = None
    time_of_day: Optional[str] = None
    pov_character: Optional[str] = None
    characters: Optional[List[str]] = None
    beats: Optional[List[str]] = None
    purpose: Optional[str] = None
    prose: Optional[str] = None
    status: Optional[str] = None
    target_emotional_point: Optional[str] = None
    target_stakes: Optional[float] = None


class Scene(SceneBase):
    id: UUID
    act_id: UUID
    context_vectors: Optional[Dict[str, Any]] = None
    conflict_flags: Optional[List[Dict[str, Any]]] = None
    prose: Optional[str] = None
    word_count: int = 0
    status: str = "pending"
    auto_accepted: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# ENTITY PROFILE MODELS
# ═══════════════════════════════════════════════════════════════════

class EntityProfileBase(BaseModel):
    entity_id: str
    entity_type: str
    name: str
    symbol: str
    symbol_color: str
    arc_type: str
    arc_template: Dict[str, Any]


class EntityProfileCreate(EntityProfileBase):
    story_id: UUID


class EntityProfileUpdate(BaseModel):
    name: Optional[str] = None
    symbol: Optional[str] = None
    symbol_color: Optional[str] = None
    arc_type: Optional[str] = None
    arc_template: Optional[Dict[str, Any]] = None
    current_emotional_point: Optional[str] = None
    current_stakes: Optional[float] = None
    current_arc_position: Optional[float] = None


class EntityProfile(EntityProfileBase):
    id: UUID
    story_id: UUID
    current_emotional_point: Optional[str] = None
    current_stakes: float = 0.5
    current_arc_position: float = 0.0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# RELATIONSHIP LINE MODELS
# ═══════════════════════════════════════════════════════════════════

class RelationshipLineBase(BaseModel):
    entity_a_id: str
    entity_b_id: str
    relationship_symbol: str
    relationship_color: str
    relationship_type: str


class RelationshipLineCreate(RelationshipLineBase):
    story_id: UUID


class RelationshipLine(RelationshipLineBase):
    id: UUID
    story_id: UUID
    current_valence: float = 0.0
    current_intensity: float = 0.5
    current_power_balance: float = 0.0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════
# OUTLINE CARD MODELS
# ═══════════════════════════════════════════════════════════════════

class OutlineCardBase(BaseModel):
    act: int
    scene_number: int
    story_position: float
    title: str
    summary: str
    primary_color: str
    color_vector_valence: float
    color_vector_arousal: float
    stakes_level: float
    stakes_color: str


class OutlineCardCreate(OutlineCardBase):
    story_id: UUID
    scene_id: UUID


class OutlineCard(OutlineCardBase):
    id: UUID
    story_id: UUID
    scene_id: UUID
    color_gradient: List[str] = []
    entity_symbols: List[str] = []
    active_relationships: List[str] = []
    inbound_connections: List[str] = []
    outbound_connections: List[str] = []
    user_modifications: Dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
