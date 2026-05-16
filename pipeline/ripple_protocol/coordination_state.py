"""Typed coordination state θ for the Ripple Protocol.

Five named slots — they are the only knobs the textual-gradient aggregator
mutates between rounds. Mirrors `StoryCoordinationState` from
`pipeline.graph.coordinator` in spirit (typed dataclass with explicit fields).

`world_grounding_consensus` is emergent and may refine unconstrained dimensions
of the project's `world_lock` — but it must never contradict it. The aggregator
prompt enforces this.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CoordinationState:
    """θ — the shared state that ripples across workers between rounds."""

    # Free-text consensus paragraph derived from cross-worker sensitivities
    # touching era / culture / atmosphere / lighting. Refines world_lock; never
    # contradicts it.
    world_grounding_consensus: str = ""

    # Keyed by physics_grounding.md axis name (e.g. "light_and_shadow",
    # "fabric_mechanics", "fatigue_and_exertion"). Value is the current dominant
    # constraint from that axis as synthesized by the aggregator.
    physics_state_factors: dict[str, str] = field(default_factory=dict)

    # Cross-entity coherence pressure — observations like "cast_001 and
    # cast_002 currently share both build and clothing_style; anti-correlation
    # round needed." One short string per pressure.
    cross_entity_coherence_pressure: list[str] = field(default_factory=list)

    # Continuity pressures across frames — e.g. "frame_002 → frame_003 must
    # carry prop_signal_pager; no handoff event in dialogue."
    continuity_pressures: list[str] = field(default_factory=list)

    # Unresolved tensions: a physics inference contradicted world_lock, or two
    # workers emitted contradicting sensitivities for the same field. Cleared
    # by the rational-logic judge.
    unresolved_tensions: list[str] = field(default_factory=list)

    # Blocking consensus per (cast_id, scene_id) — Movie Coordination pattern
    # from REP paper §7. Computed coordinate-wise (mode for categorical enums
    # = median analogue) over per-frame blocking preferences emitted by
    # Frame-Position-REP in the prior round. Workers in the next round either
    # accept or emit a structured break citing a position_sensitivity.
    # Keyed `<cast_id>@<scene_id>`; value is the BlockingConsensus.to_dict().
    cast_blocking_consensus: dict[str, dict] = field(default_factory=dict)

    round_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_grounding_consensus": self.world_grounding_consensus,
            "physics_state_factors": dict(self.physics_state_factors),
            "cross_entity_coherence_pressure": list(self.cross_entity_coherence_pressure),
            "continuity_pressures": list(self.continuity_pressures),
            "unresolved_tensions": list(self.unresolved_tensions),
            "cast_blocking_consensus": dict(self.cast_blocking_consensus),
            "round_index": int(self.round_index),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CoordinationState":
        return cls(
            world_grounding_consensus=str(data.get("world_grounding_consensus", "")),
            physics_state_factors=dict(data.get("physics_state_factors", {})),
            cross_entity_coherence_pressure=list(data.get("cross_entity_coherence_pressure", [])),
            continuity_pressures=list(data.get("continuity_pressures", [])),
            unresolved_tensions=list(data.get("unresolved_tensions", [])),
            cast_blocking_consensus=dict(data.get("cast_blocking_consensus", {})),
            round_index=int(data.get("round_index", 0)),
        )

    def to_prompt_block(self) -> str:
        """Render θ as a system-prompt section for workers entering a round."""
        if self.round_index == 0:
            return "## Coordination state (round 0, no prior signals)\n"

        lines = [f"## Coordination state (after round {self.round_index})"]
        if self.world_grounding_consensus:
            lines.append("### World grounding consensus")
            lines.append(self.world_grounding_consensus)
        if self.physics_state_factors:
            lines.append("### Physics state factors")
            for axis, constraint in self.physics_state_factors.items():
                lines.append(f"- **{axis}**: {constraint}")
        if self.cross_entity_coherence_pressure:
            lines.append("### Cross-entity coherence pressures")
            for p in self.cross_entity_coherence_pressure:
                lines.append(f"- {p}")
        if self.continuity_pressures:
            lines.append("### Continuity pressures")
            for p in self.continuity_pressures:
                lines.append(f"- {p}")
        if self.unresolved_tensions:
            lines.append("### Unresolved tensions")
            for t in self.unresolved_tensions:
                lines.append(f"- {t}")
        if self.cast_blocking_consensus:
            lines.append("### Blocking consensus per (cast, scene) — REP §7 median pattern")
            lines.append(
                "Each entry is the coordinate-wise consensus across all frames "
                "of the scene where the cast appears. R4 revision should accept "
                "consensus unless the frame's beat requires a documented break."
            )
            for key, bc in sorted(self.cast_blocking_consensus.items()):
                sp = bc.get("consensus_screen_position", "(none)")
                fd = bc.get("consensus_facing_direction", "(none)")
                anchors = bc.get("consensus_relational_anchors") or []
                fcount = bc.get("member_frame_count", 0)
                breaks = bc.get("breakaway_frames") or []
                lines.append(f"- **{key}** ({fcount} frames): screen=`{sp}` facing=`{fd}` anchors={anchors}")
                if breaks:
                    for bf in breaks:
                        lines.append(
                            f"    - break at `{bf.get('frame_id','?')}`: "
                            f"actual=`{bf.get('actual_screen_position','?')}` "
                            f"(rationale: {(bf.get('rationale') or '(none)')[:80]})"
                        )
        return "\n".join(lines) + "\n"


__all__ = ["CoordinationState"]
