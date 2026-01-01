"""
The Four Questions - Creative foundation for every generation.

Every generation starts by answering:
1. What does the character WANT? (visceral, immediate)
2. What's STOPPING them? (obstacle that matters most)
3. What's the WORST that could happen? (stakes)
4. What would be SURPRISING but INEVITABLE? (earned surprise)
"""

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class FourQuestions:
    """
    The four questions every generation must answer.

    These questions ensure every scene/beat has:
    - Clear desire (want)
    - Meaningful conflict (obstacle)
    - Real stakes (worst)
    - Narrative satisfaction (surprise)
    """

    want: str = ""           # What does the character WANT?
    obstacle: str = ""       # What's STOPPING them?
    stakes: str = ""         # What's the WORST that could happen?
    surprise: str = ""       # What would be SURPRISING but INEVITABLE?

    # Optional context
    character: Optional[str] = None
    scene_context: Optional[str] = None

    def is_complete(self) -> bool:
        """Check if all four questions are answered."""
        return all([self.want, self.obstacle, self.stakes, self.surprise])

    def to_prompt(self) -> str:
        """Convert to prompt section."""
        char_line = f" ({self.character})" if self.character else ""

        return f"""THE FOUR QUESTIONS{char_line}:
1. WANT: {self.want or "[To be determined]"}
2. OBSTACLE: {self.obstacle or "[To be determined]"}
3. STAKES: {self.stakes or "[To be determined]"}
4. SURPRISE: {self.surprise or "[To be determined]"}"""

    def to_dict(self) -> Dict:
        return {
            "want": self.want,
            "obstacle": self.obstacle,
            "stakes": self.stakes,
            "surprise": self.surprise,
            "character": self.character,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "FourQuestions":
        return cls(
            want=data.get("want", ""),
            obstacle=data.get("obstacle", ""),
            stakes=data.get("stakes", ""),
            surprise=data.get("surprise", ""),
            character=data.get("character"),
        )


def generate_four_questions(
    character: str,
    scene_context: str,
    arc_beat: Optional[str] = None,
) -> FourQuestions:
    """
    Generate skeleton four questions from context.

    This provides structure for LLM to fill in.
    """
    fq = FourQuestions(
        character=character,
        scene_context=scene_context,
    )

    # Set templates based on arc beat if provided
    if arc_beat:
        beat_templates = BEAT_TEMPLATES.get(arc_beat.lower(), {})
        fq.want = beat_templates.get("want", "")
        fq.obstacle = beat_templates.get("obstacle", "")

    return fq


# Templates for common arc beats
BEAT_TEMPLATES = {
    "inciting_incident": {
        "want": "To maintain their current life/status quo",
        "obstacle": "An event disrupts everything they knew",
    },
    "refusal": {
        "want": "To avoid the call to action",
        "obstacle": "The call persists and consequences mount",
    },
    "crossing_threshold": {
        "want": "To commit to the journey",
        "obstacle": "Fear of the unknown, attachment to the old",
    },
    "ordeal": {
        "want": "To survive/overcome the major challenge",
        "obstacle": "The challenge is greater than anticipated",
    },
    "climax": {
        "want": "To achieve their ultimate goal",
        "obstacle": "Everything stands against them",
    },
    "resolution": {
        "want": "To integrate their transformation",
        "obstacle": "The pull of old patterns",
    },
    "revelation": {
        "want": "To understand the truth",
        "obstacle": "The truth is hidden/protected",
    },
    "decision": {
        "want": "To make the right choice",
        "obstacle": "All options have costs",
    },
    "confrontation": {
        "want": "To face their opponent/fear",
        "obstacle": "Their opponent/fear is formidable",
    },
}
