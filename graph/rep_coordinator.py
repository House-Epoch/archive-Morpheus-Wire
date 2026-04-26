"""REP-style coordination layer for parallel frame enrichment.

This implements the core Ripple Effect Protocol primitives directly in
asyncio for the frame-enricher pipeline:

1. enrich frames in parallel
2. extract sensitivities from decisions
3. aggregate neighbor decisions into coordination variables
4. inject that context into the next round
5. stop when screen-position drift converges

It deliberately does not depend on the AgentTorch REP SDK; the existing
pipeline already has the transport and worker fan-out it needs.
"""

from __future__ import annotations

import asyncio
import copy
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_POSITION_LADDER: tuple[str, ...] = (
    "frame_left",
    "frame_left_third",
    "frame_center",
    "frame_right_third",
    "frame_right",
)


@dataclass
class CastSensitivity:
    cast_id: str
    screen_position: str = ""
    facing_direction: str = ""
    looking_at: str = ""
    position_confidence: float = 0.5
    would_shift_if: dict[str, str] = field(default_factory=dict)


@dataclass
class LightingSensitivity:
    direction: str = ""
    quality: str = ""
    note: str = ""


@dataclass
class FrameSensitivity:
    frame_id: str
    scene_id: str = ""
    cast_sensitivities: dict[str, CastSensitivity] = field(default_factory=dict)
    lighting_sensitivity: LightingSensitivity = field(default_factory=LightingSensitivity)
    emotional_arc: str = ""
    emotional_arc_reasoning: str = ""


@dataclass
class SceneCoordinationState:
    scene_id: str
    position_history: dict[str, list[str]] = field(default_factory=dict)
    emotional_trajectory: list[str] = field(default_factory=list)
    lighting_chain: list[dict[str, str]] = field(default_factory=list)
    round_number: int = 0
    results_by_frame: dict[str, dict[str, Any]] = field(default_factory=dict)
    sensitivities_by_frame: dict[str, FrameSensitivity] = field(default_factory=dict)


def _frame_id(result_or_input: dict[str, Any]) -> str:
    return str(result_or_input.get("frame_id") or "").strip()


def _scene_id(payload: dict[str, Any]) -> str:
    scene_context = payload.get("scene_context") or {}
    return str(payload.get("scene_id") or scene_context.get("scene_id") or "").strip()


