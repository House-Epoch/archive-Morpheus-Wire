"""Content-addressed identity of one authoring call.

A receipt is the effective model request, not the fan-out label. `prefix_hash`
covers segments 1–8 and therefore cannot see Viewer `prior_holds` or the
assigned `chr_` slice. Those live in the user turn; hashing that turn is what
makes reuse fail closed when the handoff changes.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from storyatom.agents.runner import TEMPERATURE, _sampling_temperature
from storyatom.context.assembly import Payload
from storyatom.waves.spec import AgentSpec

__all__ = ["digest_text", "effective_temperature", "work_receipt_hash"]


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def effective_temperature(requested: float = TEMPERATURE) -> float:
    return _sampling_temperature(requested)


def work_receipt_hash(
    *,
    spec: AgentSpec,
    payload: Payload,
    scope: str | None,
    target: str | None,
    temperature: float | None = None,
) -> str:
    """sha256 of the canonical request that uniquely determines the computation."""
    images = [
        {"path": str(path), "mime": mime}
        for path, mime in (payload.images or [])
    ]
    body: dict[str, Any] = {
        "agent": spec.name,
        "wave": spec.wave,
        "scope": scope or "",
        "target": target or "",
        "model": spec.model,
        "reasoning_effort": spec.reasoning_effort or "",
        "temperature": effective_temperature(
            TEMPERATURE if temperature is None else temperature
        ),
        "system_hash": digest_text(payload.system),
        "user_hash": digest_text(payload.user),
        "prefix_hash": payload.prefix_hash,
        "shared_prefix_hash": payload.shared_prefix_hash or "",
        "images": images,
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
