"""
MorpheusWire — Continuity Validator
===================================

Deterministic graph integrity checks. No LLM calls.
Runs after Haiku enrichment to audit the complete NarrativeGraph.

Returns a list of issue dicts:
    {severity, frame_id, check_name, message}

Severity:
    ERROR — blocks pipeline
    WARN  — logged, pipeline continues

Checks:
    a. Spatial consistency across cuts (SPATIAL_JUMP)
    b. Cast state delta continuity (CLOTHING_STATE_JUMP, INJURY_UNEXPLAINED,
       PROP_PICKUP_MISSING, STATE_TAG_UNMOTIVATED)
    c. Dialogue coverage (DIALOGUE_FRAME_UNCOVERED, DIALOGUE_ORPHAN_VISUAL_FRAME,
       MISSING_SPOKEN_BY_EDGE, MISSING_DIALOGUE_SPANS_EDGE)
    d. Edge completeness (MISSING_BELONGS_TO_SCENE, MISSING_FOLLOWS_EDGE,
       MISSING_AT_LOCATION, MISSING_APPEARS_IN)
    e. Graph data completeness (INCOMPLETE_FRAME_DATA, INCOMPLETE_CAST_STATE)
    f. Staging plan compliance (STAGING_VIOLATION)

CLI:
    python3 pipeline/graph/validators/continuity.py --project-dir ./projects/test [--strict] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

# ─── Import resolution (package vs. direct execution) ─────────────────────────

if not __package__:
    # Direct CLI execution from the nested pipeline package.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from pipeline.graph.api import get_frame_cast_records
from pipeline.graph.frame_dialogue import dialogue_records_by_id, frame_dialogue_records, iter_frame_dialogue_records
from pipeline.graph.reference_collector import pose_state_from_cast_state
from pipeline.graph.schema import (
    NarrativeGraph,
    FrameCastVisible,
    CastFrameRole,
    EdgeType,
    BeatNode,
    FrameNode,
    GraphEdge,
    canonical_edge_id,
    Provenance,
)


# ─── Issue builder ─────────────────────────────────────────────────────────────

def _issue(severity: str, frame_id: str, check_name: str, message: str, **structured) -> dict:
    """Build an issue dict.

    ``structured`` carries machine-readable fields (cast_id, dialogue_id,
    frame_ids, ...) so `_apply_fixes` reads ids directly instead of
    regex-extracting them back out of the human-readable message (audit G16).
    """
    issue = {
        "severity": severity,
        "frame_id": frame_id,
        "check_name": check_name,
        "message": message,
    }
    for key, value in structured.items():
        if value not in (None, ""):
            issue[key] = value
    return issue


# ─── Edge index ────────────────────────────────────────────────────────────────

def _build_edge_index(graph: NarrativeGraph) -> dict[str, set[str]]:
    """Build bidirectional edge index for O(1) lookups.

    Forward key:  "{source_id}::{edge_type}" → set[target_id]
    Reverse key:  "{edge_type}::{target_id}" → set[source_id]
    """
    idx: dict[str, set[str]] = {}
    for edge in graph.edges:
        et = edge.edge_type.value if hasattr(edge.edge_type, "value") else str(edge.edge_type)
        fwd = f"{edge.source_id}::{et}"
        rev = f"{et}::{edge.target_id}"
        idx.setdefault(fwd, set()).add(edge.target_id)
        idx.setdefault(rev, set()).add(edge.source_id)
    return idx


def _fwd(idx: dict, source_id: str, edge_type: EdgeType) -> set[str]:
    """Forward lookup: which targets does source_id point to via edge_type?"""
    return idx.get(f"{source_id}::{edge_type.value}", set())


def _rev(idx: dict, edge_type: EdgeType, target_id: str) -> set[str]:
    """Reverse lookup: which sources point to target_id via edge_type?"""
    return idx.get(f"{edge_type.value}::{target_id}", set())


# ─── Graph traversal helpers ──────────────────────────────────────────────────

def _ordered_frames(graph: NarrativeGraph) -> list[FrameNode]:
    """Return FrameNodes in global sequence order."""
    if graph.frame_order:
        return [graph.frames[fid] for fid in graph.frame_order if fid in graph.frames]
    return sorted(graph.frames.values(), key=lambda f: f.sequence_index)


def _beat_frames_ordered(graph: NarrativeGraph, beat_id: str) -> list[FrameNode]:
    """Return FrameNodes for a beat in sequence order."""
    beat = graph.beats.get(beat_id)
    if not beat:
        return []
    if graph.frame_order:
        beat_frame_ids = set(beat.frame_ids)
        return [graph.frames[fid] for fid in graph.frame_order
                if fid in beat_frame_ids and fid in graph.frames]
    return [graph.frames[fid] for fid in beat.frame_ids if fid in graph.frames]


def _get_cast_state(
    graph: NarrativeGraph, cast_id: str, frame_id: str
) -> Optional[FrameCastVisible]:
    """Retrieve a frame-owned cast record for cast_id at frame_id."""
    return next(
        (record for record in get_frame_cast_records(graph, frame_id) if record.cast_id == cast_id),
        None,
    )


def _cast_label(graph: NarrativeGraph, cast_id: str) -> str:
    node = graph.cast.get(cast_id)
    return node.name if node else cast_id


# ─── Check a: Spatial consistency ─────────────────────────────────────────────

_MOVEMENT_POSTURES = {"walking", "running"}
_MOTION_DELTA_FIELDS = {"action", "spatial_position", "screen_position", "posture", "facing_direction"}
_MOTION_ACTION_WORDS = {"cross", "walk", "run", "move", "approach", "retreat", "step",
                        "lunge", "sprint", "stride", "dart", "rush"}


def _is_motivated_move(cs: FrameCastVisible) -> bool:
    """Return True if the cast state's action or posture implies purposeful movement."""
    if cs.posture and cs.posture.value in _MOVEMENT_POSTURES:
        return True
    action = (cs.action or "").lower()
    if any(word in action for word in _MOTION_ACTION_WORDS):
        return True
    if cs.movement:
        return True
    return False


