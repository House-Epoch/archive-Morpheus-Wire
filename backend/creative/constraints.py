"""
Creative Constraints - Generative constraints for focused output.

Constraints help guide generation by limiting the solution space
in productive ways.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class CreativeConstraint:
    """A creative constraint for generation."""

    name: str
    category: str           # structural, character, dialogue, sensory, emotional
    instruction: str        # What to do
    anti_pattern: str       # What to avoid
    examples: List[str] = field(default_factory=list)

    # Application scope
    applies_to: List[str] = field(default_factory=lambda: ["all"])

    def to_prompt_line(self) -> str:
        """Convert to single-line prompt instruction."""
        return f"- {self.name}: {self.instruction}"

    def to_full_prompt(self) -> str:
        """Convert to full prompt section."""
        lines = [
            f"CONSTRAINT: {self.name}",
            f"Do: {self.instruction}",
            f"Avoid: {self.anti_pattern}",
        ]
        if self.examples:
            lines.append("Examples:")
            for ex in self.examples[:2]:
                lines.append(f"  - {ex}")
        return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
# CONSTRAINT LIBRARY
# ═══════════════════════════════════════════════════════════════════

CONSTRAINT_LIBRARY: Dict[str, CreativeConstraint] = {
    # Structural Constraints
    "enter_late": CreativeConstraint(
        name="Enter Late, Leave Early",
        category="structural",
        instruction="Start scenes in the middle of action, end before resolution",
        anti_pattern="Beginning with setup, ending with wrap-up",
        examples=[
            "Open mid-conversation, not with greetings",
            "Cut away before the obvious reaction",
        ],
        applies_to=["scene", "chapter"],
    ),

    "scene_purpose": CreativeConstraint(
        name="Scene Purpose",
        category="structural",
        instruction="Every scene must change something - relationship, knowledge, or stakes",
        anti_pattern="Scenes that only convey information or establish atmosphere",
        examples=[
            "Character learns truth that changes their plan",
            "Relationship shifts from trust to suspicion",
        ],
        applies_to=["scene"],
    ),

    # Character Constraints
    "voice_variance": CreativeConstraint(
        name="Voice Differentiation",
        category="character",
        instruction="Each character uses distinct vocabulary, rhythm, and perspective",
        anti_pattern="Characters who sound interchangeable",
        examples=[
            "Character A uses formal language, B uses slang",
            "One speaks in questions, another in declarations",
        ],
        applies_to=["dialogue", "scene"],
    ),

    "contradiction": CreativeConstraint(
        name="Character Contradiction",
        category="character",
        instruction="Characters hold contradictory desires or beliefs that create internal tension",
        anti_pattern="Characters with simple, consistent motivations",
        examples=[
            "Wants freedom but fears abandonment",
            "Believes in justice but protects a guilty loved one",
        ],
        applies_to=["character", "scene"],
    ),

    # Dialogue Constraints
    "subtext": CreativeConstraint(
        name="Subtext Over Text",
        category="dialogue",
        instruction="Characters rarely say exactly what they mean; meaning lives in implications",
        anti_pattern="On-the-nose dialogue that states feelings directly",
        examples=[
            "'Nice weather' meaning 'I'm avoiding the real topic'",
            "Offering tea meaning 'please stay'",
        ],
        applies_to=["dialogue"],
    ),

    "action_beats": CreativeConstraint(
        name="Action Beats",
        category="dialogue",
        instruction="Intersperse dialogue with physical action that reveals character",
        anti_pattern="Long exchanges of pure dialogue without grounding",
        examples=[
            "She straightened the already-straight papers (nervous)",
            "He kept his back turned while speaking (avoidance)",
        ],
        applies_to=["dialogue", "scene"],
    ),

    # Sensory Constraints
    "sensory_anchor": CreativeConstraint(
        name="Sensory Anchor",
        category="sensory",
        instruction="Ground each scene in 2-3 specific sensory details",
        anti_pattern="Abstract description without physical grounding",
        examples=[
            "The scratch of chalk, smell of old books",
            "Cold metal against palm, distant traffic hum",
        ],
        applies_to=["scene", "description"],
    ),

    "specific_over_general": CreativeConstraint(
        name="Specific Over General",
        category="sensory",
        instruction="Use concrete, specific details rather than abstract generalities",
        anti_pattern="Generic descriptions like 'beautiful' or 'impressive'",
        examples=[
            "'1987 Honda Civic with a cracked windshield' not 'old car'",
            "'Her mother's jade bracelet' not 'jewelry'",
        ],
        applies_to=["description", "scene"],
    ),

    # Emotional Constraints
    "emotional_gradient": CreativeConstraint(
        name="Emotional Gradient",
        category="emotional",
        instruction="Emotions shift gradually through observable stages",
        anti_pattern="Instant emotional transitions without buildup",
        examples=[
            "Confusion → suspicion → hurt → anger (not just: calm → angry)",
            "Hope → doubt → acceptance → peace",
        ],
        applies_to=["scene", "emotional"],
    ),

    "show_dont_tell": CreativeConstraint(
        name="Show Don't Tell Emotion",
        category="emotional",
        instruction="Reveal emotions through behavior, not labels",
        anti_pattern="Stating emotions: 'She felt sad' or 'He was angry'",
        examples=[
            "Her grip tightened on the cup (instead of 'she was tense')",
            "He couldn't meet her eyes (instead of 'he felt guilty')",
        ],
        applies_to=["scene", "emotional"],
    ),
}


def get_constraints_for_operation(
    operation: str,
    genre: Optional[str] = None,
) -> List[CreativeConstraint]:
    """Get applicable constraints for an operation type."""
    applicable = []

    for constraint in CONSTRAINT_LIBRARY.values():
        if "all" in constraint.applies_to or operation in constraint.applies_to:
            applicable.append(constraint)

    return applicable


def apply_constraints(
    constraints: List[CreativeConstraint],
    max_constraints: int = 4,
) -> str:
    """Format constraints for prompt inclusion."""
    if not constraints:
        return ""

    lines = ["CREATIVE CONSTRAINTS:"]
    for constraint in constraints[:max_constraints]:
        lines.append(constraint.to_prompt_line())

    return "\n".join(lines)


def get_constraint(name: str) -> Optional[CreativeConstraint]:
    """Get constraint by name."""
    return CONSTRAINT_LIBRARY.get(name)
