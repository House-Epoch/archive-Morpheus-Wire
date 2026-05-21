"""Wave-based ripple controller — §4.5.4 and §4.6 wave mechanics.

Implements the asymmetric ripple pattern:
  Wave 1 (forward — establish)
  Wave 2 (backward — align and direct upstream)
  Wave 3 (forward — execute directives, conditional)
  Re-verify (backward — check convergence)

Used for both beat-level and frame-level ripple.  The controller does not
call LLMs directly; it orchestrates the wave sequence and convergence
detection, delegating agent invocations to a caller-supplied callback.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from pipeline.graph.dsl.schema import BeatSensitivityPack, FrameSensitivityPack

logger = logging.getLogger(__name__)

MAX_RIPPLE_PASSES = 3


@dataclass
class DirectiveEntry:
    """One directive issued during a wave-2 pass."""
    source_id: str
    target_id: str
    agent_type: str
    directive_kind: str
    directive_text: str


@dataclass
class RippleResult:
    """Outcome of a ripple sequence."""
    converged: bool = False
    total_waves: int = 0
    directives_issued: list[DirectiveEntry] = field(default_factory=list)
    directives_satisfied: list[DirectiveEntry] = field(default_factory=list)
    directives_conflicted: list[DirectiveEntry] = field(default_factory=list)
    final_packs: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════════
# Beat-level ripple
# ═══════════════════════════════════════════════════════════════════════════════


def _extract_beat_directives(pack: BeatSensitivityPack) -> list[DirectiveEntry]:
    """Extract non-none directives from a beat sensitivity pack."""
    directives: list[DirectiveEntry] = []
    for agent_type, section in [
        ("location_tracker", pack.location_tracker),
        ("state_manager", pack.state_manager),
        ("beat_writer", pack.beat_writer),
    ]:
        kind = getattr(section, "to_prev_beat_directive_kind", "none") or "none"
        text = getattr(section, "to_prev_beat", "") or ""
        if kind != "none" and text:
            directives.append(DirectiveEntry(
                source_id=pack.beat_id,
                target_id="",  # Filled by caller based on beat order
                agent_type=agent_type,
                directive_kind=kind,
                directive_text=text,
            ))
    return directives


def run_beat_ripple(
    beat_ids: list[str],
    run_beat_micro_sequence: Callable[..., BeatSensitivityPack],
    get_prev_pack: Callable[[str], Optional[BeatSensitivityPack]],
    get_next_pack: Callable[[str], Optional[BeatSensitivityPack]],
    get_self_prior_pack: Callable[[str], Optional[BeatSensitivityPack]],
) -> RippleResult:
    """Run the beat-level wave ripple over an ordered list of beat IDs.

    Parameters
    ----------
    beat_ids : ordered beat IDs in this scene.
    run_beat_micro_sequence : callback(beat_id, wave, prev_pack, next_pack,
        self_prior_pack, directives) → BeatSensitivityPack.
    get_prev_pack / get_next_pack / get_self_prior_pack : lookup callbacks.

    Returns
    -------
    RippleResult with convergence status and final packs.
    """
    result = RippleResult()
    packs: dict[str, BeatSensitivityPack] = {}

    # Wave 1 — forward, establish
    logger.info("Beat ripple: wave 1 (forward)")
    for bid in beat_ids:
        packs[bid] = run_beat_micro_sequence(
            bid, 1, get_prev_pack(bid), None, get_self_prior_pack(bid), []
        )
    result.total_waves = 1

    # Wave 2 — backward, align and direct upstream
    logger.info("Beat ripple: wave 2 (backward)")
    all_directives: list[DirectiveEntry] = []
    for bid in reversed(beat_ids):
        idx = beat_ids.index(bid)
        next_pack = packs.get(beat_ids[idx + 1]) if idx + 1 < len(beat_ids) else None
        prev_pack = packs.get(beat_ids[idx - 1]) if idx > 0 else None
        packs[bid] = run_beat_micro_sequence(
            bid, 2, prev_pack, next_pack, packs.get(bid), []
        )
        dirs = _extract_beat_directives(packs[bid])
        for d in dirs:
            if idx > 0:
                d.target_id = beat_ids[idx - 1]
        all_directives.extend(dirs)
    result.total_waves = 2
    result.directives_issued = list(all_directives)

    # Convergence check
    if not all_directives:
        logger.info("Beat ripple: converged after wave 2 (zero directives)")
        result.converged = True
        result.final_packs = {k: v.model_dump(mode="json") for k, v in packs.items()}
        return result

    # Wave 3 — forward, execute directives
    logger.info("Beat ripple: wave 3 (forward, execute directives)")
    for bid in beat_ids:
        idx = beat_ids.index(bid)
        incoming_dirs = [d for d in all_directives if d.target_id == bid]
        next_pack = packs.get(beat_ids[idx + 1]) if idx + 1 < len(beat_ids) else None
        prev_pack = packs.get(beat_ids[idx - 1]) if idx > 0 else None
        packs[bid] = run_beat_micro_sequence(
            bid, 3, prev_pack, next_pack, packs.get(bid), incoming_dirs
        )
    result.total_waves = 3

    # Re-verify — backward pass checking for remaining directives
    logger.info("Beat ripple: re-verify (backward)")
    remaining_directives: list[DirectiveEntry] = []
    for bid in reversed(beat_ids):
        idx = beat_ids.index(bid)
        next_pack = packs.get(beat_ids[idx + 1]) if idx + 1 < len(beat_ids) else None
        prev_pack = packs.get(beat_ids[idx - 1]) if idx > 0 else None
        packs[bid] = run_beat_micro_sequence(
            bid, 2, prev_pack, next_pack, packs.get(bid), []
        )
        dirs = _extract_beat_directives(packs[bid])
        for d in dirs:
            if idx > 0:
                d.target_id = beat_ids[idx - 1]
        remaining_directives.extend(dirs)

    if not remaining_directives:
        logger.info("Beat ripple: converged after re-verify")
        result.converged = True
    else:
        logger.warning(
            "Beat ripple: NOT converged after %d waves, %d directives remain",
            result.total_waves, len(remaining_directives),
        )
        result.directives_conflicted = remaining_directives

    result.final_packs = {k: v.model_dump(mode="json") for k, v in packs.items()}
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# Frame-level ripple (same mechanics, different pack type)
# ═══════════════════════════════════════════════════════════════════════════════


def _extract_frame_directives(pack: FrameSensitivityPack) -> list[DirectiveEntry]:
    """Extract non-none directives from a frame sensitivity pack."""
    directives: list[DirectiveEntry] = []
    for agent_type, section in [
        ("shot_description", pack.shot_description),
        ("blocking", pack.blocking),
    ]:
        kind = getattr(section, "to_prev_frame_directive_kind", "none") or "none"
        text = getattr(section, "to_prev_frame", "") or ""
        if kind != "none" and text:
            directives.append(DirectiveEntry(
                source_id=pack.frame_id,
                target_id="",
                agent_type=agent_type,
                directive_kind=kind,
                directive_text=text,
            ))
    return directives


def run_frame_ripple(
    frame_ids: list[str],
    parent_beat_id: str,
    run_frame_micro_sequence: Callable[..., FrameSensitivityPack],
    get_prev_pack: Callable[[str], Optional[FrameSensitivityPack]],
    get_next_pack: Callable[[str], Optional[FrameSensitivityPack]],
    get_self_prior_pack: Callable[[str], Optional[FrameSensitivityPack]],
) -> RippleResult:
    """Run the frame-level wave ripple within a single beat.

    Same wave mechanics as beat ripple but bounded to frames within one beat.
    """
    result = RippleResult()
    packs: dict[str, FrameSensitivityPack] = {}

    # Wave 1 — forward
    logger.info("Frame ripple (beat %s): wave 1 (forward)", parent_beat_id)
    for fid in frame_ids:
        packs[fid] = run_frame_micro_sequence(
            fid, 1, get_prev_pack(fid), None, get_self_prior_pack(fid), []
        )
    result.total_waves = 1

    # Wave 2 — backward
    logger.info("Frame ripple (beat %s): wave 2 (backward)", parent_beat_id)
    all_directives: list[DirectiveEntry] = []
    for fid in reversed(frame_ids):
        idx = frame_ids.index(fid)
        next_pack = packs.get(frame_ids[idx + 1]) if idx + 1 < len(frame_ids) else None
        prev_pack = packs.get(frame_ids[idx - 1]) if idx > 0 else None
        packs[fid] = run_frame_micro_sequence(
            fid, 2, prev_pack, next_pack, packs.get(fid), []
        )
        dirs = _extract_frame_directives(packs[fid])
        for d in dirs:
            if idx > 0:
                d.target_id = frame_ids[idx - 1]
        all_directives.extend(dirs)
    result.total_waves = 2
    result.directives_issued = list(all_directives)

    if not all_directives:
        logger.info("Frame ripple (beat %s): converged after wave 2", parent_beat_id)
        result.converged = True
        result.final_packs = {k: v.model_dump(mode="json") for k, v in packs.items()}
        return result

    # Wave 3 — forward, execute directives
    logger.info("Frame ripple (beat %s): wave 3 (forward)", parent_beat_id)
    for fid in frame_ids:
        idx = frame_ids.index(fid)
        incoming_dirs = [d for d in all_directives if d.target_id == fid]
        next_pack = packs.get(frame_ids[idx + 1]) if idx + 1 < len(frame_ids) else None
        prev_pack = packs.get(frame_ids[idx - 1]) if idx > 0 else None
        packs[fid] = run_frame_micro_sequence(
            fid, 3, prev_pack, next_pack, packs.get(fid), incoming_dirs
        )
    result.total_waves = 3

    # Re-verify
    remaining: list[DirectiveEntry] = []
    for fid in reversed(frame_ids):
        idx = frame_ids.index(fid)
        next_pack = packs.get(frame_ids[idx + 1]) if idx + 1 < len(frame_ids) else None
        prev_pack = packs.get(frame_ids[idx - 1]) if idx > 0 else None
        packs[fid] = run_frame_micro_sequence(
            fid, 2, prev_pack, next_pack, packs.get(fid), []
        )
        dirs = _extract_frame_directives(packs[fid])
        for d in dirs:
            if idx > 0:
                d.target_id = frame_ids[idx - 1]
        remaining.extend(dirs)

    result.converged = len(remaining) == 0
    if not result.converged:
        result.directives_conflicted = remaining
    result.final_packs = {k: v.model_dump(mode="json") for k, v in packs.items()}
    return result
