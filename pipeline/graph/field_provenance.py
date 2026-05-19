"""
Per-field provenance.

Audit observation 2026-05-03 (docs/Pipeline_Quality_Finding.md):
The graph carries node-level `Provenance` (run_id, last_modified_by,
source_prose_chunk) on `CastNode` / `LocationNode` / `PropNode` /
`FrameNode` etc., but the failure modes that surface in production
audits are **field-level**: a stray `cast_team` node fabricated by
the parser, a `hair_length="wild"` written by the wrong slot of
the prose tag, an `era=None` that was supposed to be a
default-string sentinel, a hallucinated `cast_all_rangers` slipping
into `prop_power_coin.associated_cast[]`. None of those drifts is
addressable without knowing exactly *which writer* set the bad
value — and node-level provenance only records the most recent
node-level mutation.

This module provides:

  - `FieldProvenance`           a small pydantic model holding
                                writer identity + timestamp +
                                optional source pointer + the
                                superseded-count counter.
  - `record_field_write(...)`   the canonical writer-side helper:
                                set `node.<dotted.path>` AND stamp
                                `node.field_provenance[path]`.
  - `explain_field(...)`        reader-side helper for
                                debug/audit UIs: returns
                                `(value, provenance_entry)`.
  - `migrate_node_provenance`   helper for one-shot retroactive
                                stamping (e.g. when a writer is
                                instrumented after-the-fact and we
                                want to attribute existing fields
                                to "unknown" rather than leave
                                them blank).

Storage shape is additive: nodes that opt in carry
`field_provenance: dict[str, FieldProvenance]` keyed by the
dotted field path (`"identity.era"`,
`"voice.accent"`, `"associated_cast"`). Existing graphs without
the slot load fine because every consumer node declares it with
`default_factory=dict`. Existing readers keep working — they read
the field directly; provenance is sidecar metadata.

Cost: ~200 bytes per recorded field. A 13-cast / 50-frame project
adds ~280 KB to the graph blob in the worst case (every field
stamped). The graph is already ~1 MB on a typical project — the
ceiling is acceptable.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from typing import Any, Optional

from pydantic import BaseModel, Field


logger = logging.getLogger("graph.field_provenance")


class FieldProvenance(BaseModel):
    """Per-field write record.

    Attached to a node under `node.field_provenance[<dotted.path>]`.
    The dotted path resolves into the node's pydantic structure
    (e.g. `"identity.era"` on a CastNode → `node.identity.era`).
    """

    written_by: str = ""
    """Writer identity. Recommended convention:

      cc_parser                              — Phase 3a deterministic parser
      entity_enricher                        — Phase 2 tail Grok lift
      prose_rep:r{n}                         — Phase 2 REP round n
      schema_keeper                          — Phase 2 schema counterwave
      schema_refresh                         — workspace_api.refresh_schema
      asset_validation:phase_{n}             — Phase n asset gate fix-up
      asset_index_overlay                    — server.py overlay reconciler
      operator:<user_id_or_email>            — chat / direct-edit by operator
      morpheus_action:<tool_name>            — agent action tool write

    Free-form for forwards-compat. Validators should treat unknown
    writer strings as "external/unspecified" rather than reject.
    """

    written_at: str = ""
    """ISO-8601 timestamp of the write."""

    run_id: Optional[str] = None
    """The orchestration run that produced the write, if applicable."""

    source_chunk: Optional[str] = None
    """One-line excerpt from the prose / tag that produced the value.
    Truncated to ~200 chars by the helper for size hygiene."""

    source_path: Optional[str] = None
    """File path / tag identifier pointing at where the value came
    from (e.g. `"creative_output/outline_skeleton.md:///CAST id=cast_x"`,
    `"creative_output/scenes/scene_03_draft.md:line=42"`, or
    `"chat:msg_<id>"` for operator-driven edits)."""

    confidence: Optional[float] = None
    """Optional 0.0–1.0 confidence score. Writers that have a
    natural confidence signal (e.g. structured-output schema
    validation pass-rate) should populate; deterministic writers
    can leave None (read as 1.0)."""

    supersedes_count: int = 0
    """How many times this field has been rewritten before the
    current value. 0 = first write. Increments on each subsequent
    write. Lets a forensic reader spot churn-prone fields without
    needing the full history."""

    prior_value_hash: Optional[str] = None
    """SHA-256 (12 hex chars) of the JSON-encoded prior value. Lets
    a reader detect "the value is the same as before but a new
    writer touched it" without storing the prior value verbatim
    (size hygiene). Empty/None for the initial write."""

    notes: Optional[str] = None
    """Optional free-form annotation from the writer. Use sparingly —
    structured fields above should carry the load."""


# ─── helpers ────────────────────────────────────────────────────────────────


_MAX_SOURCE_CHUNK_LEN = 200


def _stable_hash(value: Any) -> Optional[str]:
    """Short stable hash of a JSON-encodable value, for prior-value
    change detection without storing the value verbatim."""
    if value is None:
        return None
    try:
        encoded = json.dumps(value, default=str, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        encoded = repr(value)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:12]


def _walk_to_leaf(node: Any, dotted_path: str) -> tuple[Any, str]:
    """Resolve `node.<dotted.path>` to (parent_obj, leaf_attr_name).

    Walks pydantic submodels and dict-typed fields. Raises
    `AttributeError` / `KeyError` on a bad path so the caller can
    fall back gracefully.
    """
    parts = dotted_path.split(".")
    if not parts or any(not p for p in parts):
        raise ValueError(f"invalid dotted path: {dotted_path!r}")
    cursor = node
    for key in parts[:-1]:
        if isinstance(cursor, dict):
            cursor = cursor[key]
        else:
            cursor = getattr(cursor, key)
    return cursor, parts[-1]


def _truncate_source_chunk(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    if len(s) <= _MAX_SOURCE_CHUNK_LEN:
        return s
    return s[: _MAX_SOURCE_CHUNK_LEN - 3] + "..."


def record_field_write(
    node: Any,
    field_path: str,
    value: Any,
    *,
    writer: str,
    source_chunk: Optional[str] = None,
    source_path: Optional[str] = None,
    confidence: Optional[float] = None,
    run_id: Optional[str] = None,
    notes: Optional[str] = None,
) -> bool:
    """Set `node.<field_path> = value` AND stamp provenance.

    Returns True when both the value-set and the provenance-stamp
    succeeded. Returns False when the node doesn't carry a
    `field_provenance` map (older schema, opt-out node, or a
    non-pydantic dict node) — in that case the value is still set,
    just unstamped, so the helper is safe to drop in across the
    codebase without breaking older code paths.

    Why a single helper instead of two phases (`setattr` + manual
    map.update`)? Two reasons:

      1. Forces every write site to think about *who* it is. A
         writer that hasn't decided its identity string can't even
         use the helper, which makes it easy to grep-audit the
         codebase for "writers that aren't yet self-identified".
      2. The supersedes_count + prior_value_hash logic only works
         if the new-value write and the provenance write are
         atomic from the caller's POV. Splitting them invites
         drift.
    """
    # 1. Resolve and apply the value.
    try:
        parent, leaf = _walk_to_leaf(node, field_path)
    except (AttributeError, KeyError, ValueError) as exc:
        logger.debug(
            "record_field_write: bad path %r on %s: %s",
            field_path, type(node).__name__, exc,
        )
        return False

    if isinstance(parent, dict):
        prior_value = parent.get(leaf)
        parent[leaf] = value
    else:
        prior_value = getattr(parent, leaf, None)
        try:
            setattr(parent, leaf, value)
        except (AttributeError, ValueError) as exc:
            logger.debug(
                "record_field_write: setattr failed on %s.%s: %s",
                type(parent).__name__, leaf, exc,
            )
            return False

    # 2. Stamp provenance — opt-in via the `field_provenance` slot.
    # Pydantic node: `node.field_provenance`. Raw-dict node (e.g.
    # workspace_api's dict-form graph): `node["field_provenance"]`.
    if isinstance(node, dict):
        fp_map = node.setdefault("field_provenance", {})
    else:
        fp_map = getattr(node, "field_provenance", None)
    if not isinstance(fp_map, dict):
        return False

    prior_entry = fp_map.get(field_path)
    if isinstance(prior_entry, FieldProvenance):
        prior_supersedes = prior_entry.supersedes_count
    elif isinstance(prior_entry, dict):
        prior_supersedes = int(prior_entry.get("supersedes_count") or 0)
    else:
        prior_supersedes = -1  # no prior entry
    supersedes_count = prior_supersedes + 1 if prior_supersedes >= 0 else 0

    new_entry = FieldProvenance(
        written_by=str(writer or "").strip() or "unknown",
        written_at=datetime.now(timezone.utc).isoformat(),
        run_id=run_id,
        source_chunk=_truncate_source_chunk(source_chunk),
        source_path=source_path,
        confidence=confidence,
        supersedes_count=supersedes_count,
        prior_value_hash=_stable_hash(prior_value),
        notes=notes,
    )
    # Store as dict on dict-form nodes so the same JSON round-trips
    # without any pydantic model on the read side; store as model on
    # pydantic nodes so the typed slot's contract holds.
    fp_map[field_path] = new_entry.model_dump() if isinstance(node, dict) else new_entry
    return True


def stamp_field_provenance(
    node: Any,
    field_path: str,
    *,
    writer: str,
    source_chunk: Optional[str] = None,
    source_path: Optional[str] = None,
    confidence: Optional[float] = None,
    run_id: Optional[str] = None,
    notes: Optional[str] = None,
) -> bool:
    """Stamp provenance for a field whose value was already set
    (e.g. via pydantic constructor).

    Useful at node-creation sites where the values flow through the
    `CastNode(...)` constructor directly and we want to attribute
    those initial values without rewriting each field through
    `record_field_write`. Skips the value-set step.
    """
    fp_map = getattr(node, "field_provenance", None)
    if not isinstance(fp_map, dict):
        return False
    try:
        parent, leaf = _walk_to_leaf(node, field_path)
    except (AttributeError, KeyError, ValueError):
        return False
    current_value = parent.get(leaf) if isinstance(parent, dict) else getattr(parent, leaf, None)
    prior_entry = fp_map.get(field_path)
    supersedes_count = (prior_entry.supersedes_count + 1) if isinstance(prior_entry, FieldProvenance) else 0
    fp_map[field_path] = FieldProvenance(
        written_by=str(writer or "").strip() or "unknown",
        written_at=datetime.now(timezone.utc).isoformat(),
        run_id=run_id,
        source_chunk=_truncate_source_chunk(source_chunk),
        source_path=source_path,
        confidence=confidence,
        supersedes_count=supersedes_count,
        # `prior_value_hash` here would just hash the current value,
        # since this stamp records the existing state. Leave None so
        # the field reads as "this was the initial value".
        prior_value_hash=None,
        notes=notes,
    )
    return True


def explain_field(node: Any, field_path: str) -> dict[str, Any]:
    """Return the current value + provenance for a field.

    For audit / debug UIs. Returns a dict shape regardless of
    whether the node carries provenance, so the caller can render a
    "no provenance recorded" state without try/except.
    """
    try:
        parent, leaf = _walk_to_leaf(node, field_path)
    except (AttributeError, KeyError, ValueError) as exc:
        return {
            "field_path": field_path,
            "value": None,
            "error": f"{type(exc).__name__}: {exc}",
            "provenance": None,
        }
    value = parent.get(leaf) if isinstance(parent, dict) else getattr(parent, leaf, None)
    fp_map = getattr(node, "field_provenance", None)
    entry = fp_map.get(field_path) if isinstance(fp_map, dict) else None
    return {
        "field_path": field_path,
        "value": value,
        "provenance": (entry.model_dump() if isinstance(entry, FieldProvenance) else None),
    }


def migrate_node_provenance(
    node: Any,
    *,
    writer: str = "unknown",
    fields: Optional[list[str]] = None,
) -> int:
    """Retroactively stamp every populated field on a node.

    Used once when a writer is instrumented after-the-fact and we
    want to attribute the existing values to a known
    "writer=unknown" or "writer=legacy" rather than leave them
    blank. `fields` constrains the stamp to a known list; if None,
    the helper walks the node's pydantic model_fields and stamps
    every non-default scalar/list/dict.

    Returns the number of fields stamped.
    """
    fp_map = getattr(node, "field_provenance", None)
    if not isinstance(fp_map, dict):
        return 0
    if fields is None:
        if not hasattr(node, "model_fields"):
            return 0
        fields = [
            name for name in node.model_fields
            if name != "field_provenance"
        ]
    stamped = 0
    for path in fields:
        if path in fp_map:
            continue  # already stamped — don't clobber
        try:
            stamp_field_provenance(node, path, writer=writer)
            stamped += 1
        except Exception:
            continue
    return stamped


__all__ = [
    "FieldProvenance",
    "record_field_write",
    "stamp_field_provenance",
    "explain_field",
    "migrate_node_provenance",
]