def _check_spatial_consistency(graph: NarrativeGraph) -> list[dict]:
    """a. Flag SPATIAL_JUMP when screen_position changes without motivated action."""
    issues = []
    ordered = _ordered_frames(graph)

    for i in range(len(ordered) - 1):
        fn = ordered[i]
        fn1 = ordered[i + 1]

        if fn.beat_id != fn1.beat_id:
            continue  # beat cuts are exempt

        for cs_n in get_frame_cast_records(graph, fn.frame_id):
            if cs_n.frame_role == CastFrameRole.REFERENCED:
                continue
            cast_id = cs_n.cast_id
            cs_n1 = _get_cast_state(graph, cast_id, fn1.frame_id)
            if cs_n1 is None or cs_n1.frame_role == CastFrameRole.REFERENCED:
                continue

            pos_n = cs_n.screen_position
            pos_n1 = cs_n1.screen_position
            if not pos_n or not pos_n1 or pos_n == pos_n1:
                continue

            if not _is_motivated_move(cs_n1) and not _is_motivated_move(cs_n):
                issues.append(_issue(
                    "WARN",
                    fn1.frame_id,
                    "SPATIAL_JUMP",
                    f"{_cast_label(graph, cast_id)} jumps {pos_n} → {pos_n1} "
                    f"between {fn.frame_id} → {fn1.frame_id} without intervening action",
                ))

    return issues


# ─── Check b: Cast state delta continuity ─────────────────────────────────────

_DAMAGE_STATES = {"damaged", "torn_clothing", "bloodied", "wet"}
_DAMAGE_CAUSE_WORDS = {
    "hit", "stab", "wound", "bleed", "rain", "water", "tear", "rip",
    "splash", "soak", "burn", "attack", "fall", "crash", "fight", "strike",
    "shoot", "cut", "drench", "flood", "spill",
}
_INJURY_CAUSE_WORDS = {
    "hit", "stab", "wound", "bleed", "attack", "strike",
    "fall", "crash", "fight", "shoot", "cut", "burn", "slam", "throw",
}
_STATE_TAG_TRIGGERS: dict[str, set[str]] = {
    "wet": {"rain", "water", "soak", "splash", "swim", "river", "flood", "drench", "spill"},
    "sweating": {"sweat", "exert", "run", "fight", "heat", "struggle"},
    "wounded": {"wound", "bleed", "stab", "hit", "attack", "cut", "shot", "strike"},
    "bloodied": {"blood", "wound", "bleed", "stab", "cut", "kill"},
    "dirty": {"dirt", "mud", "crawl", "fall", "ground", "grapple", "roll"},
    "torn_clothing": {"tear", "rip", "fight", "fall", "grab", "struggle"},
    "exhausted": {"exhaust", "collapse", "struggle", "tire", "drag", "barely"},
    "disguised": {"disguise", "costume", "change", "wear", "put on", "dress"},
    "formal": {"formal", "dress", "suit", "ceremony", "gala"},
    "casual": {"casual", "change", "relax", "comfortable"},
}


def _action_text(cs: FrameCastVisible, frame: Optional[FrameNode] = None) -> str:
    parts = [cs.action or ""]
    if frame:
        parts.append(frame.narrative_beat or "")
        parts.append(frame.source_text or "")
    return " ".join(parts).lower()


def _check_cast_state_delta(graph: NarrativeGraph) -> list[dict]:
    """b. Clothing state, injury, prop pickup, and active_state_tag continuity."""
    issues = []
    ordered = _ordered_frames(graph)

    for i in range(len(ordered) - 1):
        fn = ordered[i]
        fn1 = ordered[i + 1]

        for cs_n1 in get_frame_cast_records(graph, fn1.frame_id):
            if cs_n1.frame_role == CastFrameRole.REFERENCED:
                continue
            cast_id = cs_n1.cast_id
            cs_n = _get_cast_state(graph, cast_id, fn.frame_id)
            label = _cast_label(graph, cast_id)

            if cs_n is None:
                continue  # first appearance — no prior state to compare

            # b1. clothing_state: base → damaged without cause
            prev_cloth = cs_n.clothing_state
            curr_cloth = cs_n1.clothing_state
            if prev_cloth == "base" and curr_cloth in _DAMAGE_STATES:
                combined = _action_text(cs_n, fn) + " " + _action_text(cs_n1, fn1)
                if not any(w in combined for w in _DAMAGE_CAUSE_WORDS):
                    issues.append(_issue(
                        "WARN",
                        fn1.frame_id,
                        "CLOTHING_STATE_JUMP",
                        f"{label} clothing state {prev_cloth} → {curr_cloth} "
                        f"({fn.frame_id} → {fn1.frame_id}) without apparent cause",
                    ))

            # b2. injury: appears without preceding action
            prev_injury = cs_n.injury
            curr_injury = cs_n1.injury
            if curr_injury and not prev_injury:
                combined = _action_text(cs_n, fn) + " " + _action_text(cs_n1, fn1)
                if not any(w in combined for w in _INJURY_CAUSE_WORDS):
                    issues.append(_issue(
                        "WARN",
                        fn1.frame_id,
                        "INJURY_UNEXPLAINED",
                        f"{label} has new injury '{curr_injury}' in {fn1.frame_id} "
                        f"without preceding action (from {fn.frame_id})",
                    ))

            # b3. props_held: new props must have been interacted with
            prev_held = set(cs_n.props_held)
            curr_held = set(cs_n1.props_held)
            new_props = curr_held - prev_held
            prior_interactions = set(cs_n.props_interacted) | set(cs_n1.props_interacted)
            for prop_id in new_props:
                if prop_id not in prior_interactions:
                    prop_node = graph.props.get(prop_id)
                    prop_label = prop_node.name if prop_node else prop_id
                    issues.append(_issue(
                        "WARN",
                        fn1.frame_id,
                        "PROP_PICKUP_MISSING",
                        f"{label} holds '{prop_label}' in {fn1.frame_id} "
                        f"with no prior pickup/interaction (from {fn.frame_id})",
                    ))

            # b4. active_state_tag: change must align with narrative beat
            prev_tag = cs_n.active_state_tag
            curr_tag = cs_n1.active_state_tag
            if prev_tag != curr_tag:
                triggers = _STATE_TAG_TRIGGERS.get(curr_tag, set())
                if triggers:
                    combined = _action_text(cs_n, fn) + " " + _action_text(cs_n1, fn1)
                    if not any(w in combined for w in triggers):
                        issues.append(_issue(
                            "WARN",
                            fn1.frame_id,
                            "STATE_TAG_UNMOTIVATED",
                            f"{label} active_state_tag {prev_tag} → {curr_tag} "
                            f"in {fn1.frame_id} without matching narrative beat",
                        ))

    return issues


# ─── Check c: Dialogue coverage ───────────────────────────────────────────────