def _cast_state_by_id(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    states: dict[str, dict[str, Any]] = {}
    for item in result.get("cast_states") or []:
        if isinstance(item, dict):
            cast_id = str(item.get("cast_id") or "").strip()
            if cast_id:
                states[cast_id] = item
    return states


def _position_index(position: str) -> int | None:
    try:
        return _POSITION_LADDER.index(position)
    except ValueError:
        return None


def extract_sensitivity(result: dict[str, Any]) -> FrameSensitivity:
    """Extract REP sensitivity signals from an enrichment result."""
    sensitivity_payload = result.get("sensitivity") or {}
    if not isinstance(sensitivity_payload, dict):
        sensitivity_payload = {}
    try:
        confidence = float(sensitivity_payload.get("position_confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = max(0.0, min(1.0, confidence))

    frame_sensitivity = FrameSensitivity(
        frame_id=str(result.get("frame_id") or ""),
        scene_id=str(result.get("scene_id") or ""),
        emotional_arc=str(result.get("emotional_arc") or ""),
        emotional_arc_reasoning=str(sensitivity_payload.get("emotional_arc_reasoning") or ""),
        lighting_sensitivity=LightingSensitivity(
            direction=str(((result.get("environment") or {}).get("lighting") or {}).get("direction") or ""),
            quality=str(((result.get("environment") or {}).get("lighting") or {}).get("quality") or ""),
            note=str(sensitivity_payload.get("lighting_continuity_note") or ""),
        ),
    )
    shift_note = str(sensitivity_payload.get("would_shift_if_prev_changed") or "")
    for cast_id, state in _cast_state_by_id(result).items():
        frame_sensitivity.cast_sensitivities[cast_id] = CastSensitivity(
            cast_id=cast_id,
            screen_position=str(state.get("screen_position") or ""),
            facing_direction=str(state.get("facing_direction") or ""),
            looking_at=str(state.get("looking_at") or ""),
            position_confidence=confidence,
            would_shift_if={"prev_changed": shift_note} if shift_note else {},
        )
    return frame_sensitivity


def _input_by_frame(inputs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {_frame_id(inp): inp for inp in inputs if _frame_id(inp)}


def _scene_frame_order(inputs: list[dict[str, Any]]) -> dict[str, list[str]]:
    by_scene: dict[str, list[str]] = {}
    for inp in sorted(inputs, key=lambda item: int(item.get("sequence_index") or 0)):
        scene_id = _scene_id(inp)
        frame_id = _frame_id(inp)
        if scene_id and frame_id:
            by_scene.setdefault(scene_id, []).append(frame_id)
    return by_scene


def _neighbor_ids(frame_id: str, scene_frames: list[str]) -> tuple[str | None, str | None]:
    try:
        idx = scene_frames.index(frame_id)
    except ValueError:
        return None, None
    prev_id = scene_frames[idx - 1] if idx > 0 else None
    next_id = scene_frames[idx + 1] if idx + 1 < len(scene_frames) else None
    return prev_id, next_id


def aggregate_neighbor_sensitivities(
    frame_id: str,
    scene_state: SceneCoordinationState | None,
    neighbor_sensitivities: list[FrameSensitivity],
) -> dict[str, Any]:
    """REP Agg_phi operator for frame blocking.

    For each cast member, average neighbor screen-position ladder indices,
    weighted by position confidence. This yields a compact consistency signal
    that the next enrichment round can use without forcing exact equality.
    """
    weighted_indices: dict[str, tuple[float, float]] = {}
    for sensitivity in neighbor_sensitivities:
        for cast_id, cast_sensitivity in sensitivity.cast_sensitivities.items():
            idx = _position_index(cast_sensitivity.screen_position)
            if idx is None:
                continue
            weight = max(0.1, min(1.0, cast_sensitivity.position_confidence))
            total, total_weight = weighted_indices.get(cast_id, (0.0, 0.0))
            weighted_indices[cast_id] = (total + (idx * weight), total_weight + weight)

    cast_position_hint: dict[str, str] = {}
    cast_position_index: dict[str, float] = {}
    for cast_id, (total, total_weight) in weighted_indices.items():
        if total_weight <= 0:
            continue
        avg_index = total / total_weight
        ladder_index = max(0, min(len(_POSITION_LADDER) - 1, round(avg_index)))
        cast_position_hint[cast_id] = _POSITION_LADDER[ladder_index]
        cast_position_index[cast_id] = round(avg_index, 3)

    return {
        "frame_id": frame_id,
        "neighbor_position_hints": cast_position_hint,
        "neighbor_position_weighted_index": cast_position_index,
        "scene_position_trend": dict(scene_state.position_history) if scene_state else {},
        "scene_emotional_trajectory": list(scene_state.emotional_trajectory) if scene_state else [],
        "lighting_chain": list(scene_state.lighting_chain[-3:]) if scene_state else [],
    }


def inject_coordination_context(
    input_dict: dict[str, Any],
    scene_state: SceneCoordinationState | None,
    *,
    prev_result: dict[str, Any] | None = None,
    next_result: dict[str, Any] | None = None,
    neighbor_sensitivities: list[FrameSensitivity] | None = None,
    round_number: int = 1,
) -> dict[str, Any]:
    """Return a copied input dict with REP coordination_context injected."""
    enriched = copy.deepcopy(input_dict)
    context = aggregate_neighbor_sensitivities(
        _frame_id(input_dict),
        scene_state,
        neighbor_sensitivities or [],
    )
    context.update(
        {
            "round": round_number,
            "prev_frame_decided": _compact_decision(prev_result),
            "next_frame_decided": _compact_decision(next_result),
        }
    )
    enriched["coordination_context"] = context
    return enriched


def _compact_decision(result: dict[str, Any] | None) -> dict[str, Any]:
    if not result:
        return {}
    return {
        "frame_id": result.get("frame_id"),
        "emotional_arc": result.get("emotional_arc"),
        "lighting": ((result.get("environment") or {}).get("lighting") or {}),
        "cast_states": [
            {
                "cast_id": item.get("cast_id"),
                "screen_position": item.get("screen_position"),
                "facing_direction": item.get("facing_direction"),
                "looking_at": item.get("looking_at"),
                "emotion": item.get("emotion"),
            }
            for item in (result.get("cast_states") or [])
            if isinstance(item, dict)
        ],
    }


def compute_drift(
    prev_results: dict[str, dict[str, Any]],
    curr_results: dict[str, dict[str, Any]],
) -> int:
    """Count cast screen_position changes between REP rounds."""
    changed = 0
    for frame_id, curr in curr_results.items():
        prev = prev_results.get(frame_id)
        if prev is None:
            continue
        prev_cast = _cast_state_by_id(prev)
        curr_cast = _cast_state_by_id(curr)
        for cast_id, curr_state in curr_cast.items():
            prev_state = prev_cast.get(cast_id)
            if not prev_state:
                continue
            if curr_state.get("screen_position") != prev_state.get("screen_position"):
                changed += 1
    return changed


def _update_scene_state(
    scene_states: dict[str, SceneCoordinationState],
    input_by_id: dict[str, dict[str, Any]],
    result: dict[str, Any],
    sensitivity: FrameSensitivity,
    round_number: int,
) -> None:
    frame_id = sensitivity.frame_id
    input_dict = input_by_id.get(frame_id, {})
    scene_id = sensitivity.scene_id or _scene_id(input_dict)
    if not scene_id:
        return
    sensitivity.scene_id = scene_id
    state = scene_states.setdefault(scene_id, SceneCoordinationState(scene_id=scene_id))
    state.round_number = round_number
    state.results_by_frame[frame_id] = result
    state.sensitivities_by_frame[frame_id] = sensitivity
    if sensitivity.emotional_arc:
        state.emotional_trajectory.append(sensitivity.emotional_arc)
    if sensitivity.lighting_sensitivity.direction or sensitivity.lighting_sensitivity.quality:
        state.lighting_chain.append(
            {
                "frame_id": frame_id,
                "direction": sensitivity.lighting_sensitivity.direction,
                "quality": sensitivity.lighting_sensitivity.quality,
            }
        )
    for cast_id, cast_sensitivity in sensitivity.cast_sensitivities.items():
        if cast_sensitivity.screen_position:
            state.position_history.setdefault(cast_id, []).append(cast_sensitivity.screen_position)


def _changed_or_neighbor_changed(
    frame_id: str,
    prev_round: dict[str, dict[str, Any]],
    curr_results: dict[str, dict[str, Any]],
    scene_frames: list[str],
) -> bool:
    candidate_ids = [frame_id]
    prev_id, next_id = _neighbor_ids(frame_id, scene_frames)
    if prev_id:
        candidate_ids.append(prev_id)
    if next_id:
        candidate_ids.append(next_id)
    for candidate_id in candidate_ids:
        if compute_drift(
            {candidate_id: prev_round[candidate_id]} if candidate_id in prev_round else {},
            {candidate_id: curr_results[candidate_id]} if candidate_id in curr_results else {},
        ):
            return True
    return False


async def _parallel_enrich(
    inputs: list[dict[str, Any]],
    api_key: str,
    *,
    max_concurrent: int,
) -> list[dict[str, Any]]:
    from .frame_enricher import enrich_single_frame

    semaphore = asyncio.Semaphore(max(1, max_concurrent))

    async def _bounded(input_dict: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            try:
                return await enrich_single_frame(input_dict, api_key)
            except Exception as exc:  # noqa: BLE001
                return {"frame_id": _frame_id(input_dict), "error": f"rep_loop_error: {exc}"}

    return await asyncio.gather(*(_bounded(inp) for inp in inputs))


async def rep_enrichment_loop(
    inputs: list[dict[str, Any]],
    api_key: str,
    graph: Any | None = None,
    store: Any | None = None,
    *,
    max_rounds: int = 3,
    max_concurrent: int = 40,
    convergence_threshold: int = 0,
) -> list[dict[str, Any]]:
    """Run REP coordination rounds for frame enrichment."""
    del graph, store  # reserved for future checkpointing hooks
    if not inputs:
        return []

    input_by_id = _input_by_frame(inputs)
    scene_frames = _scene_frame_order(inputs)
    scene_states: dict[str, SceneCoordinationState] = {}
    all_results: dict[str, dict[str, Any]] = {}
    prev_round_results: dict[str, dict[str, Any]] = {}
    pending_ids = [_frame_id(inp) for inp in inputs if _frame_id(inp)]

    for round_number in range(1, max(1, max_rounds) + 1):
        pending_inputs: list[dict[str, Any]] = []
        for frame_id in pending_ids:
            input_dict = input_by_id.get(frame_id)
            if not input_dict:
                continue
            scene_id = _scene_id(input_dict)
            frames_for_scene = scene_frames.get(scene_id, [])
            prev_id, next_id = _neighbor_ids(frame_id, frames_for_scene)
            state = scene_states.get(scene_id)
            neighbor_sensitivities = [
                state.sensitivities_by_frame[nid]
                for nid in (prev_id, next_id)
                if state and nid and nid in state.sensitivities_by_frame
            ]
            pending_inputs.append(
                inject_coordination_context(
                    input_dict,
                    state,
                    prev_result=all_results.get(prev_id or ""),
                    next_result=all_results.get(next_id or ""),
                    neighbor_sensitivities=neighbor_sensitivities,
                    round_number=round_number,
                )
            )

        if not pending_inputs:
            break

        logger.info(
            "REP frame enrichment round %d/%d: enriching %d frame(s)",
            round_number,
            max_rounds,
            len(pending_inputs),
        )
        round_results_list = await _parallel_enrich(
            pending_inputs,
            api_key,
            max_concurrent=max_concurrent,
        )
        round_results = {
            _frame_id(result): result
            for result in round_results_list
            if _frame_id(result)
        }
        for result in round_results.values():
            if "error" in result:
                all_results[_frame_id(result)] = result
                continue
            sensitivity = extract_sensitivity(result)
            if not sensitivity.scene_id:
                sensitivity.scene_id = _scene_id(input_by_id.get(sensitivity.frame_id, {}))
            _update_scene_state(scene_states, input_by_id, result, sensitivity, round_number)
            all_results[sensitivity.frame_id] = result

        drift = compute_drift(prev_round_results, round_results)
        logger.info("REP frame enrichment round %d drift=%d", round_number, drift)
        if round_number > 1 and drift <= convergence_threshold:
            break

        if round_number == 1:
            # Round 2 gives every frame one chance to react to neighbor
            # decisions from the initial fan-out.
            next_pending = list(input_by_id)
        else:
            next_pending = []
            for frame_id in input_by_id:
                scene_id = _scene_id(input_by_id[frame_id])
                if _changed_or_neighbor_changed(
                    frame_id,
                    prev_round_results,
                    all_results,
                    scene_frames.get(scene_id, []),
                ):
                    next_pending.append(frame_id)
        prev_round_results = {
            frame_id: copy.deepcopy(result)
            for frame_id, result in all_results.items()
            if "error" not in result
        }
        pending_ids = next_pending

    return [all_results.get(_frame_id(inp), {"frame_id": _frame_id(inp), "error": "rep_missing_result"}) for inp in inputs]
