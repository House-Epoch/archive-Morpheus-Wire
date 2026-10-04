"""Morpheus-owned durable generated-media facts.

This is the continuity boundary for already-generated cloud media. It carries
artifact/provider provenance together with the admitted observer reference.
Current frame and clip facts can become the next input only after the real
observer attempt and machine acceptance have been bound to that exact output.
"""
from __future__ import annotations

from typing import Any, Mapping


FORMAT = "morpheus.generated_media/v1"


def fact_id(slot: Mapping[str, Any]) -> str | None:
    """Return the durable generated-media identity for a hydrated slot."""
    return slot.get("generated_media_id")


def fact(slot: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Return the current durable generated-media fact."""
    return slot.get("generated_media")


def record(slot: Mapping[str, Any]) -> Mapping[str, Any]:
    value = fact(slot)
    if not isinstance(value, Mapping):
        raise ValueError("slot has no durable generated-media fact")
    body = value.get("record") if isinstance(value.get("record"), Mapping) else value
    if not isinstance(body, Mapping):
        raise ValueError("generated-media fact record is malformed")
    return body


def artifact(slot: Mapping[str, Any]) -> Mapping[str, Any]:
    value = record(slot).get("artifact")
    if not isinstance(value, Mapping):
        raise ValueError("generated-media fact has no durable artifact reference")
    return value


def current(slot: Mapping[str, Any]) -> bool:
    value = fact(slot)
    return bool(value) and fact_id(slot) == value.get("id")


def new_record(*, target_id: str, intent_sha256: str, operation: str,
               input_reference: Mapping[str, Any], direction_reference: Mapping[str, Any],
               artifact_reference: Mapping[str, Any], provider_receipt: Mapping[str, Any],
               predecessor_id: str | None = None, observation_reference: Mapping[str, Any] | None = None,
               **extra: Any) -> dict[str, Any]:
    """Build the mechanical fact written by the generated-media transition."""
    value = {
        "format": FORMAT,
        "target_id": target_id,
        "intent_sha256": intent_sha256,
        "operation": operation,
        "input": dict(input_reference),
        "direction": dict(direction_reference),
        "artifact": dict(artifact_reference),
        "provider_receipt": dict(provider_receipt),
        "predecessor_id": predecessor_id,
    }
    if observation_reference is not None:
        value["observation"] = dict(observation_reference)
    value.update(extra)
    return value