def _check_dialogue_coverage(graph: NarrativeGraph, idx: dict) -> list[dict]:
    """c. Every dialogue frame has a dialogue record; legacy records have edges."""
    issues = []

    # c1. is_dialogue=True frames must have at least one dialogue record referencing them
    for frame_id, frame in graph.frames.items():
        if not frame.is_dialogue:
            continue
        spans_sources = _rev(idx, EdgeType.DIALOGUE_SPANS, frame_id)
        if not spans_sources and not frame.dialogue_ids and not frame_dialogue_records(graph, frame_id):
            issues.append(_issue(
                "ERROR",
                frame_id,
                "DIALOGUE_FRAME_UNCOVERED",
                f"Frame {frame_id} is_dialogue=True but no dialogue record references it",
            ))

    # c2-c4. Per-dialogue checks. Edge checks remain legacy-only while
    # dialogue ownership migrates onto FrameNode.
    for dlg in iter_frame_dialogue_records(graph):
        dlg_id = str(dlg.get("dialogue_id") or "").strip()
        if not dlg_id:
            continue
        primary_frame = str(dlg.get("primary_visual_frame") or dlg.get("frame_id") or "").strip()
        cast_id = str(dlg.get("cast_id") or "").strip()
        anchor = primary_frame or dlg_id

        # c2. primary_visual_frame must exist
        if primary_frame not in graph.frames:
            issues.append(_issue(
                "ERROR",
                primary_frame or dlg_id,
                "DIALOGUE_ORPHAN_VISUAL_FRAME",
                f"Dialogue {dlg_id} primary_visual_frame '{primary_frame}' "
                f"not in graph.frames",
            ))

        if dlg_id not in graph.dialogue:
            continue

        # c3. Legacy SPOKEN_BY edge must exist
        spoken_targets = _fwd(idx, dlg_id, EdgeType.SPOKEN_BY)
        if not spoken_targets:
            issues.append(_issue(
                "ERROR",
                anchor,
                "MISSING_SPOKEN_BY_EDGE",
                f"Dialogue {dlg_id} has no SPOKEN_BY edge (cast_id={cast_id})",
                dialogue_id=dlg_id,
                cast_id=cast_id,
            ))

        # c4. Legacy DIALOGUE_SPANS edges must cover start_frame..end_frame range
        spans_targets = _fwd(idx, dlg_id, EdgeType.DIALOGUE_SPANS)
        start = str(dlg.get("start_frame") or dlg.get("frame_id") or "").strip()
        end = str(dlg.get("end_frame") or start).strip()
        if graph.frame_order and start in graph.frame_order and end in graph.frame_order:
            s = graph.frame_order.index(start)
            e = graph.frame_order.index(end)
            expected = set(graph.frame_order[s : e + 1])
        else:
            expected = {start, end}
        missing_spans = expected - spans_targets
        if missing_spans:
            issues.append(_issue(
                "ERROR",
                start,
                "MISSING_DIALOGUE_SPANS_EDGE",
                f"Dialogue {dlg_id} missing DIALOGUE_SPANS for: {sorted(missing_spans)}",
                dialogue_id=dlg_id,
                missing_frame_ids=sorted(missing_spans),
            ))

    return issues


# ─── Check d: Edge completeness ───────────────────────────────────────────────

def _check_edge_completeness(graph: NarrativeGraph, idx: dict) -> list[dict]:
    """d. Verify structural edges exist for every frame and visible cast."""
    issues = []

    first_frame = graph.frame_order[0] if graph.frame_order else None

    # Build set of frames that are FOLLOWS targets (have an incoming FOLLOWS)
    follows_targets: set[str] = set()
    for edge in graph.edges:
        if edge.edge_type == EdgeType.FOLLOWS:
            follows_targets.add(edge.target_id)

    for frame_id, frame in graph.frames.items():
        # BELONGS_TO_SCENE
        if not _fwd(idx, frame_id, EdgeType.BELONGS_TO_SCENE):
            issues.append(_issue(
                "ERROR",
                frame_id,
                "MISSING_BELONGS_TO_SCENE",
                f"Frame {frame_id} has no BELONGS_TO_SCENE edge",
            ))

        # FOLLOWS — every frame except the first must have an incoming FOLLOWS
        if frame_id != first_frame and frame_id not in follows_targets:
            issues.append(_issue(
                "ERROR",
                frame_id,
                "MISSING_FOLLOWS_EDGE",
                f"Frame {frame_id} has no incoming FOLLOWS edge",
            ))

        # AT_LOCATION
        if not _fwd(idx, frame_id, EdgeType.AT_LOCATION):
            issues.append(_issue(
                "ERROR",
                frame_id,
                "MISSING_AT_LOCATION",
                f"Frame {frame_id} has no AT_LOCATION edge",
            ))

        # APPEARS_IN for each physically-present cast member
        for cs in get_frame_cast_records(graph, frame_id):
            if cs.frame_role == CastFrameRole.REFERENCED:
                continue
            appears_in_frames = _fwd(idx, cs.cast_id, EdgeType.APPEARS_IN)
            if frame_id not in appears_in_frames:
                label = _cast_label(graph, cs.cast_id)
                issues.append(_issue(
                    "ERROR",
                    frame_id,
                    "MISSING_APPEARS_IN",
                    f"{label} ({cs.cast_id}) visible in {frame_id} "
                    f"but has no APPEARS_IN edge to this frame",
                    cast_id=cs.cast_id,
                ))

    return issues


# ─── Check e: Data completeness ──────────────────────────────────────────────

_REQUIRED_FRAME_FIELDS = [
    ("shot_description",        lambda f: f.shot_description),
    ("action_summary",          lambda f: f.action_summary),
    ("background_visual_description", lambda f: f.background_visual_description),
]

# Full enrichment required for cast members the camera is grammatically
# focused on (SUBJECT) or that the action is directed at (OBJECT). The
# downstream prompt assembler reads every one of these to compose the
# image; missing values produce hallucinated or contradictory frames.
_REQUIRED_CAST_STATE_FIELDS_FOCAL = [
    ("screen_position",  lambda cs: cs.screen_position),
    ("looking_at",       lambda cs: cs.looking_at),
    ("emotion",          lambda cs: cs.emotion),
    ("posture",          lambda cs: cs.posture),
    ("facing_direction", lambda cs: cs.facing_direction),
    ("eye_direction",    lambda cs: cs.eye_direction),
]

