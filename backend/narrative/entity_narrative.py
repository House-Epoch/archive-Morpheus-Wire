"""
Entity Narrative Line - Per-entity trajectory tracking.

Tracks each entity's emotional journey through the story.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class NarrativePoint:
    """A single point on an entity's narrative line."""

    scene_id: str
    story_position: float    # 0.0 to 1.0
    arc_position: float      # Position within character's arc

    # Emotional state
    emotional_point_id: str  # E_XXYY format
    valence: float           # -1.0 to +1.0
    arousal: float           # 0.0 to 1.0
    stakes: float            # 0.0 to 1.0

    # Display
    display_color: str       # HSL color

    # Verbose event
    event_summary: str
    event_type: str          # revelation, decision, confrontation, etc.
    arc_beat: str            # Which arc beat this represents

    # Causality
    caused_by: List[str] = field(default_factory=list)   # Event IDs that caused this
    causes: List[str] = field(default_factory=list)       # Event IDs this causes

    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        return {
            "scene_id": self.scene_id,
            "story_position": self.story_position,
            "arc_position": self.arc_position,
            "emotional_point_id": self.emotional_point_id,
            "valence": self.valence,
            "arousal": self.arousal,
            "stakes": self.stakes,
            "display_color": self.display_color,
            "event_summary": self.event_summary,
            "event_type": self.event_type,
            "arc_beat": self.arc_beat,
        }


@dataclass
class EntityNarrativeLine:
    """
    Complete narrative trajectory for an entity.

    Tracks emotional journey through the story with:
    - Emotional state at each scene
    - Arc beat progression
    - Causal connections between events
    """

    entity_id: str           # [CHAR_MEI]
    entity_type: str         # character, location, etc.
    name: str

    # Visual identity
    symbol: str              # ◆
    symbol_color: str        # #4A90D9

    # Arc configuration
    arc_type: str            # transformation, fall, rise, etc.

    # Trajectory points
    points: List[NarrativePoint] = field(default_factory=list)

    # Current state (latest point)
    current_emotional_point: Optional[str] = None
    current_stakes: float = 0.5
    current_arc_position: float = 0.0

    def add_point(self, point: NarrativePoint) -> None:
        """Add a narrative point."""
        self.points.append(point)
        self.points.sort(key=lambda p: p.story_position)

        # Update current state
        self.current_emotional_point = point.emotional_point_id
        self.current_stakes = point.stakes
        self.current_arc_position = point.arc_position

    def get_point_at(self, story_position: float) -> Optional[NarrativePoint]:
        """Get the narrative point nearest to a story position."""
        if not self.points:
            return None

        closest = min(
            self.points,
            key=lambda p: abs(p.story_position - story_position)
        )

        return closest if abs(closest.story_position - story_position) < 0.1 else None

    def get_points_in_range(
        self,
        start: float,
        end: float
    ) -> List[NarrativePoint]:
        """Get all points within a story position range."""
        return [
            p for p in self.points
            if start <= p.story_position <= end
        ]

    def get_emotional_trajectory(self) -> List[tuple]:
        """Get the emotional trajectory as (position, valence, arousal) tuples."""
        return [
            (p.story_position, p.valence, p.arousal)
            for p in self.points
        ]

    def get_arc_progression(self) -> List[Dict]:
        """Get arc beat progression."""
        return [
            {
                "position": p.story_position,
                "arc_position": p.arc_position,
                "beat": p.arc_beat,
                "event": p.event_summary,
            }
            for p in self.points
            if p.arc_beat
        ]

    def calculate_emotional_distance(
        self,
        from_position: float,
        to_position: float
    ) -> float:
        """Calculate emotional distance traveled between positions."""
        points_in_range = self.get_points_in_range(from_position, to_position)

        if len(points_in_range) < 2:
            return 0.0

        total_distance = 0.0
        for i in range(1, len(points_in_range)):
            prev = points_in_range[i - 1]
            curr = points_in_range[i]
            distance = (
                (curr.valence - prev.valence) ** 2 +
                (curr.arousal - prev.arousal) ** 2
            ) ** 0.5
            total_distance += distance

        return total_distance

    def predict_next_state(
        self,
        arc_template=None
    ) -> Dict[str, float]:
        """Predict the next emotional state based on arc template and trajectory."""
        if not self.points:
            return {
                "valence": 0.0,
                "arousal": 0.5,
                "stakes": 0.5,
                "position": 0.1,
            }

        last_point = self.points[-1]

        # Default: slight progression
        next_position = min(1.0, last_point.story_position + 0.05)

        if arc_template:
            # Use arc template to predict
            expected_v, expected_a = arc_template.get_expected_emotion_at(next_position)
            return {
                "valence": expected_v,
                "arousal": expected_a,
                "stakes": min(1.0, last_point.stakes + 0.05),
                "position": next_position,
            }

        # Without template, maintain trajectory
        if len(self.points) >= 2:
            prev_point = self.points[-2]
            v_delta = last_point.valence - prev_point.valence
            a_delta = last_point.arousal - prev_point.arousal

            return {
                "valence": max(-1, min(1, last_point.valence + v_delta * 0.5)),
                "arousal": max(0, min(1, last_point.arousal + a_delta * 0.5)),
                "stakes": min(1.0, last_point.stakes + 0.02),
                "position": next_position,
            }

        return {
            "valence": last_point.valence,
            "arousal": last_point.arousal,
            "stakes": last_point.stakes,
            "position": next_position,
        }

    def to_dict(self) -> Dict:
        """Export as dictionary."""
        return {
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "name": self.name,
            "symbol": self.symbol,
            "symbol_color": self.symbol_color,
            "arc_type": self.arc_type,
            "current_state": {
                "emotional_point": self.current_emotional_point,
                "stakes": self.current_stakes,
                "arc_position": self.current_arc_position,
            },
            "points": [p.to_dict() for p in self.points],
        }
