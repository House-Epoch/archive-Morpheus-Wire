"""
Creative Lenses - Three lenses for generating varied options.

Every outline spin produces 3 options:
A. Expected Path - Competent, satisfying, meets expectations
B. Character Lens - Emotional truth over plot mechanics
C. Unexpected Angle - Subvert one expectation meaningfully
"""

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class CreativeLens:
    """A creative lens for generating varied options."""

    code: str               # A, B, or C
    name: str               # Human-readable name
    temperature: float      # LLM temperature setting
    focus: str              # Primary focus area
    instruction: str        # Guidance for the LLM
    description: str        # Full description

    # Optional modifiers
    valence_bias: float = 0.0     # Emotional valence bias
    risk_tolerance: float = 0.5   # How much narrative risk to take

    def to_prompt_instruction(self) -> str:
        """Get instruction for LLM prompt."""
        return f"""CREATIVE LENS: {self.name}
Focus: {self.focus}
Approach: {self.instruction}"""


# ═══════════════════════════════════════════════════════════════════
# CREATIVE LENS DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

CREATIVE_LENSES: Dict[str, CreativeLens] = {
    "A": CreativeLens(
        code="A",
        name="Expected Path",
        temperature=0.4,
        focus="structure",
        instruction="Deliver the competent, satisfying version that meets genre expectations",
        description=(
            "The Expected Path lens prioritizes structural integrity and genre "
            "satisfaction. It delivers what readers would hope for while executing "
            "competently. This is the 'safe' option that respects conventions."
        ),
        valence_bias=0.0,
        risk_tolerance=0.3,
    ),

    "B": CreativeLens(
        code="B",
        name="Character Lens",
        temperature=0.6,
        focus="character",
        instruction="Prioritize emotional truth and character depth over plot mechanics",
        description=(
            "The Character Lens sacrifices plot efficiency for character authenticity. "
            "It allows characters to make decisions that are true to themselves even if "
            "they complicate the plot. Emotional resonance takes priority."
        ),
        valence_bias=0.1,  # Slightly more emotionally rich
        risk_tolerance=0.5,
    ),

    "C": CreativeLens(
        code="C",
        name="Unexpected Angle",
        temperature=0.8,
        focus="surprise",
        instruction="Subvert ONE expectation meaningfully while remaining narratively earned",
        description=(
            "The Unexpected Angle lens finds the 'surprising but inevitable' option. "
            "It deliberately subverts one genre/story expectation while ensuring the "
            "subversion feels earned and adds depth rather than being random."
        ),
        valence_bias=-0.1,  # Slightly more willing to go dark
        risk_tolerance=0.8,
    ),
}


def get_lens(code: str) -> Optional[CreativeLens]:
    """Get creative lens by code (A, B, or C)."""
    return CREATIVE_LENSES.get(code.upper())


def get_all_lenses() -> List[CreativeLens]:
    """Get all creative lenses."""
    return list(CREATIVE_LENSES.values())


def get_lens_for_context(
    genre: str,
    story_position: float,
    is_climax: bool = False,
) -> CreativeLens:
    """Get recommended lens based on context."""
    # During climax, often want the Expected Path for satisfaction
    if is_climax:
        return CREATIVE_LENSES["A"]

    # Early in story, Character Lens helps establish connection
    if story_position < 0.3:
        return CREATIVE_LENSES["B"]

    # Middle of story, Unexpected Angle keeps things interesting
    if 0.3 <= story_position < 0.7:
        return CREATIVE_LENSES["C"]

    # Approaching climax, return to Expected Path
    return CREATIVE_LENSES["A"]


def adjust_lens_for_genre(lens: CreativeLens, genre: str) -> CreativeLens:
    """Adjust lens parameters for specific genre."""
    import copy

    adjusted = copy.copy(lens)

    # Genre-specific adjustments
    genre_lower = genre.lower()

    if "thriller" in genre_lower or "horror" in genre_lower:
        # Higher tension, more risk
        adjusted.risk_tolerance = min(1.0, adjusted.risk_tolerance + 0.1)
        adjusted.valence_bias -= 0.1

    elif "romance" in genre_lower or "comedy" in genre_lower:
        # More character focus, positive bias
        adjusted.valence_bias += 0.1

    elif "literary" in genre_lower or "drama" in genre_lower:
        # Higher temperature for more nuanced output
        adjusted.temperature = min(1.0, adjusted.temperature + 0.05)

    return adjusted