# Minimum viable fields for cast members who are visible but not focal —
# BACKGROUND (ambient presence) and PARTIAL (over-the-shoulder, hand only,
# off-screen-but-implied). Demanding the full focal set on these caused
# false-positive Phase-2C hard halts on legitimate skeletons:
#   - Swarm / abstract entities (e.g. cast_fireflies in the 2026-04-27
#     firefly skeleton: gender=neutral, age=timeless, skin=n/a) where
#     posture / facing_direction / eye_direction don't have meaningful
#     values, and Haiku enrichment correctly returns nothing.
#   - Crowd / extras whose detailed staging is intentionally left to the
#     image model rather than authored beat-by-beat.
# screen_position is still required because the prompt assembler needs at
# least a position hint to place them in the frame.
_REQUIRED_CAST_STATE_FIELDS_AMBIENT = [
    ("screen_position",  lambda cs: cs.screen_position),
]


def _required_cast_state_fields(frame_role: CastFrameRole) -> list:
    """Pick the field bundle for a cast member's frame role.

    REFERENCED is filtered out by the caller (the cast isn't physically
    present, so no staging applies). The split between focal and ambient
    matches the prompt assembler's ladder: focal cast carry the full
    composition; ambient cast just need a position so they don't fall out
    of frame.
    """
    if frame_role in (CastFrameRole.BACKGROUND, CastFrameRole.PARTIAL):
        return _REQUIRED_CAST_STATE_FIELDS_AMBIENT
    return _REQUIRED_CAST_STATE_FIELDS_FOCAL


def _check_data_completeness(graph: NarrativeGraph) -> list[dict]:
    """e. Verify all required fields are populated after Haiku enrichment."""
    issues = []

    for frame_id, frame in graph.frames.items():
        for field_name, getter in _REQUIRED_FRAME_FIELDS:
            if not getter(frame):
                issues.append(_issue(
                    "ERROR",
                    frame_id,
                    "INCOMPLETE_FRAME_DATA",
                    f"Frame {frame_id} missing required field: {field_name}",
                ))

        for cs in get_frame_cast_records(graph, frame_id):
            if cs.frame_role == CastFrameRole.REFERENCED:
                continue
            label = _cast_label(graph, cs.cast_id)
            for field_name, getter in _required_cast_state_fields(cs.frame_role):
                if not getter(cs):
                    issues.append(_issue(
                        "ERROR",
                        frame_id,
                        "INCOMPLETE_CAST_STATE",
                        f"FrameCastVisible for {label} in {frame_id} "
                        f"missing required field: {field_name}",
                    ))

    return issues


# ─── Check f: Staging plan compliance ────────────────────────────────────────

# Canonical ladder used to measure "one step" of lateral drift — same
# order as the outliner's screen_position vocabulary. Two positions that
# aren't on this ladder (or a cone of {now, heading_to}) fall back to
# strict equality.
_SCREEN_POSITION_LADDER: tuple[str, ...] = (
    "frame_left",
    "frame_left_third",
    "frame_center",
    "frame_right_third",
    "frame_right",
)

_FACING_DIRECTION_LADDER: tuple[str, ...] = (
    "away",
    "profile_left",
    "three_quarter_left",
    "toward_camera",
    "three_quarter_right",
    "profile_right",
)


def _position_ladder_distance(a: str, b: str) -> Optional[int]:
    """Return |rank(a) - rank(b)| on the screen_position ladder, or None if
    either value isn't on the ladder (custom values, etc. — strict equality
    check will handle those).
    """
    try:
        ai = _SCREEN_POSITION_LADDER.index(a)
        bi = _SCREEN_POSITION_LADDER.index(b)
    except ValueError:
        return None
    return abs(ai - bi)


def _facing_within_cone(
    face_now: Optional[str],
    face_next: Optional[str],
    actual: Optional[str],
) -> bool:
    """Return True when actual sits on the shorter circular arc between endpoints."""
    if not actual or not face_now or not face_next:
        return False
    try:
        start = _FACING_DIRECTION_LADDER.index(face_now)
        end = _FACING_DIRECTION_LADDER.index(face_next)
        actual_idx = _FACING_DIRECTION_LADDER.index(actual)
    except ValueError:
        return False

    size = len(_FACING_DIRECTION_LADDER)
    clockwise = (end - start) % size
    counter_clockwise = (start - end) % size
    if clockwise <= counter_clockwise:
        return any((start + step) % size == actual_idx for step in range(clockwise + 1))
    return any((start - step) % size == actual_idx for step in range(counter_clockwise + 1))


def _staging_cone_for_frame(
    scene: BeatNode,
    frame_position_ratio: float,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]], str, str]:
    """Return (now_beat, next_beat, now_key, next_key) for a frame.

    Operates on the already-loaded BeatNode so the validator does not need a
    separate staging-enrichment pass. Any beats absent from the authored plan
    fall through to whichever is present.
    """
    staging_plan = scene.staging_plan or {}
    present = [b for b in ("start", "mid", "end") if b in staging_plan]
    if not present:
        return None, None, "start", "start"
    if len(present) == 1:
        only = staging_plan.get(present[0])
        return only, only, present[0], present[0]
    segment = frame_position_ratio * (len(present) - 1)
    now_idx = int(segment)
    next_idx = min(now_idx + 1, len(present) - 1)
    if segment >= len(present) - 1 - 0.01:
        now_idx = next_idx = len(present) - 1
    return (
        staging_plan.get(present[now_idx]),
        staging_plan.get(present[next_idx]),
        present[now_idx],
        present[next_idx],
    )


def _staging_field(beat: dict[str, Any] | None, field: str) -> dict[str, str]:
    if not isinstance(beat, dict):
        return {}
    value = beat.get(field)
    return value if isinstance(value, dict) else {}


