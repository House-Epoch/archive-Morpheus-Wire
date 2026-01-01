"""
Arc Templates - Character arc progression patterns.

Provides standard arc templates with key beat positions:
- Inciting incident
- Crisis point
- Climax
- Resolution
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


@dataclass
class ArcBeat:
    """A key beat in a character arc."""

    name: str
    position: float  # 0.0 to 1.0
    description: str
    emotional_shift: float  # Expected change in emotional state


@dataclass
class ArcTemplate:
    """Template for a character arc."""

    name: str
    description: str
    beats: List[ArcBeat]

    # Key positions
    inciting_position: float
    crisis_position: float
    climax_position: float
    resolution_position: float

    # Emotional trajectory
    start_valence: float = 0.0
    end_valence: float = 0.0
    peak_arousal: float = 0.8

    def get_beat_at_position(self, position: float) -> Optional[ArcBeat]:
        """Get the nearest beat to a story position."""
        closest = None
        min_distance = float('inf')

        for beat in self.beats:
            distance = abs(beat.position - position)
            if distance < min_distance:
                min_distance = distance
                closest = beat

        return closest if min_distance < 0.1 else None

    def get_expected_emotion_at(self, position: float) -> tuple:
        """Get expected valence and arousal at a story position."""
        # Simple linear interpolation with arc-specific modifications
        if position < self.inciting_position:
            # Setup phase
            valence = self.start_valence
            arousal = 0.3
        elif position < self.crisis_position:
            # Rising action
            progress = (position - self.inciting_position) / (self.crisis_position - self.inciting_position)
            valence = self.start_valence + progress * (0 - self.start_valence)  # Move toward neutral
            arousal = 0.3 + progress * 0.4
        elif position < self.climax_position:
            # Approaching climax
            progress = (position - self.crisis_position) / (self.climax_position - self.crisis_position)
            valence = progress * self.end_valence  # Move toward end state
            arousal = 0.7 + progress * (self.peak_arousal - 0.7)
        else:
            # Resolution
            progress = (position - self.climax_position) / (self.resolution_position - self.climax_position)
            progress = min(1.0, progress)
            valence = self.end_valence
            arousal = self.peak_arousal - progress * (self.peak_arousal - 0.4)

        return (valence, arousal)


# ═══════════════════════════════════════════════════════════════════
# ARC TEMPLATE DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

ARC_TEMPLATES: Dict[str, ArcTemplate] = {
    "transformation": ArcTemplate(
        name="Transformation",
        description="Character starts flawed, transforms through struggle into better version",
        inciting_position=0.10,
        crisis_position=0.60,
        climax_position=0.85,
        resolution_position=0.95,
        start_valence=-0.3,
        end_valence=0.7,
        peak_arousal=0.85,
        beats=[
            ArcBeat("Ordinary World", 0.05, "Character in flawed state", 0.0),
            ArcBeat("Inciting Incident", 0.10, "Call to change", 0.2),
            ArcBeat("Refusal", 0.15, "Initial resistance", -0.1),
            ArcBeat("Crossing Threshold", 0.25, "Commits to journey", 0.3),
            ArcBeat("Tests & Allies", 0.35, "Faces challenges", 0.1),
            ArcBeat("Ordeal Approach", 0.50, "Approaching major test", 0.2),
            ArcBeat("Ordeal", 0.60, "Crisis moment", -0.4),
            ArcBeat("Reward", 0.70, "Gains insight/power", 0.5),
            ArcBeat("The Road Back", 0.75, "Return journey begins", 0.1),
            ArcBeat("Resurrection", 0.85, "Final transformation", 0.6),
            ArcBeat("Return", 0.95, "New equilibrium", 0.2),
        ]
    ),

    "fall": ArcTemplate(
        name="Fall",
        description="Character starts high, falls through choices or fate into ruin",
        inciting_position=0.15,
        crisis_position=0.75,
        climax_position=0.90,
        resolution_position=0.98,
        start_valence=0.6,
        end_valence=-0.8,
        peak_arousal=0.9,
        beats=[
            ArcBeat("Height", 0.05, "Character at peak", 0.0),
            ArcBeat("Hubris", 0.15, "Fatal flaw revealed", -0.1),
            ArcBeat("First Mistake", 0.25, "Wrong choice made", -0.2),
            ArcBeat("Deeper In", 0.35, "Commitment to wrong path", -0.1),
            ArcBeat("Warning Signs", 0.45, "Ignored warnings", -0.2),
            ArcBeat("Point of No Return", 0.55, "Cannot turn back", -0.3),
            ArcBeat("Consequences Begin", 0.65, "Results emerge", -0.3),
            ArcBeat("Downfall", 0.75, "Everything crumbles", -0.4),
            ArcBeat("Rock Bottom", 0.85, "Lowest point", -0.2),
            ArcBeat("Final Reckoning", 0.90, "Faces truth", -0.1),
            ArcBeat("Aftermath", 0.98, "New reality", 0.1),
        ]
    ),

    "rise": ArcTemplate(
        name="Rise",
        description="Character rises from low position to triumph",
        inciting_position=0.10,
        crisis_position=0.50,
        climax_position=0.80,
        resolution_position=0.95,
        start_valence=-0.6,
        end_valence=0.8,
        peak_arousal=0.85,
        beats=[
            ArcBeat("Lowly State", 0.05, "Character at bottom", 0.0),
            ArcBeat("Opportunity", 0.10, "Chance appears", 0.3),
            ArcBeat("First Victory", 0.20, "Small win", 0.3),
            ArcBeat("Growing", 0.30, "Building strength", 0.2),
            ArcBeat("Major Challenge", 0.45, "Serious test", -0.2),
            ArcBeat("Setback", 0.50, "Knocked down", -0.4),
            ArcBeat("Recovery", 0.60, "Finds new strength", 0.4),
            ArcBeat("Final Push", 0.70, "All-in commitment", 0.3),
            ArcBeat("Triumph", 0.80, "Victory achieved", 0.5),
            ArcBeat("New Status", 0.95, "Established at top", 0.1),
        ]
    ),

    "flat": ArcTemplate(
        name="Flat/Steadfast",
        description="Character remains true to themselves, changes the world around them",
        inciting_position=0.10,
        crisis_position=0.60,
        climax_position=0.85,
        resolution_position=0.95,
        start_valence=0.3,
        end_valence=0.5,
        peak_arousal=0.75,
        beats=[
            ArcBeat("Established Belief", 0.05, "Core values shown", 0.0),
            ArcBeat("Challenge Arrives", 0.10, "Values threatened", -0.2),
            ArcBeat("First Stand", 0.20, "Defends beliefs", 0.2),
            ArcBeat("Pressure Mounts", 0.35, "World pushes back", -0.1),
            ArcBeat("Temptation", 0.45, "Offered easy path", -0.2),
            ArcBeat("Holds True", 0.55, "Refuses compromise", 0.3),
            ArcBeat("Crisis Point", 0.60, "Maximum pressure", -0.3),
            ArcBeat("Inspires Others", 0.70, "Character affects world", 0.3),
            ArcBeat("Vindication", 0.85, "Values proven right", 0.4),
            ArcBeat("World Changed", 0.95, "Impact realized", 0.2),
        ]
    ),

    "test": ArcTemplate(
        name="Test/Trial",
        description="Character is tested, returns transformed by the experience",
        inciting_position=0.10,
        crisis_position=0.50,
        climax_position=0.75,
        resolution_position=0.90,
        start_valence=0.2,
        end_valence=0.4,
        peak_arousal=0.80,
        beats=[
            ArcBeat("Before", 0.05, "Life before test", 0.0),
            ArcBeat("Called to Test", 0.10, "Challenge presented", 0.2),
            ArcBeat("Enters Trial", 0.20, "Accepts challenge", 0.1),
            ArcBeat("Early Struggles", 0.30, "Initial difficulties", -0.2),
            ArcBeat("Deepening", 0.40, "Test intensifies", -0.1),
            ArcBeat("Breaking Point", 0.50, "Nearly fails", -0.4),
            ArcBeat("Discovery", 0.60, "Finds inner resource", 0.4),
            ArcBeat("Final Trial", 0.70, "Last challenge", 0.2),
            ArcBeat("Completion", 0.75, "Test passed", 0.5),
            ArcBeat("Return Changed", 0.90, "Integration of growth", 0.2),
        ]
    ),

    "corruption": ArcTemplate(
        name="Corruption",
        description="Character starts good, becomes corrupted by power/circumstances",
        inciting_position=0.20,
        crisis_position=0.70,
        climax_position=0.90,
        resolution_position=0.95,
        start_valence=0.5,
        end_valence=-0.7,
        peak_arousal=0.85,
        beats=[
            ArcBeat("Innocence", 0.05, "Pure intentions", 0.0),
            ArcBeat("First Taste", 0.20, "Power/temptation introduced", 0.1),
            ArcBeat("Justified Use", 0.30, "Uses dark means for good ends", -0.1),
            ArcBeat("Slippery Slope", 0.40, "Easier each time", -0.2),
            ArcBeat("Rationalization", 0.50, "Explains away conscience", -0.2),
            ArcBeat("Others Notice", 0.60, "Change visible to others", -0.1),
            ArcBeat("Confrontation", 0.70, "Called out", -0.3),
            ArcBeat("Rejection", 0.75, "Abandons old values", -0.2),
            ArcBeat("Full Corruption", 0.85, "Embraces darkness", -0.2),
            ArcBeat("New Order", 0.90, "Corrupted normal", -0.1),
            ArcBeat("Aftermath", 0.95, "Lives with choice", 0.1),
        ]
    ),

    "redemption": ArcTemplate(
        name="Redemption",
        description="Character starts fallen, achieves redemption through sacrifice",
        inciting_position=0.15,
        crisis_position=0.55,
        climax_position=0.80,
        resolution_position=0.95,
        start_valence=-0.6,
        end_valence=0.6,
        peak_arousal=0.85,
        beats=[
            ArcBeat("Fallen State", 0.05, "Living with past sins", 0.0),
            ArcBeat("Reminder", 0.15, "Past catches up", -0.2),
            ArcBeat("Desire to Change", 0.25, "Glimpse of redemption", 0.3),
            ArcBeat("First Step", 0.35, "Begins amends", 0.2),
            ArcBeat("Resistance", 0.45, "Old habits pull back", -0.2),
            ArcBeat("Commitment", 0.55, "Fully commits to change", 0.3),
            ArcBeat("Testing", 0.65, "Old temptations return", -0.1),
            ArcBeat("Sacrifice", 0.75, "Gives up something precious", 0.2),
            ArcBeat("Redemption Moment", 0.80, "Proves transformation", 0.5),
            ArcBeat("Forgiveness", 0.90, "Receives/gives forgiveness", 0.3),
            ArcBeat("Peace", 0.95, "At peace with past", 0.1),
        ]
    ),
}


def get_arc_template(arc_type: str) -> Optional[ArcTemplate]:
    """Get arc template by type name."""
    return ARC_TEMPLATES.get(arc_type.lower())


def list_arc_types() -> List[str]:
    """List all available arc types."""
    return list(ARC_TEMPLATES.keys())
