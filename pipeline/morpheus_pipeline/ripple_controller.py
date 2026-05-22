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
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from pipeline.graph.dsl.schema import BeatSensitivityPack, FrameSensitivityPack

logger = logging.getLogger(__name__)

MAX_RIPPLE_PASSES = 3


def _max_align_cycles(default: int = 4) -> int:
    """Per Plan/§4.5 — how many (backward-align → forward-execute) cycles to
    run before giving up on convergence. Each cycle is two waves: backward to
    extract directives, forward to execute them. LLM cost at this scale is
    cheap relative to a residual-directive run, so the default leans generous.
    Override with ``MORPHEUSWIRE_RIPPLE_MAX_ALIGN_CYCLES``.
    """
    raw = os.getenv("MORPHEUSWIRE_RIPPLE_MAX_ALIGN_CYCLES", "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return max(1, value)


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
        kind_raw = getattr(section, "to_prev_beat_directive_kind", "none") or "none"
        text = getattr(section, "to_prev_beat", "") or ""
        # Normalize case + strip; models occasionally emit "NONE" / "None" /
        # "  none  " variants which would defeat the `!= "none"` convergence
        # check and create infinite-cycle directive oscillation.
        kind_normalized = str(kind_raw).strip().lower()
        text_normalized = str(text).strip().lower()
        if kind_normalized in ("none", "") or text_normalized in ("none", ""):
            continue
        directives.append(DirectiveEntry(
            source_id=pack.beat_id,
            target_id="",  # Filled by caller based on beat order
            agent_type=agent_type,
            directive_kind=kind_normalized,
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

    # Alignment cycles: each cycle is (backward extract → forward execute).
    # Loop until convergence (zero directives on the backward pass) or hit
    # the cap. LLM cost is cheap relative to shipping a non-converged scene.
    max_cycles = _max_align_cycles()
    all_directives: list[DirectiveEntry] = []
    last_directives: list[DirectiveEntry] = []
    converged_this_cycle = False

    for cycle in range(1, max_cycles + 1):
        # Backward pass — emit directives.
        logger.info("Beat ripple: cycle %s/%s backward pass", cycle, max_cycles)
        last_directives = []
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
            last_directives.extend(dirs)
        result.total_waves += 1
        all_directives.extend(last_directives)

        if not last_directives:
            logger.info("Beat ripple: converged after cycle %s backward pass (zero directives)", cycle)
            converged_this_cycle = True
            break

        # Forward pass — execute directives. We always run this so each
        # directive gets at least one chance to be satisfied before the next
        # cycle re-evaluates.
        logger.info(
            "Beat ripple: cycle %s/%s forward pass (executing %s directives)",
            cycle, max_cycles, len(last_directives),
        )
        for bid in beat_ids:
            idx = beat_ids.index(bid)
            incoming_dirs = [d for d in last_directives if d.target_id == bid]
            next_pack = packs.get(beat_ids[idx + 1]) if idx + 1 < len(beat_ids) else None
            prev_pack = packs.get(beat_ids[idx - 1]) if idx > 0 else None
            packs[bid] = run_beat_micro_sequence(
                bid, 3, prev_pack, next_pack, packs.get(bid), incoming_dirs
            )
        result.total_waves += 1

    result.directives_issued = list(all_directives)
    if converged_this_cycle:
        result.converged = True
    else:
        # Run one final backward pass to capture the truly residual directives
        # (the previous loop's forward pass may have resolved some).
        residual: list[DirectiveEntry] = []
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
            residual.extend(dirs)
        result.total_waves += 1
        if not residual:
            logger.info("Beat ripple: converged after final re-verify")
            result.converged = True
        else:
            logger.warning(
                "Beat ripple: NOT converged after %s waves (%s cycles), %s directives remain",
                result.total_waves, max_cycles, len(residual),
            )
            result.directives_conflicted = residual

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
        kind_raw = getattr(section, "to_prev_frame_directive_kind", "none") or "none"
        text = getattr(section, "to_prev_frame", "") or ""
        kind_normalized = str(kind_raw).strip().lower()
        text_normalized = str(text).strip().lower()
        if kind_normalized in ("none", "") or text_normalized in ("none", ""):
            continue
        directives.append(DirectiveEntry(
            source_id=pack.frame_id,
            target_id="",
            agent_type=agent_type,
            directive_kind=kind_normalized,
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

    max_cycles = _max_align_cycles()
    all_directives: list[DirectiveEntry] = []
    last_directives: list[DirectiveEntry] = []
    converged_this_cycle = False

    for cycle in range(1, max_cycles + 1):
        logger.info(
            "Frame ripple (beat %s): cycle %s/%s backward pass",
            parent_beat_id, cycle, max_cycles,
        )
        last_directives = []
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
            last_directives.extend(dirs)
        result.total_waves += 1
        all_directives.extend(last_directives)

        if not last_directives:
            logger.info(
                "Frame ripple (beat %s): converged after cycle %s backward pass",
                parent_beat_id, cycle,
            )
            converged_this_cycle = True
            break

        logger.info(
            "Frame ripple (beat %s): cycle %s/%s forward pass (executing %s directives)",
            parent_beat_id, cycle, max_cycles, len(last_directives),
        )
        for fid in frame_ids:
            idx = frame_ids.index(fid)
            incoming_dirs = [d for d in last_directives if d.target_id == fid]
            next_pack = packs.get(frame_ids[idx + 1]) if idx + 1 < len(frame_ids) else None
            prev_pack = packs.get(frame_ids[idx - 1]) if idx > 0 else None
            packs[fid] = run_frame_micro_sequence(
                fid, 3, prev_pack, next_pack, packs.get(fid), incoming_dirs
            )
        result.total_waves += 1

    result.directives_issued = list(all_directives)
    if converged_this_cycle:
        result.converged = True
    else:
        residual: list[DirectiveEntry] = []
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
            residual.extend(dirs)
        result.total_waves += 1
        result.converged = len(residual) == 0
        if not result.converged:
            result.directives_conflicted = residual

    result.final_packs = {k: v.model_dump(mode="json") for k, v in packs.items()}
    return result