def _check_staging_compliance(graph: NarrativeGraph) -> list[dict]:
    """f. Flag STAGING_VIOLATION when a FrameCastVisible drifts outside the
    cone between the frame's current beat and its destination beat without
    a motivated-move exemption.

    Prior behaviour: snapped the frame to one of three beats (start/mid/end)
    via a ratio cutoff and demanded EXACT equality between cs.screen_position
    and beat.cast_positions[cast_id]. That fought with the B-author design
    where beats are guardrails and the LLM is expected to author fluid
    motion between them. A character drifting from frame_left at "start"
    toward frame_center at "mid" would WARN on every intermediate frame
    even when the motion was intended.

    New behaviour: for each frame we pull BOTH the current beat's position
    and the next beat's position for the cast. A screen_position that
    matches EITHER is trivially fine. A position strictly between the two
    on _SCREEN_POSITION_LADDER (e.g. frame_left_third when now=frame_left
    and heading_to=frame_center) is also fine — that's the authored
    interpolation we wanted. Anything outside that range without a
    motivated move fires STAGING_VIOLATION.
    """
    issues = []

    for beat_id, beat in graph.beats.items():
        if not beat.staging_plan:
            continue

        beat_frames = _beat_frames_ordered(graph, beat_id)
        total = len(beat_frames)
        if total == 0:
            continue

        for pos_idx, frame in enumerate(beat_frames):
            ratio = pos_idx / max(total - 1, 1) if total > 1 else 0.0
            now_beat, next_beat, now_key, next_key = _staging_cone_for_frame(beat, ratio)
            if now_beat is None:
                continue

            for cs in get_frame_cast_records(graph, frame.frame_id):
                if cs.frame_role == CastFrameRole.REFERENCED:
                    continue
                if _is_motivated_move(cs):
                    continue

                cast_id = cs.cast_id
                label = _cast_label(graph, cast_id)

                # screen_position: accept anywhere in the cone between
                # now_beat and next_beat. Strict equality where either
                # endpoint isn't on the ladder.
                anchor_now = _staging_field(now_beat, "cast_positions").get(cast_id)
                anchor_next = _staging_field(next_beat, "cast_positions").get(cast_id) if next_beat else anchor_now
                if cs.screen_position and (anchor_now or anchor_next):
                    candidates = {p for p in (anchor_now, anchor_next) if p}
                    if cs.screen_position not in candidates:
                        # Within-cone check via ladder rank
                        within_cone = False
                        if anchor_now and anchor_next and anchor_now != anchor_next:
                            try:
                                lo = _SCREEN_POSITION_LADDER.index(
                                    min(anchor_now, anchor_next, key=_SCREEN_POSITION_LADDER.index)
                                )
                                hi = _SCREEN_POSITION_LADDER.index(
                                    max(anchor_now, anchor_next, key=_SCREEN_POSITION_LADDER.index)
                                )
                                actual = _SCREEN_POSITION_LADDER.index(cs.screen_position)
                                within_cone = lo <= actual <= hi
                            except ValueError:
                                within_cone = False
                        if not within_cone:
                            beat_label = (
                                now_key if now_key == next_key else f"{now_key}→{next_key}"
                            )
                            expected = (
                                f"between '{anchor_now}' and '{anchor_next}'"
                                if anchor_now and anchor_next and anchor_now != anchor_next
                                else f"'{anchor_now or anchor_next}'"
                            )
                            issues.append(_issue(
                                "WARN",
                                frame.frame_id,
                                "STAGING_VIOLATION",
                                f"{label} at '{cs.screen_position}' but staging "
                                f"{beat_label} cone expects {expected} in {frame.frame_id}",
                            ))

                # looking_at: accept either endpoint.
                look_now = _staging_field(now_beat, "cast_looking_at").get(cast_id)
                look_next = _staging_field(next_beat, "cast_looking_at").get(cast_id) if next_beat else look_now
                if cs.looking_at and (look_now or look_next):
                    candidates = {v for v in (look_now, look_next) if v}
                    if cs.looking_at not in candidates:
                        beat_label = (
                            now_key if now_key == next_key else f"{now_key}→{next_key}"
                        )
                        issues.append(_issue(
                            "WARN",
                            frame.frame_id,
                            "STAGING_VIOLATION",
                            f"{label} looking_at '{cs.looking_at}' but staging "
                            f"{beat_label} cone expects one of "
                            f"{sorted(candidates)} in {frame.frame_id}",
                        ))

                # facing_direction: accept either endpoint, or a value
                # between them on the circular facing ladder.
                face_now = _staging_field(now_beat, "cast_facing").get(cast_id)
                face_next = _staging_field(next_beat, "cast_facing").get(cast_id) if next_beat else face_now
                if cs.facing_direction and (face_now or face_next):
                    candidates = {v for v in (face_now, face_next) if v}
                    if cs.facing_direction not in candidates:
                        within_cone = _facing_within_cone(
                            face_now,
                            face_next,
                            cs.facing_direction,
                        )
                        if not within_cone:
                            beat_label = (
                                now_key if now_key == next_key else f"{now_key}→{next_key}"
                            )
                            issues.append(_issue(
                                "WARN",
                                frame.frame_id,
                                "STAGING_VIOLATION",
                                f"{label} facing_direction '{cs.facing_direction}' but staging "
                                f"{beat_label} cone expects one of "
                                f"{sorted(candidates)} in {frame.frame_id}",
                            ))

                # eye_direction is a loose guardrail: eyes can move faster
                # than body blocking, so drift is WARN-only.
                eye_now = _staging_field(now_beat, "cast_eye_direction").get(cast_id)
                eye_next = _staging_field(next_beat, "cast_eye_direction").get(cast_id) if next_beat else eye_now
                if cs.eye_direction and (eye_now or eye_next):
                    candidates = {v for v in (eye_now, eye_next) if v}
                    if cs.eye_direction not in candidates:
                        beat_label = (
                            now_key if now_key == next_key else f"{now_key}→{next_key}"
                        )
                        issues.append(_issue(
                            "WARN",
                            frame.frame_id,
                            "STAGING_VIOLATION",
                            f"{label} eye_direction '{cs.eye_direction}' but staging "
                            f"{beat_label} cone expects one of "
                            f"{sorted(candidates)} in {frame.frame_id}",
                        ))

    return issues


def _pose_frame_sequence(pose: dict[str, Any] | None) -> int:
    if not pose:
        return -1
    try:
        return int(str(pose.get("frame_id") or "").split("_")[-1])
    except (TypeError, ValueError):
        return -1


def _pose_for_frame_dict(sheet: dict[str, Any], frame_id: str) -> dict[str, Any] | None:
    frame_poses = sheet.get("frame_poses") or {}
    exact = frame_poses.get(frame_id)
    if isinstance(exact, dict):
        return exact
    try:
        target_seq = int(str(frame_id).split("_")[-1])
    except (TypeError, ValueError):
        current = sheet.get("current_pose")
        return current if isinstance(current, dict) else None
    candidates: list[dict[str, Any]] = []
    for pose in frame_poses.values():
        if isinstance(pose, dict) and _pose_frame_sequence(pose) <= target_seq:
            candidates.append(pose)
    for pose in sheet.get("pose_history") or []:
        if isinstance(pose, dict) and _pose_frame_sequence(pose) <= target_seq:
            candidates.append(pose)
    current = sheet.get("current_pose")
    if isinstance(current, dict) and 0 <= _pose_frame_sequence(current) <= target_seq:
        candidates.append(current)
    if not candidates:
        return current if isinstance(current, dict) else None
    return max(candidates, key=_pose_frame_sequence)


