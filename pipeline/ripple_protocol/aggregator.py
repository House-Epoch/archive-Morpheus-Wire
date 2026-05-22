"""Textual-gradient aggregator for the Ripple Protocol.

Mirrors the signature of `pipeline.graph.coordinator._aggregate_prose_neighbors`
(synchronous pure-function transform on dicts) but uses an LLM call to
synthesize free-form sensitivities into the typed θ slots.

Honors --dry-run-llm: in dry-run mode, returns prior_theta with round_index
incremented and a single appended `cross_entity_coherence_pressure` so the
PDF report has something to show.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

from pipeline.ripple_protocol.blocking import compute_blocking_consensus
from pipeline.ripple_protocol.coordination_state import CoordinationState
from pipeline.ripple_protocol.token_budget import TokenBudget, extract_usage
from pipeline.ripple_protocol.trace import Tracer
from pipeline.ripple_protocol.workers import load_prompt

logger = logging.getLogger("ripple_protocol.aggregator")


_AGGREGATOR_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "world_grounding_consensus": {"type": "string"},
        "physics_state_factors": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
        "cross_entity_coherence_pressure": {
            "type": "array",
            "items": {"type": "string"},
        },
        "continuity_pressures": {
            "type": "array",
            "items": {"type": "string"},
        },
        "unresolved_tensions": {
            "type": "array",
            "items": {"type": "string"},
        },
        "round_index": {"type": "integer"},
        # cast_blocking_consensus is computed deterministically by the
        # aggregator after the LLM call; LLM does not synthesize it.
        "cast_blocking_consensus": {"type": "object", "additionalProperties": True},
    },
    "required": [
        "world_grounding_consensus",
        "physics_state_factors",
        "cross_entity_coherence_pressure",
        "continuity_pressures",
        "unresolved_tensions",
        "round_index",
    ],
}


def _dry_run_aggregate(
    prior_theta: CoordinationState,
    sensitivities_by_worker: dict[str, list[dict]],
) -> CoordinationState:
    """Deterministic stub that demonstrates aggregation without LLM cost."""
    new_theta = CoordinationState.from_dict(prior_theta.to_dict())
    new_theta.round_index = prior_theta.round_index + 1

    # Synthesize physics_state_factors by clustering basis strings
    axis_buckets: dict[str, list[str]] = {}
    for worker, slist in sensitivities_by_worker.items():
        for s in slist:
            basis = (s.get("physical_basis") or "").lower()
            # crude axis tagging
            for axis_key, marker in [
                ("light_and_shadow", "§1"),
                ("gravity_and_support", "§2"),
                ("fabric_mechanics", "§3"),
                ("fatigue_and_exertion", "§4"),
                ("burden_and_encumbrance", "§5"),
                ("social_proximity_and_gaze", "§6"),
                ("temperature_and_weather", "§7"),
                ("surface_and_friction", "§8"),
            ]:
                if marker in basis:
                    axis_buckets.setdefault(axis_key, []).append(
                        f"{worker}: {s.get('predicted_delta','')[:120]}"
                    )

    for axis, observations in axis_buckets.items():
        new_theta.physics_state_factors[axis] = " | ".join(observations[:3])

    # Add a single coherence pressure note so downstream rendering has signal
    if sensitivities_by_worker.get("entity_rep"):
        new_theta.cross_entity_coherence_pressure.append(
            "(dry-run) entity_rep emitted sensitivities — anti-correlate before next round"
        )

    if not new_theta.world_grounding_consensus:
        new_theta.world_grounding_consensus = (
            "(dry-run) Stage 1 world_lock honored; no consensus refinement yet."
        )
    return new_theta


async def aggregate(
    *,
    prior_theta: CoordinationState,
    world_lock: dict[str, Any],
    decisions_by_worker: dict[str, list[dict]],
    sensitivities_by_worker: dict[str, list[dict]],
    scene_id_by_frame: Optional[dict[str, str]] = None,
    dry_run: bool = False,
    budget: Optional[TokenBudget] = None,
    tracer: Optional[Tracer] = None,
) -> CoordinationState:
    """Aggregate one round of (decisions, sensitivities) into the next θ.

    Side effect: if `frame_position_rep` emitted decisions this round, computes
    coordinate-wise blocking consensus per (cast, scene) and merges it into
    the returned θ — this is the Movie Coordination median pattern from REP §7.
    """

    # Compute blocking consensus from frame_position_rep decisions this round
    # (independent of dry-run / live path — pure deterministic transform).
    fp_decisions = decisions_by_worker.get("frame_position_rep") or []
    blocking_consensus = {}
    if fp_decisions and scene_id_by_frame:
        bc_objs = compute_blocking_consensus(
            fp_decisions, scene_id_by_frame=scene_id_by_frame
        )
        blocking_consensus = {k: v.to_dict() for k, v in bc_objs.items()}

    if dry_run:
        new_theta = _dry_run_aggregate(prior_theta, sensitivities_by_worker)
        if blocking_consensus:
            # merge — newest round wins
            merged = dict(prior_theta.cast_blocking_consensus or {})
            merged.update(blocking_consensus)
            new_theta.cast_blocking_consensus = merged
        return new_theta

    import os
    import time

    from pipeline.llm.xai_client import (  # noqa: SLF001
        DEFAULT_MODEL,
        XAIClient,
        _extract_chat_text,
        _parse_json_response,
        resolve_model_alias,
    )

    api_key = os.environ.get("MORPHEUSWIRE_XAI_API_KEY") or os.environ.get("XAI_API_KEY")
    if not api_key:
        raise RuntimeError("MORPHEUSWIRE_XAI_API_KEY (or XAI_API_KEY) is not set")

    model = resolve_model_alias(
        os.environ.get("MORPHEUSWIRE_REP_OVERLAY_AGGREGATOR_MODEL", DEFAULT_MODEL),
        task_hint="ripple_protocol_aggregator",
    )

    client = XAIClient(api_key=api_key)
    system_prompt = load_prompt("aggregator")
    input_payload = {
        "round_index": prior_theta.round_index,
        "world_lock": world_lock,
        "prior_theta": prior_theta.to_dict(),
        "decisions_by_worker": decisions_by_worker,
        "sensitivities_by_worker": sensitivities_by_worker,
    }

    user_msg = f"## Aggregator input\n```json\n{json.dumps(input_payload, default=str)[:60000]}\n```\n"

    if budget is not None:
        budget.check_room(anticipated=3000, label="aggregator")

    t0 = time.monotonic()
    response = await client._chat_create(  # noqa: SLF001
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_msg},
        ],
        temperature=0.2,
        max_tokens=5000,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "ripple_protocol_theta",
                "schema": _AGGREGATOR_SCHEMA,
                "strict": True,
            },
        },
    )
    latency_ms = int((time.monotonic() - t0) * 1000)
    prompt_tokens, completion_tokens, cached_tokens = extract_usage(response)
    if budget is not None:
        budget.record(prompt_tokens, completion_tokens, label="aggregator", cached_tokens=cached_tokens)

    text = _extract_chat_text(response)
    if tracer is not None:
        tracer.record(
            worker="aggregator",
            round_index=prior_theta.round_index,
            model=model,
            system_prompt=system_prompt,
            user_message=user_msg,
            response_text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            extra={"cached_tokens": cached_tokens},
        )
    try:
        parsed = _parse_json_response(text, context="ripple_protocol:aggregator")
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "aggregator JSON parse failed (%s); falling back to prior_theta with round_index bumped",
            exc,
        )
        new_theta = CoordinationState.from_dict(prior_theta.to_dict())
        new_theta.round_index = prior_theta.round_index + 1
        new_theta.unresolved_tensions.append(f"aggregator_parse_failed: {type(exc).__name__}")
    else:
        # The LLM may emit cast_blocking_consensus with malformed shape (string
        # values instead of nested dicts). It's computed deterministically below,
        # so always strip whatever the LLM produced and overwrite.
        parsed.pop("cast_blocking_consensus", None)
        new_theta = CoordinationState.from_dict(parsed)

    # Merge deterministic blocking consensus (newest round wins per-key)
    merged = dict(prior_theta.cast_blocking_consensus or {})
    if blocking_consensus:
        merged.update(blocking_consensus)
    new_theta.cast_blocking_consensus = merged

    # Defense in depth: ensure any consensus entry is a dict; coerce strings to {}
    coerced: dict[str, dict] = {}
    for k, v in new_theta.cast_blocking_consensus.items():
        coerced[k] = v if isinstance(v, dict) else {}
    new_theta.cast_blocking_consensus = coerced

    return new_theta


__all__ = ["aggregate"]
