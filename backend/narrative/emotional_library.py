"""
Emotional Library - 500-point valence-arousal grid.

Provides:
- 25 valence columns (-1.0 to +1.0)
- 20 arousal rows (0.0 to 1.0)
- 500 unique emotional coordinates
- HSL color mapping based on valence/arousal/stakes
"""

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class EmotionalPoint:
    """A single point in the emotional library."""

    point_id: str          # E_XXYY format
    valence_index: int     # 0-24
    arousal_index: int     # 0-19
    valence: float         # -1.0 to +1.0
    arousal: float         # 0.0 to 1.0
    name: str              # Human-readable name
    description: str       # Brief description
    keywords: List[str]    # Associated keywords

    @property
    def quadrant(self) -> str:
        """Get the emotional quadrant."""
        if self.valence >= 0 and self.arousal >= 0.5:
            return "Q1"  # Positive + High Arousal
        elif self.valence < 0 and self.arousal >= 0.5:
            return "Q2"  # Negative + High Arousal
        elif self.valence < 0 and self.arousal < 0.5:
            return "Q3"  # Negative + Low Arousal
        else:
            return "Q4"  # Positive + Low Arousal


def calculate_narrative_color(
    valence: float,
    arousal: float,
    stakes: float = 0.5
) -> str:
    """
    Calculate display color for a narrative point.

    Uses HSL color space:
    - Hue: Derived from valence (-1 to +1)
    - Saturation: Derived from arousal (0 to 1)
    - Lightness: Derived from stakes (0 to 1)
    """
    hue = _valence_to_hue(valence)
    saturation = int(20 + arousal * 80)
    lightness = int(30 + stakes * 40)

    return f"hsl({hue}, {saturation}%, {lightness}%)"


def _valence_to_hue(valence: float) -> int:
    """Map valence to hue value."""
    # -1.0 to -0.5: Blue (240) to Purple (280)
    if valence <= -0.5:
        return 240 + int((valence + 1.0) / 0.5 * 40)
    # -0.5 to 0.0: Purple (280) to Cyan (180)
    elif valence <= 0.0:
        return 280 - int((valence + 0.5) / 0.5 * 100)
    # 0.0 to 0.5: Cyan (180) to Yellow (60)
    elif valence <= 0.5:
        return 180 - int(valence / 0.5 * 120)
    # 0.5 to 1.0: Yellow (60) to Red (0)
    else:
        return 60 - int((valence - 0.5) / 0.5 * 60)


# ═══════════════════════════════════════════════════════════════════
# EMOTIONAL POINT DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

# Key emotional points with names and keywords
EMOTIONAL_POINTS: Dict[str, Dict] = {
    # Q1: Positive + High Arousal
    "E_2419": {"name": "Ecstatic", "keywords": ["joy", "elation", "euphoric"]},
    "E_2318": {"name": "Triumphant", "keywords": ["victory", "winning", "success"]},
    "E_2217": {"name": "Exhilarated", "keywords": ["thrill", "excitement", "rush"]},
    "E_2116": {"name": "Passionate", "keywords": ["desire", "ardor", "fervor"]},
    "E_2015": {"name": "Enthusiastic", "keywords": ["eager", "keen", "motivated"]},
    "E_1914": {"name": "Hopeful", "keywords": ["optimistic", "anticipation", "promise"]},
    "E_1813": {"name": "Inspired", "keywords": ["creative", "moved", "awakened"]},
    "E_1712": {"name": "Delighted", "keywords": ["pleased", "happy", "cheerful"]},

    # Q2: Negative + High Arousal
    "E_0419": {"name": "Terrified", "keywords": ["fear", "panic", "horror"]},
    "E_0518": {"name": "Enraged", "keywords": ["fury", "wrath", "anger"]},
    "E_0617": {"name": "Desperate", "keywords": ["frantic", "hopeless", "urgent"]},
    "E_0716": {"name": "Alarmed", "keywords": ["alert", "startled", "worried"]},
    "E_0815": {"name": "Anxious", "keywords": ["nervous", "tense", "apprehensive"]},
    "E_0914": {"name": "Frustrated", "keywords": ["irritated", "annoyed", "blocked"]},
    "E_1013": {"name": "Stressed", "keywords": ["pressure", "overwhelmed", "strained"]},
    "E_1112": {"name": "Agitated", "keywords": ["restless", "unsettled", "disturbed"]},

    # Q3: Negative + Low Arousal
    "E_0401": {"name": "Depressed", "keywords": ["despair", "hopeless", "desolate"]},
    "E_0502": {"name": "Grief-stricken", "keywords": ["mourning", "loss", "sorrow"]},
    "E_0603": {"name": "Lonely", "keywords": ["isolated", "abandoned", "forsaken"]},
    "E_0704": {"name": "Sad", "keywords": ["unhappy", "down", "melancholy"]},
    "E_0805": {"name": "Disappointed", "keywords": ["letdown", "dismayed", "unfulfilled"]},
    "E_0906": {"name": "Resigned", "keywords": ["acceptance", "defeat", "surrender"]},
    "E_1007": {"name": "Weary", "keywords": ["tired", "exhausted", "drained"]},
    "E_1108": {"name": "Numb", "keywords": ["detached", "empty", "disconnected"]},

    # Q4: Positive + Low Arousal
    "E_2401": {"name": "Peaceful", "keywords": ["serene", "tranquil", "at ease"]},
    "E_2302": {"name": "Content", "keywords": ["satisfied", "fulfilled", "complete"]},
    "E_2203": {"name": "Relaxed", "keywords": ["calm", "comfortable", "unhurried"]},
    "E_2104": {"name": "Grateful", "keywords": ["thankful", "appreciative", "blessed"]},
    "E_2005": {"name": "Relieved", "keywords": ["unburdened", "released", "free"]},
    "E_1906": {"name": "Tender", "keywords": ["gentle", "soft", "caring"]},
    "E_1807": {"name": "Nostalgic", "keywords": ["wistful", "reminiscent", "longing"]},
    "E_1708": {"name": "Contemplative", "keywords": ["thoughtful", "reflective", "pensive"]},

    # Neutral/Center
    "E_1210": {"name": "Neutral", "keywords": ["balanced", "centered", "stable"]},
    "E_1211": {"name": "Curious", "keywords": ["interested", "wondering", "inquisitive"]},
    "E_1309": {"name": "Alert", "keywords": ["attentive", "aware", "focused"]},
    "E_1110": {"name": "Uncertain", "keywords": ["ambivalent", "unsure", "questioning"]},
}