def _check_cast_bible_alignment(
    graph: NarrativeGraph,
    cast_bible: Optional[dict[str, Any]],
) -> list[dict]:
    """g. Ensure the persisted cast bible matches the canonical graph states."""
    ordered = _ordered_frames(graph)
    if not ordered:
        return []

    if cast_bible is None:
        return [
            _issue(
                "WARN",
                ordered[0].frame_id,
                "CAST_BIBLE_MISSING",
                "No cast bible snapshot exists for the current graph state.",
            )
        ]

    issues: list[dict] = []
    for frame in ordered:
        for cast_state in get_frame_cast_records(graph, frame.frame_id):
            if cast_state.frame_role == CastFrameRole.REFERENCED:
                continue

            sheet = (cast_bible.get("characters") or {}).get(cast_state.cast_id)
            label = _cast_label(graph, cast_state.cast_id)
            if sheet is None:
                issues.append(
                    _issue(
                        "WARN",
                        frame.frame_id,
                        "CAST_BIBLE_MISSING_CHARACTER",
                        f"{label} has no cast bible sheet for {frame.frame_id}.",
                    )
                )
                continue

            locked_pose = _pose_for_frame_dict(sheet, frame.frame_id)
            if locked_pose is None:
                issues.append(
                    _issue(
                        "WARN",
                        frame.frame_id,
                        "CAST_BIBLE_MISSING_POSE",
                        f"{label} has no pose snapshot for {frame.frame_id}.",
                    )
                )
                continue

            expected_pose = pose_state_from_cast_state(
                cast_state,
                frame_id=frame.frame_id,
                sequence_index=frame.sequence_index,
                frame_text=" ".join(
                    part
                    for part in (frame.narrative_beat, frame.source_text)
                    if part
                ),
            )
            if (
                locked_pose.get("pose") != expected_pose.get("pose")
                or locked_pose.get("modifiers") != expected_pose.get("modifiers")
            ):
                issues.append(
                    _issue(
                        "WARN",
                        frame.frame_id,
                        "CAST_BIBLE_POSE_MISMATCH",
                        f"{label} pose lock drifted: cast bible has "
                        f"'{locked_pose.get('pose')}' but graph state resolves to "
                        f"'{expected_pose.get('pose')}'.",
                    )
                )

    return issues


# ─── Auto-fix helpers ─────────────────────────────────────────────────────────

def _make_edge(source_id: str, edge_type: EdgeType, target_id: str) -> GraphEdge:
    """Create a minimal auto-generated GraphEdge.

    edge_id is required downstream by NarrativeGraph's contract validator
    (schema.py), which rejects edges with a missing or mismatched id. The
    sister factory in cc_parser.py sets it via canonical_edge_id; this one
    used to forget, which meant every auto-fixed APPEARS_IN / AT_LOCATION
    / etc. edge blew up Phase 2 with
    `Graph contract validation failed: edge missing edge_id: ...`.
    """
    return GraphEdge(
        edge_id=canonical_edge_id(source_id, edge_type, target_id),
        source_id=source_id,
        target_id=target_id,
        edge_type=edge_type,
        evidence=["auto_fixed_by_validator"],
        provenance=Provenance(
            source_prose_chunk=f"(continuity_validator auto_fix {source_id} -> {target_id})",
            generated_by="continuity_validator",
        ),
    )


def _existing_edge(graph: NarrativeGraph, source_id: str, edge_type: EdgeType, target_id: str) -> bool:
    """Return True if this exact edge already exists on the graph."""
    for e in graph.edges:
        if e.source_id == source_id and e.edge_type == edge_type and e.target_id == target_id:
            return True
    return False


def _infer_beat_for_orphan(graph: NarrativeGraph, frame_id: str) -> Optional[str]:
    """Try to infer a beat id for an orphan frame from adjacent frames in frame_order."""
    if not graph.frame_order or frame_id not in graph.frame_order:
        # Fall back: look for any beat that lists this frame
        for beat_id, beat in graph.beats.items():
            if frame_id in beat.frame_ids:
                return beat_id
        return None

    idx = graph.frame_order.index(frame_id)
    # Check neighbours (prev, then next)
    for neighbour_idx in (idx - 1, idx + 1):
        if 0 <= neighbour_idx < len(graph.frame_order):
            neighbour_id = graph.frame_order[neighbour_idx]
            neighbour = graph.frames.get(neighbour_id)
            if neighbour and neighbour.beat_id:
                return neighbour.beat_id
    return None


