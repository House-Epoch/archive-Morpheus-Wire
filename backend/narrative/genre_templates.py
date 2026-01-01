"""
Genre Templates - Genre-specific emotional curves and patterns.

Each genre has characteristic:
- Valence curve (positive/negative trajectory)
- Arousal curve (tension level)
- Stakes curve (consequence intensity)
- Climax positioning
"""

import math
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


@dataclass
class GenreTemplate:
    """Template for genre-specific emotional patterns."""

    name: str
    description: str
    signature: str  # Brief description of the genre's emotional signature

    # Curve functions (take position 0-1, return value)
    valence_curve: Callable[[float], float]
    arousal_curve: Callable[[float], float]
    stakes_curve: Callable[[float], float]

    # Key positions
    climax_position: float
    inciting_incident_position: float = 0.12
    midpoint_position: float = 0.50
    resolution_start: float = 0.90

    # Typical arc types for protagonists
    typical_arcs: List[str] = None

    def get_emotional_state(self, position: float) -> Dict[str, float]:
        """Get expected emotional state at a story position."""
        return {
            "valence": self.valence_curve(position),
            "arousal": self.arousal_curve(position),
            "stakes": self.stakes_curve(position),
        }

    def get_target_for_scene(
        self,
        scene_position: float,
        scene_purpose: str = None
    ) -> Dict[str, float]:
        """Get target emotional state for a scene."""
        base = self.get_emotional_state(scene_position)

        # Adjust based on scene purpose
        if scene_purpose:
            purpose_lower = scene_purpose.lower()

            if "climax" in purpose_lower or "confrontation" in purpose_lower:
                base["arousal"] = min(1.0, base["arousal"] + 0.2)
                base["stakes"] = min(1.0, base["stakes"] + 0.2)

            elif "quiet" in purpose_lower or "reflection" in purpose_lower:
                base["arousal"] = max(0.0, base["arousal"] - 0.2)

            elif "twist" in purpose_lower or "revelation" in purpose_lower:
                base["arousal"] = min(1.0, base["arousal"] + 0.15)

        return base


# ═══════════════════════════════════════════════════════════════════
# GENRE TEMPLATE DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

