"""
CineProAgent - Core Engine Package
Transforms narrative content into production-ready creative prompts.
"""

from .models import (
    SessionStatus,
    GeneratorType,
    GenerateRequest,
    StageRequest,
    EstimateRequest,
    CameraSetup,
    Frame,
    Scene,
    SceneGraph,
    CostItem,
    CostBreakdown,
    GeneratorOutput,
    GenerateResponse,
    StageResponse,
    SessionProgress
)

from .config import settings
from .engine import CineProEngine
from .staging import StagingProcessor
from .db import SupabaseClient
from .cost_tracker import CostTracker

__version__ = "1.0.0"

__all__ = [
    # Models
    "SessionStatus",
    "GeneratorType",
    "GenerateRequest",
    "StageRequest",
    "EstimateRequest",
    "CameraSetup",
    "Frame",
    "Scene",
    "SceneGraph",
    "CostItem",
    "CostBreakdown",
    "GeneratorOutput",
    "GenerateResponse",
    "StageResponse",
    "SessionProgress",
    # Config
    "settings",
    # Engine
    "CineProEngine",
    "StagingProcessor",
    "SupabaseClient",
    "CostTracker",
]

