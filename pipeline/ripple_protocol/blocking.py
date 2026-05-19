"""Blocking consensus — Movie Coordination pattern from REP paper §7.

Each cast appearance in a frame emits not just a `screen_position` decision
but also:

  - `relational_position`: anchored to other visible entities
    (`left_of:cast_X`, `behind:prop_Y`, `anchored_to:loc_kitchen_pass`)
  - `position_sensitivities`: counterfactual signals naming exactly what
    would change THIS position (and the predicted new value)
  - `confidence`: gradient magnitude

The aggregator then computes coordinate-wise consensus per (cast_id,
scene_id) across all frames in that scene:

  - screen_position consensus: mode (median analogue for categorical)
  - relational anchor consensus: most-frequent anchor entity
  - facing_direction consensus: mode
  - frame breakouts: frames whose position diverges from consensus,
    along with the position_sensitivity that justifies the break

This is the paper's two-stage approach: stage 1 = local decision +
sensitivity; stage 2 = coordinate-wise median consensus across the
"neighborhood" (scene), with explicit break-or-conform per frame.

Tie-breaking is by confidence; if still tied, alphabetical on the value
itself (deterministic). Mode is used in place of literal median because
screen_position is enum-valued; the paper's median consensus is exactly
this for categorical coordination variables.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Optional


# Acceptable screen position values — kept loose because the LLM emits
# from a slightly larger vocabulary (frame_center, frame_left, frame_left_third,
# frame_right_third, background_center, etc.). Consensus uses whatever values
# appear, just clusters by exact-string match.

_SCREEN_POSITION_ENUM_HINT = (
    "frame_left", "frame_left_third", "frame_center", "frame_right_third",
    "frame_right", "foreground_center", "background_center",
)


@dataclass
class BlockingPreference:
    """One cast appearance's preferred blocking, with relational anchors."""

    cast_id: str
    frame_id: str
    scene_id: str
    screen_position: str = ""
    facing_direction: str = ""
    # Relational anchor strings — e.g. "left_of:cast_drew",
    # "behind:prop_grill", "anchored_to:loc_kitchen_pass_window".
    relational_position: list[str] = field(default_factory=list)
    # Sensitivities specifically about THIS position field.
    position_sensitivities: list[dict] = field(default_factory=list)
    confidence: float = 0.5
    rationale: str = ""

    def to_dict(self) -> dict:
        return {
            "cast_id": self.cast_id,
            "frame_id": self.frame_id,
            "scene_id": self.scene_id,
            "screen_position": self.screen_position,
            "facing_direction": self.facing_direction,
            "relational_position": list(self.relational_position),
            "position_sensitivities": list(self.position_sensitivities),
            "confidence": float(self.confidence),
            "rationale": self.rationale,
        }


@dataclass
class BlockingConsensus:
    """Per-(cast,scene) coordinate-wise consensus across all frames in scene."""

    cast_id: str
    scene_id: str
    consensus_screen_position: str
    consensus_facing_direction: str
    consensus_relational_anchors: list[str]
    member_frame_count: int
    screen_position_frequency: dict[str, int] = field(default_factory=dict)
    facing_direction_frequency: dict[str, int] = field(default_factory=dict)
    relational_anchor_frequency: dict[str, int] = field(default_factory=dict)
    breakaway_frames: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "cast_id": self.cast_id,
            "scene_id": self.scene_id,
            "consensus_screen_position": self.consensus_screen_position,
            "consensus_facing_direction": self.consensus_facing_direction,
            "consensus_relational_anchors": list(self.consensus_relational_anchors),
            "member_frame_count": self.member_frame_count,
            "screen_position_frequency": dict(self.screen_position_frequency),
            "facing_direction_frequency": dict(self.facing_direction_frequency),
            "relational_anchor_frequency": dict(self.relational_anchor_frequency),
            "breakaway_frames": list(self.breakaway_frames),
        }


def _mode_with_confidence(values: list[tuple[str, float]]) -> tuple[str, dict[str, int]]:
    """Coordinate-wise mode of a list of (value, confidence) pairs.

    Tie-break (1) by sum of confidences within the tied set, (2) alphabetical.
    Returns (chosen_value, full_frequency_table).
    """
    if not values:
        return ("", {})
    counter: Counter = Counter()
    conf_sum: dict[str, float] = defaultdict(float)
    for v, c in values:
        if v is None or v == "":
            continue
        counter[v] += 1
        conf_sum[v] += float(c)
    if not counter:
        return ("", {})
    max_freq = max(counter.values())
    candidates = [v for v, f in counter.items() if f == max_freq]
    if len(candidates) == 1:
        return (candidates[0], dict(counter))
    # confidence tie-break
    candidates.sort(key=lambda v: (-conf_sum[v], v))
    return (candidates[0], dict(counter))