def _apply_fixes(graph: NarrativeGraph, issues: list[dict]) -> None:
    """Mutate graph in-place to fix deterministic issues. Annotates each issue dict."""
    ordered = _ordered_frames(graph)
    frame_pos: dict[str, int] = {f.frame_id: i for i, f in enumerate(ordered)}
    first_frame_id = graph.frame_order[0] if graph.frame_order else None

    for issue in issues:
        check = issue["check_name"]
        frame_id = issue["frame_id"]

        # ── Deterministic edge fixes ───────────────────────────────────────

        if check == "MISSING_FOLLOWS_EDGE":
            if frame_id == first_frame_id:
                issue["auto_fixed"] = True  # first frame never needs FOLLOWS
                continue
            pos = frame_pos.get(frame_id)
            if pos is not None and pos > 0:
                prev_id = ordered[pos - 1].frame_id
                if not _existing_edge(graph, prev_id, EdgeType.FOLLOWS, frame_id):
                    graph.edges.append(_make_edge(prev_id, EdgeType.FOLLOWS, frame_id))
                issue["auto_fixed"] = True
            else:
                issue["needs_re_enrichment"] = True

        elif check == "MISSING_BELONGS_TO_SCENE":
            frame = graph.frames.get(frame_id)
            beat_id = (frame.beat_id if frame else None) or _infer_beat_for_orphan(graph, frame_id)
            if beat_id and beat_id in graph.beats:
                if not _existing_edge(graph, frame_id, EdgeType.BELONGS_TO_SCENE, beat_id):
                    graph.edges.append(_make_edge(frame_id, EdgeType.BELONGS_TO_SCENE, beat_id))
                if frame and not frame.beat_id:
                    frame.beat_id = beat_id
                beat = graph.beats[beat_id]
                if frame_id not in beat.frame_ids:
                    beat.frame_ids.append(frame_id)
                issue["auto_fixed"] = True
            else:
                issue["needs_re_enrichment"] = True

        elif check == "MISSING_AT_LOCATION":
            frame = graph.frames.get(frame_id)
            beat_id = frame.beat_id if frame else None
            location_id = None
            if beat_id and beat_id in graph.beats:
                location_id = graph.beats[beat_id].location_id
            if location_id and location_id in graph.locations:
                if not _existing_edge(graph, frame_id, EdgeType.AT_LOCATION, location_id):
                    graph.edges.append(_make_edge(frame_id, EdgeType.AT_LOCATION, location_id))
                issue["auto_fixed"] = True
            else:
                issue["needs_re_enrichment"] = True

        elif check == "MISSING_APPEARS_IN":
            # Structured field attached at creation (audit G16); the regex on
            # the human message is a fallback for legacy serialized issues only.
            cast_id = str(issue.get("cast_id") or "") or None
            if not cast_id:
                import re as _re
                m = _re.search(r"\((\S+)\) visible in", issue.get("message", ""))
                if m:
                    cast_id = m.group(1)
            if cast_id:
                if not _existing_edge(graph, cast_id, EdgeType.APPEARS_IN, frame_id):
                    graph.edges.append(_make_edge(cast_id, EdgeType.APPEARS_IN, frame_id))
                issue["auto_fixed"] = True
            else:
                issue["needs_re_enrichment"] = True

        elif check == "MISSING_SPOKEN_BY_EDGE":
            dlg_id = str(issue.get("dialogue_id") or "") or None
            cast_id = str(issue.get("cast_id") or "") or None
            if not (dlg_id and cast_id):
                # Legacy fallback: extract from the human-readable message.
                import re as _re
                m = _re.search(
                    r"Dialogue(?:Node)? (\S+) has no SPOKEN_BY.*cast_id=(\S+)\)",
                    issue.get("message", ""),
                )
                if m:
                    dlg_id, cast_id = m.group(1), m.group(2)
            if dlg_id and cast_id:
                dlg = dialogue_records_by_id(graph).get(dlg_id)
                if dlg:
                    if not _existing_edge(graph, dlg_id, EdgeType.SPOKEN_BY, cast_id):
                        graph.edges.append(_make_edge(dlg_id, EdgeType.SPOKEN_BY, cast_id))
                    issue["auto_fixed"] = True
                    continue
            issue["needs_re_enrichment"] = True

        elif check == "MISSING_DIALOGUE_SPANS_EDGE":
            dlg_id = str(issue.get("dialogue_id") or "") or None
            missing_fids = [
                str(fid).strip()
                for fid in (issue.get("missing_frame_ids") or [])
                if str(fid).strip()
            ]
            if not (dlg_id and missing_fids):
                # Legacy fallback: extract from the human-readable message.
                import re as _re
                msg = issue.get("message", "")
                m_dlg = _re.search(r"Dialogue(?:Node)? (\S+) missing", msg)
                m_frames = _re.search(r"missing DIALOGUE_SPANS for: \[(.+)\]", msg)
                if m_dlg and m_frames:
                    dlg_id = m_dlg.group(1)
                    raw_ids = m_frames.group(1).replace("'", "").replace('"', "")
                    missing_fids = [fid.strip() for fid in raw_ids.split(",")]
            if dlg_id and missing_fids:
                for fid in missing_fids:
                    if fid and not _existing_edge(graph, dlg_id, EdgeType.DIALOGUE_SPANS, fid):
                        graph.edges.append(_make_edge(dlg_id, EdgeType.DIALOGUE_SPANS, fid))
                issue["auto_fixed"] = True
            else:
                issue["needs_re_enrichment"] = True

        # ── Haiku re-enrichment required ──────────────────────────────────

        elif check in ("INCOMPLETE_FRAME_DATA", "INCOMPLETE_CAST_STATE"):
            msg = issue.get("message", "")
            issue["needs_re_enrichment"] = True
            # Extract what's missing for correction context
            import re as _re
            m = _re.search(r"missing required field: (.+)$", msg)
            if m:
                issue["what"] = f"missing required field: {m.group(1)}"
            else:
                issue["what"] = msg

        elif check in ("SPATIAL_JUMP", "STAGING_VIOLATION"):
            issue["needs_re_enrichment"] = True
            issue["what"] = issue.get("message", check)


# ─── Check g: Reciprocal Keyframe Model ───────────────────────────────────────

_MOTION_VERBS_IN_POSE = (
    "stands up", "stand up", "sits down", "rises", "walks", "walking",
    "runs", "running", "opens", "opening", "shuts", "closes", "turns", "reaches",
    "steps", "lunges", "grabs", "pushes", "pulls", "raises", "lowers", "throws",
    "swings", "leaps", "spins", "lifts",
)


def _check_reciprocity(graph: NarrativeGraph) -> list[dict]:
    """g. Reciprocal Keyframe Model (advisory / WARN).

    Frame = a held pose (state); the clip carries the transition that lands on
    the next frame's pose. These are deterministic, non-blocking signals — a
    Phase 6 gate can escalate them to blocking. Skipped entirely on
    pre-migration graphs that don't author the model, so legacy projects are
    not flooded with warnings.
    """
    issues: list[dict] = []
    ordered = _ordered_frames(graph)
    # Gate on genuinely-authored reciprocal fields only. transition_action is
    # backfilled from legacy action_summary by FrameNode._sync_reciprocal_action,
    # so keying on it would opt pre-migration graphs into the model and emit
    # noisy RECIPROCITY_MISSING_FRAME_STATE warnings. frame_state / anchor_role
    # have no legacy alias.
    uses_model = any(
        (getattr(f, "anchor_role", "") or getattr(f, "frame_state", ""))
        for f in ordered
    )
    if not uses_model:
        return issues

    n = len(ordered)
    for i, frame in enumerate(ordered):
        fid = frame.frame_id
        role = str(getattr(frame, "anchor_role", "") or "").strip().lower()
        frame_state = str(getattr(frame, "frame_state", "") or "").strip()
        transition = str(
            getattr(frame, "transition_action", "")
            or getattr(frame, "action_summary", "")
            or ""
        ).strip()

        if role and role not in ("rise", "resolve"):
            issues.append(_issue(
                "WARN", fid, "RECIPROCITY_INVALID_ANCHOR_ROLE",
                f"Frame {fid} anchor_role '{role}' is not 'rise' or 'resolve'.",
            ))

        if not frame_state:
            issues.append(_issue(
                "WARN", fid, "RECIPROCITY_MISSING_FRAME_STATE",
                f"Frame {fid} has no frame_state — the still has no authored held pose.",
            ))
        else:
            low = frame_state.lower()
            hit = next((v for v in _MOTION_VERBS_IN_POSE if v in low), None)
            if hit:
                issues.append(_issue(
                    "WARN", fid, "RECIPROCITY_STILL_HAS_MOTION",
                    f"Frame {fid} frame_state reads as motion ('{hit}'); the still should hold a "
                    f"pose — the motion belongs to transition_action.",
                ))

        # Every frame except the last carries a clip that must land on the next
        # pose; a missing transition means the clip has no authored motion.
        if i < n - 1 and not transition:
            issues.append(_issue(
                "WARN", fid, "RECIPROCITY_MISSING_TRANSITION",
                f"Frame {fid} has no transition_action — the clip has no authored motion to "
                f"carry toward the next frame's pose.",
            ))

    return issues


