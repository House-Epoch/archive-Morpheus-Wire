"""
Morpheus Narrative Line System.

Components:
- EmotionalLibrary: 500-point valence-arousal grid
- ArcTemplates: Character arc progression patterns
- EntityNarrative: Per-entity trajectory tracking
- RelationshipLine: Relationship state over time
- GenreTemplates: Genre-specific emotional curves
"""

from .emotional_library import (
    EmotionalLibrary,
    EmotionalPoint,
    calculate_narrative_color,
    get_emotional_point,
)
from .arc_templates import (
    ArcTemplate,
    ARC_TEMPLATES,
    get_arc_template,
)
from .entity_narrative import (
    EntityNarrativeLine,
    NarrativePoint,
)
from .genre_templates import (
    GenreTemplate,
    GENRE_TEMPLATES,
    get_genre_template,
)

__all__ = [
    # Emotional Library
    "EmotionalLibrary",
    "EmotionalPoint",
    "calculate_narrative_color",
    "get_emotional_point",
    # Arc Templates
    "ArcTemplate",
    "ARC_TEMPLATES",
    "get_arc_template",
    # Entity Narrative
    "EntityNarrativeLine",
    "NarrativePoint",
    # Genre Templates
    "GenreTemplate",
    "GENRE_TEMPLATES",
    "get_genre_template",
]
