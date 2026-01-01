"""
Temperature Control - Dynamic temperature adjustment for LLM calls.

Adjusts temperature based on:
- Operation type
- Story position
- Quality feedback
- Genre requirements
"""

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class TemperatureProfile:
    """Temperature settings for an operation."""

    base: float
    min_temp: float
    max_temp: float

    # Adjustments
    genre_modifier: float = 0.0
    position_modifier: float = 0.0
    quality_modifier: float = 0.0
    retry_modifier: float = 0.0

    @property
    def effective(self) -> float:
        """Calculate effective temperature with all modifiers."""
        total = (
            self.base +
            self.genre_modifier +
            self.position_modifier +
            self.quality_modifier +
            self.retry_modifier
        )
        return max(self.min_temp, min(self.max_temp, total))


class TemperatureController:
    """
    Controls LLM temperature dynamically.

    Philosophy:
    - Lower temperature for structure (outlines, continuity)
    - Higher temperature for creativity (prose, dialogue)
    - Adjust based on feedback and context
    """

    # Base temperatures by operation
    BASE_TEMPERATURES = {
        "outline": 0.5,
        "scene_write": 0.76,
        "dialogue": 0.8,
        "continuity": 0.3,
        "conflict_fix": 0.5,
        "context": 0.3,
    }

    # Genre modifiers
    GENRE_MODIFIERS = {
        "literary": 0.1,
        "experimental": 0.15,
        "thriller": -0.05,
        "mystery": -0.05,
        "romance": 0.05,
        "comedy": 0.1,
        "horror": 0.0,
        "fantasy": 0.05,
        "sci-fi": 0.0,
    }

    # Limits
    MIN_TEMP = 0.1
    MAX_TEMP = 1.0

    def __init__(self):
        self._quality_history: Dict[str, float] = {}
        self._retry_counts: Dict[str, int] = {}

    def get_temperature(
        self,
        operation: str,
        genre: Optional[str] = None,
        story_position: float = 0.5,
        quality_feedback: Optional[float] = None,
        is_retry: bool = False,
    ) -> TemperatureProfile:
        """
        Get temperature profile for an operation.

        Args:
            operation: Type of operation (outline, scene_write, etc.)
            genre: Story genre
            story_position: Position in story (0-1)
            quality_feedback: Previous quality score (0-1)
            is_retry: Whether this is a retry attempt

        Returns:
            TemperatureProfile with calculated settings
        """
        # Get base temperature
        base = self.BASE_TEMPERATURES.get(operation, 0.7)

        profile = TemperatureProfile(
            base=base,
            min_temp=self.MIN_TEMP,
            max_temp=self.MAX_TEMP,
        )

        # Apply genre modifier
        if genre:
            genre_lower = genre.lower()
            for genre_key, modifier in self.GENRE_MODIFIERS.items():
                if genre_key in genre_lower:
                    profile.genre_modifier = modifier
                    break

        # Apply position modifier (higher temp for middle of story)
        if 0.3 < story_position < 0.7:
            profile.position_modifier = 0.05
        elif story_position > 0.85:
            # Lower temp for climax/resolution
            profile.position_modifier = -0.05

        # Apply quality feedback modifier
        if quality_feedback is not None:
            if quality_feedback < 0.5:
                # Low quality - try higher temp
                profile.quality_modifier = 0.1
            elif quality_feedback > 0.8:
                # High quality - can go slightly higher
                profile.quality_modifier = 0.05

        # Apply retry modifier (vary temperature on retries)
        if is_retry:
            retry_key = f"{operation}_{story_position:.2f}"
            retry_count = self._retry_counts.get(retry_key, 0) + 1
            self._retry_counts[retry_key] = retry_count

            # Alternate between higher and lower
            if retry_count % 2 == 1:
                profile.retry_modifier = 0.1
            else:
                profile.retry_modifier = -0.1

        return profile

    def record_quality(
        self,
        operation: str,
        story_position: float,
        quality_score: float,
    ) -> None:
        """Record quality feedback for future adjustments."""
        key = f"{operation}_{story_position:.1f}"
        self._quality_history[key] = quality_score

    def get_quality_trend(self, operation: str) -> Optional[str]:
        """Get quality trend for an operation type."""
        relevant = [
            score for key, score in self._quality_history.items()
            if key.startswith(operation)
        ]

        if len(relevant) < 3:
            return None

        recent = relevant[-3:]
        if all(r > 0.7 for r in recent):
            return "high"
        elif all(r < 0.5 for r in recent):
            return "low"
        elif recent[-1] > recent[0]:
            return "improving"
        elif recent[-1] < recent[0]:
            return "declining"
        else:
            return "stable"

    def reset(self) -> None:
        """Reset all tracking."""
        self._quality_history.clear()
        self._retry_counts.clear()
