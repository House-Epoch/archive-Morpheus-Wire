"""
CineProAgent - Pydantic Models
Request/Response models and scene graph structures.
"""

from pydantic import BaseModel, Field
from typing import Optional, Literal, Union
from enum import Enum


class SessionStatus(str, Enum):
    PENDING = "pending"
    STAGING = "staging"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class GeneratorType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    DIALOGUE = "dialogue"
    SOUND = "sound"


# ============================================================================
# REQUEST MODELS
# ============================================================================

class GenerateRequest(BaseModel):
    input_type: Literal["text", "json"]
    content: Union[str, dict]
    generators: list[GeneratorType] = Field(
        default=[GeneratorType.IMAGE, GeneratorType.VIDEO,
                 GeneratorType.DIALOGUE, GeneratorType.SOUND]
    )
    project_id: Optional[str] = None


class StageRequest(BaseModel):
    content: str


class EstimateRequest(BaseModel):
    input_type: Literal["text", "json"]
    content: Union[str, dict]
    generators: list[GeneratorType]


# ============================================================================
# SCENE GRAPH MODELS
# ============================================================================

class DialogueLine(BaseModel):
    speaker: str
    line: str
    verbatim: bool = False


class CameraSetup(BaseModel):
    ref: str  # [1.1.cA]
    shot_type: str  # MS, CU, WS, etc.
    angle: str  # EL, HA, LA, etc.
    description: str
    movement: Optional[str] = None
    subjects: Optional[list[str]] = None
    props: Optional[list[str]] = None


class Frame(BaseModel):
    id: int
    cameras: list[CameraSetup]
    action: Optional[str] = None
    dialogue: Optional[list[DialogueLine]] = None
    duration: Optional[float] = None


class Scene(BaseModel):
    id: int
    title: str
    frames: list[Frame]
    environment: Optional[str] = None


class SceneGraphMetadata(BaseModel):
    title: Optional[str] = None
    genre: Optional[str] = None
    style_tag: Optional[str] = None


class SceneGraph(BaseModel):
    scenes: list[Scene]
    metadata: Optional[SceneGraphMetadata] = None


# ============================================================================
# RESPONSE MODELS
# ============================================================================

class CostItem(BaseModel):
    input_tokens: int
    output_tokens: int
    cost: float


class CostBreakdown(BaseModel):
    staging: Optional[CostItem] = None
    image: Optional[CostItem] = None
    video: Optional[CostItem] = None
    dialogue: Optional[CostItem] = None
    sound: Optional[CostItem] = None
    total: CostItem


class GeneratorOutput(BaseModel):
    json_data: dict = Field(alias="json")
    markdown: str

    model_config = {"populate_by_name": True}


class GenerateResponse(BaseModel):
    session_id: str
    status: SessionStatus
    staged: dict
    outputs: dict[str, Union[GeneratorOutput, dict]]  # dict for errors
    costs: CostBreakdown


class StageResponse(BaseModel):
    session_id: str
    staged: dict
    estimate: dict[str, float]
    costs: CostBreakdown


class SessionProgress(BaseModel):
    staging: SessionStatus
    image: Optional[SessionStatus] = None
    video: Optional[SessionStatus] = None
    dialogue: Optional[SessionStatus] = None
    sound: Optional[SessionStatus] = None

