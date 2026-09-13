"""Content-addressed identity of one authoring call.

A receipt is the canonical semantic request, not the fan-out label.
Runtime repair diagnostics are preserved separately with an effective-input hash;
they cannot reset dependency retry budgets or invalidate accepted artifacts. `prefix_hash`
covers segments 1–8. Hashing the canonical user turn also binds the assigned
subject. Optional derived context is excluded from semantic identity.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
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
        {"sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "mime": mime}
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


def accepted_semantic_artifact(store, spec: AgentSpec, scope: str | None) -> str:
    """Fingerprint current accepted owner output, including empty registries.

    Receipt reuse also verifies this digest: a removed, edited or stale artifact
    cannot borrow an earlier call's success. No authored content is changed.
    """
    from storyatom.store.query import registry
    from storyatom.contracts.graph_authority import is_legacy_record
    rows = []
    for prefix in spec.namespaces or spec.patch_targets:
        for node in registry(store, prefix, scope=scope):
            if spec.namespaces and node.authored_by != spec.name:
                continue
            fields = node.fields if spec.namespaces else {
                field: node.fields.get('applies_by_scope', {}).get(scope)
                if field == 'applies' else node.fields.get(field)
                for field in spec.patch_fields
            }
            rows.append({'cid': node.cid, 'scope': node.scope, 'fields': fields,
                         'body': node.body if spec.namespaces else '', 'stale': node.stale})
    edges = [{'from': edge.from_cid, 'to': edge.to_cid, 'type': edge.type,
              'evidence': edge.evidence, 'span': edge.span}
             for edge in store.edges() if edge.authored_by == spec.name
             and not is_legacy_record(edge.from_cid) and not is_legacy_record(edge.to_cid)]
    value = json.dumps({'nodes': sorted(rows, key=lambda row: (row['cid'], row['scope'] or '')),
                        'edges': sorted(edges, key=lambda row: json.dumps(row, sort_keys=True))},
                       sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return digest_text(value)