GENRE_TEMPLATES: Dict[str, GenreTemplate] = {
    "thriller": GenreTemplate(
        name="Thriller",
        description="High-stakes tension with urgent pacing",
        signature="High arousal, negative-leaning until resolution",
        valence_curve=lambda t: -0.3 + 0.2 * math.sin(t * 6) + 0.5 * t,
        arousal_curve=lambda t: 0.4 + 0.45 * t + 0.15 * math.sin(t * 8),
        stakes_curve=lambda t: 0.2 + 0.75 * t,
        climax_position=0.85,
        typical_arcs=["transformation", "test"],
    ),

    "romance": GenreTemplate(
        name="Romance",
        description="Emotional journey toward connection",
        signature="Positive trend with emotional reveal peaks",
        valence_curve=lambda t: -0.1 + 0.7 * t - 0.25 * math.sin(t * 4),
        arousal_curve=lambda t: 0.5 + 0.25 * math.sin(t * 3),
        stakes_curve=lambda t: 0.3 + 0.35 * math.sin(t * math.pi),
        climax_position=0.75,
        typical_arcs=["transformation", "rise"],
    ),

    "tragedy": GenreTemplate(
        name="Tragedy",
        description="Downward spiral toward inevitable end",
        signature="Declining valence with rising stakes",
        valence_curve=lambda t: 0.4 - 0.9 * t,
        arousal_curve=lambda t: 0.35 + 0.5 * t,
        stakes_curve=lambda t: 0.3 + 0.65 * t,
        climax_position=0.90,
        typical_arcs=["fall", "corruption"],
    ),

    "comedy": GenreTemplate(
        name="Comedy",
        description="Light-hearted with escalating absurdity",
        signature="Positive with playful tension peaks",
        valence_curve=lambda t: 0.3 + 0.4 * math.sin(t * 5) + 0.2 * t,
        arousal_curve=lambda t: 0.4 + 0.3 * math.sin(t * 7),
        stakes_curve=lambda t: 0.2 + 0.3 * math.sin(t * 4),
        climax_position=0.80,
        typical_arcs=["rise", "flat"],
    ),

    "horror": GenreTemplate(
        name="Horror",
        description="Escalating dread with terror peaks",
        signature="Negative with sharp arousal spikes",
        valence_curve=lambda t: -0.1 - 0.6 * t + 0.2 * math.sin(t * 10),
        arousal_curve=lambda t: 0.3 + 0.6 * t + 0.1 * math.sin(t * 15),
        stakes_curve=lambda t: 0.3 + 0.7 * t,
        climax_position=0.85,
        typical_arcs=["test", "fall"],
    ),

    "mystery": GenreTemplate(
        name="Mystery",
        description="Intellectual tension with revelation peaks",
        signature="Neutral valence, peaks at discoveries",
        valence_curve=lambda t: 0.1 * math.sin(t * 6),
        arousal_curve=lambda t: 0.5 + 0.3 * math.sin(t * 5) + 0.15 * t,
        stakes_curve=lambda t: 0.4 + 0.4 * t + 0.1 * math.sin(t * 4),
        climax_position=0.88,
        typical_arcs=["flat", "transformation"],
    ),

    "action": GenreTemplate(
        name="Action",
        description="Physical tension with confrontation peaks",
        signature="High arousal throughout, punctuated by setbacks",
        valence_curve=lambda t: 0.2 + 0.3 * math.sin(t * 4) + 0.3 * t,
        arousal_curve=lambda t: 0.6 + 0.3 * t + 0.1 * math.sin(t * 8),
        stakes_curve=lambda t: 0.4 + 0.5 * t,
        climax_position=0.82,
        typical_arcs=["rise", "test"],
    ),

    "drama": GenreTemplate(
        name="Drama",
        description="Character-driven emotional journey",
        signature="Varied emotional landscape, character-focused",
        valence_curve=lambda t: -0.2 + 0.6 * t - 0.3 * math.sin(t * 3),
        arousal_curve=lambda t: 0.4 + 0.25 * math.sin(t * 4),
        stakes_curve=lambda t: 0.35 + 0.4 * t,
        climax_position=0.80,
        typical_arcs=["transformation", "redemption"],
    ),

    "adventure": GenreTemplate(
        name="Adventure",
        description="Journey-based with discovery and wonder",
        signature="Positive trend with excitement peaks",
        valence_curve=lambda t: 0.2 + 0.4 * t + 0.2 * math.sin(t * 5),
        arousal_curve=lambda t: 0.5 + 0.25 * t + 0.15 * math.sin(t * 6),
        stakes_curve=lambda t: 0.3 + 0.45 * t,
        climax_position=0.78,
        typical_arcs=["rise", "transformation", "test"],
    ),

    "fantasy": GenreTemplate(
        name="Fantasy",
        description="Epic scale with transformative journey",
        signature="Building toward epic confrontation",
        valence_curve=lambda t: -0.1 + 0.5 * t - 0.2 * math.sin(t * 3),
        arousal_curve=lambda t: 0.35 + 0.5 * t + 0.1 * math.sin(t * 4),
        stakes_curve=lambda t: 0.25 + 0.7 * t,
        climax_position=0.85,
        typical_arcs=["transformation", "rise", "test"],
    ),

    "sci-fi": GenreTemplate(
        name="Science Fiction",
        description="Conceptual exploration with discovery peaks",
        signature="Intellectual excitement with revelation moments",
        valence_curve=lambda t: 0.1 + 0.3 * t + 0.15 * math.sin(t * 4),
        arousal_curve=lambda t: 0.45 + 0.35 * t + 0.1 * math.sin(t * 5),
        stakes_curve=lambda t: 0.3 + 0.55 * t,
        climax_position=0.82,
        typical_arcs=["transformation", "flat"],
    ),
}


def get_genre_template(genre: str) -> Optional[GenreTemplate]:
    """Get genre template by name."""
    # Normalize genre name
    normalized = genre.lower().replace(" ", "_").replace("-", "_")

    # Direct match
    if normalized in GENRE_TEMPLATES:
        return GENRE_TEMPLATES[normalized]

    # Partial match
    for key, template in GENRE_TEMPLATES.items():
        if key in normalized or normalized in key:
            return template

    return None


def list_genres() -> List[str]:
    """List all available genres."""
    return list(GENRE_TEMPLATES.keys())


def get_default_genre() -> GenreTemplate:
    """Get default genre template (drama)."""
    return GENRE_TEMPLATES["drama"]