# ─── Public API ───────────────────────────────────────────────────────────────

def validate_reciprocity(graph: NarrativeGraph, *, gate: bool = False) -> list[dict]:
    """Public entry for the Reciprocal Keyframe Model checks.

    Advisory (WARN) by default — the warn-early half. With ``gate=True`` the
    structural failures (missing transition on a non-terminal frame, invalid
    anchor_role) are escalated to ERROR for the Phase 6 gate-at-video half.
    """
    issues = _check_reciprocity(graph)
    if gate:
        for issue in issues:
            if issue.get("check_name") in (
                "RECIPROCITY_MISSING_TRANSITION",
                "RECIPROCITY_INVALID_ANCHOR_ROLE",
            ):
                issue["severity"] = "ERROR"
    return issues


def validate_continuity(
    graph: NarrativeGraph,
    fix: bool = False,
    project_dir: Optional[Path] = None,
    strict_mode: bool = False,
) -> list[dict]:
    """Run all continuity checks on a fully-enriched NarrativeGraph.

    Args:
        graph:       Complete NarrativeGraph after Haiku enrichment.
        fix:         When True, attempt deterministic auto-fixes for missing
                     edges and orphan frames directly on the graph. Issues that
                     cannot be fixed deterministically are flagged with
                     needs_re_enrichment=True. The graph is saved after fixes.
        project_dir: Required when fix=True — path to the project directory
                     so the fixed graph can be persisted.
        strict_mode: When True, raise GraphValidationError if any ERROR or
                     WARN issues remain after fixes (or when fix=False if any
                     exist at all). Prevents corrupted graphs from reaching
                     expensive downstream stages.

    Returns:
        List of issue dicts: {severity, frame_id, check_name, message}
        Auto-fixed issues also carry:  auto_fixed=True
        Un-fixable issues also carry:  needs_re_enrichment=True, what=<description>
        Ordered by check category, then frame sequence order.
    """
    idx = _build_edge_index(graph)
    issues: list[dict] = []
    cast_bible = None

    # Progress markers so the UI shows "Validating spatial continuity" /
    # "Validating cast state delta" / ... instead of a static "Building the
    # narrative graph" heading during the validator sweep. Kept local so a
    # brand-new deploy missing graph.progress_markers still runs.
    try:
        from pipeline.graph.progress_markers import emit_activity, emit_substage  # type: ignore

        emit_substage(phase=2, stage="2c", label="Validating continuity")
        _emit_activity = emit_activity
    except Exception:  # noqa: BLE001
        def _emit_activity(**_: object) -> None:  # type: ignore[misc]
            pass

    if project_dir is not None:
        from pipeline.graph.store import GraphStore
        cast_bible = GraphStore(project_dir).load_latest_cast_bible(
            sequence_id=getattr(graph.project, "project_id", "") or "",
        )

    checks: list[tuple[str, object]] = [
        ("spatial_consistency", lambda: _check_spatial_consistency(graph)),
        ("cast_state_delta", lambda: _check_cast_state_delta(graph)),
        ("dialogue_coverage", lambda: _check_dialogue_coverage(graph, idx)),
        ("edge_completeness", lambda: _check_edge_completeness(graph, idx)),
        ("data_completeness", lambda: _check_data_completeness(graph)),
        ("staging_compliance", lambda: _check_staging_compliance(graph)),
        ("reciprocity", lambda: _check_reciprocity(graph)),
    ]
    if project_dir is not None:
        checks.append(
            ("cast_bible_alignment", lambda: _check_cast_bible_alignment(graph, cast_bible))
        )
    for check_name, runner in checks:
        _emit_activity(kind="check", id=check_name, action="validate")
        issues.extend(runner())  # type: ignore[misc]

    if fix:
        if issues:
            _apply_fixes(graph, issues)
        if project_dir is not None:
            from pipeline.graph.reference_collector import ReferenceImageCollector
            from pipeline.graph.store import GraphStore
            store = GraphStore(project_dir)
            store.save(graph)
            ReferenceImageCollector(graph, Path(project_dir)).sync_cast_bible(
                store=store,
                sequence_id=getattr(graph.project, "project_id", "") or "",
            )

    if strict_mode:
        from pipeline.graph.errors import GraphValidationError
        unfixable = [i for i in issues if i.get("severity") in ("ERROR", "WARN")]
        if unfixable:
            raise GraphValidationError(
                f"Graph validation failed with {len(unfixable)} unfixable issue(s)",
                issues=unfixable,
            )

    return issues


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate narrative graph continuity and data integrity.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--project-dir",
        required=True,
        metavar="DIR",
        help="Project directory containing graph/narrative_graph.json",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any WARN issues exist (default: only ERRORs cause non-zero exit)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output issues as a JSON array",
    )
    args = parser.parse_args()

    # Load graph
    from pipeline.graph.store import GraphStore

    project_dir = Path(args.project_dir)
    store = GraphStore(project_dir)
    try:
        graph = store.load()
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)

    from pipeline.graph.errors import GraphValidationError
    try:
        issues = validate_continuity(graph, strict_mode=args.strict)
    except GraphValidationError as exc:
        issues = exc.issues
    errors = [i for i in issues if i["severity"] == "ERROR"]
    warns  = [i for i in issues if i["severity"] == "WARN"]

    if args.json_output:
        print(json.dumps(issues, indent=2))
    else:
        if not issues:
            print("[OK] No continuity issues found.")
        else:
            col_w = 36
            for issue in issues:
                sev   = issue["severity"]
                fid   = issue["frame_id"]
                check = issue["check_name"]
                msg   = issue["message"]
                tag   = "ERROR" if sev == "ERROR" else " WARN"
                print(f"[{tag}] {fid:>8} | {check:<{col_w}} | {msg}")

        print(f"\nSummary: {len(errors)} error(s), {len(warns)} warning(s) -- {len(issues)} total")

    if errors:
        sys.exit(1)
    if args.strict and warns:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
