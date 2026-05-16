"""Sensitivity dataclasses for the Ripple Protocol.

Pattern matches `pipeline.graph.coordinator.ProseSensitivity` exactly — one
`*_sensitivity: str` field per concern axis plus a confidence float. Every
sensitivity dataclass also carries a `field_path` so the aggregator can stamp
provenance atomically with the decision.

The single shared `Sensitivity` record is what each worker actually emits in
its JSON output; the per-worker dataclasses below are convenience containers
that group several sensitivities by concern axis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["info", "warn", "error"]


@dataclass
class Sensitivity:
    """One counterfactual signal emitted alongside a field write.

    `physical_basis` must cite a physics_grounding.md axis (1-8) or "world_lock"
    or "controlled_vocabulary". Sensitivities without a basis are style, not
    physics — drop them.
    """

    field_path: str
    counterfactual: str
    predicted_delta: str
    physical_basis: str
    confidence: float = 0.5

    def to_dict(self) -> dict:
        return {
            "field_path": self.field_path,
            "counterfactual": self.counterfactual,
            "predicted_delta": self.predicted_delta,
            "physical_basis": self.physical_basis,
            "confidence": float(self.confidence),
        }


@dataclass
class EntitySensitivity:
    """Entity-REP per-entity sensitivity bundle."""

    entity_id: str
    entity_kind: str  # "cast" | "location" | "prop"
    identity_grounding_sensitivity: str = ""
    wardrobe_physics_sensitivity: str = ""
    voice_anchor_sensitivity: str = ""
    cultural_envelope_sensitivity: str = ""
    cross_entity_contrast_sensitivity: str = ""
    sensitivities: list[Sensitivity] = field(default_factory=list)
    confidence: float = 0.5


@dataclass
class FramePositionSensitivity:
    """Frame-Position-REP per-frame sensitivity bundle."""

    frame_id: str
    posture_physics_sensitivity: str = ""
    gaze_geometry_sensitivity: str = ""
    blocking_continuity_sensitivity: str = ""
    encumbrance_sensitivity: str = ""
    sensitivities: list[Sensitivity] = field(default_factory=list)
    confidence: float = 0.5


@dataclass
class StateVariantSensitivity:
    """State-Variant-REP per-variant sensitivity bundle."""

    cast_id: str
    state_tag: str
    state_phase: str  # "pre" | "during" | "post"
    delta_physics_sensitivity: str = ""
    arc_position_sensitivity: str = ""
    sensitivities: list[Sensitivity] = field(default_factory=list)
    confidence: float = 0.5


@dataclass
class ShotCompositionSensitivity:
    """Shot-Composition-REP per-frame sensitivity bundle."""

    frame_id: str
    lens_choice_sensitivity: str = ""
    framing_rule_sensitivity: str = ""
    depth_staging_sensitivity: str = ""
    motion_motivation_sensitivity: str = ""
    sensitivities: list[Sensitivity] = field(default_factory=list)
    confidence: float = 0.5


@dataclass
class CastContinuitySensitivity:
    """Cast-Continuity-REP cross-frame sensitivity bundle."""

    cast_id: str
    frame_window: tuple[str, str]  # (from_frame_id, to_frame_id)
    wardrobe_continuity_sensitivity: str = ""
    prop_carry_sensitivity: str = ""
    state_decay_sensitivity: str = ""
    emotional_arc_sensitivity: str = ""
    sensitivities: list[Sensitivity] = field(default_factory=list)
    confidence: float = 0.5


@dataclass
class RationalLogicFinding:
    """Rational-Logic-REP advisory finding — does NOT write fields."""

    field_path: str
    severity: Severity
    rationale: str
    suggested_re_writer: str = ""  # e.g. "entity_rep:filler:r3"
    physical_basis: str = ""

    def to_dict(self) -> dict:
        return {
            "field_path": self.field_path,
            "severity": self.severity,
            "rationale": self.rationale,
            "suggested_re_writer": self.suggested_re_writer,
            "physical_basis": self.physical_basis,
        }


__all__ = [
    "Sensitivity",
    "EntitySensitivity",
    "FramePositionSensitivity",
    "StateVariantSensitivity",
    "ShotCompositionSensitivity",
    "CastContinuitySensitivity",
    "RationalLogicFinding",
    "Severity",
]