def _extract_blocking_preferences(decision: dict, scene_id_lookup: dict[str, str]) -> list[BlockingPreference]:
    """Pull BlockingPreference records out of a frame_position_rep decision.

    Tolerates the three live shapes:
      - flat: {cast_id, frame_id, screen_position, ..., blocking_preferences?}
      - nested under cast_frame_states dict
      - nested under fields
    """
    out: list[BlockingPreference] = []
    fid = decision.get("frame_id") or ""
    scene_id = scene_id_lookup.get(fid, "")

    def _build(cid: str, payload: dict) -> Optional[BlockingPreference]:
        if not cid:
            return None
        prefs = payload.get("blocking_preferences") or {}
        # Tolerate "blocking_preferences" being either a dict (single) or list
        if isinstance(prefs, list):
            prefs = prefs[0] if prefs else {}
        return BlockingPreference(
            cast_id=cid,
            frame_id=fid,
            scene_id=scene_id,
            screen_position=(prefs.get("preferred_screen_position") if prefs else None)
                or payload.get("screen_position", ""),
            facing_direction=(prefs.get("preferred_facing_direction") if prefs else None)
                or payload.get("facing_direction", ""),
            relational_position=list((prefs.get("relational_position") if prefs else None) or []),
            position_sensitivities=list((prefs.get("position_sensitivities") if prefs else None) or []),
            confidence=float((prefs.get("confidence") if prefs else None)
                             or payload.get("emotion_intensity", 0.5) or 0.5),
            rationale=(prefs.get("rationale") if prefs else "") or "",
        )

    if "cast_frame_states" in decision and isinstance(decision["cast_frame_states"], dict):
        for cid, payload in decision["cast_frame_states"].items():
            bp = _build(cid, payload or {})
            if bp is not None:
                out.append(bp)
    elif "fields" in decision and isinstance(decision["fields"], dict):
        bp = _build(decision.get("cast_id", ""), decision["fields"])
        if bp is not None:
            out.append(bp)
    elif "cast_id" in decision:
        bp = _build(decision["cast_id"], decision)
        if bp is not None:
            out.append(bp)
    return out


def compute_blocking_consensus(
    frame_position_decisions: list[dict],
    *,
    scene_id_by_frame: dict[str, str],
) -> dict[str, BlockingConsensus]:
    """Compute per-(cast_id, scene_id) blocking consensus from R2 decisions.

    Returns dict keyed `<cast_id>@<scene_id>`.
    """
    # Gather every BlockingPreference
    prefs: list[BlockingPreference] = []
    for d in frame_position_decisions:
        prefs.extend(_extract_blocking_preferences(d, scene_id_by_frame))

    # Group by (cast_id, scene_id)
    grouped: dict[tuple[str, str], list[BlockingPreference]] = defaultdict(list)
    for p in prefs:
        grouped[(p.cast_id, p.scene_id)].append(p)

    consensus: dict[str, BlockingConsensus] = {}
    for (cid, scene_id), bucket in grouped.items():
        if not cid:
            continue
        screen_vals = [(b.screen_position, b.confidence) for b in bucket]
        facing_vals = [(b.facing_direction, b.confidence) for b in bucket]
        anchor_pairs: list[tuple[str, float]] = []
        for b in bucket:
            for a in b.relational_position:
                anchor_pairs.append((a, b.confidence))

        consensus_sp, sp_freq = _mode_with_confidence(screen_vals)
        consensus_fd, fd_freq = _mode_with_confidence(facing_vals)
        _, anchor_freq = _mode_with_confidence(anchor_pairs)
        # consensus anchors = top-3 most-frequent (with confidence tiebreak)
        top_anchors = sorted(anchor_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        consensus_anchors = [k for k, _ in top_anchors]

        # Breakaway frames = those whose screen_position differs from consensus
        breakaways: list[dict] = []
        for b in bucket:
            if consensus_sp and b.screen_position and b.screen_position != consensus_sp:
                breakaways.append({
                    "frame_id": b.frame_id,
                    "actual_screen_position": b.screen_position,
                    "consensus_screen_position": consensus_sp,
                    "confidence": b.confidence,
                    "rationale": b.rationale,
                    "supporting_sensitivities": list(b.position_sensitivities),
                })

        key = f"{cid}@{scene_id}"
        consensus[key] = BlockingConsensus(
            cast_id=cid,
            scene_id=scene_id,
            consensus_screen_position=consensus_sp,
            consensus_facing_direction=consensus_fd,
            consensus_relational_anchors=consensus_anchors,
            member_frame_count=len(bucket),
            screen_position_frequency=sp_freq,
            facing_direction_frequency=fd_freq,
            relational_anchor_frequency=anchor_freq,
            breakaway_frames=breakaways,
        )
    return consensus


def render_blocking_consensus_block(consensus: dict[str, BlockingConsensus]) -> str:
    """Render the consensus dict as a system-prompt block for R4 revision."""
    if not consensus:
        return "## Blocking consensus (none — first round or no preferences yet)\n"
    lines = ["## Blocking consensus (coordinate-wise mode per cast per scene — REP §7 median)"]
    lines.append(
        "Below is the coordinate-wise mode of every blocking preference emitted "
        "for each (cast, scene) pair. In your R4 revision: ACCEPT the consensus "
        "unless your frame's beat genuinely requires a break — and if you break, "
        "you MUST emit a `blocking_break` entry citing the position_sensitivity "
        "that justifies it."
    )
    for key, bc in sorted(consensus.items()):
        lines.append(f"\n### {key}  ({bc.member_frame_count} frames)")
        lines.append(f"- **Consensus screen_position**: `{bc.consensus_screen_position or '(none)'}` (frequencies: {bc.screen_position_frequency})")
        lines.append(f"- **Consensus facing_direction**: `{bc.consensus_facing_direction or '(none)'}`")
        if bc.consensus_relational_anchors:
            lines.append(f"- **Consensus relational anchors**: {bc.consensus_relational_anchors}")
        if bc.breakaway_frames:
            lines.append(f"- **Breakaway frames** ({len(bc.breakaway_frames)}):")
            for bf in bc.breakaway_frames:
                lines.append(
                    f"  - `{bf['frame_id']}` has `{bf['actual_screen_position']}` "
                    f"(vs consensus `{bf['consensus_screen_position']}`); "
                    f"rationale: {bf['rationale'][:120] or '(none provided)'}"
                )
    return "\n".join(lines) + "\n"


__all__ = [
    "BlockingPreference",
    "BlockingConsensus",
    "compute_blocking_consensus",
    "render_blocking_consensus_block",
]