class EmotionalLibrary:
    """
    500-point emotional library based on valence-arousal model.

    Grid Structure:
    - Valence: 25 columns (-1.0 to +1.0)
    - Arousal: 20 rows (0.0 to 1.0)
    - Total: 500 unique points

    Point ID Format: E_XXYY
    - XX: Valence index (00-24)
    - YY: Arousal index (00-19)
    """

    VALENCE_COLS = 25  # -1.0 to +1.0
    AROUSAL_ROWS = 20  # 0.0 to 1.0

    def __init__(self):
        self._points: Dict[str, EmotionalPoint] = {}
        self._initialize_grid()

    def _initialize_grid(self) -> None:
        """Initialize the 500-point grid."""
        for v_idx in range(self.VALENCE_COLS):
            for a_idx in range(self.AROUSAL_ROWS):
                point_id = f"E_{v_idx:02d}{a_idx:02d}"
                valence = (v_idx / (self.VALENCE_COLS - 1)) * 2 - 1  # -1 to +1
                arousal = a_idx / (self.AROUSAL_ROWS - 1)  # 0 to 1

                # Get predefined data or generate
                point_data = EMOTIONAL_POINTS.get(point_id, {})

                self._points[point_id] = EmotionalPoint(
                    point_id=point_id,
                    valence_index=v_idx,
                    arousal_index=a_idx,
                    valence=valence,
                    arousal=arousal,
                    name=point_data.get("name", self._generate_name(valence, arousal)),
                    description=point_data.get("description", ""),
                    keywords=point_data.get("keywords", []),
                )

    def _generate_name(self, valence: float, arousal: float) -> str:
        """Generate a default name based on position."""
        v_desc = "positive" if valence > 0.3 else "negative" if valence < -0.3 else "neutral"
        a_desc = "high" if arousal > 0.6 else "low" if arousal < 0.4 else "mid"
        return f"{v_desc.title()}-{a_desc}"

    def get(self, point_id: str) -> Optional[EmotionalPoint]:
        """Get emotional point by ID."""
        return self._points.get(point_id)

    def get_by_coords(self, valence: float, arousal: float) -> EmotionalPoint:
        """Get nearest emotional point for given coordinates."""
        v_idx = round((valence + 1) / 2 * (self.VALENCE_COLS - 1))
        a_idx = round(arousal * (self.AROUSAL_ROWS - 1))

        v_idx = max(0, min(self.VALENCE_COLS - 1, v_idx))
        a_idx = max(0, min(self.AROUSAL_ROWS - 1, a_idx))

        point_id = f"E_{v_idx:02d}{a_idx:02d}"
        return self._points[point_id]

    def search(self, query: str) -> List[EmotionalPoint]:
        """Search for emotional points by keyword."""
        query_lower = query.lower()
        results = []

        for point in self._points.values():
            if query_lower in point.name.lower():
                results.append(point)
                continue

            if any(query_lower in kw.lower() for kw in point.keywords):
                results.append(point)

        return results

    def get_transition_path(
        self,
        from_point: str,
        to_point: str,
        steps: int = 3
    ) -> List[EmotionalPoint]:
        """Get a smooth transition path between two emotional points."""
        start = self.get(from_point)
        end = self.get(to_point)

        if not start or not end:
            return []

        path = [start]

        for i in range(1, steps + 1):
            t = i / (steps + 1)
            interp_v = start.valence + (end.valence - start.valence) * t
            interp_a = start.arousal + (end.arousal - start.arousal) * t
            path.append(self.get_by_coords(interp_v, interp_a))

        path.append(end)
        return path

    def get_quadrant_points(self, quadrant: str) -> List[EmotionalPoint]:
        """Get all points in a quadrant (Q1, Q2, Q3, Q4)."""
        return [p for p in self._points.values() if p.quadrant == quadrant]

    def distance(self, point_a: str, point_b: str) -> float:
        """Calculate emotional distance between two points."""
        a = self.get(point_a)
        b = self.get(point_b)

        if not a or not b:
            return float('inf')

        return math.sqrt(
            (a.valence - b.valence) ** 2 +
            (a.arousal - b.arousal) ** 2
        )

    def get_color(
        self,
        point_id: str,
        stakes: float = 0.5
    ) -> str:
        """Get display color for a point."""
        point = self.get(point_id)
        if not point:
            return "hsl(0, 0%, 50%)"

        return calculate_narrative_color(point.valence, point.arousal, stakes)


# Singleton instance
_library = EmotionalLibrary()


def get_emotional_point(point_id: str) -> Optional[EmotionalPoint]:
    """Get emotional point from library."""
    return _library.get(point_id)


def search_emotions(query: str) -> List[EmotionalPoint]:
    """Search emotional library."""
    return _library.search(query)


def get_emotion_by_coords(valence: float, arousal: float) -> EmotionalPoint:
    """Get emotion by coordinates."""
    return _library.get_by_coords(valence, arousal)
