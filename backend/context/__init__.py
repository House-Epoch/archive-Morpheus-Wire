"""
Morpheus Context Engine Module.

Components:
- ContextCache: Pre-computed context for speed optimization
- CVA (Context Vector Array): Compiled context for generation
- RollingContext: Accumulating narrative context
- ConflictDetector: Continuity issue detection
"""

from .cache import ContextCache, CacheEntry
from .vector_array import ContextVectorArray, EntityContext, RelationshipContext
from .rolling_context import RollingContext, RollingContextItem
from .conflict_detector import ConflictDetector, Conflict, ConflictType

__all__ = [
    "ContextCache",
    "CacheEntry",
    "ContextVectorArray",
    "EntityContext",
    "RelationshipContext",
    "RollingContext",
    "RollingContextItem",
    "ConflictDetector",
    "Conflict",
    "ConflictType",
]
