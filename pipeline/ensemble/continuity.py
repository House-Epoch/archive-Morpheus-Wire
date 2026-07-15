"""Mechanical beat-state forward fill and flicker validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from pipeline.graph.v5.models import BeatNode, CastNode, EntityStateBinding, PropNode


@dataclass(frozen=True, slots=True)
class ContinuityIssue:
    beat_id: str
    entity_id: str
    severity: str
    message: str


def _state_catalog(cast: Iterable[CastNode], props: Iterable[PropNode]) -> dict[str, dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}
    for entity in [*cast, *props]:
        entity_id = getattr(entity, "cast_id", None) or entity.prop_id
        states = {state.state_id: state.trigger for state in entity.states}
        if not states:
            states = {"base": ""}
        catalog[str(entity_id)] = states
    return catalog


def apply_state_continuity(
    beats: list[BeatNode],
    *,
    cast: Iterable[CastNode],
    props: Iterable[PropNode],
    scene_entities: dict[str, set[str]] | None = None,
) -> tuple[list[BeatNode], list[ContinuityIssue]]:
    """Forward-fill bindings in authored story order and flag state flicker."""
    catalog = _state_catalog(cast, props)
    current: dict[str, str] = {}
    issues: list[ContinuityIssue] = []
    result: list[BeatNode] = []
    for beat in beats:
        text = f"{beat.initial_action} {beat.resolving_action}".lower()
        next_cast: list[EntityStateBinding] = []
        next_prop: list[EntityStateBinding] = []
        authored = [*beat.cast_states, *beat.prop_states]
        authored_ids = {item.entity_id for item in authored}
        for binding in authored:
            choices = catalog.get(binding.entity_id)
            if choices is None:
                issues.append(
                    ContinuityIssue(beat.beat_id, binding.entity_id, "error", "unknown bound entity")
                )
                continue
            state_id = binding.state_id
            reset = binding.base_reset or state_id == "base_reset"
            if reset:
                state_id = "base" if "base" in choices else next(iter(choices))
            if state_id not in choices:
                issues.append(
                    ContinuityIssue(
                        beat.beat_id,
                        binding.entity_id,
                        "error",
                        f"unknown state {state_id}",
                    )
                )
                continue
            prior = current.get(binding.entity_id)
            if prior and prior != state_id and not reset:
                trigger = choices.get(state_id, "").lower()
                if trigger and not any(word in text for word in trigger.split() if len(word) > 3):
                    issues.append(
                        ContinuityIssue(
                            beat.beat_id,
                            binding.entity_id,
                            "warning",
                            f"state changes {prior}->{state_id} without visible trigger",
                        )
                    )
            current[binding.entity_id] = state_id
            normalized = EntityStateBinding(
                entity_id=binding.entity_id,
                state_id=state_id,
                base_reset=reset,
            )
            (next_cast if binding.entity_id.startswith("cast_") else next_prop).append(normalized)

        active_ids = (
            scene_entities.get(beat.scene_id, set())
            if scene_entities is not None
            else authored_ids | {item.cast_id for item in beat.performance}
        )
        for entity_id, state_id in sorted(current.items()):
            if entity_id in authored_ids:
                continue
            if entity_id not in active_ids:
                continue
            inherited = EntityStateBinding(entity_id=entity_id, state_id=state_id)
            (next_cast if entity_id.startswith("cast_") else next_prop).append(inherited)
        result.append(beat.model_copy(update={"cast_states": next_cast, "prop_states": next_prop}))
    return result, issues


__all__ = ["ContinuityIssue", "apply_state_continuity"]
